# atualiza_dados_pesados.py
# -*- coding: utf-8 -*-

"""Atualiza as bases que alimentam a versão pública do Observatório Macro.

O site continua offline-first: somente este processo acessa a internet. Depois
da coleta, ``verificar_dados.py`` valida integridade e atualidade antes da
publicação dos arquivos em ``data/``.

Cada coletor é independente: a falha de um não impede os demais de rodar.
Falha PARCIAL não impede publicar o resto: ``main()`` grava
``data/status_coleta.json`` confessando as falhas (status "parcial"), lista
no log e retorna 0, para a automação commitar/publicar o que coletou — o
site declara a idade de cada base, então base velha aparece como velha.
Retorna 1 só quando NENHUM coletor teve sucesso: aí não há resto para publicar
e sucesso seria falso.
"""

import os
import signal
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/Sao_Paulo")

# Status honesto da coleta (publicado junto com data/): parcial confessa.
STATUS_COLETA_PATH = Path(__file__).resolve().parent / "data" / "status_coleta.json"


def _agora() -> datetime:
    return datetime.now(LOCAL_TZ)


def _exigir_nao_vazio(nome: str, obj):
    """Coletor principal vazio não é sucesso silencioso."""
    if obj is None:
        raise RuntimeError(f"{nome}: coletor retornou None")
    try:
        n = len(obj)
    except TypeError:
        return obj
    if n == 0:
        raise RuntimeError(f"{nome}: coletor retornou vazio")
    if isinstance(obj, dict):
        vazias = [k for k, v in obj.items()
                  if v is None or (hasattr(v, "__len__") and len(v) == 0)]
        if vazias:
            raise RuntimeError(
                f"{nome}: séries vazias no retorno: {', '.join(map(str, vazias))}")
    return obj


def _gravar_status_coleta(falhas, sucessos: int) -> dict:
    """Grava data/status_coleta.json (atômico) e devolve o payload."""
    from escrita_atomica import salvar_json_atomico

    status = "ok" if not falhas else ("parcial" if sucessos else "erro")
    # Fallback oficial que salvou uma série não é sucesso silencioso:
    # entra como aviso nomeado (a série está fresca, a via mudou).
    try:
        from ibge_fallback import AVISOS_FALLBACK
        avisos = list(AVISOS_FALLBACK)
    except Exception:
        avisos = []
    payload = {
        "gerado_em": _agora().isoformat(timespec="seconds"),
        "status": status,
        "coletores_ok": sucessos,
        "falhas": [{"coletor": nome, "erro": erro} for nome, erro in falhas],
        "avisos": avisos,
    }
    try:
        salvar_json_atomico(STATUS_COLETA_PATH, payload, ensure_ascii=False)
    except Exception as e:  # status não pode derrubar a publicação do resto
        print(f"    ⚠ Não consegui gravar status_coleta.json: {e}")
    return payload


import pandas as pd

from curvas_anbima import atualizar_todas_as_curvas
from ibovespa_ipea import atualizar_historico_ibovespa
from dados_curto_prazo_br import atualizar_cache_curto_prazo
from tesouro_direto import atualizar_cache_tesouro_bruto
from dados_focus import atualizar_cache_focus
from balanca_comercial_bcb import atualizar_csv_balanca_comercial
from risco_brasil_spread_10y import atualizar_spread_10y
from dados_macro_fiscal_br import (
    atualizar_divida_bruta_csv,
    atualizar_resultado_primario_csv,
    atualizar_pnad_desemprego_csv,
)
from ipca_ibge import (atualizar_ipca_grupos_csv, atualizar_ipca_mensal_csv,
                       atualizar_ipca15_mensal_csv)
from caged_saldo_brasil import atualizar_caged_saldo_brasil_csv
from fgv_confianca import atualizar_fgv_indice, rebuild_sondagens_fgv_consolidado, importar_sondagens_fgv_csv_wide
from ibcbr_bcb import atualizar_ibcbr_csv
from atividade_ibge import (
    atualizar_pib_trimestral_csv,
    atualizar_pim_csv,
    atualizar_pmc_csv,
    atualizar_pms_csv,
)
from noticias import atualizar_noticias_multifonte_csv
from mercados_globais import atualizar_mercados_globais_csv
from dados_faltantes_coletores import atualizar_dados_faltantes
from agenda_releases import atualizar_agenda_releases_csv, validar_status_agenda_releases_ou_erro
from credito_bcb import atualizar_credito_bcb
from nucleos_externo_bcb import atualizar_nucleos_externo
from divida_dpf_tesouro import atualizar_divida_dpf





