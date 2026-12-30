const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const espera = ms => new Promise(r => setTimeout(r, ms));
const calmo = matchMedia('(prefers-reduced-motion: reduce)').matches;

let E = null;          // estado vindo do servidor
let sel = null;        // id da regra aberta na frase
let editando = null;   // null, id da regra ou 'nova'
let reservaAberta = null;
let convSel = null;
let fioCache = '';
let foneCarregado = false;

let sid = localStorage.getItem('zapauto-sessao');
if (!sid) { sid = Array.from(crypto.getRandomValues(new Uint8Array(12)), b => (b % 36).toString(36)).join(''); localStorage.setItem('zapauto-sessao', sid); }

async function api(metodo, url, corpo) {
  const r = await fetch(url, { method: metodo, headers: { 'X-Sessao': sid, ...(corpo && { 'Content-Type': 'application/json' }) }, body: corpo ? JSON.stringify(corpo) : undefined });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Não foi possível salvar. Tente de novo.');
  return r.json();
}

function conta(el, ate) {
  const de = +el.textContent || 0;
  if (calmo || de === ate) { el.textContent = ate; return; }
  const t0 = performance.now();
  (function passo(t) { const k = Math.min(1, (t - t0) / 500); el.textContent = Math.round(de + (ate - de) * (1 - (1 - k) ** 3)); if (k < 1) requestAnimationFrame(passo); })(t0);
}

async function carregar() {
  E = await api('GET', '/api/estado');
  if (!E.regras.some(r => r.id === sel)) sel = E.regras[0]?.id ?? null;
  desenhar();
}

function desenhar() {
  abas(); if (editando === null) frase();
  faixa(); painel(); conexao();
  if (!foneCarregado) { foneCarregado = true; foneInicial(); }
}

/* ---------- 1. regras ---------- */
const palavras = r => r.palavras.split(',').map(p => p.trim()).filter(Boolean);

function abas() {
  $('#tabs').innerHTML = E.regras.map(r => `<button role="tab" data-id="${r.id}" class="${r.id === sel && editando !== 'nova' ? 'on' : ''} ${r.ativa ? '' : 'off'}" aria-selected="${r.id === sel}">${esc(r.nome)}</button>`).join('')
    + `<button class="nova ${editando === 'nova' ? 'on' : ''}" data-nova>+ Nova regra</button>`;
}
$('#tabs').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.nova !== undefined) { editando = 'nova'; abas(); editor(null); return; }
  sel = +b.dataset.id; editando = null; abas(); frase();
});

function frase() {
  const r = E.regras.find(r => r.id === sel), area = $('#frase-area');
  if (!r) { area.innerHTML = `<p class="frase">Nenhuma regra ainda.</p><p class="lead" style="margin-top:12px">Crie a primeira em "+ Nova regra". Sem regras, o robô só manda as boas-vindas e a resposta padrão.</p>`; return; }
  const [principal, ...outras] = palavras(r);
  area.innerHTML = `<p class="frase">Quando alguém escrever <mark>${esc(principal)}</mark>, o robô responde <mark class="r">${esc(r.resposta)}</mark>${r.chama_pessoa ? ' <small>e</small> <mark class="p">chama uma pessoa</mark>' : ''}</p>
   ${outras.length ? `<p class="tambem">Também vale para ${outras.map(p => `<span>${esc(p)}</span>`).join('')}</p>` : ''}
   <div class="uso"><b>${r.usos}</b><div><h3>${r.usos === 1 ? 'resposta dada' : 'respostas dadas'} por esta regra</h3><p>${r.ativa ? 'Regra ligada.' : 'Regra desligada: o robô não usa esta frase.'}</p></div>
   <div class="acoes"><button class="btn" data-editar>Editar frase</button><button class="btn claro" data-alternar>${r.ativa ? 'Desligar' : 'Ligar'}</button></div></div>`;
}
$('#frase-area').addEventListener('click', async e => {
  const r = E.regras.find(r => r.id === sel);
  if (e.target.closest('[data-editar]')) { editando = sel; editor(r); }
  else if (e.target.closest('[data-alternar]')) { await api('PUT', '/api/regras/' + r.id, { ...r, ativa: !r.ativa, chama_pessoa: !!r.chama_pessoa }); carregar(); }
  else if (e.target.closest('[data-cancelar]')) { editando = null; abas(); frase(); }
  else if (e.target.closest('[data-apagar]')) {
    if (!confirm(`Apagar a regra "${r.nome}"? Não dá para desfazer.`)) return;
    await api('DELETE', '/api/regras/' + r.id); editando = null; sel = null; carregar();
  }
});

