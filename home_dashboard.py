"""Página inicial terminal: KPIs, curva, Focus, agenda, notícias e matriz.

Só lê arquivos aprovados em ``data/`` (offline-first). Observado, expectativa
(Focus) e interpretação (matriz) aparecem rotulados e separados. Fonte fora da
auditoria = painel com ausência declarada, nunca número inventado.
"""
from pathlib import Path
import html
import numpy as np
import pandas as pd
import altair as alt
import streamlit as st
from observation_changes import overview_comparisons
import terminal_shell as term
import abertura_assessor as abertura

SPECS = {
    'ipca': ('Inflação', 'IPCA acumulado em 12 meses', 'precos/ipca_mensal_ibge.csv', 'IBGE', 'https://www.ibge.gov.br/estatisticas/economicas/precos-e-custos/9256-indice-nacional-de-precos-ao-consumidor-amplo.html'),
    'ibc': ('Atividade', 'IBC-Br: variação mensal', 'atividade/ibcbr.csv', 'Banco Central', 'https://www.bcb.gov.br/estatisticas/indicadoresconsolidados'),
    'selic': ('Juros', 'Meta Selic', 'curto_prazo/selic_meta_aa.csv', 'Banco Central', 'https://www.bcb.gov.br/controleinflacao/taxaselic'),
}

def number(value, signed=False):
    return f'{value:+.2f}'.replace('.', ',') if signed else f'{value:.2f}'.replace('.', ',')


def history_frame(frame, key):
    """Mantém buracos como ausentes, inclusive nas janelas de inflação."""
    out=frame[['data','valor']].copy()
    out['data']=pd.to_datetime(out['data'],errors='coerce')
    out['valor']=pd.to_numeric(out['valor'],errors='coerce').replace([np.inf,-np.inf],np.nan)
    out=out.dropna(subset=['data']).sort_values('data').drop_duplicates('data',keep='last').set_index('data')
    if out.empty:
        return pd.DataFrame(columns=['data','valor'])
    if key!='selic':
        out.index=out.index.to_period('M').to_timestamp()
        out=out[~out.index.duplicated(keep='last')].asfreq('MS')
        if key=='ipca':
            out['valor']=(1+out['valor']/100).rolling(12,min_periods=12).apply(np.prod,raw=True).sub(1).mul(100)
        else:
            out['valor']=out['valor'].where(out['valor']>0).pct_change(fill_method=None)*100
    return out.reset_index(names='data')


def observations(comparisons):
    items=[]
    for key in ['ipca','ibc']:
        row=comparisons.get(key)
        if not row:
            continue
        if key=='ipca':
            direction='desacelerou' if row['delta']<-.005 else 'acelerou' if row['delta']>.005 else 'ficou estável'
            title=f'A inflação em 12 meses {direction}.'
            implication=('A pressão acumulada diminuiu, mas isso não significa que os preços caíram. A próxima leitura precisa confirmar a evolução.' if row['delta']<-.005 else 'Acompanhar a composição do índice e as próximas leituras ajuda a avaliar a persistência da inflação.')
        else:
            direction='recuou' if row['current']<-.005 else 'avançou' if row['current']>.005 else 'ficou estável'
            title=f'A atividade {direction} no mês.'
            implication='O IBC-Br é um indicador de atividade, não o PIB. Compare o movimento com indústria, serviços e varejo antes de concluir sobre o ciclo.'
        items.append({'key':key,'title':title,'implication':implication,**row})
    return items


@st.cache_data(show_spinner=False, max_entries=12)
def _history(path, modified, size, key):
    return history_frame(pd.read_csv(path),key)


def _head(title, subtitle):
    return (f'<div class="term-panel-head"><h2><i>▸</i>{html.escape(title)}</h2>'
            f'<small>{html.escape(subtitle)}</small></div>')


def _absence(title, subtitle, message):
    return term.panel_html(title, subtitle, f'<p class="term-absence">{html.escape(message)}</p>')


def _curve_panel(root, approved):
    if term.SRC_CURVAS not in approved:
        st.markdown(_absence('Curva de juros ANBIMA', 'prefixada · observado',
                             'Fonte fora da leitura aprovada nesta auditoria; curva omitida.'), unsafe_allow_html=True)
        return
    curve = term.curve_data(root)
    if not curve:
        st.markdown(_absence('Curva de juros ANBIMA', 'prefixada · observado',
                             'Curva indisponível na base local.'), unsafe_allow_html=True)
        return
    with st.container(border=True):
        subtitle = f"prefixada · {curve['date']:%d/%m/%Y}"
        if curve.get('previous_day_date') is not None:
            subtitle += f" vs pregão anterior {curve['previous_day_date']:%d/%m/%Y}"
        elif curve['previous_date'] is not None:
            subtitle += f" vs {curve['previous_date']:%d/%m/%Y}"
        st.markdown(_head('Curva de juros ANBIMA', subtitle), unsafe_allow_html=True)
        frames = [pd.DataFrame({'anos': curve['years'], 'taxa': curve['rates'],
                                'serie': f"Atual ({curve['date']:%d/%m})"})]
        if curve['previous_rates']:
            frames.append(pd.DataFrame({'anos': curve['previous_years'],
                                        'taxa': curve['previous_rates'],
                                        'serie': f"Há ~1 mês ({curve['previous_date']:%d/%m})"}))
        chart_frame = pd.concat(frames, ignore_index=True)
        chart = (
            alt.Chart(chart_frame)
            .mark_line(point=True, strokeWidth=2)
            .encode(
                x=alt.X('anos:Q', title='Prazo (anos)'),
                y=alt.Y('taxa:Q', title='Taxa prefixada (% a.a.)', scale=alt.Scale(zero=False)),
                color=alt.Color('serie:N', title=None,
                                scale=alt.Scale(range=['#f5a623', '#7d8aa5'])),
                tooltip=[alt.Tooltip('serie:N', title='Curva'),
                         alt.Tooltip('anos:Q', title='Prazo (anos)', format='.1f'),
                         alt.Tooltip('taxa:Q', title='Taxa (% a.a.)', format='.2f')],
            )
            .properties(height=210)
            .configure_view(strokeOpacity=0)
            .configure_axis(labelColor='#9fb0c3', titleColor='#9fb0c3', gridColor='#1d2a3a')
            .configure_legend(labelColor='#d7e1ee')
        )
        st.altair_chart(chart, width='stretch')
        has_delta = curve['previous_date'] is not None
        has_day = curve.get('previous_day_date') is not None
        def delta_cell(value):
            tone = 'dn' if (value or 0) > 0 else 'up' if (value or 0) < 0 else ''
            text = term.fmt_br(value, 0, ' bp', signed=True) if value is not None else '—'
            return f"<td class='num term-{tone}'>{text}</td>"
        rows = ''.join(
            f"<tr><td>{v['label']}</td><td class='num'>{term.fmt_br(v['rate'], 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(v['real'], 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(v.get('breakeven'), 2, '%')}</td>"
            + (delta_cell(v.get('delta_day_bp')) if has_day else '')
            + (delta_cell(v['delta_bp']) if has_delta else '')
            + "</tr>"
            for v in curve['vertices']
        )
        notes = []
        if not has_day:
            notes.append('Sem curva do pregão anterior na base aprovada (histórico ANBIMA acumula por dia de coleta, sem backfill); Δ do dia omitido, não estimado.')
        if not has_delta:
            notes.append('Sem curva de ~1 mês atrás na base aprovada; comparação mensal omitida.')
        note = ''.join(f'<p class="term-note">{n}</p>' for n in notes)
        delta_head = ('<th class="num">Δ pregão ant.</th>' if has_day else '') + \
                     ('<th class="num">Δ ~1 mês</th>' if has_delta else '')
        st.markdown(
            '<table class="term-table"><thead><tr><th>Vértice</th><th class="num">Prefixada</th>'
            f'<th class="num">IPCA+</th><th class="num">Breakeven (Fisher)</th>{delta_head}</tr></thead>'
            f'<tbody>{rows}</tbody></table>{note}',
            unsafe_allow_html=True,
        )