# Teto da coleta INTEIRA: passou dele, corta onde estiver, confessa no
# status e publica o resto (parcial). Sem isso, coletor travado segurava
# a automação por >15 min (crédito/balança BCB, 22/12/2026). SIGALRM é
# Unix (CI); no Windows valem os tetos por requisição/coletor.
COLETA_TETO_PADRAO_S = 720.0
_ESTADO_COLETA: dict = {"falhas": [], "sucessos": []}


class _TetoColeta(BaseException):
    """BaseException de propósito: except Exception dos coletores não
    pode engolir o corte do teto e seguir coletando."""


def main() -> int:
    teto = float(os.getenv("COLETA_TETO_S", "") or COLETA_TETO_PADRAO_S)
    usa_alarme = (hasattr(signal, "SIGALRM")
                  and threading.current_thread() is threading.main_thread())
    if not usa_alarme:
        return _main_coleta()
    anterior = signal.signal(
        signal.SIGALRM,
        lambda *_: (_ for _ in ()).throw(
            _TetoColeta(f"teto da coleta ({teto:.0f}s) estourado")))
    signal.setitimer(signal.ITIMER_REAL, teto)
    try:
        return _main_coleta()
    except _TetoColeta as erro:
        signal.setitimer(signal.ITIMER_REAL, 0)
        falhas = _ESTADO_COLETA["falhas"]
        sucessos = _ESTADO_COLETA["sucessos"]
        falhas.append(("Teto da coleta", str(erro)))
        _gravar_status_coleta(falhas, len(sucessos))
        print(f"    ⏱ {erro}: cortando e publicando o resto "
              f"({len(sucessos)} coletor(es) ok).")
        return 0 if sucessos else 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, anterior)


