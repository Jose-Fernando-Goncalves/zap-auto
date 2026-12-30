"""Banco SQLite e a regra de negócio de receber uma mensagem e responder."""
import functools
import os
import sqlite3
import threading
from collections import OrderedDict
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path

from .motor import Regra, responder

RAIZ = Path(__file__).resolve().parent.parent
CAMINHO = Path(os.environ.get("ZAPAUTO_BANCO", RAIZ / "dados" / "zapauto.db"))

_trava = threading.RLock()
MAX_VISITANTES = 200  # no site publicado, o visitante mais antigo sai para entrar outro
_cons: OrderedDict[str, sqlite3.Connection] = OrderedDict()
em_uso: set[str] = set()  # visitantes com WhatsApp ligado: o banco deles não sai da memória
visitante: ContextVar[str] = ContextVar("visitante", default="")

PADROES = {
    "boas_vindas": "Olá! Sou o assistente automático. Pergunte sobre horário, preço ou endereço.",
    "padrao": "Não entendi. Posso ajudar com horário, preço ou endereço. Para falar com uma pessoa, escreva atendente.",
    "permitidos": "",
    "intervalo": "3",
    "modo_real": "0",
}

REGRAS_INICIAIS = [
    ("horário", "horário, hora, abre, aberto, funciona", "Atendemos de segunda a sexta, das 9h às 18h.", 0),
    ("preço", "preço, valor, quanto custa, quanto é", "Te mando a tabela agora. Qual serviço você procura?", 0),
    ("endereço", "endereço, onde fica, localização", "Estamos na Rua das Flores, 120, Centro.", 0),
    ("atendente", "atendente, humano, pessoa", "Certo, vou chamar uma pessoa. Aguarde um instante.", 1),
]

# Conversas fictícias para o painel não abrir vazio. Somem em "Apagar exemplos".
EXEMPLOS = [
    ("Marina Duarte", ["Oi, qual o horário de vocês?"]),
    ("Caio Ferraz", ["Quanto custa?", "Quero falar com atendente"]),
    ("Rafael Nogueira Albuquerque de Sá", ["boa tarde", "onde fica a loja?"]),
    ("+55 11 90000-0142", ["vcs abrem sábado?", "ok obrigado"]),
    ("Dona Lúcia", ["Prefiro falar com uma pessoa, por favor"]),
]


def _um_por_vez(f):
    """A conexão é uma só e o site atende várias telas ao mesmo tempo: cada função espera a sua vez."""
    @functools.wraps(f)
    def dentro(*a, **k):
        with _trava:
            return f(*a, **k)
    return dentro


def con() -> sqlite3.Connection:
    """Banco em arquivo no uso normal; no site publicado, um banco em memória para cada visitante."""
    chave = visitante.get()
    with _trava:
        if chave not in _cons:
            if chave:
                livres = [k for k in _cons if k and k not in em_uso]
                for k in livres[:max(0, len(_cons) - MAX_VISITANTES + 1)]:
                    _cons.pop(k).close()
            else:
                CAMINHO.parent.mkdir(parents=True, exist_ok=True)
            c = _cons[chave] = sqlite3.connect(":memory:" if chave else CAMINHO, check_same_thread=False)
            c.row_factory = sqlite3.Row
            _criar(c)
        _cons.move_to_end(chave)
        return _cons[chave]


def _criar(c: sqlite3.Connection):
    c.executescript("""
    create table if not exists regras(id integer primary key, nome text not null, palavras text not null,
      resposta text not null, ativa integer not null default 1, chama_pessoa integer not null default 0,
      usos integer not null default 0, ordem integer not null default 0);
    create table if not exists config(chave text primary key, valor text not null);
    create table if not exists conversas(id integer primary key, canal text not null, contato text not null,
      nome text not null, precisa_pessoa integer not null default 0, atualizado text not null,
      unique(canal, contato));
    create table if not exists mensagens(id integer primary key, conversa_id integer not null
      references conversas(id) on delete cascade, direcao text not null, texto text not null,
      origem text, criado text not null);
    """)
    c.execute("pragma foreign_keys=on")
    if not c.execute("select 1 from config limit 1").fetchone():
        c.executemany("insert into config values(?,?)", PADROES.items())
        c.executemany("insert into regras(nome,palavras,resposta,chama_pessoa,ordem) values(?,?,?,?,?)",
                      [(*r, i) for i, r in enumerate(REGRAS_INICIAIS)])
        c.commit()
        for i, (nome, falas) in enumerate(EXEMPLOS):
            quando = datetime.now() - timedelta(minutes=50 - 9 * i)
            for j, fala in enumerate(falas):
                receber("exemplo", f"ex{i}", nome, fala, quando + timedelta(seconds=40 * j))


def _agora(quando: datetime | None = None) -> str:
    return (quando or datetime.now()).isoformat(timespec="seconds")


# ---------- regras e configuração ----------

def regras() -> list[dict]:
    return [dict(r) for r in con().execute("select * from regras order by ordem, id")]


def _para_motor(linhas: list[dict]) -> list[Regra]:
    return [Regra(r["id"], r["nome"], [p.strip() for p in r["palavras"].split(",") if p.strip()],
                  r["resposta"], bool(r["ativa"]), bool(r["chama_pessoa"])) for r in linhas]


