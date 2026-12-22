#!/usr/bin/env node
// Convierte el transcript .jsonl de una sesión de Claude Code en Markdown limpio,
// con el encabezado de plantilla.md. Solo lee el transcript; escribe un archivo.
//
//   node exportar.mjs                         la sesión actual → .sessions/AAAA-MM-DD-<título>.md
//   node exportar.mjs <destino>               archivo .md o carpeta
//   node exportar.mjs --sesion <id|ruta>      otra sesión (id, prefijo del id o ruta al .jsonl)
//   node exportar.mjs --stdout                imprime en vez de escribir
//
// Opciones: --max <n> (corte de cada salida, 4000), --sin-herramientas (solo la
// conversación), --ocultar-env <archivo> (repetible: oculta los valores de ese .env),
// --plantilla <archivo>, --usuario <nombre> (por defecto $USER), --forzar (pisa un
// export de OTRA sesión con el mismo nombre).
//
// La sesión se busca primero en $CLAUDE_CONFIG_DIR y después en ~/.claude*/projects/*/.
// Siempre se ocultan las cabeceras Basic/Bearer, las asignaciones *PASS*/*TOKEN*/*SECRET*/
// *KEY*=… y los valores del .env del directorio de la sesión, si existe.

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const HOME = os.homedir();

// ── Argumentos ────────────────────────────────────────────────────────────

const args = process.argv.slice(2);
const opc = { max: 4000, ocultarEnv: [], usuario: process.env.USER || 'usuario' };
const sueltos = [];
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  const valor = () => {
    const v = args[++i];
    if (v === undefined || v.startsWith('--')) falla(`${a} necesita un valor`);
    return v;
  };
  if (a === '--sesion') opc.sesion = valor();
  else if (a === '--salida') opc.salida = valor();
  else if (a === '--plantilla') opc.plantilla = valor();
  else if (a === '--usuario') opc.usuario = valor();
  else if (a === '--ocultar-env') opc.ocultarEnv.push(valor());
  else if (a === '--max') { opc.max = Number(valor()); if (!(opc.max > 0)) falla('--max necesita un número positivo'); }
  else if (a === '--stdout') opc.stdout = true;
  else if (a === '--sin-herramientas') opc.sinHerramientas = true;
  else if (a === '--forzar') opc.forzar = true;
  else if (a.startsWith('--')) falla(`opción desconocida: ${a}`);
  else sueltos.push(a);
}
// Un argumento suelto es la sesión si es un .jsonl o parece un id; si no, el destino.
for (const s of sueltos) {
  if (/\.jsonl$/.test(s) || /^[0-9a-f]{6,}(-[0-9a-f-]*)?$/i.test(s)) {
    if (opc.sesion) falla(`dos sesiones: ${opc.sesion} y ${s}`);
    opc.sesion = s;
  } else {
    if (opc.salida) falla(`dos destinos: ${opc.salida} y ${s}`);
    opc.salida = s;
  }
}

function falla(msg) {
  console.error(`exportar: ${msg}`);
  process.exit(1);
}

// ── Ubicar el transcript ──────────────────────────────────────────────────

/** Carpetas de config de Claude Code: primero la de la cuenta actual. */
function raicesDeCuentas() {
  const cuentas = fs.readdirSync(HOME).filter((n) => /^\.claude(-[a-z0-9]+)?$/.test(n)).map((n) => path.join(HOME, n));
  return [...new Set([process.env.CLAUDE_CONFIG_DIR, ...cuentas].filter(Boolean).map((r) => path.resolve(r)))];
}

/** Transcripts de una cuenta cuyo id empieza por `clave`. */
function transcriptsEn(raiz, clave) {
  const proyectos = path.join(raiz, 'projects');
  if (!fs.existsSync(proyectos)) return [];
  return fs.readdirSync(proyectos).map((p) => path.join(proyectos, p))
    .filter((dir) => fs.statSync(dir).isDirectory())
    .flatMap((dir) => fs.readdirSync(dir).filter((f) => f.startsWith(clave) && f.endsWith('.jsonl')).map((f) => path.join(dir, f)));
}

