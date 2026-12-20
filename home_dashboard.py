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
        if curve['previous_date'] is not None:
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
        rows = ''.join(
            f"<tr><td>{v['label']}</td><td class='num'>{term.fmt_br(v['rate'], 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(v['real'], 2, '%')}</td>"
            f"<td class='num term-{'dn' if (v['delta_bp'] or 0) > 0 else 'up' if (v['delta_bp'] or 0) < 0 else ''}'>"
            f"{term.fmt_br(v['delta_bp'], 0, ' bp', signed=True) if v['delta_bp'] is not None else '—'}</td></tr>"
            for v in curve['vertices']
        )
        note = '' if curve['previous_date'] is not None else (
            '<p class="term-note">Sem curva de ~1 mês atrás na base aprovada; comparação omitida.</p>')
        st.markdown(
            '<table class="term-table"><thead><tr><th>Vértice</th><th class="num">Prefixada</th>'
            '<th class="num">IPCA+</th><th class="num">Δ ~1 mês</th></tr></thead>'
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
        revision = row['revision']
        tone = 'dn' if (revision or 0) > 0.005 else 'up' if (revision or 0) < -0.005 else ''
        rows += (
            f"<tr><td>{html.escape(row['label'])}</td>"
            f"<td class='num'>{term.fmt_br(row['current'], row['decimals'])}</td>"
            f"<td class='num'>{term.fmt_br(row['next'], row['decimals'])}</td>"
            f"<td class='num term-{tone}'>{term.fmt_br(revision, 2, '', signed=True) if revision is not None else '—'}</td></tr>"
        )
    body = (
        '<table class="term-table"><thead><tr><th>Indicador</th>'
        f"<th class='num'>{focus['current_year']}</th><th class='num'>{focus['current_year'] + 1}</th>"
        '<th class="num">Revisão 4 sem.</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '<p class="term-note">Mediana das expectativas de mercado. Expectativa não é dado observado.</p>'
    )
    st.markdown(term.panel_html('Expectativa de mercado — Focus',
                                f"BCB · {focus['date']:%d/%m/%Y}", body), unsafe_allow_html=True)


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
    body = (
        f'<div class="term-spread"><b>{term.fmt_br(last["spread_pb"], 0, " bp")}</b>'
        f'<span class="term-{tone}">{term.fmt_br(delta, 0, " bp", signed=True) if delta is not None else ""}</span>'
        f"{term.sparkline_svg(frame['spread_pb'].tail(30), tone)}</div>"
        f'<p class="term-note">ANBIMA 10a {term.fmt_br(last.get("br_10y"), 2, "%")} · '
        f'UST 10a {term.fmt_br(last.get("us10y"), 2, "%")} · {pd.Timestamp(last["data"]):%d/%m/%Y}<br>{warning}</p>'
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
            f'<p>{html.escape(item["implication"])}</p>'
            f'<a href="{SPECS[item["key"]][4]}" target="_blank" rel="noopener">Fonte: {SPECS[item["key"]][3]} ↗</a></article>'
            for item in stories
        )
    st.markdown(term.panel_html('Últimas mudanças', 'observado · períodos consecutivos', body),
                unsafe_allow_html=True)


def _news_panel(root, approved):
    if term.SRC_NOTICIAS not in approved:
        st.markdown(_absence('Notícias', 'curadoria automática',
                             'Fonte fora da leitura aprovada nesta auditoria; notícias omitidas.'),
                    unsafe_allow_html=True)
        return
    try:
        from conteudo_curadoria import prepare_editorial_news, select_editorial_highlights
        raw = term.read_csv(root, 'data/noticias/noticias.csv')
        curated = prepare_editorial_news(raw, today=pd.Timestamp.now(), days=7)
        highlights = select_editorial_highlights(curated, limit=5)
    except Exception:
        highlights = pd.DataFrame()
    if highlights.empty:
        st.markdown(_absence('Notícias', 'curadoria automática',
                             'Nenhuma notícia recente na base aprovada.'), unsafe_allow_html=True)
        return
    items = ''
    for _, row in highlights.iterrows():
        link = str(row.get('link') or '').strip()
        title = html.escape(str(row.get('titulo') or ''))
        if link.startswith(('https://', 'http://')):
            title = f'<a href="{html.escape(link, quote=True)}" target="_blank" rel="noopener">{title}</a>'
        when = pd.Timestamp(row['data']).strftime('%d/%m %H:%M') if pd.notna(row.get('data')) else '—'
        items += (f'<li><span>{when} · {html.escape(str(row.get("fonte") or ""))}</span>{title}</li>')
    st.markdown(term.panel_html('Notícias', 'últimos 7 dias · curadoria automática',
                                f'<ul class="term-news">{items}</ul>'), unsafe_allow_html=True)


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
            f"<td>{html.escape(str(item.get('evidence') or ''))}</td>"
            f"<td>{html.escape(str(item.get('confidence') or ''))}</td></tr>"
        )
    body = (
        '<table class="term-table"><thead><tr><th>Classe</th><th>Leitura</th>'
        '<th>Evidência</th><th>Confiança</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '<p class="term-note">Interpretação do cenário, não recomendação de investimento. '
        'Detalhes, horizonte e condições de mudança em Investimentos.</p>'
    )
    st.markdown(term.panel_html('Matriz de investimentos', 'interpretação · por classe', body),
                unsafe_allow_html=True)


