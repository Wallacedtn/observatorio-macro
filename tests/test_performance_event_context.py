import pandas as pd
from agenda_expectations import event_expectation

def test_expectation_matches_only_its_event_and_valid_window():
    assert event_expectation('BCE: reunião de política monetária','2026-09-10',now='2026-09-09')['expected']==2.5
    assert event_expectation('BCE: reunião de política monetária','2026-10-29',now='2026-09-09') is None
    assert event_expectation('BCE: reunião de política monetária','2026-09-10',now='2026-09-10T12:00Z') is None
    assert event_expectation('BCE: reunião de política monetária','2026-09-10',now='2026-09-08') is None
    assert event_expectation('Copom: política monetária','2026-09-10',now='2026-09-09') is None

def test_focus_cache_reads_once_and_invalidates_when_file_changes(tmp_path, monkeypatch):
    import indicadores_macro_br as app
    path=tmp_path/'focus.csv';path.write_text('valor\n1\n')
    calls=[]
    monkeypatch.setattr(app,'_enriquecer_df_focus_anuais',lambda frame: calls.append(True) or frame)
    app._focus_local_cached.clear()
    assert app._focus_local(path,'annual').valor.iloc[0]==1
    assert app._focus_local(path,'annual').valor.iloc[0]==1
    assert len(calls)==1
    path.write_text('valor\n222\n')
    assert app._focus_local(path,'annual').valor.iloc[0]==222
    assert len(calls)==2
    app._focus_local_cached.clear()

def test_agenda_reference_does_not_mix_series_or_invent_consensus():
    from agenda_expectations import agenda_reference
    data={'atividade':{'pms':{'mm_pct':0,'referencia':'06/2026'},'pim':{'mm_pct':.2,'referencia':'07/2026'}},'ipca':{'mensal':.07,'referencia':'07/2026'}}
    assert agenda_reference('Pesquisa Mensal de Serviços',data)['value']==0
    assert agenda_reference('Pesquisa Industrial Mensal: Regional',data) is None
    assert agenda_reference('IPCA-15',data) is None
    assert agenda_reference('Índice Nacional de Preços ao Consumidor Amplo',data)['value']==.07
    assert agenda_reference('Índice Nacional de Preços ao Consumidor',data) is None
    assert agenda_reference('Focus: expectativas IPCA',data) is None
    assert agenda_reference('Pesquisa Mensal de Serviços',{}) is None
    assert 'expected' not in agenda_reference('IPCA',data)