function ubicar(sesion) {
  const clave = sesion || process.env.CLAUDE_CODE_SESSION_ID;
  if (!clave) falla('no hay sesión actual ($CLAUDE_CODE_SESSION_ID vacío): pasa --sesion <id|ruta>');
  if (clave.endsWith('.jsonl')) {
    if (!fs.existsSync(clave)) falla(`no existe ${clave}`);
    return path.resolve(clave);
  }
  const raices = raicesDeCuentas();
  for (const raiz of raices) {
    const hallados = transcriptsEn(raiz, clave);
    if (hallados.length > 1) falla(`«${clave}» coincide con varias sesiones en ${raiz}:\n  ${hallados.join('\n  ')}`);
    if (hallados.length === 1) return hallados[0];
  }
  falla(`no encontré la sesión «${clave}» en ${raices.join(', ')}`);
}

const JSONL = ubicar(opc.sesion);
const entradas = [];
for (const [n, linea] of fs.readFileSync(JSONL, 'utf8').split('\n').entries()) {
  if (!linea.trim()) continue;
  try { entradas.push(JSON.parse(linea)); } catch { console.error(`exportar: línea ${n + 1} del jsonl no es JSON; se salta`); }
}
if (!entradas.length) falla(`${JSONL} está vacío`);

// ── Utilidades de texto ───────────────────────────────────────────────────