function editor(r) {
  $('#frase-area').innerHTML = `<form class="editor" id="editor" novalidate>
    <h3>${r ? 'Editar a regra' : 'Nova regra'}</h3>
    <div class="duo">
     <label>Nome da regra<input type="text" name="nome" maxlength="30" value="${esc(r?.nome)}" placeholder="pix"></label>
     <label>Quando alguém escrever<input type="text" name="palavras" maxlength="200" value="${esc(r?.palavras)}" placeholder="pix, chave pix"><small>Separe as palavras por vírgula. Acento e maiúscula não importam.</small></label>
    </div>
    <label>O robô responde<textarea name="resposta" maxlength="500" placeholder="Aceitamos Pix. A chave é o nosso telefone.">${esc(r?.resposta)}</textarea></label>
    <label class="check"><input type="checkbox" name="chama_pessoa" ${r?.chama_pessoa ? 'checked' : ''}>Depois desta resposta, o robô para e a conversa espera uma pessoa</label>
    <div class="acoes"><button class="btn">Salvar regra</button><button type="button" class="btn claro" data-cancelar>Cancelar</button>
     ${r ? '<button type="button" class="btn perigo" data-apagar style="margin-left:auto">Apagar regra</button>' : ''}</div>
    <p class="erro" role="alert" hidden></p></form>`;
  $('#editor [name=nome]').focus();
}
$('#frase-area').addEventListener('submit', async e => {
  e.preventDefault();
  const f = e.target, erro = $('.erro', f), d = Object.fromEntries(new FormData(f));
  const falta = !d.nome.trim() ? 'Dê um nome à regra.' : !d.palavras.replace(/,/g, '').trim() ? 'Escreva pelo menos uma palavra.' : !d.resposta.trim() ? 'Escreva a resposta do robô.' : '';
  if (falta) { erro.textContent = falta; erro.hidden = false; return; }
  const atual = E.regras.find(r => r.id === editando);
  const corpo = { nome: d.nome, palavras: d.palavras, resposta: d.resposta, chama_pessoa: !!d.chama_pessoa, ativa: atual ? !!atual.ativa : true };
  try {
    const salva = atual ? await api('PUT', '/api/regras/' + atual.id, corpo) : await api('POST', '/api/regras', corpo);
    sel = salva.id; editando = null; carregar();
  } catch (x) { erro.textContent = x.message; erro.hidden = false; }
});

/* ---------- celular ---------- */
const fone = $('#fone-msgs');
function bolha(html, classe = '') { const b = document.createElement('div'); b.className = 'bub ' + classe; b.innerHTML = html; fone.append(b); fone.scrollTop = fone.scrollHeight; return b; }
const dica = () => bolha('Escreva uma mensagem ou toque em uma sugestão. Nada é enviado ao WhatsApp.', 'sis nota');
const minhaConversa = () => E.conversas.find(c => c.canal === 'demo' && c.contato === sid);

