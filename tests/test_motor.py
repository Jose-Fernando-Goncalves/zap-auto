from app.motor import Regra, achar_regra, normalizar, responder

REGRAS = [
    Regra(1, "horário", ["horário", "hora", "abre"], "Das 9h às 18h."),
    Regra(2, "preço", ["preço", "quanto custa"], "Mando a tabela."),
    Regra(3, "atendente", ["atendente", "humano"], "Vou chamar.", chama_pessoa=True),
    Regra(4, "desligada", ["promoção"], "Nunca sai.", ativa=False),
]


def test_normaliza_acento_e_pontuacao():
    assert normalizar("Qual o HORÁRIO?!") == "qual o horario"


def test_acha_com_e_sem_acento_e_no_plural():
    assert achar_regra("qual o horario", REGRAS).id == 1
    assert achar_regra("Quais os horários?", REGRAS).id == 1


def test_palavra_no_meio_de_outra_nao_conta():
    assert achar_regra("agora nao posso", REGRAS) is None


def test_expressao_de_duas_palavras():
    assert achar_regra("oi, quanto custa o corte?", REGRAS).id == 2
    assert achar_regra("quanto tempo custa", REGRAS) is None


def test_regra_desligada_nao_responde():
    assert achar_regra("tem promoção?", REGRAS) is None


def test_primeira_regra_da_lista_ganha():
    assert achar_regra("preço e horário", REGRAS).id == 1


def test_sem_regra_primeira_mensagem_recebe_boas_vindas():
    r = responder("oi", REGRAS, True, "Olá!", "Não entendi.")
    assert (r.texto, r.origem) == ("Olá!", "boas-vindas")


def test_sem_regra_depois_recebe_padrao():
    r = responder("blabla", REGRAS, False, "Olá!", "Não entendi.")
    assert (r.texto, r.origem) == ("Não entendi.", "padrão")


def test_regra_ganha_das_boas_vindas():
    r = responder("quero um humano", REGRAS, True, "Olá!", "Não entendi.")
    assert r.origem == "regra" and r.regra.chama_pessoa
