"""Página inicial: mudanças observadas, contexto e exploração histórica."""
from pathlib import Path
import html
import numpy as np
import pandas as pd
import altair as alt
import streamlit as st
from observation_changes import overview_comparisons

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


def render_dashboard(data, *, on_navigate, render_agenda):
    root=Path(__file__).parent/'data'
    comparisons=overview_comparisons(root,data)
    stories=observations(comparisons)
    st.markdown('<section class="daily-heading"><span>ECONOMIA BRASILEIRA</span><h1>O que mudou. O que acompanhar.</h1><p>Compare as últimas leituras e explore os dados que ajudam a entender os investimentos.</p></section>',unsafe_allow_html=True)
    tiles=[]
    for key,spec in SPECS.items():
        row=comparisons.get(key)
        if not row:
            tiles.append(f'<div><span>{spec[0]}</span><strong>—</strong><small>Comparação indisponível</small></div>')
            continue
        date=row['current_ref'].strftime('%d/%m/%Y' if key=='selic' else '%m/%Y')
        delta='Sem alteração' if abs(row['delta'])<.005 else number(row['delta'],True)+' p.p.'
        tiles.append(f'<div><span>{spec[1]}</span><strong>{number(row["current"])}<em>%{ " a.a." if key=="selic" else ""}</em></strong><small>{date} · {delta}</small></div>')
    st.markdown('<div class="daily-numbers">'+''.join(tiles)+'</div>',unsafe_allow_html=True)
    main,aside=st.columns([1.55,1],gap='large')
    with main:
        st.markdown('### As últimas mudanças')
        st.caption('Entre períodos consecutivos; não significa que os dados foram publicados hoje.')
        if not stories:
            st.info('Ainda não há histórico comparável para esta leitura.')
        for item in stories:
            spec=SPECS[item['key']]
            dates=f'{item["previous_ref"]:%m/%Y} → {item["current_ref"]:%m/%Y}'
            st.markdown(f'<article class="daily-observation"><span>{spec[0].upper()} · {dates}</span><h3>{html.escape(item["title"])}</h3><div class="observation-change">{number(item["previous"])}% <span>→</span> {number(item["current"])}% <small>({number(item["delta"],True)} p.p.)</small></div><p>{html.escape(item["implication"])}</p><a href="{spec[4]}" target="_blank" rel="noopener">Fonte: {spec[3]} ↗</a></article>',unsafe_allow_html=True)
        st.button('Aprofundar nos indicadores →',key='daily_brasil',on_click=on_navigate,args=('Brasil',))
    with aside:
        st.markdown('### Na agenda')
        st.caption('Os próximos eventos de maior impacto potencial.')
        render_agenda()
        st.button('Abrir agenda e expectativas →',key='daily_radar',on_click=on_navigate,args=('Radar',))
    st.markdown('<div class="history-heading"><h2>Um número precisa de contexto.</h2><p>Explore a trajetória e compare o último movimento com o histórico.</p></div>',unsafe_allow_html=True)
    available=[key for key in SPECS if key in comparisons]
    if not available:
        return
    chosen=st.segmented_control('Indicador',available,format_func=lambda key:SPECS[key][0],default=available[0],key='daily_history_series',width='stretch') or available[0]
    months=st.selectbox('Janela de observação',[12,24,36],format_func=lambda x:f'Últimos {x} meses',key='daily_history_window')
    spec=SPECS[chosen]
    path=root/spec[2]
    try:
        info=path.stat()
        frame=_history(str(path),info.st_mtime_ns,info.st_size,chosen)
        end=comparisons[chosen]['current_ref']
        # Nunca plota dados posteriores ao snapshot aprovado.
        frame=frame[(frame.data<=end)&(frame.data>end-pd.DateOffset(months=months))].copy()
        frame['segment']=frame['valor'].isna().cumsum()
        base=alt.Chart(frame).encode(detail='segment:N',x=alt.X('data:T',title=None,axis=alt.Axis(format='%m/%Y')),y=alt.Y('valor:Q',title='Variação mensal (%)' if chosen=='ibc' else 'Taxa (% a.a.)' if chosen=='selic' else 'Acumulado em 12 meses (%)',scale=alt.Scale(zero=True)),tooltip=[alt.Tooltip('data:T',title='Referência',format='%d/%m/%Y' if chosen=='selic' else '%m/%Y'),alt.Tooltip('valor:Q',title='Valor (%)',format='.2f')])
        chart=base.mark_bar(color='#66e3d4') if chosen=='ibc' else base.mark_line(color='#66e3d4',strokeWidth=2.5,interpolate='step-after' if chosen=='selic' else 'linear',point=chosen=='ipca')
        st.altair_chart(chart.properties(height=300,title=spec[1]).configure_view(strokeOpacity=0),width='stretch')
        st.caption(f'Fonte: {spec[3]}. Série na versão atualmente disponível, sujeita a revisões. Lacunas não são preenchidas. p.p. = pontos percentuais.')
        st.download_button('Baixar dados deste gráfico',frame.to_csv(index=False).encode('utf-8-sig'),file_name=f'{chosen}_historico.csv',mime='text/csv',key='daily_export')
    except (OSError,ValueError,KeyError):
        st.info('Histórico indisponível para esta seleção.')
    with st.expander('Como usar esta leitura'):
        st.write('Os destaques comparam observações consecutivas da mesma série, usando apenas bases autorizadas pelo painel. A inflação de 12 meses compara duas janelas anuais; o IBC-Br mostra variações mensais; a Selic compara a última observação diária com a anterior. Mudanças observadas não são recomendações de compra ou venda.')
