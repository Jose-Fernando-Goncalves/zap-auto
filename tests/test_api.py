from fastapi.testclient import TestClient

from app import dados, whats
from app.main import app

c = TestClient(app)
S = "sessaoteste1"


def manda(texto):
    return c.post("/api/demo/mensagem", json={"sessao": S, "texto": texto}).json()["resposta"]


def test_estado_inicial_tem_regras_e_exemplos():
    e = c.get("/api/estado").json()
    assert len(e["regras"]) == 4 and e["numeros"]["tem_exemplos"]
    assert e["conexao"] == {"liberado": False, "travado": False, "estado": "desligado", "qr": "", "erro": "", "publico": False}


def test_demo_responde_pela_regra_e_conta_uso():
    antes = {r["nome"]: r["usos"] for r in dados.regras()}["horário"]
    r = manda("Que horas vocês abrem?")
    assert r["origem"] == "regra horário" and "9h" in r["texto"]
    assert {x["nome"]: x["usos"] for x in dados.regras()}["horário"] == antes + 1


def test_pedir_atendente_para_o_robo_ate_marcar_atendida():
    r = manda("quero um atendente")
    assert r["chamou_pessoa"]
    assert manda("qual o horário?") is None
    c.post(f"/api/conversas/{r['conversa_id']}/atendida")
    assert manda("qual o horário?")["origem"] == "regra horário"


def test_criar_editar_e_apagar_regra():
    nova = c.post("/api/regras", json={"nome": "pix", "palavras": "pix, chave", "resposta": "Aceitamos Pix."}).json()
    assert manda("aceita pix?")["texto"] == "Aceitamos Pix."
    c.put(f"/api/regras/{nova['id']}", json={"nome": "pix", "palavras": "pix", "resposta": "Pix sim.", "ativa": False})
    assert manda("aceita pix?")["origem"] == "padrão"
    c.delete(f"/api/regras/{nova['id']}")
    assert len(dados.regras()) == 4


def test_regra_vazia_e_recusada():
    assert c.post("/api/regras", json={"nome": "", "palavras": "x", "resposta": "y"}).status_code == 422


def test_config_muda_resposta_padrao():
    c.put("/api/config", json={"padrao": "Não peguei."})
    assert manda("xyzzy")["texto"] == "Não peguei."


def test_modo_real_desligado_recusa_ligar():
    assert c.post("/api/conexao/ligar").status_code == 403


def test_chave_do_passo_1_libera_e_fecha_o_modo_real():
    assert c.post("/api/conexao/modo", json={"ligado": True}).json()["liberado"]
    assert c.get("/api/estado").json()["conexao"]["liberado"]
    assert not c.post("/api/conexao/modo", json={"ligado": False}).json()["liberado"]
    assert c.post("/api/conexao/ligar").status_code == 403


def test_env_nao_bloqueia_a_chave(monkeypatch):
    monkeypatch.setenv("ZAPAUTO_MODO_REAL", "nao")
    assert c.post("/api/conexao/modo", json={"ligado": True}).status_code == 403
    assert c.get("/api/estado").json()["conexao"]["travado"]


def test_apagar_exemplos():
    c.delete("/api/exemplos")
    assert not c.get("/api/estado").json()["numeros"]["tem_exemplos"]


def test_lista_de_permitidos():
    assert whats.pode_responder(["5511900000142"], "")
    assert whats.pode_responder(["5511900000142"], "+55 (11) 90000-0142")
    assert whats.pode_responder(["123lid", "5511900000142"], "11900000142")
    assert not whats.pode_responder(["5511988887777"], "11900000142")


def test_qr_code_sai_inteiro_e_sem_tamanho_fixo():
    svg = whats.qr_em_svg(b"2@" + b"x" * 180)
    assert "viewBox=" in svg and "width=" not in svg.split(">")[0]


def test_site_publicado_da_um_banco_a_cada_visitante(monkeypatch):
    monkeypatch.setenv("ZAPAUTO_MODO_REAL", "nao")
    a, b = {"X-Sessao": "visitantea1"}, {"X-Sessao": "visitanteb2"}
    c.post("/api/regras", json={"nome": "so do a", "palavras": "x", "resposta": "y"}, headers=a)
    c.post("/api/demo/mensagem", json={"sessao": "visitantea1", "texto": "segredo"}, headers=a)
    de_a, de_b = (c.get("/api/estado", headers=h).json() for h in (a, b))
    assert len(de_a["regras"]) == 5 and len(de_b["regras"]) == 4
    assert "segredo" not in str(de_b) and any(v["canal"] == "demo" for v in de_a["conversas"])
    monkeypatch.setenv("ZAPAUTO_MODO_REAL", "")
    assert "so do a" not in str(c.get("/api/estado").json())


def test_visitantes_antigos_saem_da_memoria(monkeypatch):
    monkeypatch.setenv("ZAPAUTO_MODO_REAL", "nao")
    monkeypatch.setattr(dados, "MAX_VISITANTES", 5)
    for i in range(12):
        assert c.get("/api/estado", headers={"X-Sessao": f"visita{i:03}"}).status_code == 200
    assert len(dados._cons) <= 5


def test_site_publico_cada_visitante_tem_a_propria_conexao(monkeypatch):
    monkeypatch.setenv("ZAPAUTO_PUBLICO", "sim")
    monkeypatch.setattr(whats.Conexao, "_rodar", lambda self: None)
    a, b, d = ({"X-Sessao": f"donodozap{i}"} for i in range(3))
    for h in (a, b, d):
        assert c.post("/api/conexao/modo", json={"ligado": True}, headers=h).json()["liberado"]
    assert c.post("/api/conexao/ligar", headers=a).json()["estado"] == "iniciando"
    assert c.get("/api/estado", headers=b).json()["conexao"]["estado"] == "desligado"
    c.post("/api/conexao/desligar", headers=b)  # um visitante não derruba o outro
    assert c.get("/api/estado", headers=a).json()["conexao"]["estado"] == "iniciando"
    monkeypatch.setattr(whats, "MAX_LIGADOS", 1)
    assert c.post("/api/conexao/ligar", headers=d).status_code == 429
    assert c.post("/api/conexao/modo", json={"ligado": True}).status_code == 403  # sem sessão própria

    ficha = dados.visitante.set("donodozap0")
    dados.receber("whatsapp", "111", "Contato", "oi")
    dados.visitante.reset(ficha)
    assert "Contato" in str(c.get("/api/estado", headers=a).json()["conversas"])
    assert "Contato" not in str(c.get("/api/estado", headers=b).json()["conversas"])
    c.post("/api/conexao/desligar", headers=a)
    assert "Contato" not in str(c.get("/api/estado", headers=a).json()["conversas"])
    assert "donodozap0" not in dados.em_uso


def test_site_publico_desliga_depois_do_tempo(monkeypatch):
    from app.main import conexoes
    monkeypatch.setenv("ZAPAUTO_PUBLICO", "sim")
    monkeypatch.setattr(whats.Conexao, "_rodar", lambda self: None)
    h = {"X-Sessao": "demorado01"}
    c.post("/api/conexao/modo", json={"ligado": True}, headers=h)
    c.post("/api/conexao/ligar", headers=h)
    conexoes.limpar()
    assert c.get("/api/estado", headers=h).json()["conexao"]["estado"] == "iniciando"
    monkeypatch.setattr(whats, "TEMPO_LIGADO", -1)
    conexoes.limpar()
    assert "tempo" in c.get("/api/estado", headers=h).json()["conexao"]["erro"]
