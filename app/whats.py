"""Modo real: liga um número de WhatsApp pela neonize (não oficial, imita o WhatsApp Web).

Travas: só responde quem escreveu primeiro, ignora grupos e mensagens antigas,
espera alguns segundos antes de responder e respeita a lista de números permitidos.
"""
import os
import tempfile
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from . import dados

SESSAO = dados.RAIZ / "dados" / "sessao-whatsapp.db"
VALIDADE_QR = 75  # segundos sem código novo: o WhatsApp parou de mandar
MAX_POR_HORA = 30  # respostas por contato; acima disso o robô se cala

# No site publicado, cada visitante liga o próprio número por um tempo curto.
MAX_LIGADOS = 3
TEMPO_LIGADO = 30 * 60


def travado() -> bool:
    """ZAPAUTO_MODO_REAL=nao no .env impede ligar o modo real pelo site (útil ao publicar)."""
    return os.environ.get("ZAPAUTO_MODO_REAL", "").strip().lower() in ("0", "nao", "não", "false")


def publico() -> bool:
    """ZAPAUTO_PUBLICO=sim: site aberto na internet, com banco e conexão separados para cada visitante."""
    return os.environ.get("ZAPAUTO_PUBLICO", "").strip().lower() in ("1", "sim", "true")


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
    def __init__(self, avisar=lambda: None, visitante: str = ""):
        self.visitante = visitante
        self.sessao = SESSAO
        self.ligado_em = 0.0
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
        return {"liberado": liberado(), "travado": travado(), "estado": self.estado, "qr": self.qr_svg, "erro": self.erro,
                "publico": publico()}

    def _muda(self, estado: str, erro: str = ""):
        self.estado, self.erro = estado, erro
        if estado != "aguardando_qr":
            self.qr_svg = ""
        self.avisar()

    def ligar(self):
        if not liberado() or self.estado in ("iniciando", "aguardando_qr", "conectado"):
            return
        self.erro = ""
        if self.visitante:
            self.sessao = Path(tempfile.mkdtemp(prefix="zapauto-")) / "sessao.db"
            dados.em_uso.add(self.visitante)
        self.ligado_em = time.time()
        self._muda("iniciando")
        threading.Thread(target=self._rodar, daemon=True).start()

    def _rodar(self):
        dados.visitante.set(self.visitante)
        cliente = None
        try:
            from neonize.client import NewClient
            from neonize.events import ConnectedEv, LoggedOutEv, MessageEv

            self.sessao.parent.mkdir(parents=True, exist_ok=True)
            cliente = NewClient(str(self.sessao))
            if self.estado != "iniciando":  # desistiu antes de abrir
                return
            self.cliente = cliente

            @cliente.event.qr
            def _qr(_, codigo: bytes):
                if self.cliente is not cliente:
                    return
                self.qr_svg = qr_em_svg(codigo)
                self._qr_em = time.time()
                self._muda("aguardando_qr")

            @cliente.event(ConnectedEv)
            def _ok(_, __):
                if self.cliente is cliente:
                    self._muda("conectado")

            @cliente.event(LoggedOutEv)
            def _saiu(_, __):
                if self.cliente is cliente:
                    self._muda("desligado")

            @cliente.event(MessageEv)
            def _msg(c, ev):
                if self.cliente is not cliente:
                    return
                dados.visitante.set(self.visitante)  # a neonize chama de outra thread
                try:
                    self._chegou(c, ev)
                except Exception as e:  # uma mensagem estranha não derruba a conexão
                    print("zapauto: mensagem ignorada:", e)

            cliente.connect()  # bloqueia enquanto a conexão vive
            if self.cliente is cliente and self.estado != "erro":
                self._muda("desligado")
        except Exception as e:
            print("zapauto: erro na conexão:", e)
            if self.cliente is cliente:
                self._muda("erro", str(e))
            dados.em_uso.discard(self.visitante)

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
        if self.cliente is not cliente:  # desligou durante a espera
            return
        cliente.send_message(fonte.Chat, resposta["texto"])
        fila.append(time.time())

    def desligar(self, sair_da_conta: bool = False):
        """No site publicado, desligar sempre sai da conta e apaga o que chegou pelo WhatsApp."""
        cliente, self.cliente = self.cliente, None
        sair_da_conta = sair_da_conta or bool(self.visitante)
        if cliente:
            try:
                cliente.logout() if sair_da_conta and self.estado == "conectado" else cliente.disconnect()
            except Exception as e:
                print("zapauto: ao desligar:", e)
            if self.visitante:
                cliente.stop()
        if self.visitante:
            self._apagar_rastros()
        elif sair_da_conta and self.sessao.exists() and not cliente:
            self.sessao.unlink()
        self._envios.clear()
        self._muda("desligado")

    def _apagar_rastros(self):
        if self.sessao != SESSAO:
            for arquivo in self.sessao.parent.glob("*"):
                try:
                    arquivo.unlink()
                except OSError:  # no Windows o arquivo pode seguir preso até o programa fechar
                    pass
        ficha = dados.visitante.set(self.visitante)
        try:
            dados.apagar_conversas("whatsapp")
        finally:
            dados.visitante.reset(ficha)
            dados.em_uso.discard(self.visitante)


class Conexoes:
    """Uma conexão por visitante no site publicado; uma só no uso normal."""

    def __init__(self, avisar=lambda: None):
        self.avisar = avisar
        self._todas: dict[str, Conexao] = {}
        self._trava = threading.Lock()

    def minha(self) -> Conexao:
        chave = dados.visitante.get()
        with self._trava:
            if chave not in self._todas:
                for k in [k for k, c in self._todas.items() if k and c.estado in ("desligado", "erro")][:-200]:
                    del self._todas[k]
                self._todas[chave] = Conexao(self.avisar, chave)
            return self._todas[chave]

    def tem_vaga(self) -> bool:
        with self._trava:
            ligadas = [c for c in self._todas.values() if c.estado in ("iniciando", "aguardando_qr", "conectado")]
        return not publico() or self.minha() in ligadas or len(ligadas) < MAX_LIGADOS

    def limpar(self):
        """Desliga visitantes que passaram do tempo ou deixaram o QR code vencer."""
        with self._trava:
            visitantes = [c for k, c in self._todas.items() if k]
        for c in visitantes:
            c.resumo()
            if c.estado in ("iniciando", "aguardando_qr", "conectado") and time.time() - c.ligado_em > TEMPO_LIGADO:
                c.desligar()
                c.erro = "O tempo da demonstração acabou e o número foi desconectado."
                c.estado = "erro"
                self.avisar()

    def desligar_todas(self):
        with self._trava:
            todas = list(self._todas.values())
        for c in todas:
            c.desligar()
