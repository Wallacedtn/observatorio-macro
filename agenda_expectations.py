"""Contexto pontual de evento, com fonte e validade próprias."""
import json
from pathlib import Path
import pandas as pd


def _instante(valor):
    ts = pd.Timestamp(valor)
    return ts.tz_localize('UTC') if ts.tzinfo is None else ts.tz_convert('UTC')


def resultado_curado(item, *, now=None):
    """Resultado pós-divulgação só com fonte e data de coleta.

    Resultado sem ``resultado_fonte`` + ``resultado_coletado_em`` (ou
    texto/curto) não entra: número solto na curadoria não vira fato.
    ``resultado_exibir_ate`` limita a exibição; sem ele, vale a janela
    padrão do chamador (evento + 2 dias).
    """
    if not isinstance(item, dict):
        return None
    if not (item.get('resultado_fonte')
            and item.get('resultado_coletado_em')):
        return None
    if item.get('resultado') is None and not (
            item.get('resultado_texto') or item.get('resultado_curto')):
        return None
    if now is not None and item.get('resultado_exibir_ate'):
        try:
            if _instante(now) >= _instante(item['resultado_exibir_ate']):
                return None
        except (ValueError, TypeError):
            return None
    return {k: v for k, v in item.items() if k.startswith('resultado')}


def event_expectation(event, event_end, *, now=None, path=None):
    text=str(event).casefold()
    # Consenso curado geral da agenda: só entra com fonte, data do
    # evento e validade; vencido ou de outro evento, some. Sem fonte
    # gratuita estruturada de consenso (Broadcast/Valor/Bloomberg são
    # pagos), a curadoria é manual e datada — nunca Focus de outra
    # série disfarçado de esperado.
    #
    # Pós-divulgação (23/12/2026): valid_until é o frescor da coleta
    # do consenso, não o fim da exibição. O IPCA-15 tinha
    # valid_until = 12:00Z = 09:00 de Brasília, o instante exato da
    # divulgação: o esperado sumia justamente quando virava o
    # comparável do resultado. Consenso que estava válido até perto
    # da divulgação continua exibível por 2 dias depois do evento
    # (resultado vs esperado vs anterior); consenso vencido muito
    # antes do evento continua fora, e resultado curado só entra
    # com fonte + data de coleta (resultado_curado).
    try:
        curado=json.loads((Path(__file__).parent/'data/agenda/consenso_curado.json').read_text(encoding='utf-8-sig'))
        clock=pd.Timestamp.now(tz='UTC') if now is None else _instante(now)
        dia_evento=pd.Timestamp(event_end).normalize()
        for item in curado.get('consensos',[]):
            if str(item.get('evento_contem','')).casefold() not in text:
                continue
            if dia_evento!=pd.Timestamp(item['data_evento']).normalize():
                continue
            valid_until=_instante(item['valid_until'])
            # Janela pós: até o fim do 2º dia depois do evento
            # (data do evento é dia de Brasília; margem em UTC).
            fim_pos=(dia_evento+pd.Timedelta(days=3)).tz_localize('UTC')
            valido_ate_a_divulgacao=valid_until>=(
                dia_evento-pd.Timedelta(days=1)).tz_localize('UTC')
            if clock<valid_until or (
                    valido_ate_a_divulgacao and clock<fim_pos):
                saida={'curado':True, **item}
                # Resultado coletado depois do relógio da edição não
                # vaza pra trás (replay pré-divulgação não sabe o fato).
                coletado=str(item.get('resultado_coletado_em') or '')
                if coletado and clock.tz_convert(
                        'America/Sao_Paulo').strftime('%Y-%m-%d')<coletado:
                    for chave in [k for k in saida
                                  if k.startswith('resultado')]:
                        saida.pop(chave)
                if resultado_curado(item, now=clock) is None:
                    for chave in [k for k in saida
                                  if k.startswith('resultado')]:
                        saida.pop(chave)
                return saida
    except (OSError,ValueError,KeyError,TypeError):
        pass
    if not any(term in text for term in ('bce:', 'ecb:')) or 'monetária' not in text:
        return None
    try:
        payload=json.loads(Path(path or Path(__file__).parent/'data/agenda/expectativa_bce.json').read_text(encoding='utf-8-sig'))
        clock=pd.Timestamp.now(tz='UTC') if now is None else _instante(now)
        if clock>=pd.Timestamp(payload['valid_until']) or clock<pd.Timestamp(payload['verified_at'],tz='UTC'):
            return None
        if pd.Timestamp(event_end).date()!=pd.Timestamp(payload['event_date']).date():
            return None
        return payload
    except (OSError,ValueError,KeyError,TypeError):
        return None

def agenda_reference(event, overview):
    """Associa apenas medidas equivalentes; não transforma último dado em consenso."""
    import math
    import unicodedata
    text=''.join(c for c in unicodedata.normalize('NFKD',str(event).casefold()) if not unicodedata.combining(c))
    if any(word in text for word in ('regional','ipca-15','ipca15','ipca 15','focus')):
        return None
    series, field, label, source = {}, '', '', ''
    if 'copom' in text or 'selic' in text:
        series,field,label,source=overview.get('selic',{}),'valor','Selic vigente (% a.a.)','https://www.bcb.gov.br/controleinflacao/taxaselic'
    elif 'ipca' in text or text == 'indice nacional de precos ao consumidor amplo':
        series,field,label,source=overview.get('ipca',{}),'mensal','IPCA mensal (%)','https://www.ibge.gov.br/estatisticas/economicas/precos-e-custos/9256-indice-nacional-de-precos-ao-consumidor-amplo.html'
    else:
        for terms,key,title in [(('pesquisa mensal de servicos','servicos pms','pms'),'pms','Serviços: variação mensal (%)'),(('pesquisa mensal de comercio','varejo pmc','pmc'),'pmc','Varejo: variação mensal (%)'),(('pesquisa industrial mensal','producao industrial','industria pim','pim'),'pim','Indústria: variação mensal (%)')]:
            if any(term in text for term in terms):
                series,field,label,source=overview.get('atividade',{}).get(key,{}),'mm_pct',title,'https://www.ibge.gov.br/estatisticas/economicas.html'
                break
    try:
        value=float(series[field])
        if not math.isfinite(value):
            return None
        ref=series.get('referencia') or pd.Timestamp(series['data']).strftime('%d/%m/%Y')
        return {'label':label,'value':value,'reference':str(ref),'source':source}
    except (KeyError,ValueError,TypeError):
        return None