def _focus_panel(root, approved):
    if term.SRC_FOCUS not in approved:
        st.markdown(_absence('Expectativa de mercado — Focus', 'BCB · expectativa',
                             'Fonte fora da leitura aprovada nesta auditoria; Focus omitido.'), unsafe_allow_html=True)
        return
    focus = term.focus_rows(root)
    if not focus:
        st.markdown(_absence('Expectativa de mercado — Focus', 'BCB · expectativa',
                             'Medianas indisponíveis na base local.'), unsafe_allow_html=True)
        return
    rows = ''
    for row in focus['rows']:
        def rev_cell(revision):
            tone = term._tone(revision, up_is_bad=row.get('up_is_bad', True)) \
                if revision is not None and abs(revision) >= 0.005 else ''
            return (f"<td class='num term-{tone}'>"
                    f"{term.fmt_br(revision, 2, '', signed=True) if revision is not None else '—'}</td>")
        rows += (
            f"<tr><td>{html.escape(row['label'])}</td>"
            f"<td class='num'>{term.fmt_br(row['current'], row['decimals'])}</td>"
            f"<td class='num'>{term.fmt_br(row['next'], row['decimals'])}</td>"
            + rev_cell(row['revision']) + rev_cell(row.get('revision_next')) + "</tr>"
        )
    extra = term.focus_extra(root)
    extra_lines = []
    if extra['divergence']:
        div = ' · '.join(
            f"{item['label']} {term.fmt_br(item['diff'], 2, item['suffix'], signed=True)}"
            for item in extra['divergence'])
        extra_lines.append(
            f"Top5 (instituições mais assertivas) − consenso {extra['divergence'][0]['year']}: {div}")
    if extra['ipca_next_month']:
        nxt = extra['ipca_next_month']
        extra_lines.append(
            f"IPCA {nxt['periodo'].strftime('%m/%Y')} (próxima divulgação) Focus: "
            f"{term.fmt_br(nxt['mediana'], 2, '%')}"
            + (f" · desvio {term.fmt_br(nxt['desvio'], 2, ' p.p.')} · {nxt['respondentes']} resp."
               if nxt['desvio'] is not None and nxt['respondentes'] else ""))
    extra_lines.extend(abertura.focus_openings(root))
    body = (
        '<table class="term-table"><thead><tr><th>Indicador</th>'
        f"<th class='num'>{focus['current_year']}</th><th class='num'>{focus['current_year'] + 1}</th>"
        f"<th class='num'>Rev. 4 sem. {focus['current_year']}</th>"
        f"<th class='num'>Rev. 4 sem. {focus['current_year'] + 1}</th></tr></thead>"
        f'<tbody>{rows}</tbody></table>'
        + ''.join(f'<p class="term-note">{html.escape(line)}</p>' for line in extra_lines)
    )
    age_days = (pd.Timestamp.now().normalize() - pd.Timestamp(focus['date']).normalize()).days
    stale = ' · ⚠ boletim defasado (Focus é semanal)' if age_days > 7 else ''
    st.markdown(term.panel_html('Expectativa de mercado — Focus',
                                f"BCB · {focus['date']:%d/%m/%Y}{stale}", body), unsafe_allow_html=True)