def _global_panel(root, approved):
    if term.SRC_MUNDO not in approved:
        st.markdown(_absence('Mercados globais', 'observado',
                             'Fonte fora da leitura aprovada nesta auditoria; mercados omitidos.'),
                    unsafe_allow_html=True)
        return
    rows_data = term.global_rows(root)
    if not rows_data:
        st.markdown(_absence('Mercados globais', 'observado',
                             'Mercados globais indisponíveis na base local.'), unsafe_allow_html=True)
        return
    rows = ''.join(
        f"<tr><td>{html.escape(row['label'])}</td><td class='num'>{html.escape(row['value'])}</td>"
        f"<td class='num term-{row['tone']}'>{html.escape(row['variation_text'])}</td>"
        f"<td class='num'>{html.escape(row['ref'])}</td></tr>"
        for row in rows_data
    )
    body = ('<table class="term-table"><thead><tr><th>Ativo</th><th class="num">Nível</th>'
            '<th class="num">Variação</th><th class="num">Ref.</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')
    st.markdown(term.panel_html('Mercados globais', 'observado · Yahoo/FRED', body),
                unsafe_allow_html=True)


def render_dashboard(data, *, on_navigate, render_agenda, approved=None):
    project_root = Path(__file__).parent
    root = project_root / 'data'
    approved = set(approved) if approved is not None else set()
    comparisons = overview_comparisons(root, data)
    stories = observations(comparisons)

    st.markdown(
        '<div class="term-edition"><span><b>HOJE</b> · painel do gestor</span>'
        '<span>Observado ≠ expectativa ≠ interpretação · só bases aprovadas na auditoria</span></div>',
        unsafe_allow_html=True,
    )
    cards = term.kpi_cards(project_root, approved, comparisons)
    if cards:
        st.markdown(term.kpis_html(cards), unsafe_allow_html=True)
    else:
        st.info('Indicadores-chave indisponíveis nas bases aprovadas.')

    curve_col, side_col = st.columns([1.6, 1], gap='medium')
    with curve_col:
        _curve_panel(project_root, approved)
    with side_col:
        _focus_panel(project_root, approved)
        _spread_panel(project_root, approved)

    changes_col, agenda_col, news_col = st.columns([1, 1, 1], gap='medium')
    with changes_col:
        _changes_panel(stories)
    with agenda_col:
        with st.container(border=True):
            st.markdown(_head('Agenda', 'próximos 30 dias · maior impacto'), unsafe_allow_html=True)
            render_agenda()
    with news_col:
        _news_panel(project_root, approved)

    matrix_col, global_col = st.columns([1.6, 1], gap='medium')
    with matrix_col:
        _matrix_panel(data)
    with global_col:
        _global_panel(project_root, approved)

    nav_cols = st.columns(4)
    nav_cols[0].button('Indicadores do Brasil →', key='daily_brasil', on_click=on_navigate, args=('Brasil',), width='stretch')
    nav_cols[1].button('Investimentos →', key='daily_investimentos', on_click=on_navigate, args=('Investimentos',), width='stretch')
    nav_cols[2].button('Agenda e riscos →', key='daily_radar', on_click=on_navigate, args=('Radar',), width='stretch')
    nav_cols[3].button('Notícias e contexto →', key='daily_conteudo', on_click=on_navigate, args=('Conteúdo',), width='stretch')

    st.markdown('<div class="term-history-head"><h2>Histórico</h2>'
                '<p>Trajetória das séries observadas; lacunas não são preenchidas.</p></div>',
                unsafe_allow_html=True)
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
    with st.expander('Como usar esta leitura'):
        st.write('Os destaques comparam observações consecutivas da mesma série, usando apenas bases autorizadas pelo painel. A inflação de 12 meses compara duas janelas anuais; o IBC-Br mostra variações mensais; a Selic compara a última observação diária com a anterior. O Focus é expectativa de mercado, não dado observado; a matriz é interpretação do cenário. Mudanças observadas não são recomendações de compra ou venda.')
