# ZapAuto

Site em Python que responde mensagens de WhatsApp por regras ("quando alguém escrever *horário*, o robô responde..."). Peça de portfólio.

**Demonstração no ar:** https://zap-auto-v8q1.onrender.com (hospedagem grátis: se estiver parada, a primeira visita leva cerca de 1 minuto para abrir).

Tem dois modos:

- **Demonstração** (padrão): um celular na tela faz o papel do cliente. Nada é enviado ao WhatsApp.
- **Real** (opcional): liga um número pelo QR code e as mesmas regras respondem de verdade.

## Como abrir

Precisa do Python 3.10 ou mais novo.

**No Windows:** dê dois cliques em `iniciar.bat`. Na primeira vez ele instala tudo (leva uns minutos) e depois abre `http://127.0.0.1:8000` no navegador.

**Pelo terminal**, dentro desta pasta:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Para fechar, feche a janela preta ou aperte Ctrl+C nela.

## O que tem na página

1. **Regras**: cada regra é uma frase. Dá para criar, editar, desligar e apagar, e testar no celular ao lado.
2. **Respostas**: quantas mensagens de hoje caíram em regra, e os textos de boas-vindas e de resposta padrão.
3. **Conversas**: tudo o que chegou e o que o robô respondeu. Quando alguém pede um atendente, o robô para naquela conversa até você marcar "Já atendi".
4. **Conexão**: liga o número de verdade e ajusta as travas.

As conversas que já vêm no painel são de exemplo, com nomes fictícios. O botão "Apagar conversas de exemplo" tira todas.

## Modo real

A ligação usa a [neonize](https://pypi.org/project/neonize/), uma biblioteca **não oficial** que funciona como o WhatsApp Web. O WhatsApp não autoriza esse tipo de ligação e **pode bloquear o número**. Use um chip secundário, nunca o seu número principal.

1. No site, vá em **Conexão** e ative a chave "Modo real" do passo 1.
2. Clique em "Ligar e mostrar o QR code".
3. No celular: WhatsApp, Aparelhos conectados, Conectar um aparelho.

Para impedir que alguém ative o modo real (por exemplo, se o site for publicado), copie `.env.example` com o nome `.env` e escreva `ZAPAUTO_MODO_REAL=nao`.

Travas que já vêm ligadas:

- o robô só responde quem escreveu primeiro e nunca inicia conversa;
- ignora grupos e mensagens antigas;
- espera alguns segundos antes de cada resposta;
- no máximo 30 respostas por contato por hora;
- lista opcional de números permitidos.

Regras de uso do WhatsApp continuam valendo: mensagem só para quem quer receber, nada de disparo em massa.

## Como é feito

| Parte | Arquivo |
|---|---|
| Decisão da resposta (sem banco, sem WhatsApp) | `app/motor.py` |
| Banco SQLite e fluxo de receber e responder | `app/dados.py` |
| Rotas do site e atualização ao vivo | `app/main.py` |
| Ligação com o WhatsApp | `app/whats.py` |
| Tela | `static/` |
| Testes | `tests/` |

Rodar os testes:

```powershell
.venv\Scripts\python -m pip install pytest httpx
.venv\Scripts\python -m pytest -q
```

A pasta `dados/` (banco e sessão do WhatsApp) e o arquivo `.env` ficam fora do git.

## Publicar a demonstração

O arquivo `render.yaml` publica o site no Render com `ZAPAUTO_PUBLICO=sim`. Nesse modo, cada visitante tem um banco próprio, em memória, e pode ligar o próprio WhatsApp pelo QR code. Ninguém vê nem controla a conexão de outro.

Limites do site público: até 3 números ligados ao mesmo tempo, por no máximo 30 minutos cada. Ao desconectar, o site sai da conta e apaga as conversas do WhatsApp. Se a hospedagem reiniciar, a ligação cai. Para publicar sem o modo real, use `ZAPAUTO_MODO_REAL=nao`.

Projeto sem vínculo com o WhatsApp ou a Meta.