async function foneInicial() {
  const c = minhaConversa();
  if (!c) return dica();
  for (const m of await api('GET', '/api/conversas/' + c.id)) bolha(esc(m.texto) + (m.origem ? `<small>robô · ${esc(m.origem)}</small>` : ''), m.direcao === 'out' ? 'out' : '');
  if (c.precisa_pessoa) parou();
}
function parou() {
  $$('.sis', fone).forEach(b => b.remove());
  bolha('O robô parou: esta conversa espera uma pessoa.<button data-atendi>Marcar como atendida</button>', 'sis');
}
fone.addEventListener('click', async e => {
  if (!e.target.closest('[data-atendi]')) return;
  const c = minhaConversa(); if (c) await api('POST', `/api/conversas/${c.id}/atendida`);
  e.target.closest('.bub').innerHTML = 'Atendida. O robô voltou a responder.';
  carregar();
});

let ocupado = false;
async function mandar(texto) {
  texto = texto.trim(); if (!texto || ocupado) return; ocupado = true;
  $$('.sis', fone).forEach(b => b.querySelector('button') || b.remove());
  bolha(esc(texto));
  const pontos = bolha('<i></i><i></i><i></i>', 'out dig');
  try {
    const [{ resposta }] = await Promise.all([api('POST', '/api/demo/mensagem', { sessao: sid, texto }), espera(calmo ? 0 : 800)]);
    pontos.remove();
    if (resposta) {
      bolha(esc(resposta.texto) + `<small>robô · ${esc(resposta.origem)}</small>`, 'out');
      if (resposta.regra_id) { sel = resposta.regra_id; if (editando !== null) { editando = null; } }
      await carregar();
      if (resposta.regra_id) {
        $('.frase')?.classList.add('pisca');
        $(`.balao[data-id="${resposta.regra_id}"]`)?.classList.add('hit');
      }
      if (resposta.chamou_pessoa) parou();
    } else { await carregar(); parou(); }
  } catch (x) { pontos.remove(); bolha('Não consegui falar com o servidor. Confira se o site está aberto pelo comando do projeto.', 'sis'); }
  ocupado = false;
}
$('#fone-form').addEventListener('submit', e => { e.preventDefault(); const i = $('#fone-in'); mandar(i.value); i.value = ''; });
$('#chips').innerHTML = ['Qual o horário?', 'Quanto custa?', 'Quero falar com atendente'].map(t => `<button class="chip">${t}</button>`).join('');
$('#chips').addEventListener('click', e => { const b = e.target.closest('.chip'); if (b) { mandar(b.textContent); if (innerWidth < 960) $('.phone').scrollIntoView({ block: 'center' }); } });
$('#recomecar').addEventListener('click', async () => { await api('DELETE', '/api/demo/' + sid); fone.innerHTML = ''; dica(); carregar(); });

/* ---------- 2. respostas ---------- */
function faixa() {
  const n = E.numeros;
  conta($('#n-pct'), n.pct_regra);
  $('#resto').textContent = n.recebidas
    ? `${n.recebidas} ${n.recebidas === 1 ? 'mensagem chegou' : 'mensagens chegaram'} hoje e ${n.por_regra} ${n.por_regra === 1 ? 'caiu' : 'caíram'} em uma regra. As outras receberam as boas-vindas ou a resposta padrão.`
    : 'Nenhuma mensagem chegou hoje. Escreva no celular lá em cima para ver este número mudar.';
  const maior = Math.max(1, ...E.regras.map(r => r.usos));
  $('#nuvem').innerHTML = E.regras.map((r, i) => `<button class="balao ${r.chama_pessoa ? 'cp' : 'c' + (i % 4 + 1)} ${r.ativa ? '' : 'off'}" data-id="${r.id}" aria-label="Abrir a regra ${esc(r.nome)}">
     <div class="cima"><span class="nome">${esc(r.nome)}</span>${!r.ativa ? '<span class="tag">desligada</span>' : r.chama_pessoa ? '<span class="tag">chama pessoa</span>' : ''}</div>
     <div class="n">${r.usos}<span>${r.usos === 1 ? 'resposta' : 'respostas'}</span></div>
     <p>${esc(r.resposta)}</p><div class="barra"><i style="width:${r.usos / maior * 100}%"></i></div></button>`).join('')
    || '<p class="lead">Nenhuma regra criada ainda.</p>';
  if (reservaAberta === null) reservas();
}
$('#nuvem').addEventListener('click', e => { const b = e.target.closest('.balao'); if (!b) return; sel = +b.dataset.id; editando = null; abas(); frase(); $('#tabs').scrollIntoView({ block: 'start' }); });

