"""ZapAuto: site de automação de respostas de WhatsApp (FastAPI)."""
import asyncio
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import dados, whats

RAIZ = Path(__file__).resolve().parent.parent


def _ler_env():
    arquivo = RAIZ / ".env"
    if arquivo.exists():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                chave, valor = linha.split("=", 1)
                os.environ.setdefault(chave.strip(), valor.strip())


_ler_env()

_filas: set[asyncio.Queue] = set()
_laco: asyncio.AbstractEventLoop | None = None


def avisar():
    """Manda as telas abertas buscarem o estado novo. Pode ser chamada de outra thread."""
    if _laco:
        for fila in list(_filas):
            _laco.call_soon_threadsafe(fila.put_nowait, "mudou")


conexoes = whats.Conexoes(avisar)


@asynccontextmanager
async def vida(_: FastAPI):
    global _laco
    _laco = asyncio.get_running_loop()
    dados.con()

    async def faxina():
        while True:
            await asyncio.sleep(30)
            await asyncio.to_thread(conexoes.limpar)

    tarefa = asyncio.create_task(faxina())
    yield
    tarefa.cancel()
    await asyncio.to_thread(conexoes.desligar_todas)


app = FastAPI(title="ZapAuto", lifespan=vida)


class UmBancoPorVisitante:
    """No site publicado, o que um visitante escreve não aparece para os outros."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not (whats.publico() or whats.travado()):
            return await self.app(scope, receive, send)
        sessao = dict(scope["headers"]).get(b"x-sessao", b"").decode("latin-1")
        ficha = dados.visitante.set(sessao if re.fullmatch(r"[a-z0-9]{6,40}", sessao) else "anonimo")
        try:
            await self.app(scope, receive, send)
        finally:
            dados.visitante.reset(ficha)


app.add_middleware(UmBancoPorVisitante)


class RegraIn(BaseModel):
    nome: str = Field(min_length=1, max_length=30)
    palavras: str = Field(min_length=1, max_length=200)
    resposta: str = Field(min_length=1, max_length=500)
    ativa: bool = True
    chama_pessoa: bool = False


class ConfigIn(BaseModel):
    boas_vindas: str | None = Field(None, min_length=1, max_length=500)
    padrao: str | None = Field(None, min_length=1, max_length=500)
    permitidos: str | None = Field(None, max_length=300)
    intervalo: int | None = Field(None, ge=1, le=60)


class DemoIn(BaseModel):
    sessao: str = Field(min_length=6, max_length=40, pattern=r"^[a-z0-9]+$")
    texto: str = Field(min_length=1, max_length=300)


@app.get("/api/estado")
def estado():
    return {"regras": dados.regras(), "config": dados.config(), "numeros": dados.numeros(),
            "conversas": dados.conversas(), "conexao": conexoes.minha().resumo()}


@app.get("/api/conversas/{id}")
def ver_conversa(id: int):
    return dados.mensagens(id)


@app.post("/api/conversas/{id}/atendida")
def atendida(id: int):
    dados.marcar_atendida(id)
    avisar()
    return {"ok": True}


@app.delete("/api/exemplos")
def apagar_exemplos():
    dados.apagar_conversas("exemplo")
    avisar()
    return {"ok": True}


@app.post("/api/regras")
def criar_regra(r: RegraIn):
    regra = dados.salvar_regra(r.model_dump())
    avisar()
    return regra


@app.put("/api/regras/{id}")
def mudar_regra(id: int, r: RegraIn):
    regra = dados.salvar_regra(r.model_dump(), id)
    avisar()
    return regra


@app.delete("/api/regras/{id}")
def tirar_regra(id: int):
    dados.apagar_regra(id)
    avisar()
    return {"ok": True}


@app.put("/api/config")
def mudar_config(c: ConfigIn):
    dados.salvar_config(c.model_dump(exclude_none=True))
    avisar()
    return dados.config()


@app.post("/api/demo/mensagem")
def demo(m: DemoIn):
    """Celular de demonstração: passa pelas mesmas regras, sem enviar nada ao WhatsApp."""
    resposta = dados.receber("demo", m.sessao, "Você (teste)", m.texto.strip())
    avisar()
    return {"resposta": resposta}


@app.delete("/api/demo/{sessao}")
def demo_reiniciar(sessao: str):
    dados.apagar_demo(sessao)
    avisar()
    return {"ok": True}


class ModoIn(BaseModel):
    ligado: bool


@app.post("/api/conexao/modo")
def modo_real(m: ModoIn):
    """A chave do passo 1: libera ou fecha o modo real."""
    if m.ligado and whats.travado():
        raise HTTPException(403, "O modo real está bloqueado nesta instalação pelo arquivo .env.")
    if m.ligado and dados.visitante.get() == "anonimo":
        raise HTTPException(403, "Abra o site pelo navegador para ligar um número.")
    dados.salvar_config({"modo_real": "1" if m.ligado else "0"})
    if not m.ligado:
        conexoes.minha().desligar()
    avisar()
    return conexoes.minha().resumo()


@app.post("/api/conexao/ligar")
def ligar():
    if not whats.liberado():
        raise HTTPException(403, "O modo real está desligado. Ative a chave do passo 1.")
    if not conexoes.tem_vaga():
        raise HTTPException(429, "Já há muitos números ligados nesta demonstração. Tente de novo em alguns minutos.")
    conexoes.minha().ligar()
    return conexoes.minha().resumo()


@app.post("/api/conexao/desligar")
def desligar(sair: bool = False):
    conexoes.minha().desligar(sair)
    return conexoes.minha().resumo()


@app.get("/api/eventos")
async def eventos():
    fila: asyncio.Queue = asyncio.Queue()
    _filas.add(fila)

    async def fluxo():
        try:
            yield "data: oi\n\n"
            while True:
                try:
                    yield f"data: {await asyncio.wait_for(fila.get(), 20)}\n\n"
                except asyncio.TimeoutError:
                    yield ": vivo\n\n"
        finally:
            _filas.discard(fila)

    return StreamingResponse(fluxo(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/")
def inicio():
    return FileResponse(RAIZ / "static" / "index.html")


app.mount("/", StaticFiles(directory=RAIZ / "static"), name="static")