def _spread_panel(root, approved):
    warning = 'Diferencial de juros nominais (ANBIMA 10a − UST 10a). Não é EMBI+ nem CDS de risco-país.'
    if term.SRC_DIFERENCIAL not in approved:
        st.markdown(_absence('Diferencial BR–EUA 10 anos', 'observado',
                             'Fonte fora da leitura aprovada nesta auditoria; diferencial omitido. ' + warning),
                    unsafe_allow_html=True)
        return
    frame = term.spread_series(root)
    if frame.empty:
        st.markdown(_absence('Diferencial BR–EUA 10 anos', 'observado',
                             'Arquivo do diferencial ausente na base local. ' + warning),
                    unsafe_allow_html=True)
        return
    last = frame.iloc[-1]
    delta = float(last['spread_pb'] - frame.iloc[-2]['spread_pb']) if len(frame) >= 2 else None
    tone = term._tone(delta, up_is_bad=True)
    window = frame['spread_pb'].tail(252)
    faixa = (f' · faixa das últimas {len(window)} obs.: '
             f'{term.fmt_br(window.min(), 0, " bp")}–{term.fmt_br(window.max(), 0, " bp")}'
             if len(window) >= 20 else '')
    body = (
        f'<div class="term-spread"><b>{term.fmt_br(last["spread_pb"], 0, " bp")}</b>'
        f'<span class="term-{tone}">{term.fmt_br(delta, 0, " bp", signed=True) if delta is not None else ""}'
        f'{" vs obs. anterior" if delta is not None else ""}</span>'
        f"{term.sparkline_svg(frame['spread_pb'].tail(30), tone)}</div>"
        f'<p class="term-note">ANBIMA 10a {term.fmt_br(last.get("br_10y"), 2, "%")} · '
        f'UST 10a {term.fmt_br(last.get("us10y"), 2, "%")} · {pd.Timestamp(last["data"]):%d/%m/%Y}{faixa}<br>{warning}</p>'
    )
    st.markdown(term.panel_html('Diferencial BR–EUA 10 anos', 'observado', body), unsafe_allow_html=True)


def _changes_panel(stories):
    if not stories:
        body = '<p class="term-absence">Ainda não há histórico comparável para esta leitura.</p>'
    else:
        body = ''.join(
            f'<article class="term-change"><span>{SPECS[item["key"]][0].upper()} · '
            f'{item["previous_ref"]:%m/%Y} → {item["current_ref"]:%m/%Y}</span>'
            f'<h3>{html.escape(item["title"])}</h3>'
            f'<div class="term-change-values">{number(item["previous"])}% → {number(item["current"])}% '
            f'<small>({number(item["delta"], True)} p.p.)</small></div>'
            f'<a href="{SPECS[item["key"]][4]}" target="_blank" rel="noopener">Fonte: {SPECS[item["key"]][3]} ↗</a></article>'
            for item in stories
        )
    st.markdown(term.panel_html('Últimas mudanças', 'observado · períodos consecutivos', body),
                unsafe_allow_html=True)


def _news_panel(root, approved):
    """Notícias como seção final da home: tabela completa de até 8 itens."""
    if term.SRC_NOTICIAS not in approved:
        st.markdown(_absence('Notícias — últimos 7 dias', 'fontes oficiais',
                             'Fonte fora da leitura aprovada nesta auditoria; notícias omitidas.'),
                    unsafe_allow_html=True)
        return
    try:
        from conteudo_curadoria import prepare_editorial_news, select_editorial_highlights
        from content_lens import build_content_briefing
        raw = term.read_csv(root, 'data/noticias/noticias.csv')
        curated = prepare_editorial_news(raw, today=pd.Timestamp.now(), days=7)
        selected = select_editorial_highlights(curated, limit=16)
        briefing = build_content_briefing(selected)
        items = list(briefing['items'])
    except Exception:
        items = []
    if not items:
        st.markdown(_absence('Notícias — últimos 7 dias', 'fontes oficiais',
                             'Nenhuma notícia recente na base aprovada.'), unsafe_allow_html=True)
        return
    def _generic(title):
        text = title.strip().lower()
        return text.startswith(('política monetária —', 'politica monetaria —',
                                'inflação e preços —')) or len(text) < 25
    # Título genérico ("Política monetária — X") não é manchete: fora, em vez de
    # rebaixado. Brasil primeiro de verdade; ausência de Brasil é declarada.
    real_items = [i for i in items if not _generic(str(i['title']))]
    real_items.sort(key=lambda i: str(i['scope']).lower() != 'brasil')
    has_brasil = any(str(i['scope']).lower() == 'brasil' for i in real_items)
    items = real_items[:8]
    if not items:
        st.markdown(_absence('Notícias — últimos 7 dias', 'fontes oficiais',
                             'Só itens genéricos de calendário na base dos últimos 7 dias; '
                             'nenhuma manchete real para exibir.'), unsafe_allow_html=True)
        return
    rows = ''
    for item in items:
        link = str(item['link'] or '')
        title = html.escape(str(item['title']))
        if link.startswith(('http://', 'https://')):
            title = f'<a href="{html.escape(link, quote=True)}" target="_blank" rel="noopener">{title} ↗</a>'
        why = str(item['why_it_matters'] or '—')
        if why.startswith(('Pode mudar a trajetória', 'Pode alterar a leitura',
                           'Afeta renda', 'Testa a desinflação', 'Mexe com o custo')):
            why = '—'  # template genérico não é análise; ausência declarada
        summary = str(item.get('summary') or '').strip()
        if len(summary) > 180:
            summary = summary[:177].rstrip() + '…'
        summary_html = f"<small>{html.escape(summary)}</small>" if summary else ""
        rows += (
            f"<tr><td class='num'>{html.escape(str(item['date']))}<small>{html.escape(str(item['scope']))}</small></td>"
            f"<td><strong>{title}</strong>{summary_html}<small>{html.escape(str(item['source']))} · {html.escape(str(item['theme']))}</small></td>"
            f"<td>{html.escape(why)}</td>"
            f"<td>{html.escape(', '.join(str(a) for a in item['assets']))}</td></tr>"
        )
    absence_br = '' if has_brasil else (
        '<p class="term-note">Sem notícias do Brasil na base dos últimos 7 dias — '
        'coleta de fontes brasileiras a verificar.</p>')
    body = ('<table class="term-table"><thead><tr><th>Data</th><th>Manchete / fonte</th>'
            '<th>Por que importa</th><th>Classes sensíveis</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>{absence_br}')
    st.markdown(term.panel_html('Notícias — últimos 7 dias',
                                'fontes oficiais · curadoria por regras, sem síntese de IA', body),
                unsafe_allow_html=True)