const RESERVAS = { boas_vindas: ['Boas-vindas', 'Na primeira mensagem de alguém, quando nenhuma regra serve.'], padrao: ['Resposta padrão', 'Nas mensagens seguintes, quando nenhuma regra serve.'] };
function reservas() {
  $('#reservas').innerHTML = Object.entries(RESERVAS).map(([k, [titulo, quando]]) => reservaAberta === k
    ? `<form class="reserva" data-k="${k}"><h4>${titulo}</h4><p class="quando">${quando}</p><textarea maxlength="500" aria-label="${titulo}" required>${esc(E.config[k])}</textarea><div class="acoes"><button class="btn lime">Salvar</button><button type="button" class="fantasma" data-fechar>Cancelar</button></div></form>`
    : `<div class="reserva"><h4>${titulo}</h4><p class="quando">${quando}</p><blockquote>${esc(E.config[k])}</blockquote><button class="fantasma" data-abrir="${k}">Editar texto</button></div>`).join('');
}
$('#reservas').addEventListener('click', e => {
  const a = e.target.closest('[data-abrir]');
  if (a) { reservaAberta = a.dataset.abrir; reservas(); $('#reservas textarea').focus(); }
  else if (e.target.closest('[data-fechar]')) { reservaAberta = null; reservas(); }
});
$('#reservas').addEventListener('submit', async e => {
  e.preventDefault(); const t = $('textarea', e.target).value.trim(); if (!t) return;
  await api('PUT', '/api/config', { [e.target.dataset.k]: t }); reservaAberta = null; carregar();
});

/* ---------- 3. conversas ---------- */
const iniciais = n => { const p = n.match(/\p{L}+/gu); return p ? (p[0][0] + (p.length > 1 ? p[p.length - 1][0] : '')).toUpperCase() : n.replace(/\D/g, '').slice(-2) || '?'; };
const canal = c => c.canal === 'whatsapp' ? '<span class="et">WhatsApp</span>' : c.canal === 'demo' ? '<span class="et x">teste</span>' : '<span class="et x">exemplo</span>';