def _main_coleta() -> int:
    falhas: list[tuple[str, str]] = []
    sucessos: list[str] = []
    _ESTADO_COLETA["falhas"] = falhas
    _ESTADO_COLETA["sucessos"] = sucessos

    print("=" * 80)
    print(f"[{_agora()}] Iniciando atualização de dados pesados...")
    print("=" * 80)

    # 0) Séries SGS (Selic/CDI/PTAX)
    try:
        print("[0/11] Atualizando cache SGS (Selic/CDI/PTAX)...")
        sgs = atualizar_cache_curto_prazo() or {}
        if sgs.get("ok"):
            sucessos.append("SGS curto prazo")
        for nome_serie, erro_serie in (sgs.get("falhas") or {}).items():
            falhas.append((f"SGS curto prazo/{nome_serie}", erro_serie))
        if sgs.get("falhas"):
            print(f"    ⚠ SGS curto prazo parcial: ok={sgs.get('ok')} "
                  f"falhas={list(sgs['falhas'])} (cache anterior preservado).")
        else:
            print("    ✔ SGS curto prazo ok.")
    except Exception as e:
        falhas.append(("SGS curto prazo", str(e)))
        print(f"    ❌ Erro ao atualizar SGS curto prazo: {e}")

    # 1) Focus – expectativas anuais, Top5 e Mensais
    try:
        print("[1/11] Atualizando cache do Focus (anuais + Top5 + Mensais)...")
        atualizar_cache_focus()
        sucessos.append("ok")
        print("    ✔ Focus (anuais + Top5 + Mensais) ok.")
    except Exception as e:
        falhas.append(("Focus", str(e)))
        print(f"    ❌ Erro ao atualizar Focus: {e}")

    # 2) Curvas ANBIMA
    try:
        print("[2/11] Atualizando curvas ANBIMA...")
        atualizar_todas_as_curvas()
        sucessos.append("ok")
        print("    ✔ Curvas ANBIMA ok.")
    except Exception as e:
        falhas.append(("Curvas ANBIMA", str(e)))
        print(f"    ❌ Erro ao atualizar curvas ANBIMA: {e}")

    # 4) Ibovespa Yahoo (^BVSP), reserva IpeaData
    try:
        print("[4/11] Atualizando histórico Ibovespa (Yahoo ^BVSP; reserva IpeaData)...")
        df_ibov = _exigir_nao_vazio("Ibovespa", atualizar_historico_ibovespa())
        sucessos.append("ok")
        print(f"    ✔ Ibovespa ok ({len(df_ibov)} linhas).")
    except Exception as e:
        falhas.append(("Ibovespa", str(e)))
        print(f"    ❌ Erro ao atualizar Ibovespa: {e}")

    # 5) Tesouro Direto
    try:
        print("[5/11] Atualizando histórico Tesouro Direto...")
        df_td = _exigir_nao_vazio("Tesouro Direto", atualizar_cache_tesouro_bruto())
        sucessos.append("ok")
        print(f"    ✔ Tesouro Direto ok ({len(df_td)} linhas).")
    except Exception as e:
        falhas.append(("Tesouro Direto", str(e)))
        print(f"    ❌ Erro ao atualizar Tesouro Direto: {e}")
    
    # 7) Balança Comercial – saldo mensal (BCB/SGS)
    try:
        print("[7/11] Atualizando balança comercial mensal (BCB/SGS)...")
        atualizar_csv_balanca_comercial()  # gera data/setor_externo/balanca_comercial_mensal_usd.csv
        sucessos.append("ok")
        print("    ✔ Balança Comercial ok.")
    except Exception as e:
        falhas.append(("Balança Comercial", str(e)))
        print(f"    ❌ Erro ao atualizar Balança Comercial: {e}")
    
    # 8) Dívida Bruta GG (% PIB)
    try:
        print("[8/11] Atualizando Dívida Bruta GG (% PIB)...")
        df_div = _exigir_nao_vazio("Dívida Bruta GG", atualizar_divida_bruta_csv())
        sucessos.append("ok")
        print(f"    ✔ Dívida Bruta GG ok ({len(df_div)} linhas).")
    except Exception as e:
        falhas.append(("Dívida Bruta GG", str(e)))
        print(f"    ❌ Erro ao atualizar Dívida Bruta GG: {e}")
    
    # 9) Resultado Primário GC (R$ bi nominais)
    try:
        print("[9/11] Atualizando Resultado Primário GC (R$ bi)...")
        df_prim = _exigir_nao_vazio("Resultado Primário", atualizar_resultado_primario_csv())
        sucessos.append("ok")
        print(f"    ✔ Resultado Primário ok ({len(df_prim)} linhas).")
    except Exception as e:
        falhas.append(("Resultado Primário", str(e)))
        print(f"    ❌ Erro ao atualizar Resultado Primário: {e}")

    # 9c) PNAD – taxa de desocupação (IBGE/SIDRA)
    try:
        print("[9c] Atualizando PNAD – taxa de desocupação (SIDRA)...")
        df_pnad = _exigir_nao_vazio("PNAD", atualizar_pnad_desemprego_csv())
        sucessos.append("ok")
        print(f"    ✔ PNAD desemprego ok ({len(df_pnad)} linhas).")
    except Exception as e:
        falhas.append(("PNAD desemprego", str(e)))
        print(f"    ❌ Erro ao atualizar PNAD desemprego: {e}")
    
    # 10) Novo Caged – saldo de empregos formais
    try:
        print("[10/11] Atualizando Novo Caged – saldo de empregos formais...")
        df_caged = _exigir_nao_vazio("Caged", atualizar_caged_saldo_brasil_csv())
        sucessos.append("ok")
        print(f"    ✔ Caged saldo ok ({len(df_caged)} linhas).")
    except Exception as e:
        falhas.append(("Caged saldo", str(e)))
        print(f"    ❌ Erro ao atualizar Caged saldo: {e}")
    
    # 11) IPCA mensal (IBGE/SIDRA)
    try:
        print("[11/11] Atualizando IPCA mensal (IBGE/SIDRA)...")
        df_ipca = _exigir_nao_vazio("IPCA mensal", atualizar_ipca_mensal_csv())  # gera data/precos/ipca_mensal_ibge.csv
        sucessos.append("ok")
        print(f"    ✔ IPCA mensal ok ({len(df_ipca)} linhas).")
    except Exception as e:
        falhas.append(("IPCA mensal", str(e)))
        print(f"    ❌ Erro ao atualizar IPCA mensal: {e}")

    # 11b) IPCA-15 mensal (IBGE/SIDRA)
    try:
        print("[11b] Atualizando IPCA-15 mensal (IBGE/SIDRA)...")
        df_ipca15 = _exigir_nao_vazio("IPCA-15", atualizar_ipca15_mensal_csv())  # gera data/precos/ipca15_mensal_ibge.csv
        sucessos.append("ok")
        print(f"    ✔ IPCA-15 mensal ok ({len(df_ipca15)} linhas).")
    except Exception as e:
        falhas.append(("IPCA-15 mensal", str(e)))
        print(f"    ❌ Erro ao atualizar IPCA-15 mensal: {e}")
    
    # 11c) IPCA por grupo – contribuição em p.p. (IBGE/SIDRA 7060)
    try:
        print("[11c] Atualizando IPCA por grupo (contribuição, IBGE/SIDRA)...")
        df_grupos = _exigir_nao_vazio("IPCA por grupo", atualizar_ipca_grupos_csv())
        sucessos.append("ok")
        print(f"    ✔ IPCA por grupo ok ({len(df_grupos)} linhas).")
    except Exception as e:
        falhas.append(("IPCA por grupo", str(e)))
        print(f"    ❌ Erro ao atualizar IPCA por grupo: {e}")

    # 12) FGV – Índices de Confiança (Antecedentes)
    # Importação manual, cada índice e o consolidado são independentes:
    # a falha de um não impede os demais, mas entra na lista final.
    print("[12/12] Atualizando índices de confiança (ICC/ICI/ICS/ICOM/ICST/ICE)...")
    falhas_antes_fgv = len(falhas)

    # O CSV manual serve apenas como histórico-base. As divulgações
    # públicas mais recentes da FGV são sempre tentadas em seguida.
    raw_wide = Path(__file__).resolve().parent / "data" / "sondagens_fgv" / "indicadoresatualizado.csv"
    if raw_wide.exists() and raw_wide.stat().st_size > 0:
        try:
            importar_sondagens_fgv_csv_wide(
                raw_wide,
                salvar_individual=True,
                atualizar_consolidado=False,
            )
        except Exception as e:
            falhas.append(("FGV importação CSV manual", str(e)))
            print(f"    ❌ Erro ao importar CSV manual FGV: {e}")

    # O histórico completo já está nos CSVs. Na rotina diária, consultar
    # apenas os releases recentes evita percorrer centenas de PDFs antigos
    # e mantém a atualização dentro do limite do GitHub Actions.
    for s in ["ICC", "ICI", "ICS", "ICOM", "ICST", "ICE"]:
        try:
            atualizar_fgv_indice(
                s,
                max_meses=3,
                max_pages=1,
                sleep_s=0.05,
                update_consolidado=False,
            )
        except Exception as e:
            falhas.append((f"FGV {s}", str(e)))
            print(f"    ❌ Erro FGV {s}: {e}")

    try:
        rebuild_sondagens_fgv_consolidado()
    except Exception as e:
        falhas.append(("FGV consolidado", str(e)))
        print(f"    ❌ Erro ao reconstruir consolidado FGV: {e}")

    if len(falhas) == falhas_antes_fgv:
        sucessos.append("ok")
        print("    ✔ FGV ok.")

    # 13) IBC-Br (BCB/SGS) – atividade (coincidente)
    try:
        print("[13/13] Atualizando IBC-Br (BCB/SGS)...")
        out_path = atualizar_ibcbr_csv()  # gera data/atividade/ibcbr.csv
        df_ibc = pd.read_csv(out_path)
        sucessos.append("ok")
        print(f"    ✔ IBC-Br ok ({len(df_ibc)} linhas).")
    except Exception as e:
        falhas.append(("IBC-Br", str(e)))
        print(f"    ❌ Erro ao atualizar IBC-Br: {e}")

    # 14) IBGE Coincidentes – PIM/PMS/PMC (SIDRA -> CSV)
    # Cada série é independente: uma falha não pula as outras.
    print("[14/14] Atualizando IBGE Coincidentes (PIM/PMS/PMC)...")
    ibge_ok = []
    for nome_ibge, atualizar_ibge in (
        ("PIM", atualizar_pim_csv),
        ("PMS", atualizar_pms_csv),
        ("PMC", atualizar_pmc_csv),
    ):
        try:
            df_ibge = _exigir_nao_vazio("IBGE", atualizar_ibge())
            ibge_ok.append(f"{nome_ibge} ok ({len(df_ibge)} linhas)")
            sucessos.append(f"IBGE {nome_ibge}")
        except Exception as e:
            falhas.append((f"IBGE {nome_ibge}", str(e)))
            print(f"    ❌ Erro ao atualizar IBGE {nome_ibge}: {e}")
    if len(ibge_ok) == 3:
        print(f"    ✔ {' | '.join(ibge_ok)}.")
    elif ibge_ok:
        print(f"    ⚠ IBGE Coincidentes parcial: {' | '.join(ibge_ok)}.")

    # 14a) PIB trimestral e componentes da demanda (IBGE/SIDRA)
    try:
        print("[14a] Atualizando PIB trimestral e componentes da demanda...")
        df_pib = _exigir_nao_vazio("PIB", atualizar_pib_trimestral_csv())
        sucessos.append("ok")
        print(f"    ✔ PIB trimestral ok ({len(df_pib)} trimestres).")
    except Exception as e:
        falhas.append(("PIB trimestral", str(e)))
        print(f"    ❌ Erro ao atualizar PIB trimestral: {e}")

    # 14b) Crédito e condições financeiras – BCB/SGS
    try:
        print("[14b] Atualizando crédito e condições financeiras (BCB/SGS)...")
        series_credito = _exigir_nao_vazio("Crédito BCB", atualizar_credito_bcb())
        total_linhas = sum(len(df) for df in series_credito.values())
        sucessos.append("ok")
        print(f"    ✔ Crédito BCB ok ({len(series_credito)} séries; {total_linhas} linhas).")
    except Exception as e:
        falhas.append(("Crédito BCB", str(e)))
        print(f"    ❌ Erro ao atualizar crédito BCB: {e}")

    # 14c) Núcleos/difusão do IPCA e setor externo realizado – BCB/SGS
    try:
        print("[14c] Atualizando núcleos/difusão IPCA e setor externo (BCB/SGS)...")
        series_ne = _exigir_nao_vazio("Núcleos/externo", atualizar_nucleos_externo())
        total_linhas = sum(len(df) for df in series_ne.values())
        sucessos.append("ok")
        print(f"    ✔ Núcleos/externo ok ({len(series_ne)} séries; {total_linhas} linhas).")
    except Exception as e:
        falhas.append(("Núcleos/externo", str(e)))
        print(f"    ❌ Erro ao atualizar núcleos/externo: {e}")

    # 14d) Estoque DPF nominal (mercado) – Tesouro Transparente/CKAN
    try:
        print("[14d] Atualizando estoque da Dívida Pública Federal (Tesouro)...")
        df_dpf = _exigir_nao_vazio("DPF", atualizar_divida_dpf())
        sucessos.append("ok")
        print(f"    ✔ DPF ok ({len(df_dpf)} meses; último "
              f"R$ {df_dpf['valor'].iloc[-1]:.2f} tri).")
    except Exception as e:
        falhas.append(("DPF", str(e)))
        print(f"    ❌ Erro ao atualizar DPF: {e}")

    # 15) Notícias – multi-fonte (Brasil + Global)
    try:
        print("[15/15] Atualizando notícias (multi-fonte: Brasil + Global)...")
        df_news = _exigir_nao_vazio("Notícias", atualizar_noticias_multifonte_csv(
            max_total=320,
            max_items_por_fonte=80,
            baixar_imagens=False,
            max_imagens=0,
            baixar_conteudo=True,
            max_conteudo_items=60,
            conteudo_lookback_days=14,
        ))
        sucessos.append("ok")
        print(f"    ✔ Notícias ok ({len(df_news)} itens).")
        print("    ✔ Curadoria por regras será calculada pelo site, sem API externa.")
    except Exception as e:
        falhas.append(("Notícias", str(e)))
        print(f"    ❌ Erro ao atualizar Notícias: {e}")

    # 16) Mercados Globais – histórico usado no painel
    try:
        print("[16/16] Atualizando Mercados Globais...")
        df_mundo = _exigir_nao_vazio("Mercados Globais", atualizar_mercados_globais_csv())  # gera data/mundo/mercados_globais.csv
        sucessos.append("ok")
        print(f"    ✔ Mercados Globais ok ({len(df_mundo)} dias no CSV).")
    except Exception as e:
        falhas.append(("Mercados Globais", str(e)))
        print(f"    ❌ Erro ao atualizar Mercados Globais: {e}")

    # 16a) Dados faltantes (minério TIO=F, DXY, IFIX, DI janeiro B3):
    # CSV próprio por série; falha parcial confessa nomeada no
    # status_coleta e não derruba a rodada nem as outras séries.
    try:
        print("[16a] Atualizando dados faltantes (minério/DXY/IFIX/DI)...")
        faltantes = atualizar_dados_faltantes()
        for nome_faltante, item in (faltantes or {}).items():
            if item.get("ok"):
                sucessos.append("ok")
                print(f"    ✔ {nome_faltante} ok ({item.get('linhas')} linhas).")
            else:
                falhas.append((f"Dados faltantes: {nome_faltante}",
                               str(item.get("erro") or "falha sem detalhe")))
                print(f"    ❌ {nome_faltante}: {item.get('erro')}")
    except Exception as e:
        falhas.append(("Dados faltantes", str(e)))
        print(f"    ❌ Erro ao atualizar dados faltantes: {e}")

    # 16b) Diferencial nominal de juros 10Y (derivado de ANBIMA + Treasury 10y)
    # Deve rodar depois de Mercados Globais, que consolida o ^TNX/Yahoo.
    try:
        print("[16b] Recalculando diferencial de juros 10Y Brasil-EUA...")
        df_spread = _exigir_nao_vazio("Diferencial 10Y", atualizar_spread_10y())
        sucessos.append("ok")
        print(f"    ✔ Diferencial 10Y ok ({len(df_spread)} observações).")
    except Exception as e:
        falhas.append(("Diferencial 10Y", str(e)))
        print(f"    ❌ Erro ao recalcular diferencial 10Y: {e}")

    # 16c) Agenda macro – calendário de releases do painel
    try:
        print("[16c] Atualizando agenda macro (releases BR/EUA/Europa)...")
        csv_path, status_path = atualizar_agenda_releases_csv()
        # strict=True: a agenda é a última etapa, então validar aqui não
        # derruba nenhum coletor anterior — só impede ✔/exit 0 quando o
        # status gerado diz que a atualização foi insuficiente.
        validar_status_agenda_releases_ou_erro(status_path, strict=True)
        sucessos.append("ok")
        print(f"    ✔ Agenda ok ({csv_path} | {status_path}).")
    except Exception as e:
        falhas.append(("Agenda", str(e)))
        print(f"    ❌ Erro ao atualizar Agenda: {e}")

    payload = _gravar_status_coleta(falhas, len(sucessos))
    print("=" * 80)
    if falhas and sucessos:
        print(
            f"[{_agora()}] Fim da atualização PARCIAL "
            f"({len(sucessos)} coletor(es) ok, {len(falhas)} falha(s)) — "
            "publica o resto; status_coleta.json confessa:"
        )
        for nome_falha, erro_falha in falhas:
            print(f"    ❌ {nome_falha}: {erro_falha}")
        print("=" * 80)
        return 0
    if falhas:
        print(
            f"[{_agora()}] Fim da atualização COM FALHAS "
            f"({len(falhas)} coletor(es), nenhum ok — nada para publicar):"
        )
        for nome_falha, erro_falha in falhas:
            print(f"    ❌ {nome_falha}: {erro_falha}")
        print("=" * 80)
        return 1
    print(f"[{_agora()}] Fim da atualização.")
    print("=" * 80)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