def _matrix_panel(data):
    try:
        from investment_lens import build_allocation_view
        allocation = build_allocation_view(data)
    except Exception:
        allocation = []
    if not allocation:
        st.markdown(_absence('Matriz de investimentos', 'interpretação',
                             'Leitura indisponível com as bases aprovadas.'), unsafe_allow_html=True)
        return
    stance = {
        'favorece': ('▲ Favorece', 'up'),
        'pede cautela': ('▼ Cautela', 'dn'),
        'neutro': ('● Neutro', ''),
    }
    rows = ''
    for item in allocation:
        label, tone = stance.get(item.get('stance'), (str(item.get('stance') or '—'), ''))
        rows += (
            f"<tr><td>{html.escape(str(item.get('asset_class') or ''))}</td>"
            f"<td class='term-{tone}'><b>{html.escape(label)}</b></td>"
            f"<td>{html.escape(str(item.get('evidence') or ''))}</td></tr>"
        )
    body = (
        '<table class="term-table"><thead><tr><th>Classe</th><th>Leitura</th>'
        '<th>Evidência</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
    )
    st.markdown(term.panel_html('Matriz de investimentos', 'interpretação · por classe', body),
                unsafe_allow_html=True)


def _global_panel(root, approved):
    """Overnight global completo (70 colunas coletadas, antes só 6 linhas).

    Selo honesto: cada linha tem data de referência própria; snapshot da
    coleta não é tempo real e futuro de madrugada não é prometido.
    """
    if term.SRC_MUNDO not in approved:
        st.markdown(_absence('Overnight global', 'observado · snapshot da coleta',
                             'Fonte fora da leitura aprovada nesta auditoria; overnight omitido.'),
                    unsafe_allow_html=True)
        return
    rows_data = abertura.overnight_rows(root)
    if not rows_data:
        st.markdown(_absence('Overnight global', 'observado · snapshot da coleta',
                             'Mercados globais indisponíveis na base local.'),
                    unsafe_allow_html=True)
        return
    reading = abertura.overnight_reading(rows_data)
    body_parts = []
    if reading:
        body_parts.append(f'<p class="term-note"><b>Leitura:</b> {html.escape(reading)}</p>')
    current_group = None
    rows = ''
    for row in rows_data:
        if row['group'] != current_group:
            current_group = row['group']
            rows += f"<tr><td colspan='4'><b>{html.escape(current_group)}</b></td></tr>"
        age = row.get('age_days')
        ref = row['ref'] + (f" · há {age}d" if age is not None and age > 1 else "")
        rows += (
            f"<tr><td>{html.escape(row['label'])}</td><td class='num'>{html.escape(row['value'])}</td>"
            f"<td class='num term-{row['tone']}'>{html.escape(row['variation_text'])}</td>"
            f"<td class='num'>{html.escape(ref)}</td></tr>"
        )
    body_parts.append(
        '<table class="term-table"><thead><tr><th>Ativo</th><th class="num">Nível</th>'
        '<th class="num">Variação</th><th class="num">Ref.</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '<p class="term-note">Snapshot do último job de coleta (Yahoo/FRED), não é cotação em tempo real; '
        'Ásia/Europa/futuros têm 1 observação por coleta e acumulam histórico a cada execução.</p>')
    st.markdown(term.panel_html('Overnight global', 'observado · snapshot da coleta, sem tempo real',
                                ''.join(body_parts)), unsafe_allow_html=True)


def _opening_panel(root, approved, render_agenda):
    """Hoje em 3 minutos: fechamento anterior (o que mudou) + agenda do dia."""
    close_col, agenda_col = st.columns([1, 1], gap='medium')
    with close_col:
        rows = abertura.brazil_close_rows(root, approved)
        body = ''.join(
            f"<tr><td>{html.escape(r['label'])}</td><td class='num'>{html.escape(r['value'])}</td>"
            f"<td class='num term-{r['tone']}'>{html.escape(r['change'])}</td>"
            f"<td class='num'>{html.escape(r['ref'])}</td></tr>" for r in rows)
        st.markdown(term.panel_html(
            'O que mudou — fechamento anterior', 'observado · último pregão na base',
            '<table class="term-table"><thead><tr><th>Brasil</th><th class="num">Nível</th>'
            '<th class="num">Mudança</th><th class="num">Ref.</th></tr></thead>'
            f'<tbody>{body}</tbody></table>'), unsafe_allow_html=True)
    with agenda_col:
        with st.container(border=True):
            st.markdown(_head('Agenda do dia e próximos', 'hora de Brasília · expectativa Focus quando comparável'),
                        unsafe_allow_html=True)
            render_agenda()


def _real_rate_panel(root, approved, data):
    lines = abertura.real_rate_ruler(root, approved, data)
    if not lines:
        st.markdown(_absence('Régua do juro real', 'observado × expectativa, separados',
                             'Sem insumos aprovados para a régua nesta edição.'), unsafe_allow_html=True)
        return
    rows = ''.join(
        f"<tr><td>{html.escape(line['label'])}</td><td class='num'><b>{html.escape(line['value'])}</b></td>"
        f"<td>{html.escape(line['ruler'])}</td></tr>" for line in lines)
    body = ('<table class="term-table"><thead><tr><th>Medida</th><th class="num">Taxa</th>'
            f'<th>Régua / componentes</th></tr></thead><tbody>{rows}</tbody></table>')
    st.markdown(term.panel_html('Régua do juro real', 'nível + onde está na história · percentil não é previsão',
                                body), unsafe_allow_html=True)


def _profile_panel(data):
    try:
        from investment_lens import build_allocation_view
        allocation = build_allocation_view(data)
    except Exception:
        allocation = []
    profiles = abertura.profile_translation(allocation)
    if not profiles:
        return
    rows = ''.join(
        f"<tr><td><b>{html.escape(item['profile'])}</b></td><td>{html.escape(item['reading'])}</td></tr>"
        for item in profiles)
    body = ('<table class="term-table"><thead><tr><th>Perfil</th><th>Leitura por classe (sem recomendar ativo)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>'
            '<p class="term-note">Tradução da matriz acima para a conversa; peso de carteira depende de suitability, prazo e liquidez.</p>')
    st.markdown(term.panel_html('Tradução por perfil', 'interpretação por regras', body),
                unsafe_allow_html=True)


