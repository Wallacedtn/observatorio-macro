import pandas as pd
import pytest
from home_dashboard import history_frame, observations
from observation_changes import compare_series

def frame(values):
    return pd.DataFrame({'data':pd.date_range('2024-01-01',periods=len(values),freq='MS'),'valor':values})

@pytest.mark.parametrize('key,values,transform',[('ipca',[.2]*12+[.3],'inflation12'),('ibc',[100,101,100],'monthly_change'),('selic',[10,11,11],'level')])
def test_history_matches_comparison(key,values,transform):
    data=frame(values)
    result=history_frame(data,key)
    assert result.valor.iloc[-1]==pytest.approx(compare_series(data,transform)['current'])

def test_gap_does_not_create_false_activity_growth():
    data=frame([100,101,102,104]).drop(index=2)
    result=history_frame(data,'ibc')
    assert pd.isna(result.valor.iloc[-1])
    assert pd.isna(result.valor.iloc[-2])

def test_inflation_requires_twelve_complete_months():
    data=frame([.2]*14).drop(index=4)
    assert history_frame(data,'ipca').valor.isna().all()

@pytest.mark.parametrize('current,word',[(0,'estável'),(-.5,'recuou'),(.5,'avançou')])
def test_headline_describes_current_activity_not_change_in_growth(current,word):
    item=observations({'ibc':{'current':current,'previous':1,'delta':current-1}})[0]
    assert word in item['title']
