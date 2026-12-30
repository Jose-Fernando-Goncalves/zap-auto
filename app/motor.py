"""Motor de regras: decide o que o robô responde. Não conhece banco nem WhatsApp."""
import re
import unicodedata
from dataclasses import dataclass


@dataclass
class Regra:
    id: int
    nome: str
    palavras: list[str]
    resposta: str
    ativa: bool = True
    chama_pessoa: bool = False


@dataclass
class Resposta:
    texto: str
    origem: str  # "regra", "boas-vindas" ou "padrão"
    regra: Regra | None = None


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento e sem pontuação: 'Horário?' vira 'horario'."""
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", sem_acento).strip()


def _casa(palavra: str, texto: str, tokens: list[str]) -> bool:
    p = normalizar(palavra)
    if not p:
        return False
    if " " in p:  # expressão: procura o trecho inteiro
        return f" {p} " in f" {texto} "
    # palavra só: vale o começo ("horario" casa "horarios", "hora" não casa "agora")
    return any(t.startswith(p) for t in tokens)


def achar_regra(texto: str, regras: list[Regra]) -> Regra | None:
    limpo = normalizar(texto)
    tokens = limpo.split()
    for regra in regras:
        if regra.ativa and any(_casa(p, limpo, tokens) for p in regra.palavras):
            return regra
    return None


def responder(texto: str, regras: list[Regra], primeira: bool,
              boas_vindas: str, padrao: str) -> Resposta:
    regra = achar_regra(texto, regras)
    if regra:
        return Resposta(regra.resposta, "regra", regra)
    if primeira:
        return Resposta(boas_vindas, "boas-vindas")
    return Resposta(padrao, "padrão")