def _conversation_panel(root, approved, data, agenda_label=None):
    """Conversa pronta copiável na home (antes só o resumo em Alocação)."""
    facts = {'date_label': pd.Timestamp.now().strftime('%d/%m/%Y'), 'agenda': agenda_label}
    try:
        from investment_lens import build_allocation_view, build_investment_lens
        lens = build_investment_lens(data, build_allocation_view(data))
        facts['regime'] = f"{lens['regime']} — {lens['title']}"
    except Exception:
        pass
    if term.SRC_MUNDO in approved:
        facts['overnight'] = abertura.overnight_reading(abertura.overnight_rows(root))
    for row in abertura.brazil_close_rows(root, approved):
        if row['label'] == 'Ibovespa' and row['value'] != '—':
            facts['ibov'] = f"Ibovespa {row['value']} ({row['change']}, {row['ref']})"
        if row['label'].startswith('Dólar') and row['value'] != '—':
            facts['ptax'] = f"dólar PTAX {row['value']} ({row['change']})"
        if row['label'].startswith('Prefixada 5a') and row['value'] != '—':
            facts['pre5'] = f"prefixada 5a {row['value']} ({row['change']})"
    if term.SRC_FOCUS in approved:
        focus = term.focus_rows(root)
        if focus:
            bits = [f"{r['label']} {focus['current_year']} {term.fmt_br(r['current'], r['decimals'])}"
                    for r in focus['rows']]
            facts['focus'] = ' · '.join(bits) + f" (boletim {focus['date']:%d/%m/%Y})"
    ruler = abertura.real_rate_ruler(root, approved, data)
    if ruler:
        facts['real_rate'] = f"{ruler[0]['label'].split(' (')[0].lower()} {ruler[0]['value']}"
    texts = abertura.conversation_texts(facts)
    with st.container(border=True):
        st.markdown(_head('Conversa pronta para o cliente', 'copiável · fonte/data/disclaimer no texto · confira antes de enviar'),
                    unsafe_allow_html=True)
        options = list(texts)
        chosen = st.segmented_control('Versão', options, default=options[0],
                                      key='conversa_pronta_versao', width='stretch') or options[0]
        st.code(texts[chosen], language=None)
        st.download_button('Baixar texto (.txt)', texts[chosen].encode('utf-8'),
                           file_name='conversa_pronta.txt', mime='text/plain',
                           key='conversa_pronta_download')


def _nucleos_externo_panel(root, approved):
    """Credibilidade de economista: núcleos/difusão + externo realizado."""
    nucleos = abertura.nucleos_rows(root) if term.SRC_NUCLEOS in approved else None
    externo = abertura.externo_rows(root) if term.SRC_EXTERNO in approved else []
    left, right = st.columns([1.2, 1], gap='medium')
    with left:
        if not nucleos:
            st.markdown(_absence('Inflação subjacente — núcleos e difusão', 'BCB/SGS · observado',
                                 'Base ainda sem coleta aprovada (coleta nova no job); '
                                 'núcleos omitidos em vez de estimados.'), unsafe_allow_html=True)
        else:
            rows = ''.join(
                f"<tr><td><b>{html.escape(r['label'])}</b></td><td class='num'>{html.escape(r['month'])}</td>"
                f"<td class='num'>{html.escape(r['annual'])}</td>"
                f"<td class='num'>{html.escape(r['mm3_annualized'])}</td></tr>"
                for r in nucleos['rows'])
            difusao = (f'<p class="term-note">{html.escape(nucleos["difusao"])}</p>'
                       if nucleos.get('difusao') else '')
            body = ('<table class="term-table"><thead><tr><th>Núcleo</th><th class="num">Mês</th>'
                    '<th class="num">12m</th><th class="num">3m anualizado</th></tr></thead>'
                    f'<tbody>{rows}</tbody></table>{difusao}'
                    '<p class="term-note">EX0/EX3/MS/DP/P55 são os cinco núcleos atuais do BCB; '
                    '3m anualizado é cálculo próprio sobre os meses publicados.</p>')
            ref = nucleos['ref'].strftime('%m/%Y') if nucleos.get('ref') is not None else '—'
            st.markdown(term.panel_html('Inflação subjacente — núcleos e difusão',
                                        f'BCB/SGS · referência {ref}', body), unsafe_allow_html=True)
    with right:
        if not externo:
            st.markdown(_absence('Setor externo realizado', 'BCB/SGS · observado',
                                 'Base ainda sem coleta aprovada (coleta nova no job); '
                                 'externo omitido em vez de estimado.'), unsafe_allow_html=True)
        else:
            rows = ''.join(
                f"<tr><td>{html.escape(r['label'])}</td><td class='num'><b>{html.escape(r['value'])}</b></td>"
                f"<td class='num'>{html.escape(r['ref'])}</td></tr>" for r in externo)
            body = ('<table class="term-table"><thead><tr><th>Conta</th><th class="num">Valor</th>'
                    f'<th class="num">Ref.</th></tr></thead><tbody>{rows}</tbody></table>'
                    '<p class="term-note">Realizado mensal do balanço de pagamentos; expectativa Focus fica no painel Focus, separada.</p>')
            st.markdown(term.panel_html('Setor externo realizado', 'BCB/SGS · observado', body),
                        unsafe_allow_html=True)