const ANSI = /\u001b\[[0-9;?]*[ -\/]*[@-~]/g;
const sinAnsi = (t) => t.replace(ANSI, '');
const sinRecordatorios = (t) => t.replace(/<system-reminder[^>]*>[\s\S]*?<\/system-reminder>\s*/g, '');
const unaLinea = (t) => String(t ?? '').replace(/\s+/g, ' ').trim();

/** Fence que no choca con el contenido: un backtick más que la racha más larga. */
function cerco(texto, lenguaje = '') {
  const racha = Math.max(2, ...[...texto.matchAll(/`+/g)].map((m) => m[0].length));
  const f = '`'.repeat(racha + 1);
  return `${f}${lenguaje}\n${texto.replace(/\n+$/, '')}\n${f}`;
}

function cortar(t) {
  if (t.length <= opc.max) return { texto: t, resto: 0 };
  return { texto: t.slice(0, opc.max), resto: t.length - opc.max };
}

/** Escapa `<etiqueta` fuera del código en línea, para que el renderizador no la trague como HTML. */
function escaparHtml(linea) {
  return linea.split(/(`+[^`]*?`+)/).map((trozo, i) => (i % 2 ? trozo
    : trozo.replace(/<(?!https?:\/\/)(?=[A-Za-z\/!?])/g, '&lt;'))).join('');
}

/** ¿La línea cierra el bloque de código `abierto`? `f` es su coincidencia de fence. */
function cierraBloque(linea, f, abierto) {
  const mismoFence = Boolean(f) && f[1][0] === abierto[0] && f[1].length >= abierto.length;
  return mismoFence && /^ {0,3}(`+|~+)\s*$/.test(linea);
}

/** Recorre las líneas marcando cuáles están dentro de un bloque de código. */
function* lineas(t) {
  let abierto = null;
  for (const linea of t.replace(/\r\n/g, '\n').split('\n')) {
    const f = linea.match(/^ {0,3}(`{3,}|~{3,})/);
    if (abierto) {
      if (cierraBloque(linea, f, abierto)) abierto = null;
      yield { linea, codigo: true };
    } else if (f) {
      abierto = f[1];
      yield { linea, codigo: true };
    } else yield { linea, codigo: false };
  }
  if (abierto) yield { linea: abierto, codigo: true, cierre: true };
}

/**
 * Texto en Markdown de un mensaje: baja sus encabezados para que el más alto quede en
 * `###`, bajo el `##` del turno; escapa HTML suelto y cierra un fence abierto.
 */
function prosa(t, tope = 3) {
  const niveles = [...lineas(t)].filter((l) => !l.codigo).map((l) => (l.linea.match(/^(#{1,6})(\s|$)/) || [])[1]?.length).filter(Boolean);
  const bajar = niveles.length ? Math.max(0, tope - Math.min(...niveles)) : 0;
  const out = [];
  for (const { linea, codigo } of lineas(t)) {
    if (codigo) { out.push(linea); continue; }
    const h = linea.match(/^(#{1,6})(\s.*)?$/);
    out.push(escaparHtml(h ? '#'.repeat(Math.min(6, h[1].length + bajar)) + (h[2] || '') : linea));
  }
  return out.join('\n').trim();
}

const cita = (t) => prosa(t).split('\n').map((l) => (l ? `> ${l}` : '>')).join('\n');

const LENGUAJES = { mjs: 'js', js: 'js', cjs: 'js', ts: 'ts', json: 'json', md: 'markdown', py: 'python',
  sh: 'bash', zsh: 'zsh', php: 'php', html: 'html', css: 'css', yml: 'yaml', yaml: 'yaml', toml: 'toml' };
const lenguaje = (ruta) => LENGUAJES[path.extname(ruta || '').slice(1).toLowerCase()] || '';

function diff(viejo = '', nuevo = '') {
  const lineas = (t, s) => (t ? t.split('\n').map((l) => s + l) : []);
  return [...lineas(viejo, '-'), ...lineas(nuevo, '+')].join('\n');
}

// ── Herramientas ──────────────────────────────────────────────────────────

const resultados = new Map();
for (const e of entradas) {
  const c = e.type === 'user' && e.message?.content;
  if (!Array.isArray(c)) continue;
  for (const b of c) if (b.type === 'tool_result') resultados.set(b.tool_use_id, b);
}

function textoResultado(contenido) {
  if (typeof contenido === 'string') return contenido;
  return (contenido || []).map((x) => (x.type === 'text' ? x.text : x.type === 'image' ? '[imagen]' : ''))
    .filter(Boolean).join('\n');
}

function resultado(r) {
  if (!r) return '↳ *(sin resultado registrado)*';
  const t = sinAnsi(sinRecordatorios(textoResultado(r.content))).replace(/\s+$/, '');
  const etiqueta = r.is_error ? '↳ **error**' : '↳ salida';
  if (!t.trim()) return `${etiqueta} *(vacía)*`;
  const { texto, resto } = cortar(t);
  return `${etiqueta}\n\n${cerco(texto)}${restante(resto)}`;
}

const guion = (t) => (t ? ` — ${escaparHtml(unaLinea(t))}` : '');
const codigo = (t) => (t ? ` \`${t}\`` : '');
const restante = (n) => (n ? `\n\n*… ${n} caracteres más*` : '');

function rangoLeido({ offset, limit }) {
  const desde = offset || 1;
  if (limit) return ` (líneas ${desde}–${desde + limit - 1})`;
  return offset ? ` (desde la línea ${desde})` : '';
}

function pregunta(q) {
  const opciones = (q.options || []).map((o) => {
    const detalle = o.description ? `: ${escaparHtml(unaLinea(o.description))}` : '';
    return `\n  - ${escaparHtml(unaLinea(o.label))}${detalle}`;
  });
  return `- ${escaparHtml(unaLinea(q.question))}${opciones.join('')}`;
}

/** Por herramienta: `cab`, lo que sigue al nombre, y `cuerpo`, lo que va debajo. */
const FORMATOS = {
  Bash: (i) => ({ cab: guion(i.description) + (i.run_in_background ? ' *(en segundo plano)*' : ''), cuerpo: cerco(i.command || '', 'bash') }),
  Read: (i) => ({ cab: ` \`${i.file_path}\`${rangoLeido(i)}` }),
  Edit: (i) => ({ cab: ` \`${i.file_path}\`` + (i.replace_all ? ' *(todas las apariciones)*' : ''), cuerpo: cerco(diff(i.old_string, i.new_string), 'diff') }),
  Write: (i) => {
    const { texto, resto } = cortar(i.content || '');
    return { cab: ` \`${i.file_path}\``, cuerpo: cerco(texto, lenguaje(i.file_path)) + restante(resto) };
  },
  WebSearch: (i) => ({ cab: ` «${escaparHtml(unaLinea(i.query))}»` }),
  WebFetch: (i) => ({ cab: ` <${i.url}>`, cuerpo: i.prompt && cita(i.prompt) }),
  SendMessage: (i) => {
    const texto = typeof i.message === 'string' ? i.message : JSON.stringify(i.message, null, 2);
    return { cab: ` a \`${i.to}\`${guion(i.summary)}`, cuerpo: i.message && cita(texto) };
  },
  Agent: (i) => ({ cab: codigo(i.subagent_type) + guion(i.description), cuerpo: i.prompt && cita(cortar(i.prompt).texto) }),
  Skill: (i) => ({ cab: ` \`${i.skill}\`` + (i.args ? ` ${escaparHtml(unaLinea(i.args))}` : '') }),
  AskUserQuestion: (i) => ({ cuerpo: (i.questions || []).map(pregunta).join('\n') }),
  ToolSearch: (i) => ({ cab: ` \`${i.query}\`` }),
};
const otroFormato = (i) => ({ cuerpo: Object.keys(i).length ? cerco(JSON.stringify(i, null, 2), 'json') : '' });

function herramienta(b) {
  const formato = Object.hasOwn(FORMATOS, b.name) ? FORMATOS[b.name] : otroFormato;
  const { cab = '', cuerpo } = formato(b.input || {});
  // ToolSearch solo devuelve referencias a esquemas: no aporta nada al leer.
  const r = b.name === 'ToolSearch' ? '' : resultado(resultados.get(b.id));
  return [`**→ ${b.name}**${cab}`, cuerpo, r].filter(Boolean).join('\n\n');
}

// ── Eventos ───────────────────────────────────────────────────────────────

const U = opc.usuario;
const eventos = []; // { quien, titulo, ts, partes[] }
const vistos = new Set(); // mensajes ya puestos (un mensaje en cola puede llegar dos veces)
let cifras = { usuario: 0, herramientas: 0, compactaciones: 0 };

/** Cada compactación y cada tarea abren su propio turno; lo demás se suma al último si es del mismo. */
function sigueElTurno(ultimo, quien) {
  const turnoPropio = quien === 'compactación' || quien === 'tarea';
  return !turnoPropio && ultimo?.quien === quien;
}
function evento(quien, ts, titulo = quien) {
  const ultimo = eventos.at(-1);
  if (sigueElTurno(ultimo, quien)) return ultimo;
  const e = { quien, titulo, ts, partes: [] };
  eventos.push(e);
  return e;
}
function parte(quien, ts, md, titulo) {
  if (!md) return;
  const e = evento(quien, ts, titulo);
  if (e.partes.at(-1) !== md) e.partes.push(md);
}
function mensajeUsuario(ts, texto, nota = '') {
  const clave = unaLinea(texto);
  if (!clave || vistos.has(clave)) return;
  vistos.add(clave);
  cifras.usuario++;
  // Un mensaje que es solo un comando se muestra igual que su <command-name>.
  const md = /^\/[\w:-]+(\s|$)/.test(texto.trim()) && !texto.trim().includes('\n') ? `\`${texto.trim()}\`` : prosa(texto);
  parte(U, ts, md + nota);
}
function mensajeDeOtraSesion(ts, nombre, cuerpo) {
  const clave = unaLinea(cuerpo);
  if (!clave || vistos.has(clave)) return;
  vistos.add(clave);
  parte(`sesión:${nombre}`, ts, prosa(cuerpo), `${nombre} (otra sesión)`);
}

/** La última parte del turno en curso si es del usuario. */
const ultimaDelUsuario = () => (eventos.at(-1)?.quien === U ? eventos.at(-1).partes.at(-1) : undefined);

function ponerImagen([, ruta], ts) {
  const md = `*[imagen: \`${ruta}\`]*`;
  if (ultimaDelUsuario() === '*[imagen adjunta]*') eventos.at(-1).partes.splice(-1, 1, md);
  else parte(U, ts, md);
}

function ponerComando([, nombre], ts, t) {
  const argsCmd = (t.match(/<command-args>([\s\S]*?)<\/command-args>/) || [])[1]?.trim();
  const linea = `\`${nombre.trim()}${argsCmd ? ` ${argsCmd.replace(/`/g, "'")}` : ''}\``;
  if (ultimaDelUsuario() === linea) return;
  cifras.usuario++;
  parte(U, ts, linea);
}

function ponerSalidaDeComando([, salida], ts) {
  const s = sinAnsi(salida).trim();
  if (s) parte(U, ts, s.split('\n').map((l) => `> ↳ ${escaparHtml(l)}`).join('\n'));
}

function ponerBash([, orden], ts) {
  cifras.usuario++;
  parte(U, ts, { consola: `$ ${orden.trim()}` });
}

function ponerSalidaDeBash(_, ts, t) {
  const o = [...t.matchAll(/<bash-(?:stdout|stderr)>([\s\S]*?)<\/bash-(?:stdout|stderr)>/g)].map((m) => m[1]).join('\n').trim();
  const txt = sinAnsi(o).replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  if (!txt) return;
  const p = eventos.at(-1)?.partes.at(-1);
  if (!p?.consola) parte(U, ts, { consola: txt });
  else if (txt !== '(Bash completed with no output)') p.consola += `\n${txt}`;
}

function ponerTarea([, tarea], ts) {
  const campo = (k) => (tarea.match(new RegExp(`<${k}>([\\s\\S]*?)</${k}>`)) || [])[1]?.trim();
  const cabecera = `**${escaparHtml(campo('summary') || 'Tarea')}** · estado: ${campo('status') || '?'}`;
  const cuerpo = campo('result') ? prosa(campo('result')) : '';
  evento('tarea', ts, 'Tarea en segundo plano').partes.push([cabecera, cuerpo].filter(Boolean).join('\n\n'));
}

/** Lo que Claude Code envuelve en un mensaje del usuario, en orden: gana el primero que coincide. */
const ENVOLTORIOS = [
  [/<command-name>([\s\S]*?)<\/command-name>/, ponerComando],
  [/<local-command-stdout>([\s\S]*?)<\/local-command-stdout>/, ponerSalidaDeComando],
  [/<bash-input>([\s\S]*?)<\/bash-input>/, ponerBash],
  [/<bash-stdout>|<bash-stderr>/, ponerSalidaDeBash],
  [/<task-notification>([\s\S]*?)<\/task-notification>/, ponerTarea],
  [/<cross-session-message[^>]*?from-name="([^"]*)"[^>]*>([\s\S]*?)<\/cross-session-message>/,
    ([, nombre, cuerpo], ts) => mensajeDeOtraSesion(ts, nombre, cuerpo.trim())],
  [/^\s*\[Request interrupted by user/, (_, ts) => parte(U, ts, `*[${U} interrumpió a Claude]*`)],
];

/** Texto que llega como mensaje del usuario: separa comandos, salidas, avisos y el mensaje real. */
function textoDeUsuario(crudo, ts, { meta = false } = {}) {
  const entero = sinRecordatorios(crudo);
  if (/^Base directory for this skill:/.test(entero)) return; // cuerpo de una skill: ya se ve el comando
  const img = entero.match(/^\[Image: source: (.+)\]\s*$/);
  if (img) { ponerImagen(img, ts); return; }
  const t = entero.replace(/<local-command-caveat>[\s\S]*?<\/local-command-caveat>/g, '');
  for (const [patron, poner] of ENVOLTORIOS) {
    const m = t.match(patron);
    if (m) { poner(m, ts, t); return; }
  }
  if (!meta && t.trim()) mensajeUsuario(ts, t.trim()); // con meta son avisos internos del harness
}

let tsPrevio; // un mensaje en cola lleva la hora en que se encoló, no la de entrega
for (const e of entradas) {
  if (e.isSidechain) continue;
  const ts = e.timestamp;
  const tsAntes = tsPrevio;
  if (ts) tsPrevio = ts;
  if (e.type === 'user') {
    const c = e.message?.content;
    if (e.isCompactSummary) {
      cifras.compactaciones++;
      const texto = typeof c === 'string' ? c : (c || []).map((b) => b.text || '').join('\n');
      const ev = evento('compactación', ts, 'Compactación');
      ev.partes.push('*Claude Code resumió aquí la conversación anterior. Esto es lo que recibió la sesión al continuar.*', prosa(texto));
      continue;
    }
    const bloques = typeof c === 'string' ? [{ type: 'text', text: c }] : c || [];
    for (const b of bloques) {
      if (b.type === 'text') textoDeUsuario(b.text || '', ts, { meta: !!e.isMeta });
      else if (b.type === 'image') parte(U, ts, '*[imagen adjunta]*');
    }
  } else if (e.type === 'attachment' && e.attachment?.type === 'queued_command') {
    // Mensajes escritos mientras Claude trabajaba: entran a mitad de turno.
    const a = e.attachment;
    const prompt = textoResultado(a.prompt); // con una imagen llega como lista de bloques
    if (a.origin?.kind === 'human') mensajeUsuario(ts, sinRecordatorios(prompt), '\n\n*(escrito mientras Claude trabajaba)*');
    else if (a.origin?.kind === 'peer') mensajeDeOtraSesion(ts, a.origin.name || a.origin.from, a.origin.body || prompt);
    else if (a.origin?.kind === 'auto-continuation') {
      // Lo envía Claude Code (p. ej. el plan tras «Yes, clear context»), no el usuario.
      const texto = sinRecordatorios(prompt);
      const clave = unaLinea(texto);
      if (clave && !vistos.has(clave)) {
        vistos.add(clave);
        const entrega = tsAntes && tsAntes > ts ? tsAntes : ts;
        const encolado = new Date(ts).toLocaleTimeString('sv-SE', { timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone });
        parte('Claude Code (automático)', entrega, `*Mensaje automático de Claude Code, no de ${U}: encolado a las ${encolado} y entregado en este punto.*\n\n${prosa(texto)}`);
      }
    }
    else textoDeUsuario(prompt, ts);
  } else if (e.type === 'system' && e.subtype === 'local_command') {
    textoDeUsuario(e.content || '', ts);
  } else if (e.type === 'assistant') {
    for (const b of e.message?.content || []) {
      if (b.type === 'text' && b.text?.trim()) parte('Claude', ts, prosa(b.text));
      else if (b.type === 'tool_use') { cifras.herramientas++; if (!opc.sinHerramientas) parte('Claude', ts, herramienta(b)); }
    }
  }
}

// ── Metadatos y render ────────────────────────────────────────────────────

const conTs = entradas.filter((e) => e.timestamp).map((e) => e.timestamp).sort();
const zona = Intl.DateTimeFormat().resolvedOptions().timeZone;
const local = (ts) => new Date(ts).toLocaleString('sv-SE', { timeZone: zona }); // AAAA-MM-DD HH:MM:SS
const inicio = local(conTs[0]);
const fin = local(conTs.at(-1));
const primero = entradas.find((e) => e.cwd) || {};
const titulo = [...entradas].reverse().find((e) => e.type === 'custom-title')?.customTitle
  || [...entradas].reverse().find((e) => e.type === 'agent-name')?.agentName
  || path.basename(JSONL, '.jsonl');
const modelos = [...new Set(entradas.filter((e) => e.type === 'assistant').map((e) => e.message?.model).filter((m) => m && m !== '<synthetic>'))];
const carpetaCuenta = JSONL.slice(HOME.length + 1).split(path.sep)[0];
const cuenta = carpetaCuenta === '.claude' ? 'default' : carpetaCuenta.replace(/^\.claude-/, '');

const nombreTurno = (e) => (e.quien === 'compactación' || e.quien === 'tarea' || e.quien.startsWith('sesión:') ? e.titulo : e.quien);
const hora = (ts) => (local(ts).slice(0, 10) === inicio.slice(0, 10) ? local(ts).slice(11) : local(ts));
const conversacion = eventos.filter((e) => e.partes.length).map((e) => {
  const cuerpo = e.partes.map((p) => (typeof p === 'object' ? cerco(p.consola, 'console') : p)).join('\n\n');
  return `${e.quien === 'compactación' ? '---\n\n' : ''}## ${nombreTurno(e)} · ${hora(e.ts)}\n\n${cuerpo}`;
}).join('\n\n');

const valores = {
  titulo, titulo_yaml: JSON.stringify(titulo), sesion: path.basename(JSONL, '.jsonl'), cuenta,
  proyecto: primero.cwd || '?', rama: primero.gitBranch || '?', inicio, fin, zona,
  modelo: modelos.join(', ') || '?', version: primero.version || '?', usuario: U,
  mensajes_usuario: cifras.usuario, herramientas: cifras.herramientas, compactaciones: cifras.compactaciones,
  jsonl: JSONL.replace(HOME, '~'), max: opc.max, conversacion,
};
const plantilla = fs.readFileSync(opc.plantilla ? path.resolve(opc.plantilla) : path.join(AQUI, 'plantilla.md'), 'utf8');
const desconocidos = [...new Set([...plantilla.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).filter((k) => !(k in valores)))];
if (desconocidos.length) falla(`la plantilla usa marcadores que no existen: ${desconocidos.join(', ')}`);
// La conversación se pone al final para que un {{x}} escrito en ella no se reemplace.
let md = plantilla.replace(/\{\{(\w+)\}\}/g, (_, k) => (k === 'conversacion' ? '\u0000' : String(valores[k])));
md = md.replace('\u0000', () => conversacion).replace(/\n{3,}/g, '\n\n').replace(/\s*$/, '\n');

// ── Ocultar secretos ──────────────────────────────────────────────────────

let ocultos = 0;
const literales = new Set();
const envSesion = primero.cwd && path.join(primero.cwd, '.env');
for (const f of [...opc.ocultarEnv, ...(envSesion && fs.existsSync(envSesion) ? [envSesion] : [])]) {
  if (!fs.existsSync(f)) falla(`--ocultar-env: no existe ${f}`);
  for (const l of fs.readFileSync(f, 'utf8').split('\n')) {
    const m = l.match(/^\s*(?:export\s+)?[A-Za-z_][\w]*\s*=\s*(.*)$/);
    const v = m && m[1].trim().replace(/^(['"])(.*)\1$/, '$2');
    if (v && v.length >= 8) literales.add(v);
  }
}
for (const v of literales) md = md.split(v).join((ocultos += md.split(v).length - 1, '[OCULTO]'));
md = md.replace(/\b(Basic|Bearer)\s+[A-Za-z0-9+\/=._-]{16,}/g, (_, t) => (ocultos++, `${t} [OCULTO]`));
// El valor tiene que parecer un secreto (empieza con letra o número): así no se toca
// una regex como `PASS=|Basic …` ni un `PASS=$(…)` dentro de un comando.
md = md.replace(/\b([A-Z0-9_]*(?:PASS|PASSWORD|TOKEN|SECRET|API_KEY)[A-Z0-9_]*)=(["']?)([A-Za-z0-9][A-Za-z0-9+\/=._~-]{5,})\2/g,
  (_, k, q) => (ocultos++, `${k}=${q}[OCULTO]${q}`));

// ── Salida ────────────────────────────────────────────────────────────────

if (opc.stdout) { process.stdout.write(md); process.exit(0); }

const slug = titulo.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'sesion';
const nombre = `${inicio.slice(0, 10)}-${slug}.md`;
let destino = path.resolve(opc.salida || '.sessions');
if (!opc.salida || (fs.existsSync(destino) && fs.statSync(destino).isDirectory()) || opc.salida.endsWith('/')) destino = path.join(destino, nombre);
if (fs.existsSync(destino) && !opc.forzar) {
  const previa = (fs.readFileSync(destino, 'utf8').match(/^sesion: (\S+)$/m) || [])[1];
  if (previa !== valores.sesion) falla(`${destino} ya existe y es de ${previa ? `otra sesión (${previa})` : 'otro origen'}: elige otro destino o usa --forzar`);
}
fs.mkdirSync(path.dirname(destino), { recursive: true });
fs.writeFileSync(destino, md);

const git = spawnSync('git', ['-C', path.dirname(destino), 'check-ignore', '-q', destino]);
let avisoGit = git.status === 1 ? '\n⚠ el archivo NO está ignorado por git en ese repo.' : '';
// Archivos de la carpeta que git ya sigue: ignorar la carpeta no los saca del repo.
const versionados = spawnSync('git', ['-C', path.dirname(destino), 'ls-files', '--', '.'], { encoding: 'utf8' });
const nVersionados = versionados.status === 0 ? versionados.stdout.split('\n').filter(Boolean).length : 0;
if (nVersionados) avisoGit += `\n⚠ ${nVersionados} archivo(s) de ${path.relative(process.cwd(), path.dirname(destino)) || '.'}/ ya están versionados en git (git ls-files): ignorar la carpeta no los saca del repo.`;
console.log(`${path.relative(process.cwd(), destino)}\n${md.split('\n').length} líneas · ${cifras.usuario} mensajes de ${U} · ${cifras.herramientas} llamadas a herramientas · ` +
  `${cifras.compactaciones} compactaciones · ${ocultos} valores ocultos${avisoGit}`);
