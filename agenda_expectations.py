"""Contexto pontual de evento, com fonte e validade próprias."""
import json
from pathlib import Path
import pandas as pd


def event_expectation(event, event_end, *, now=None, path=None):
    text=str(event).casefold()
    # Consenso curado geral da agenda: só entra com fonte, data do
    # evento e validade; vencido ou de outro evento, some. Sem fonte
    # gratuita estruturada de consenso (Broadcast/Valor/Bloomberg são
    # pagos), a curadoria é manual e datada — nunca Focus de outra
    # série disfarçado de esperado.
    try:
        curado=json.loads((Path(__file__).parent/'data/agenda/consenso_curado.json').read_text(encoding='utf-8-sig'))
        clock=pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
        clock=clock.tz_localize('UTC') if clock.tzinfo is None else clock.tz_convert('UTC')
        for item in curado.get('consensos',[]):
            if str(item.get('evento_contem','')).casefold() in text and \
               pd.Timestamp(event_end).date()==pd.Timestamp(item['data_evento']).date() and \
               clock<pd.Timestamp(item['valid_until']):
                return {'curado':True, **item}
    except (OSError,ValueError,KeyError,TypeError):
        pass
    if not any(term in text for term in ('bce:', 'ecb:')) or 'monetária' not in text:
        return None
    try:
        payload=json.loads(Path(path or Path(__file__).parent/'data/agenda/expectativa_bce.json').read_text(encoding='utf-8-sig'))
        clock=pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
        clock=clock.tz_localize('UTC') if clock.tzinfo is None else clock.tz_convert('UTC')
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