def _regime_strip(root, approved, data):
    """Linha de regime sob os KPIs + risco, crédito/fiscal e juro real."""
    parts = []
    try:
        from investment_lens import build_allocation_view, build_investment_lens
        allocation = build_allocation_view(data)
        lens = build_investment_lens(data, allocation)
        parts.append(f"<span><b>Regime {html.escape(str(lens['regime']))}</b> · {html.escape(str(lens['title']))}</span>")
    except Exception:
        allocation = []
    try:
        from risk_lens import build_risk_lens
        risks = build_risk_lens(data)
        parts.append(f"<span><b>Risco:</b> {risks['elevated_count']} elevado(s) · {html.escape(str(risks['priority']))}</span>")
    except Exception:
        pass
    credit = data.get('credito') or {}
    snapshot = []
    if term.SRC_CREDITO in approved:
        inad = (credit.get('inadimplencia_total') or {}).get('valor')
        juros_pf = (credit.get('juros_pf') or {}).get('valor')
        if inad is not None:
            snapshot.append(f"inadimplência {term.fmt_br(inad, 1, '%')}")
        if juros_pf is not None:
            snapshot.append(f"juros PF {term.fmt_br(juros_pf, 1, '% a.a.')}")
    divida = (data.get('divida') or {}).get('nivel')
    if divida is not None:
        divida_series = term._series(root, 'data/fiscal/divida_bruta_pct_pib.csv')
        pct = abertura.percentile_rank(divida_series['valor'].tolist(), divida) \
            if not divida_series.empty else None
        pct_text = f" (percentil {term.fmt_br(pct, 0)} desde 2006)" if pct is not None else ""
        snapshot.append(f"dívida bruta {term.fmt_br(divida, 1, '% do PIB')}{pct_text}")
    if snapshot:
        parts.append(f"<span><b>Crédito/fiscal:</b> {' · '.join(snapshot)}</span>")
    # juro real ex-ante (Selic x Focus IPCA 12m a frente) e ex-post (CDI 12m x IPCA 12m)
    from paineis_rodada2 import cdi_accumulated_12m, real_rate_fisher
    selic = (data.get('selic') or {}).get('valor')
    real_parts = []
    if term.SRC_FOCUS in approved and selic is not None:
        extra = term.focus_extra(root)
        if extra['ipca_12m_ahead'] is not None:
            real_parts.append(
                f"ex-ante {term.fmt_br(real_rate_fisher(selic, extra['ipca_12m_ahead']), 2, '%')} "
                f"(Selic {term.fmt_br(selic, 2, '%')} × Focus IPCA 12m à frente {term.fmt_br(extra['ipca_12m_ahead'], 2, '%')})")
    ipca_12m = (data.get('ipca') or {}).get('acum_12m')
    if term.SRC_CDI in approved and ipca_12m is not None:
        accumulated = cdi_accumulated_12m(term._series(root, 'data/curto_prazo/cdi_diario.csv'))
        if accumulated:
            real_parts.append(
                f"ex-post {term.fmt_br(real_rate_fisher(accumulated['valor'], ipca_12m), 2, '%')} "
                f"(CDI 12m {term.fmt_br(accumulated['valor'], 2, '%')} × IPCA 12m {term.fmt_br(ipca_12m, 2, '%')})")
    if real_parts:
        parts.append(f"<span><b>Juro real:</b> {' · '.join(real_parts)}</span>")
    if parts:
        st.markdown('<div class="term-statusline">' + ''.join(parts) + '</div>', unsafe_allow_html=True)


def _tile(label, value_text, sub_text, tone=""):
    absent = " term-tile-absent" if value_text == "—" else ""
    return (f'<div class="term-tile{absent}"><label>{html.escape(label)}</label>'
            f'<b>{html.escape(value_text)}</b>'
            f'<div class="term-tile-sub"><span class="term-{tone}">{html.escape(sub_text)}</span></div></div>')


def _series_tile(label, frame, *, decimals=2, suffix="%", delta_suffix=" p.p.",
                 up_is_bad=False, delta_mode="pp", ref_fmt="%m/%Y", prefix=""):
    """Tile de série data/valor: último valor + delta vs observação anterior."""
    if frame is None or frame.empty:
        return _tile(label, "—", "sem dado na base")
    last = frame.iloc[-1]
    value = float(last["valor"])
    delta = None
    if len(frame) >= 2:
        previous = float(frame.iloc[-2]["valor"])
        delta = (value / previous - 1) * 100 if delta_mode == "pct" and previous else value - previous
    tone = term._tone(delta, up_is_bad=up_is_bad)
    ref = pd.Timestamp(last["data"]).strftime(ref_fmt)
    sub = (f"{ref} · sem alteração vs ant." if delta is not None and round(delta, decimals) == 0
           else f"{ref} · {term.fmt_br(delta, decimals, delta_suffix, signed=True)} vs ant." if delta is not None else ref)
    return _tile(label, prefix + term.fmt_br(value, decimals, suffix), sub, tone)


