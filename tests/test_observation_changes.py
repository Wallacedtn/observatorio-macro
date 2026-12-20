import pandas as pd
import pytest
from observation_changes import compare_series, comparison_label, overview_comparisons

def frame(values, start='2025-01-01'):
    return pd.DataFrame({'data':pd.date_range(start,periods=len(values),freq='MS'),'valor':values})

def test_compounds_twelve_month_inflation():
    result=compare_series(frame([1]*12+[2]),'inflation12')
    assert result['previous']==pytest.approx((1.01**12-1)*100)
    assert result['current']==pytest.approx((1.01**11*1.02-1)*100)

def test_ibc_compares_monthly_rates_not_index_points():
    result=compare_series(frame([100,110,121]),'monthly_change')
    assert result['previous']==pytest.approx(10)
    assert result['delta']==pytest.approx(0)
    assert 'Sem variação' in comparison_label(result)

@pytest.mark.parametrize('values', [[1],[1,float('nan')],[1,float('inf')]])
def test_invalid_or_short_series_is_not_compared(values):
    assert compare_series(frame(values)) is None

def test_monthly_gap_is_not_treated_as_consecutive():
    data=frame([100,101,102,103]).drop(index=2)
    assert compare_series(data,'monthly_change') is None

def test_zero_index_is_not_used_as_denominator():
    assert compare_series(frame([0,100,101]),'monthly_change') is None

def test_unapproved_or_mismatched_snapshot_has_no_comparison(tmp_path):
    folder=tmp_path/'curto_prazo';folder.mkdir()
    frame([10,11]).to_csv(folder/'selic_meta_aa.csv',index=False)
    assert overview_comparisons(tmp_path,{})=={}
    assert overview_comparisons(tmp_path,{'selic':{'data':'2025-02-01','valor':12}})=={}
    assert overview_comparisons(tmp_path,{'selic':{'data':'2025-03-01','valor':11}})=={}
    assert overview_comparisons(tmp_path,{'selic':{'data':'2025-02-01','valor':11}})['selic']['delta']==1
