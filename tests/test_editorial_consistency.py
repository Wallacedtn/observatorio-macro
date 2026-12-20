import pytest
from investment_lens import build_allocation_view, build_scenario_narratives
from content_lens import build_content_briefing
import pandas as pd

@pytest.mark.parametrize('value,word', [(0.5,'avançou'),(-0.5,'recuou'),(0,'ficou estável')])
def test_activity_narrative_tracks_observation(value, word):
    text = build_scenario_narratives({'ibc':{'mm_pct':value}})[0]['text']
    assert word in text
    assert 'Um mês isolado não define a tendência' in text

@pytest.mark.parametrize('value', [None, float('nan'), float('inf'), 'inválido'])
def test_missing_activity_does_not_imply_contraction(value):
    data={'ibc':{'mm_pct':value}, 'selic':{'valor':value}}
    assert 'aguarda' in build_scenario_narratives(data)[0]['text']
    stocks=next(x for x in build_allocation_view(data) if x['asset_class']=='Bolsa brasileira')
    assert stocks['stance']=='neutro'
    assert 'recuo' not in stocks['rationale']
    assert 'aguarda' in stocks['rationale']

@pytest.mark.parametrize('change,word', [(2,'alta'),(-2,'queda'),(0,'estável')])
def test_fiscal_narrative_tracks_debt_direction(change,word):
    assert word in build_scenario_narratives({'divida':{'nivel':75,'d12_pp':change}})[2]['text']

def test_low_rates_do_not_claim_high_rates():
    view=build_allocation_view({'selic':{'valor':5},'ibc':{'mm_pct':0}})
    by_asset={x['asset_class']:x for x in view}
    assert by_asset['Fundos imobiliários']['stance']=='neutro'
    assert 'Juros altos' not in by_asset['Fundos imobiliários']['rationale']
    assert 'elevados' not in by_asset['Pós-fixados']['rationale']
    assert 'estável' in by_asset['Bolsa brasileira']['rationale']

def test_editorial_frequency_is_not_market_impact():
    briefing=build_content_briefing(pd.DataFrame([{'tema':'Mercados e cenário global'}]))
    assert briefing['title']=='Mercados e cenário global em foco'
    assert 'não mede o impacto' in briefing['summary']
    assert briefing['source_count']==0