def _indicator_tiles(root, approved, data):
    """Grade fixa de quadradinhos (restaurada): identidade nunca muda.

    Fonte fora da auditoria = tile '— fora da leitura', nunca substituição
    silenciosa por outro indicador (foi o que fez o Wallace sentir corte).
    """
    def gated(source, tile_html, label):
        return tile_html if source in approved else _tile(label, "—", "fora da leitura aprovada")

    groups = []

    # --- Preços e juros ---
    tiles = []
    ipca12 = term.ipca_12m_series(root)
    tiles.append(gated(term.SRC_IPCA, _series_tile("IPCA 12 meses", ipca12, up_is_bad=True), "IPCA 12 meses"))
    ipca_m = term._series(root, "data/precos/ipca_mensal_ibge.csv")
    tiles.append(gated(term.SRC_IPCA, _series_tile("IPCA do mês", ipca_m, up_is_bad=True), "IPCA do mês"))
    ipca15 = term._series(root, "data/precos/ipca15_mensal_ibge.csv")
    tiles.append(_series_tile("IPCA-15 do mês", ipca15, up_is_bad=True))
    selic = term._series(root, "data/curto_prazo/selic_meta_aa.csv")
    tiles.append(gated(term.SRC_SELIC, _series_tile("Meta Selic", selic, suffix="% a.a.", ref_fmt="%d/%m/%Y", up_is_bad=True), "Meta Selic"))
    from paineis_rodada2 import cdi_accumulated_12m
    accumulated = cdi_accumulated_12m(term._series(root, "data/curto_prazo/cdi_diario.csv")) \
        if term.SRC_CDI in approved else None
    tiles.append(_tile("CDI 12 meses", term.fmt_br(accumulated["valor"], 2, "%") if accumulated else "—",
                       "acumulado 12m" if accumulated else "fora da leitura aprovada"))
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    vertex5 = next((v for v in (curve or {}).get("vertices", []) if v["years"] == 5), None)
    tiles.append(_tile("Breakeven 5a (Fisher)",
                       term.fmt_br(vertex5.get("breakeven"), 2, "%") if vertex5 else "—",
                       f"ANBIMA {curve['date']:%d/%m/%Y}" if curve else "fora da leitura aprovada"))
    groups.append(("Preços e juros", tiles))

    # --- Mercado ---
    tiles = []
    tiles.append(gated(term.SRC_PTAX, _series_tile("PTAX venda", term._series(root, "data/curto_prazo/ptax_venda.csv"),
                                                    decimals=4, suffix="", delta_suffix="%", delta_mode="pct",
                                                    ref_fmt="%d/%m/%Y", prefix="R$ ", up_is_bad=True), "PTAX venda"))
    tiles.append(gated(term.SRC_IBOV, _series_tile("Ibovespa", term._series(root, "data/curto_prazo/ibovespa_ipea.csv"),
                                                    decimals=0, suffix="", delta_suffix="%", delta_mode="pct",
                                                    ref_fmt="%d/%m/%Y"), "Ibovespa"))
    anbima10, anbima_delta, anbima_ref = term.anbima_10y(root) if term.SRC_CURVAS in approved else (None, None, None)
    tiles.append(_tile("ANBIMA 10a", term.fmt_br(anbima10, 2, "%"),
                       f"{anbima_ref:%d/%m/%Y} · {term.fmt_br(anbima_delta, 0, ' bp', signed=True)} vs ant."
                       if anbima_ref is not None else "fora da leitura aprovada",
                       term._tone(anbima_delta, up_is_bad=True)))
    spread = term.spread_series(root) if term.SRC_DIFERENCIAL in approved else pd.DataFrame()
    if not spread.empty:
        last = spread.iloc[-1]
        delta = float(last["spread_pb"] - spread.iloc[-2]["spread_pb"]) if len(spread) >= 2 else None
        tiles.append(_tile("Diferencial BR–EUA 10a", term.fmt_br(last["spread_pb"], 0, " bp"),
                           f"{pd.Timestamp(last['data']):%d/%m/%Y} · {term.fmt_br(delta, 0, ' bp', signed=True)} vs ant.",
                           term._tone(delta, up_is_bad=True)))
    else:
        tiles.append(_tile("Diferencial BR–EUA 10a", "—", "fora da leitura aprovada"))
    world = {row["label"]: row for row in term.global_rows(root)} if term.SRC_MUNDO in approved else {}
    for label in ("UST 10a", "VIX"):
        row = world.get(label)
        tiles.append(_tile(label, row["value"] if row else "—",
                           f"{row['ref']} · {row['variation_text']} vs ant." if row else "fora da leitura aprovada",
                           row["tone"] if row else ""))
    groups.append(("Mercado", tiles))

    # --- Atividade e trabalho ---
    tiles = []
    tiles.append(gated(term.SRC_IBC, _series_tile("IBC-Br mensal", term.ibc_monthly_series(root)), "IBC-Br mensal"))
    pib = term.read_csv(root, "data/atividade/pib_trimestral.csv")
    if not pib.empty and "pib_qoq" in pib.columns:
        pib_frame = pd.DataFrame({"data": pd.to_datetime(pib["data"], errors="coerce"),
                                  "valor": pd.to_numeric(pib["pib_qoq"], errors="coerce")}).dropna()
        tiles.append(gated("PIB trimestral", _series_tile("PIB t/t", pib_frame, decimals=1, suffix="% t/t"), "PIB t/t"))
    else:
        tiles.append(_tile("PIB t/t", "—", "sem dado na base"))
    for label, source, path in (("Indústria PIM m/m", "Indústria", "data/atividade/pim_pf.csv"),
                                ("Serviços PMS m/m", "Serviços", "data/atividade/pms.csv"),
                                ("Varejo PMC m/m", "Varejo", "data/atividade/pmc.csv")):
        frame = term.read_csv(root, path)
        if not frame.empty and "var_mom" in frame.columns:
            sector = pd.DataFrame({"data": pd.to_datetime(frame["data"], errors="coerce"),
                                   "valor": pd.to_numeric(frame["var_mom"], errors="coerce")}).dropna()
            tiles.append(gated(source, _series_tile(label, sector, decimals=1), label))
        else:
            tiles.append(_tile(label, "—", "sem dado na base"))
    pnad = term.read_csv(root, "data/mercado_trabalho/pnad_desemprego.csv")
    if not pnad.empty and {"ano", "valor"}.issubset(pnad.columns):
        pnad_frame = pd.DataFrame({
            "data": pd.to_datetime(pnad["ano"].astype(str) + "-01-01", errors="coerce"),
            "valor": pd.to_numeric(pnad["valor"], errors="coerce")}).dropna().reset_index(drop=True)
        # referência real é o trimestre móvel do arquivo, não o ano
        label_ref = str(pnad.iloc[-1].get("periodo_label") or "")
        values = pnad_frame["valor"].tolist()
        delta = values[-1] - values[-2] if len(values) >= 2 else None
        tile = _tile("Desemprego PNAD", term.fmt_br(values[-1], 1, "%"),
                     f"{label_ref} · {term.fmt_br(delta, 1, ' p.p.', signed=True)} vs ant.",
                     term._tone(delta, up_is_bad=True))
        tiles.append(gated("Desemprego", tile, "Desemprego PNAD"))
    else:
        tiles.append(_tile("Desemprego PNAD", "—", "sem dado na base"))
    groups.append(("Atividade e trabalho", tiles))

    # --- Fiscal, crédito e externo ---
    tiles = []
    tiles.append(_series_tile("Dívida bruta", term._series(root, "data/fiscal/divida_bruta_pct_pib.csv"),
                              decimals=1, suffix="% do PIB", up_is_bad=True))
    primario = term.read_csv(root, "data/fiscal/resultado_primario_gc_bi.csv")
    if not primario.empty and "valor_bi" in primario.columns:
        primario["data"] = pd.to_datetime(primario["data"], errors="coerce")
        primario = primario.dropna(subset=["data"]).sort_values("data")
        primario["acum12"] = pd.to_numeric(primario["valor_bi"], errors="coerce").rolling(12).sum()
        primario = primario.dropna(subset=["acum12"])
        frame = pd.DataFrame({"data": primario["data"], "valor": primario["acum12"]})
        tiles.append(_series_tile("Primário 12m gov. central", frame, decimals=1, suffix=" bi",
                                  delta_suffix=" bi", prefix="R$ "))
    else:
        tiles.append(_tile("Primário 12m gov. central", "—", "sem dado na base"))
    balanca = term.read_csv(root, "data/setor_externo/balanca_comercial_mensal_usd.csv")
    if not balanca.empty and "saldo_usd_milhoes" in balanca.columns:
        frame = pd.DataFrame({"data": pd.to_datetime(balanca["data"], errors="coerce"),
                              "valor": pd.to_numeric(balanca["saldo_usd_milhoes"], errors="coerce") / 1000}).dropna()
        tiles.append(_series_tile("Balança comercial mês", frame, decimals=1, suffix=" bi",
                                  delta_suffix=" bi", prefix="US$ "))
    else:
        tiles.append(_tile("Balança comercial mês", "—", "sem dado na base"))
    for label, path, suffix in (("Inadimplência total", "data/credito/inadimplencia_total.csv", "%"),
                                ("Juros às famílias", "data/credito/taxa_media_juros_pf.csv", "% a.a."),
                                ("Crédito / PIB", "data/credito/credito_em_relacao_ao_pib.csv", "% do PIB")):
        tiles.append(gated(term.SRC_CREDITO,
                           _series_tile(label, term._series(root, path), decimals=1, suffix=suffix, up_is_bad=True),
                           label))
    groups.append(("Fiscal, crédito e externo", tiles))

    html_parts = []
    for group_label, group_tiles in groups:
        html_parts.append(f'<div class="term-tile-group">{html.escape(group_label)}</div>')
        html_parts.append('<section class="term-tiles">' + "".join(group_tiles) + "</section>")
    return "".join(html_parts)


