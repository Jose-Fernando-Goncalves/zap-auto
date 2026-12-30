from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)


def test_varias_telas_ao_mesmo_tempo_nao_quebram():
    def uma(i):
        if i % 3 == 0:
            return c.post("/api/demo/mensagem", json={"sessao": f"paralela{i}", "texto": "qual o horário?"}).status_code
        return c.get("/api/estado").status_code

    with ThreadPoolExecutor(16) as fila:
        assert set(fila.map(uma, range(200))) == {200}
