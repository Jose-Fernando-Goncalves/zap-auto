"""Modo real: liga um número de WhatsApp pela neonize (não oficial, imita o WhatsApp Web).

Travas: só responde quem escreveu primeiro, ignora grupos e mensagens antigas,
espera alguns segundos antes de responder e respeita a lista de números permitidos.
"""
import os
import threading
import time
from collections import defaultdict, deque

from . import dados

SESSAO = dados.RAIZ / "dados" / "sessao-whatsapp.db"
VALIDADE_QR = 75  # segundos sem código novo: o WhatsApp parou de mandar
MAX_POR_HORA = 30  # respostas por contato; acima disso o robô se cala


def travado() -> bool:
    """ZAPAUTO_MODO_REAL=nao no .env impede ligar o modo real pelo site (útil ao publicar)."""
    return os.environ.get("ZAPAUTO_MODO_REAL", "").strip().lower() in ("0", "nao", "não", "false")


def liberado() -> bool:
    return not travado() and dados.config()["modo_real"] == "1"


def qr_em_svg(codigo: bytes) -> str:
    """QR code inteiro em qualquer tamanho de tela: usa viewBox, sem largura fixa, preto no branco."""
    import segno
    return segno.make_qr(codigo).svg_inline(border=4, dark="#000", light="#fff", omitsize=True)


def so_digitos(texto: str) -> str:
    return "".join(c for c in texto if c.isdigit())


def pode_responder(numeros_do_contato: list[str], permitidos: str) -> bool:
    lista = [so_digitos(p) for p in permitidos.replace(";", ",").split(",") if so_digitos(p)]
    if not lista:
        return True
    return any(n and (n.endswith(p) or p.endswith(n)) for n in numeros_do_contato for p in lista)


class Conexao:
    def __init__(self, avisar=lambda: None):
        self.estado = "desligado"  # desligado, iniciando, aguardando_qr, conectado, erro
        self.qr_svg = ""
        self.erro = ""
        self.avisar = avisar
        self.cliente = None
        self._envios = defaultdict(deque)
        self._qr_em = 0.0

    def resumo(self) -> dict:
        if self.estado == "aguardando_qr" and time.time() - self._qr_em > VALIDADE_QR:
            self.desligar()
            self.estado, self.erro = "erro", "O QR code venceu antes de ser lido. Gere outro e leia em seguida."
        return {"liberado": liberado(), "travado": travado(), "estado": self.estado, "qr": self.qr_svg, "erro": self.erro}

    def _muda(self, estado: str, erro: str = ""):
        self.estado, self.erro = estado, erro
        if estado != "aguardando_qr":
            self.qr_svg = ""
        self.avisar()

    def ligar(self):
        if not liberado() or self.estado in ("iniciando", "aguardando_qr", "conectado"):
            return
        self._muda("iniciando")
        threading.Thread(target=self._rodar, daemon=True).start()

    def _rodar(self):
        try:
            from neonize.client import NewClient
            from neonize.events import ConnectedEv, LoggedOutEv, MessageEv

            SESSAO.parent.mkdir(parents=True, exist_ok=True)
            cliente = self.cliente = NewClient(str(SESSAO))

            @cliente.event.qr
            def _qr(_, codigo: bytes):
                self.qr_svg = qr_em_svg(codigo)
                self._qr_em = time.time()
                self._muda("aguardando_qr")

            @cliente.event(ConnectedEv)
            def _ok(_, __):
                self._muda("conectado")

            @cliente.event(LoggedOutEv)
            def _saiu(_, __):
                self._muda("desligado")

            @cliente.event(MessageEv)
            def _msg(c, ev):
                try:
                    self._chegou(c, ev)
                except Exception as e:  # uma mensagem estranha não derruba a conexão
                    print("zapauto: mensagem ignorada:", e)

            cliente.connect()  # bloqueia enquanto a conexão vive
            if self.estado != "erro":
                self._muda("desligado")
        except Exception as e:
            self._muda("erro", str(e))

    def _chegou(self, cliente, ev):
        fonte = ev.Info.MessageSource
        if fonte.IsFromMe or fonte.IsGroup or fonte.Chat.Server not in ("s.whatsapp.net", "lid"):
            return
        instante = ev.Info.Timestamp
        instante = instante / 1000 if instante > 10**11 else instante
        if instante and time.time() - instante > 120:  # mensagem antiga, de antes de ligar
            return
        texto = ev.Message.conversation or ev.Message.extendedTextMessage.text
        if not texto:
            return
        cfg = dados.config()
        if not pode_responder([fonte.Sender.User, fonte.SenderAlt.User, fonte.Chat.User], cfg["permitidos"]):
            return
        contato = fonte.Chat.User
        fila = self._envios[contato]
        while fila and time.time() - fila[0] > 3600:
            fila.popleft()
        if len(fila) >= MAX_POR_HORA:
            return
        resposta = dados.receber("whatsapp", contato, ev.Info.Pushname or f"+{contato}", texto)
        self.avisar()
        if not resposta:
            return
        time.sleep(max(1.0, float(cfg["intervalo"] or 3)))
        cliente.send_message(fonte.Chat, resposta["texto"])
        fila.append(time.time())

    def desligar(self, sair_da_conta: bool = False):
        cliente, self.cliente = self.cliente, None
        if cliente:
            try:
                cliente.logout() if sair_da_conta else cliente.disconnect()
            except Exception as e:
                print("zapauto: ao desligar:", e)
        if sair_da_conta and SESSAO.exists() and not cliente:
            SESSAO.unlink()
        self._muda("desligado")