async function painel() {
  const n = E.numeros;
  conta($('#n-rec'), n.recebidas); conta($('#n-rec2'), n.recebidas); conta($('#n-robo'), n.robo); conta($('#n-esp'), n.esperam);
  const pct = n.recebidas ? Math.round(n.robo / n.recebidas * 100) : 0, semResp = n.recebidas - n.robo;
  $('#prog').style.width = pct + '%';
  $('#prog-txt').textContent = !n.recebidas ? 'Nenhuma mensagem chegou hoje.' : semResp > 0 ? `${semResp} ficou sem resposta: o robô estava parado na conversa.`.replace(/^(\d+) ficou/, (m, q) => q > 1 ? q + ' ficaram' : m) : 'Nenhuma mensagem ficou sem resposta.';
  const pico = Math.max(1, ...n.por_hora.map(h => h.n));
  $('#horas').innerHTML = n.por_hora.map((h, i) => `<div class="${i === n.por_hora.length - 1 ? 'agora' : h.n === pico && h.n ? 'pico' : ''}" style="height:${Math.max(8, h.n / pico * 100)}%" title="${h.n} às ${h.hora}h"><span>${h.hora}h</span></div>`).join('');
  $('#cartao-esp').classList.toggle('zero', !n.esperam);
  $('#esp-txt').textContent = n.esperam === 1 ? 'conversa' : 'conversas';
  $('#fila').innerHTML = n.esperam ? n.esperando.slice(0, 4).map(x => `<i>${esc(iniciais(x))}</i>`).join('') + (n.esperam > 4 ? `<em>e mais ${n.esperam - 4}</em>` : '') : '<em>Ninguém esperando. O robô está dando conta.</em>';
  $('#atender').hidden = !n.esperam;
  $('#apagar-ex').hidden = !n.tem_exemplos;
  if (!E.conversas.some(c => c.id === convSel)) convSel = E.conversas[0]?.id ?? null;
  $('#lista').innerHTML = E.conversas.map(c => `<button class="cv ${c.id === convSel ? 'on' : ''} ${c.precisa_pessoa ? 'w' : ''}" data-id="${c.id}">
     <span class="av">${esc(iniciais(c.nome))}</span><span class="txt"><b>${esc(c.nome)}</b><span>${esc(c.ultima)}</span></span>
     ${c.precisa_pessoa ? '<span class="et w">espera pessoa</span>' : canal(c)}</button>`).join('');
  const c = E.conversas.find(c => c.id === convSel), fio = $('#fio');
  if (!c) { fioCache = ''; fio.className = 'fio'; fio.innerHTML = '<p class="vazio"><b>Nenhuma conversa ainda.</b><br>Escreva no celular de demonstração, no topo da página, e ela aparece aqui.</p>'; return; }
  const ms = await api('GET', '/api/conversas/' + c.id), chave = JSON.stringify([c, ms]);
  if (chave === fioCache) return; fioCache = chave;
  fio.className = 'fio ' + (c.precisa_pessoa ? 'w' : '');
  fio.innerHTML = `<div class="cabf"><span class="av">${esc(iniciais(c.nome))}</span><b>${esc(c.nome)}</b>${canal(c)}
     ${c.precisa_pessoa ? `<button class="btn" data-atendida="${c.id}">Já atendi</button>` : ''}</div>
    ${c.precisa_pessoa ? '<div class="parou">O robô parou nesta conversa. Ele volta a responder quando você marcar "Já atendi".</div>' : ''}
    <div class="msgs">${ms.map(m => `<div class="bub ${m.direcao === 'out' ? 'out' : ''}" style="animation:none">${esc(m.texto)}${m.origem ? `<small>robô · ${esc(m.origem)}</small>` : ''}</div>`).join('')}</div>`;
  const cx = $('.msgs', fio); cx.scrollTop = cx.scrollHeight;
}
$('#lista').addEventListener('click', e => { const b = e.target.closest('.cv'); if (!b) return; convSel = +b.dataset.id; painel(); if (innerWidth < 960) $('#fio').scrollIntoView({ block: 'nearest' }); });
$('#fio').addEventListener('click', async e => { const b = e.target.closest('[data-atendida]'); if (b) { await api('POST', `/api/conversas/${b.dataset.atendida}/atendida`); carregar(); } });
$('#atender').addEventListener('click', () => { const c = E.conversas.find(c => c.precisa_pessoa); if (c) { convSel = c.id; painel(); $('.caixa').scrollIntoView({ block: 'center' }); } });
$('#apagar-ex').addEventListener('click', async () => { if (confirm('Apagar as conversas de exemplo? As suas conversas de teste ficam.')) { await api('DELETE', '/api/exemplos'); carregar(); } });

