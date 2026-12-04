import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { writeAtomic } from './cli.mjs';

const literalPattern = /"(?:[^"\\]|\\.)*"/;
const escapes = {
  '\\': '\\', '"': '"', "'": "'", a: '\x07', b: '\b', f: '\f',
  n: '\n', r: '\r', t: '\t', v: '\v',
};

function literal(line, start = 0) {
  const match = literalPattern.exec(line.slice(start));
  if (!match) return null;
  const value = match[0].slice(1, -1).replace(
    /\\(x[0-9a-f]{2}|u[0-9a-f]{4}|U[0-9a-f]{8}|[0-7]{1,3}|.)/gi,
    (escape, code) => {
      if (Object.hasOwn(escapes, code)) return escapes[code];
      if (/^[0-7]/.test(code)) return String.fromCodePoint(Number.parseInt(code, 8));
      if (/^[xuU]/.test(code) && code.length > 1) {
        const point = Number.parseInt(code.slice(1), 16);
        if (point <= 0x10ffff) return String.fromCodePoint(point);
      }
      return escape;
    },
  );
  const index = start + match.index;
  return { value, index, end: index + match[0].length };
}

export function quote(text) {
  return JSON.stringify(text);
}

export function key(kind, src) {
  return JSON.stringify([kind, src]);
}

function parseDocument(path, file) {
  const raw = readFileSync(path, 'utf8');
  const chunks = raw.split(/(\r\n|\n|\r)/);
  const lines = chunks.filter((_, index) => index % 2 === 0);
  lines[0] = lines[0].replace(/^\uFEFF/, '');
  const units = [];

  function add(kind, id, src, index, translation, speaker = '') {
    units.push({
      kind, id, file, speaker, src, zh: translation.value,
      line: index, start: translation.index, end: translation.end,
    });
  }

  for (let i = 0; i < lines.length; i++) {
    const header = /^translate\s+([\p{L}\p{N}_]+)\s+(\S+?)\s*:\s*(?:#.*)?$/u.exec(lines[i]);
    if (!header || header[2] === 'python') continue;
    const [, , id] = header;
    const start = i;
    while (i + 1 < lines.length && (/^[ \t]/.test(lines[i + 1]) || !lines[i + 1].trim())) i++;

    if (id === 'strings') {
      let source = null;
      for (let line = start + 1; line <= i; line++) {
        const pair = /^\s+(old|new)\s+/.exec(lines[line]);
        if (!pair) continue;
        const token = literal(lines[line], pair[0].length);
        if (pair[1] === 'old') {
          source = token ? { ...token, line } : null;
        } else {
          if (source && token) add('string', file + ':' + source.line, source.value, line, token);
          source = null;
        }
      }
      continue;
    }

    let source = null;
    for (let line = start + 1; line <= i; line++) {
      const content = lines[line];
      if (!content.trim()) continue;
      const comment = /^\s*#/.exec(content);
      if (comment) {
        if (!source) {
          const token = literal(content, comment[0].length);
          if (token) source = { ...token, speaker: content.slice(comment[0].length, token.index).trim() };
        }
        continue;
      }
      const token = literal(content);
      if (token) add('dialogue', id, source?.value ?? token.value, line, token, source?.speaker);
      break;
    }
  }
  return { path, raw, chunks, units };
}

export function translations(directory) {
  const documents = readdirSync(directory, { withFileTypes: true })
    .filter(entry => entry.isFile() && entry.name.endsWith('.rpy'))
    .map(entry => entry.name)
    .sort()
    .map(name => parseDocument(join(directory, name), name));
  const units = documents.flatMap(document => document.units);
  if (!units.length) throw new Error('No translation units found in ' + directory);
  return { documents, units };
}

export function applyTranslations(documents, updates) {
  for (const doc of documents) {
    const changes = doc.units.filter(unit => updates.has(unit));
    if (!changes.length) continue;
    if (readFileSync(doc.path, 'utf8') !== doc.raw) throw new Error('File changed during sync: ' + doc.path);
    for (const unit of changes) {
      const index = unit.line * 2;
      const content = doc.chunks[index];
      doc.chunks[index] = content.slice(0, unit.start) + quote(updates.get(unit)) + content.slice(unit.end);
    }
    writeAtomic(doc.path, doc.chunks.join(''));
  }
}