def salvar_regra(dados: dict, id: int | None = None) -> dict:
    campos = (dados["nome"].strip(), dados["palavras"].strip(), dados["resposta"].strip(),
              int(dados.get("ativa", True)), int(dados.get("chama_pessoa", False)))
    with _trava:
        c = con()
        if id is None:
            ordem = c.execute("select coalesce(max(ordem),0)+1 from regras").fetchone()[0]
            id = c.execute("insert into regras(nome,palavras,resposta,ativa,chama_pessoa,ordem) values(?,?,?,?,?,?)",
                           (*campos, ordem)).lastrowid
        else:
            c.execute("update regras set nome=?,palavras=?,resposta=?,ativa=?,chama_pessoa=? where id=?", (*campos, id))
        c.commit()
        return dict(c.execute("select * from regras where id=?", (id,)).fetchone())


def apagar_regra(id: int):
    with _trava:
        con().execute("delete from regras where id=?", (id,))
        con().commit()


def config() -> dict:
    return {**PADROES, **{r["chave"]: r["valor"] for r in con().execute("select * from config")}}


def salvar_config(dados: dict):
    with _trava:
        for chave, valor in dados.items():
            if chave in PADROES:
                con().execute("insert into config values(?,?) on conflict(chave) do update set valor=excluded.valor",
                              (chave, str(valor).strip()))
        con().commit()


# ---------- conversas ----------

def receber(canal: str, contato: str, nome: str, texto: str, quando: datetime | None = None) -> dict | None:
    """Guarda a mensagem que chegou e devolve a resposta do robô (ou None se ele está parado nessa conversa)."""
    with _trava:
        c = con()
        agora = _agora(quando)
        c.execute("insert into conversas(canal,contato,nome,atualizado) values(?,?,?,?) "
                  "on conflict(canal,contato) do update set atualizado=excluded.atualizado, nome=excluded.nome",
                  (canal, contato, nome, agora))
        conv = c.execute("select * from conversas where canal=? and contato=?", (canal, contato)).fetchone()
        primeira = not c.execute("select 1 from mensagens where conversa_id=? limit 1", (conv["id"],)).fetchone()
        c.execute("insert into mensagens(conversa_id,direcao,texto,criado) values(?,?,?,?)",
                  (conv["id"], "in", texto, agora))
        if conv["precisa_pessoa"]:
            c.commit()
            return None
        cfg = config()
        r = responder(texto, _para_motor(regras()), primeira, cfg["boas_vindas"], cfg["padrao"])
        origem = f"regra {r.regra.nome}" if r.regra else r.origem
        c.execute("insert into mensagens(conversa_id,direcao,texto,origem,criado) values(?,?,?,?,?)",
                  (conv["id"], "out", r.texto, origem, agora))
        if r.regra:
            c.execute("update regras set usos=usos+1 where id=?", (r.regra.id,))
            if r.regra.chama_pessoa:
                c.execute("update conversas set precisa_pessoa=1 where id=?", (conv["id"],))
        c.commit()
        return {"conversa_id": conv["id"], "texto": r.texto, "origem": origem,
                "regra_id": r.regra.id if r.regra else None,
                "chamou_pessoa": bool(r.regra and r.regra.chama_pessoa)}


def conversas() -> list[dict]:
    return [dict(r) for r in con().execute("""
      select c.*, (select texto from mensagens m where m.conversa_id=c.id order by m.id desc limit 1) ultima
      from conversas c order by c.precisa_pessoa desc, c.atualizado desc, c.id desc""")]


def mensagens(conversa_id: int) -> list[dict]:
    return [dict(r) for r in con().execute("select * from mensagens where conversa_id=? order by id", (conversa_id,))]


def marcar_atendida(conversa_id: int):
    with _trava:
        con().execute("update conversas set precisa_pessoa=0 where id=?", (conversa_id,))
        con().commit()


def apagar_conversas(canal: str):
    with _trava:
        con().execute("pragma foreign_keys=on")
        con().execute("delete from conversas where canal=?", (canal,))
        con().commit()


def apagar_demo(sessao: str):
    con().execute("pragma foreign_keys=on")
    con().execute("delete from conversas where canal='demo' and contato=?", (sessao,))
    con().commit()


def numeros() -> dict:
    hoje = datetime.now().date().isoformat()
    c = con()
    conta = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    recebidas = conta("select count(*) from mensagens where direcao='in' and criado>=?", hoje)
    robo = conta("select count(*) from mensagens where direcao='out' and criado>=?", hoje)
    por_regra = conta("select count(*) from mensagens where direcao='out' and origem like 'regra %' and criado>=?", hoje)
    agora = datetime.now()
    horas = [(agora - timedelta(hours=h)) for h in range(7, -1, -1)]
    por_hora = [{"hora": h.hour, "n": conta("select count(*) from mensagens where direcao='in' and criado like ?",
                                            h.strftime("%Y-%m-%dT%H") + "%")} for h in horas]
    esperando = [r["nome"] for r in c.execute("select nome from conversas where precisa_pessoa=1 order by atualizado")]
    return {"por_hora": por_hora, "esperando": esperando, "recebidas": recebidas, "robo": robo, "por_regra": por_regra,
            "esperam": conta("select count(*) from conversas where precisa_pessoa=1"),
            "pct_regra": round(por_regra / recebidas * 100) if recebidas else 0,
            "tem_exemplos": bool(conta("select count(*) from conversas where canal='exemplo'"))}


for _nome in ("regras", "salvar_regra", "apagar_regra", "config", "salvar_config", "receber", "conversas",
              "mensagens", "marcar_atendida", "apagar_conversas", "apagar_demo", "numeros"):
    globals()[_nome] = _um_por_vez(globals()[_nome])
