"""Comparações entre observações da mesma série, nunca entre vintages de publicação."""
from pathlib import Path
import math
import pandas as pd


def compare_series(frame, transform='level'):
    if not {'data','valor'}.issubset(frame.columns):
        return None
    df=frame[['data','valor']].copy()
    df['data']=pd.to_datetime(df['data'],errors='coerce')
    df['valor']=pd.to_numeric(df['valor'],errors='coerce')
    df=df.dropna(subset=['data']).sort_values('data').drop_duplicates('data',keep='last')
    needed=13 if transform=='inflation12' else 3 if transform=='monthly_change' else 2
    if len(df)<needed:
        return None
    tail=df.tail(needed)
    if not all(math.isfinite(v) for v in tail.valor):
        return None
    if transform!='level':
        periods=tail.data.dt.to_period('M')
        if list(periods)!=list(pd.period_range(periods.iloc[0],periods.iloc[-1],freq='M')):
            return None
    if transform=='inflation12':
        values=[((1+tail.valor.iloc[i:i+12]/100).prod()-1)*100 for i in [0,1]]
    elif transform=='monthly_change':
        if (tail.valor<=0).any():
            return None
        values=list(tail.valor.pct_change().iloc[-2:]*100)
    else:
        values=list(tail.valor.iloc[-2:])
    return {'previous':float(values[0]),'current':float(values[1]),
            'delta':float(values[1]-values[0]),'previous_ref':tail.data.iloc[-2], 'current_ref':tail.data.iloc[-1]}


def overview_comparisons(root: Path, overview: dict) -> dict:
    specs={
        'ipca':('precos/ipca_mensal_ibge.csv','inflation12','acum_12m','referencia'),
        'ibc':('atividade/ibcbr.csv','monthly_change','mm_pct','referencia'),
        'selic':('curto_prazo/selic_meta_aa.csv','level','valor','data'),
    }
    results={}
    for key,(path,transform,value_key,ref_key) in specs.items():
        current=overview.get(key) or {}
        if current.get(value_key) is None:
            continue
        try:
            result=compare_series(pd.read_csv(root/path),transform)
            ref=str(current.get(ref_key) or '')
            ref=pd.to_datetime(ref,format='%m/%Y') if len(ref)==7 and '/' in ref else pd.Timestamp(ref)
            if not result or ref.to_period('M' if key!='selic' else 'D')!=result['current_ref'].to_period('M' if key!='selic' else 'D'):
                continue
            if not math.isclose(float(current[value_key]), result['current'],abs_tol=.02):
                continue
            results[key]=result
        except (OSError,ValueError,TypeError,KeyError,pd.errors.ParserError):
            continue
    return results


def comparison_label(result, daily=False):
    if not result:
        return 'Comparação anterior indisponível'
    fmt=lambda v:f'{v:.2f}'.replace('.',',')
    date=result['previous_ref'].strftime('%d/%m/%Y' if daily else '%m/%Y')
    delta=round(result['delta'],2)
    movement='Sem variação' if delta==0 else f"{'+' if delta>0 else ''}{fmt(delta)} p.p."
    return f"Anterior: {fmt(result['previous'])}% ({date}) · {movement}"
