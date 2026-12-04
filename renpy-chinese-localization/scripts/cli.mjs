import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { randomUUID } from 'node:crypto';
import { parseArgs } from 'node:util';

export function workspacePath(...parts) {
  return join(process.env.RENPY_WORK_DIR || '.vnwork', ...parts);
}

export function options(argv, spec) {
  const schema = Object.fromEntries(Object.entries(spec).map(([name, config]) => [
    name, config !== null && typeof config === 'object' ? config : typeof config === 'boolean'
      ? { type: 'boolean', default: config }
      : { type: 'string', ...(config === null ? {} : { default: config }) },
  ]));
  const { values } = parseArgs({ args: argv, options: { ...schema, help: { type: 'boolean', short: 'h' } } });
  if (values.help) {
    for (const [name, config] of Object.entries(spec)) {
      const optional = config === null ? ' (required)' : '';
      const value = schema[name].type === 'string' ? ' <value>' : '';
      console.log('  --' + name + value + optional);
    }
    return null;
  }
  for (const [name, config] of Object.entries(spec)) {
    if (config === null && !values[name]) throw new Error('Required option: --' + name);
  }
  return values;
}

export function readText(path) {
  return readFileSync(path, 'utf8').replace(/^\uFEFF/, '');
}

export function readJsonl(path, { optional = false } = {}) {
  if (!path) return [];
  let text;
  try {
    text = readText(path);
  } catch (error) {
    if (optional && error.code === 'ENOENT') return [];
    throw error;
  }
  return text.split(/\r?\n/).flatMap((line, index) => {
    if (!line.trim()) return [];
    try {
      const value = JSON.parse(line);
      if (value === null || typeof value !== 'object' || Array.isArray(value)) throw new Error('expected an object');
      return [{ ...value }];
    } catch (error) {
      throw new Error(path + ':' + (index + 1) + ': ' + error.message, { cause: error });
    }
  });
}

export function writeAtomic(path, text) {
  const parent = dirname(resolve(path));
  mkdirSync(parent, { recursive: true });
  const temporary = join(parent, '.' + randomUUID() + '.tmp');
  try {
    writeFileSync(temporary, text, { flag: 'wx' });
    renameSync(temporary, path);
  } finally {
    rmSync(temporary, { force: true });
  }
}

export function writeJsonl(path, rows) {
  writeAtomic(path, rows.map(row => JSON.stringify(row) + '\n').join(''));
}

export function relativePath(path) {
  const normalized = path.replaceAll('\\', '/');
  const parts = normalized.split('/');
  const invalidWindowsName = part => /[<>"|?*\x00-\x1f]|[. ]$/.test(part)
    || /^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(part);
  if (/[:\0]/.test(normalized) || parts.some(part => !part || part === '.' || part === '..'
    || (process.platform === 'win32' && invalidWindowsName(part)))) {
    throw new Error('Invalid relative path: ' + path);
  }
  return normalized;
}
