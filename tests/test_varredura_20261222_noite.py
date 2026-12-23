import pathlib,re
ROOT=pathlib.Path(__file__).resolve().parents[1]
APP=(ROOT/'front/app.js').read_text(); EXP=(ROOT/'exportar_front.py').read_text()
def test_sinal_moeda(): assert 'R\\$|US\\$' in APP and 'R\\$|US\\$' in EXP
def test_manchete_fecha_baixa(): assert 'baixa|negativo|positivo' in APP and 'baixa|negativo|positivo' in EXP
def test_sem_frente_incompleta(): assert 'frente incompleta' not in APP
def test_agenda_credito(): assert 'Crédito caro ou inadimplência' in APP and 'Crédito caro ou inadimplência' in EXP
def test_sem_semana_indisponivel(): assert 'semana indisponível' not in EXP