/* ---------- 4. conexão ---------- */
let qrCache = '';
function conexao() {
  const c = E.conexao, ligado = c.estado === 'conectado';
  $('#pill').classList.toggle('on', ligado); $('#pill span').textContent = ligado ? 'Número ligado' : 'Demonstração';
  $$('.passos li').forEach((li, i) => li.classList.toggle('feito', i === 0 ? c.liberado : ligado));
  const chave = $('#chave');
  chave.setAttribute('aria-checked', c.liberado); chave.disabled = c.travado;
  $('span', chave).textContent = c.travado ? 'Bloqueado nesta instalação' : c.liberado ? 'Modo real ativado' : 'Modo real desligado';
  $('#passo1-txt').textContent = c.travado ? 'O arquivo .env desta instalação bloqueia o modo real.' : 'Ative a chave abaixo. Dá para desligar quando quiser.';
  $('#aviso-publico').hidden = !c.publico;
  const html = !c.liberado ? `<div class="bola">🔒</div><p class="estado">Modo real desligado</p><p>${c.travado ? 'Esta instalação só funciona em demonstração.' : 'Ative a chave do passo 1 para liberar.'} O celular de demonstração funciona normalmente.</p>`
    : ligado ? `<div class="bola on">✓</div><p class="estado">Número ligado</p><p>As regras estão respondendo no WhatsApp.</p>${c.publico ? '<button class="btn" data-desligar>Desconectar e apagar</button>' : '<button class="btn" data-desligar>Pausar o robô</button><button class="link" data-sair>Sair da conta neste computador</button>'}`
    : c.estado === 'aguardando_qr' ? `${c.qr}<p class="estado">${c.publico ? 'Leia com o seu WhatsApp' : 'Leia com o WhatsApp do chip secundário'}</p><p>O código muda sozinho a cada poucos segundos.</p><button class="link" data-desligar>Cancelar</button>`
    : c.estado === 'iniciando' ? `<div class="gira"></div><p class="estado">Abrindo a ligação…</p><p>Pode levar alguns segundos.</p>`
    : c.estado === 'erro' ? `<div class="bola">!</div><p class="estado">Não deu para ligar</p><p>${esc(c.erro)}</p><button class="btn" data-ligar>Tentar de novo</button>`
    : `<div class="bola">📱</div><p class="estado">Pronto para ligar</p><p>Nenhum número ligado agora.</p><button class="btn" data-ligar>Ligar e mostrar o QR code</button>`;
  if (html !== qrCache) $('#qr').innerHTML = qrCache = html;
  const f = $('#travas');
  if (!f.contains(document.activeElement)) { f.permitidos.value = E.config.permitidos; f.intervalo.value = E.config.intervalo; }
}
$('#qr').addEventListener('click', async e => {
  try {
    if (e.target.closest('[data-ligar]')) await api('POST', '/api/conexao/ligar');
    else if (e.target.closest('[data-desligar]')) await api('POST', '/api/conexao/desligar');
    else if (e.target.closest('[data-sair]')) { if (!confirm('Sair da conta? Para ligar de novo será preciso ler o QR code outra vez.')) return; await api('POST', '/api/conexao/desligar?sair=true'); }
    else return;
    carregar();
  } catch (x) { alert(x.message); }
});
$('#chave').addEventListener('click', async e => {
  const ligar = e.currentTarget.getAttribute('aria-checked') !== 'true';
  if (!ligar && E.conexao.estado === 'conectado' && !confirm('Desligar o modo real? O robô para de responder no WhatsApp.')) return;
  try { await api('POST', '/api/conexao/modo', { ligado: ligar }); carregar(); } catch (x) { alert(x.message); }
});
$('#travas').addEventListener('submit', async e => {
  e.preventDefault(); const f = e.target, ok = $('#travas-ok');
  await api('PUT', '/api/config', { permitidos: f.permitidos.value, intervalo: +f.intervalo.value });
  ok.textContent = 'Travas salvas.'; setTimeout(() => ok.textContent = '', 2500); document.activeElement.blur(); carregar();
});

/* ---------- atualização ao vivo ---------- */
setInterval(() => { if (E?.conexao.estado === 'aguardando_qr' && !ocupado) carregar(); }, 10000);
let agendado;
new EventSource('/api/eventos').onmessage = () => { clearTimeout(agendado); agendado = setTimeout(() => { if (!ocupado) carregar(); }, 200); };
carregar();
