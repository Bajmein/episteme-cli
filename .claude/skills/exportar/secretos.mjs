// Oculta secretos en el Markdown de exportar.mjs. Ante la duda, oculta: un valor de más se
// tolera, uno de menos queda escrito en un archivo.

import fs from 'node:fs';
import path from 'node:path';

const OCULTO = '[OCULTO]';
const CLAVE = '(?:pass(?:wd|word|phrase)?|pwd|token|secret|credential|(?:api|access|private|secret|auth)[_-]?key)';

/** Reglas en orden: [patrón, reemplazo]. */
const REGLAS = [
  // Bloque de clave privada; si la salida se cortó, hasta el cierre del bloque de código o el final.
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|(?=\n`{3,})|$)/g, () => OCULTO],
  // Credenciales con formato propio.
  [/\b(?:gh[pousr]_|github_pat_|glpat-|npm_|pypi-AgE|sk-|[sr]k_(?:live|test)_|xox[a-z]-|AKIA|ASIA|AIza)[A-Za-z0-9_-]{12,}/g, () => OCULTO],
  [/\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*/g, () => OCULTO],
  [/(:\/\/[^\s:/@]*:)[^\s/@]+(?=@)/g, (_, antes) => antes + OCULTO],
  [/\b(Basic|Bearer|Authorization:\s*Token)\s+[A-Za-z0-9+/=._~-]{16,}/gi, (_, tipo) => `${tipo} ${OCULTO}`],
  // CLAVE="valor", "clave": "valor" (también con las comillas escapadas de un JSON dentro de otro).
  [new RegExp(String.raw`((?:${CLAVE}[\w-]*\\?["']?\s*[=:]\s*|--[\w-]*${CLAVE}[\w-]*\s+)(\\?["']))(?![$<{[])(?:(?!\2)(?:\\.|[^\n\\])){6,}(?=\2)`, 'gi'), (_, antes) => antes + OCULTO],
  // CLAVE=valor sin comillas, como en un .env.
  [new RegExp(String.raw`\b([A-Z0-9_]*(?:PASS|PWD|TOKEN|SECRET|CREDENTIAL|KEY)[A-Z0-9_]*=)[A-Za-z0-9][^\s"'\x60]{5,}`, 'g'), (_, antes) => antes + OCULTO],
  // curl -u usuario:clave.
  [/(\s(?:-u|--user)[ =]?["']?[^\s:"']+:)[^\s"']{4,}/g, (_, antes) => antes + OCULTO],
  // clave: valor o --clave valor en minúsculas: solo si mezcla letras y números, para no tocar prosa ni tipos.
  [new RegExp(String.raw`(${CLAVE}[\w-]*\s*[=:]\s*|--[\w-]*${CLAVE}[\w-]*\s+)(?=[^\s"'\x60]*\d)(?=[^\s"'\x60]*[A-Za-z])[A-Za-z0-9][^\s"'\x60,;)]{7,}`, 'gi'), (_, antes) => antes + OCULTO],
];

/** Valor de una línea de .env, sin comillas ni comentario al final. */
function valorDeEnv(linea) {
  const crudo = linea.match(/^\s*(?:export\s+)?[A-Za-z_]\w*\s*=\s*(.*)$/)?.[1].trim() ?? '';
  const citado = crudo.match(/^(["'])(.*?)\1/);
  return citado ? citado[2] : crudo.replace(/\s+#.*$/, '');
}

/** Los .env de la carpeta de la sesión, sin las plantillas que se versionan. */
export function envsDe(dir) {
  if (!dir || !fs.existsSync(dir)) return [];
  return fs.readdirSync(dir).filter((n) => /^\.env(\.|$)/.test(n) && !/\.(example|sample|template|dist)$/.test(n))
    .map((n) => path.join(dir, n)).filter((f) => fs.statSync(f, { throwIfNoEntry: false })?.isFile());
}

/** Devuelve el texto sin los valores de `envs` ni lo que parezca una credencial, y cuántos ocultó. */
export function ocultarSecretos(texto, envs = []) {
  let ocultos = 0;
  let md = texto;
  const valores = envs.flatMap((f) => fs.readFileSync(f, 'utf8').split('\n').map(valorDeEnv)).filter((v) => v.length >= 8);
  // De mayor a menor: un valor que es prefijo de otro no deja el resto a la vista.
  for (const v of [...new Set(valores)].sort((a, b) => b.length - a.length)) {
    const trozos = md.split(v);
    ocultos += trozos.length - 1;
    md = trozos.join(OCULTO);
  }
  for (const [patron, poner] of REGLAS) md = md.replace(patron, (...m) => { ocultos++; return poner(...m); });
  return { md, ocultos };
}