def render_dashboard(data, *, render_agenda, approved=None, agenda_label=None):
    project_root = Path(__file__).parent
    root = project_root / 'data'
    approved = set(approved) if approved is not None else set()
    comparisons = overview_comparisons(root, data)
    stories = observations(comparisons)

    # Fluxo da abertura do assessor (pré-mercado → dia → cliente):
    # 1) o que mudou + agenda do dia  2) overnight global  3) grade de
    # quadradinhos (vitrine) + regime  4) curva hoje vs pregão anterior +
    # Focus + diferencial  5) régua do juro real  6) tradução por classe e
    # perfil  7) conversa pronta copiável  8) núcleos/externo (credibilidade)
    # 9) notícias e histórico. Sem sub-abas; número repetido só na grade.
    st.markdown(
        '<div class="term-edition"><span><b>HOJE EM 3 MINUTOS</b> · abertura do assessor — '
        'o que mudou, agenda do dia e conversa com o cliente</span></div>',
        unsafe_allow_html=True,
    )
    _opening_panel(project_root, approved, render_agenda)
    _global_panel(project_root, approved)
    st.markdown(_indicator_tiles(project_root, approved, data), unsafe_allow_html=True)
    _regime_strip(project_root, approved, data)

    curve_col, side_col = st.columns([1.6, 1], gap='medium')
    with curve_col:
        _curve_panel(project_root, approved)
    with side_col:
        _focus_panel(project_root, approved)
        _spread_panel(project_root, approved)

    _real_rate_panel(project_root, approved, data)
    _matrix_panel(data)
    _profile_panel(data)
    _conversation_panel(project_root, approved, data, agenda_label=agenda_label)
    _nucleos_externo_panel(project_root, approved)
    _news_panel(project_root, approved)

    with st.expander('Histórico — IPCA 12m, IBC-Br e Selic (lacunas não preenchidas)', expanded=False):
        available = [key for key in SPECS if key in comparisons]
        if not available:
            return
        controls = st.columns([2, 1])
        with controls[0]:
            chosen = st.segmented_control('Indicador', available, format_func=lambda key: SPECS[key][0],
                                          default=available[0], key='daily_history_series', width='stretch') or available[0]
        with controls[1]:
            months = st.selectbox('Janela de observação', [12, 24, 36],
                                  format_func=lambda x: f'Últimos {x} meses', key='daily_history_window')
        spec = SPECS[chosen]
        path = root / spec[2]
        try:
            info = path.stat()
            frame = _history(str(path), info.st_mtime_ns, info.st_size, chosen)
            end = comparisons[chosen]['current_ref']
            # Nunca plota dados posteriores ao snapshot aprovado.
            frame = frame[(frame.data <= end) & (frame.data > end - pd.DateOffset(months=months))].copy()
            frame['segment'] = frame['valor'].isna().cumsum()
            base = alt.Chart(frame).encode(
                detail='segment:N',
                x=alt.X('data:T', title=None, axis=alt.Axis(format='%m/%Y')),
                y=alt.Y('valor:Q', title='Variação mensal (%)' if chosen == 'ibc' else 'Taxa (% a.a.)' if chosen == 'selic' else 'Acumulado em 12 meses (%)', scale=alt.Scale(zero=True)),
                tooltip=[alt.Tooltip('data:T', title='Referência', format='%d/%m/%Y' if chosen == 'selic' else '%m/%Y'),
                         alt.Tooltip('valor:Q', title='Valor (%)', format='.2f')],
            )
            chart = base.mark_bar(color='#4cc3d9') if chosen == 'ibc' else base.mark_line(
                color='#f5a623', strokeWidth=2.2,
                interpolate='step-after' if chosen == 'selic' else 'linear', point=chosen == 'ipca')
            st.altair_chart(
                chart.properties(height=260, title=spec[1]).configure_view(strokeOpacity=0)
                .configure_axis(labelColor='#9fb0c3', titleColor='#9fb0c3', gridColor='#1d2a3a'),
                width='stretch',
            )
            st.caption(f'Fonte: {spec[3]}. Série na versão atualmente disponível, sujeita a revisões. Lacunas não são preenchidas. p.p. = pontos percentuais.')
            st.download_button('Baixar dados deste gráfico', frame.to_csv(index=False).encode('utf-8-sig'),
                               file_name=f'{chosen}_historico.csv', mime='text/csv', key='daily_export')
        except (OSError, ValueError, KeyError):
            st.info('Histórico indisponível para esta seleção.')
