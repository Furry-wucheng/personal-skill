import { join, basename } from 'node:path';
import { options, readJsonl, readText, workspacePath, writeAtomic, writeJsonl } from './cli.mjs';
import { applyTranslations, key, translations } from './units.mjs';

const hasGameWorkspace = Boolean(process.env.RENPY_WORK_DIR);
const tl = { tl: hasGameWorkspace ? workspacePath('project', 'game', 'tl', 'chinese') : 'game/tl/chinese' };
const tm = hasGameWorkspace ? workspacePath('translations.jsonl') : 'work/translations.jsonl';
const pendingPath = workspacePath('update_pending.jsonl');
const translatedPath = workspacePath('update_translated.jsonl');
const meaningful = /[A-Za-z\u3400-\u9fff]/;
const cjk = /[\u3400-\u9fff]/;
const tag = /\{[^}]*\}|\[[^\]]*\]/g;
const format = /%[sdifrx%]/g;

function metadata({ kind, src, zh, speaker, file, id }) {
  return { kind, src, zh, speaker, file, id };
}

function groupBy(rows, getKey) {
  const groups = new Map();
  for (const row of rows) {
    const group = getKey(row);
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(row);
  }
  return groups;
}

function loadMemory(path) {
  return new Map(readJsonl(path, { optional: true })
    .map(row => [key(row.kind, row.src), row]));
}

function normal(text) {
  return Array.from(text.trim().replace(/\s+/g, ' '));
}

function prepareCandidate(row) {
  const text = normal(row.src);
  const positions = new Map();
  for (let i = 0; i < text.length; i++) {
    if (!positions.has(text[i])) positions.set(text[i], []);
    positions.get(text[i]).push(i);
  }
  return { row, text, positions };
}

// Match contiguous subsequences on both sides of the longest common run,
// following SequenceMatcher's ordering for equal runs.
function similarity(a, { text: b, positions }, threshold) {
  const remaining = new Map();
  let possible = 0;
  for (const letter of a) {
    const available = remaining.get(letter) ?? positions.get(letter)?.length ?? 0;
    remaining.set(letter, available - 1);
    if (available > 0) possible++;
  }
  const total = a.length + b.length;
  if (!total) return 1;
  if (2 * possible < threshold * total) return 0;

  let matches = 0;
  const ranges = [[0, a.length, 0, b.length]];
  while (ranges.length) {
    const [aStart, aEnd, bStart, bEnd] = ranges.pop();
    let run = 0;
    let aMatch = aStart;
    let bMatch = bStart;
    let previous = new Map();
    for (let i = aStart; i < aEnd; i++) {
      const current = new Map();
      for (const j of positions.get(a[i]) ?? []) {
        if (j < bStart) continue;
        if (j >= bEnd) break;
        const length = (previous.get(j - 1) ?? 0) + 1;
        current.set(j, length);
        if (length > run) {
          run = length;
          aMatch = i - run + 1;
          bMatch = j - run + 1;
        }
      }
      previous = current;
    }
    if (!run) continue;
    matches += run;
    if (aStart < aMatch && bStart < bMatch) ranges.push([aStart, aMatch, bStart, bMatch]);
    if (aMatch + run < aEnd && bMatch + run < bEnd) ranges.push([aMatch + run, aEnd, bMatch + run, bEnd]);
  }
  return 2 * matches / total;
}

function fuzzyMatch(src, candidates, threshold) {
  const input = normal(src);
  let best;
  for (const candidate of candidates ?? []) {
    const lengths = [src.length, candidate.row.src.length];
    if (!lengths[1] || Math.min(...lengths) / Math.max(...lengths) < threshold * 0.75) continue;
    const ratio = similarity(input, candidate, threshold);
    if (ratio >= threshold && (!best || ratio > best.ratio)) best = { ratio, ...candidate.row };
  }
  return best;
}

export function sync(argv) {
  const args = options(argv, {
    ...tl, tm, fill: '', report: workspacePath('update_report.json'), pending: pendingPath,
    review: workspacePath('update_review.jsonl'), fuzzy: '0.80', 'no-fuzzy': false, 'dry-run': false,
  });
  if (!args) return;
  const threshold = Number(args.fuzzy);
  if (!args.fuzzy || !(threshold > 0 && threshold <= 1)) throw new Error('--fuzzy must be greater than 0 and at most 1');

  const { documents, units } = translations(args.tl);
  const memory = loadMemory(args.tm);
  const candidates = args['no-fuzzy'] ? new Map()
    : groupBy(Array.from(memory.values(), prepareCandidate), candidate => candidate.row.kind);
  const fill = new Map();
  const fillById = new Map();
  for (const row of readJsonl(args.fill)) {
    if (!row.zh) continue;
    if (typeof row.zh !== 'string') throw new Error('Expected a string in the fill record zh field');
    if ('src' in row) fill.set(key(row.kind ?? 'dialogue', row.src), row.zh);
    else if ('id' in row) fillById.set(key(row.file ?? '', row.id), row.zh);
  }

  const stats = {};
  const pending = [];
  const review = [];
  const updates = new Map();
  const currentKeys = new Set();
  for (const { units: fileUnits } of documents) {
    for (const [i, unit] of fileUnits.entries()) {
      const unitKey = key(unit.kind, unit.src);
      currentKeys.add(unitKey);
      let zh = fill.get(unitKey) ?? fillById.get(key(unit.file, unit.id)) ?? fillById.get(key('', unit.id));
      let method = 'fill';
      if (zh === undefined) {
        if (memory.has(unitKey)) {
          zh = memory.get(unitKey).zh;
          method = 'tm';
        } else if (unit.zh.trim() && (unit.zh !== unit.src || !meaningful.test(unit.src))) {
          zh = unit.zh;
          method = 'already_translated';
        } else if (!meaningful.test(unit.src)) {
          zh = unit.src;
          method = 'identity';
        } else if (unit.src.length >= 15) {
          const match = fuzzyMatch(unit.src, candidates.get(unit.kind), threshold);
          if (match) {
            zh = match.zh;
            method = 'fuzzy';
            review.push({
              kind: unit.kind, src: unit.src, zh, old_src: match.src,
              ratio: Number(match.ratio.toFixed(3)), file: unit.file, id: unit.id,
            });
          }
        }
      }

      if (zh === undefined) {
        method = 'pending';
        const item = { ...metadata(unit), zh: '' };
        if (unit.kind === 'dialogue') {
          const context = rows => rows.filter(row => row.kind === 'dialogue').map(row => row.src);
          item.before = context(fileUnits.slice(Math.max(0, i - 2), i));
          item.after = context(fileUnits.slice(i + 1, i + 3));
        }
        pending.push(item);
      } else if (zh !== unit.zh) {
        if (typeof zh !== 'string') throw new Error('Invalid TM translation: ' + unit.src);
        updates.set(unit, zh);
      }
      stats[method] = (stats[method] ?? 0) + 1;
    }
  }

  const strings = units.filter(unit => unit.kind === 'string').length;
  const report = {
    tl: args.tl, units: units.length, strings, dialogue: units.length - strings,
    stats, pending: pending.length, review: review.length,
    obsolete_tm_entries: Array.from(memory.keys()).filter(item => !currentKeys.has(item)).length,
    dry_run: args['dry-run'],
  };
  if (!args['dry-run']) {
    applyTranslations(documents, updates);
    writeJsonl(args.pending, pending);
    writeJsonl(args.review, review);
    writeAtomic(args.report, JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report, null, 2));
}

function sameTokens(a, b, pattern) {
  const tokens = text => JSON.stringify((text.match(pattern) ?? []).sort());
  return tokens(a) === tokens(b);
}

function translationIssues(src, zh) {
  const problems = [];
  if (!sameTokens(src, zh, tag)) problems.push('tag mismatch');
  if (!sameTokens(src, zh, format)) problems.push('%-specifier mismatch');
  if (src.split('\n').length !== zh.split('\n').length) problems.push('newline count mismatch');
  return problems;
}

export function check(argv) {
  const args = options(argv, { ...tl, 'allow-identical': false, strict: false });
  if (!args) return;
  const { units } = translations(args.tl);
  const errors = [];
  const warnings = [];
  const seen = new Map();
  for (const { file, kind, id, src, zh } of units) {
    const location = file + ':' + id;
    const unitKey = key(kind, src);
    if (seen.has(unitKey) && seen.get(unitKey).zh !== zh) {
      errors.push(location + ' conflicting translation (also in ' + seen.get(unitKey).location + ')');
    }
    if (!seen.has(unitKey)) seen.set(unitKey, { zh, location });
    if (kind === 'string' && cjk.test(src)) errors.push(location + ' Chinese characters in old source');
    if (!zh.trim()) {
      errors.push(location + ' empty translation: ' + src.slice(0, 60));
      continue;
    }
    for (const issue of translationIssues(src, zh)) errors.push(location + ' ' + issue);
    if (src.startsWith(' ') !== zh.startsWith(' ')) warnings.push(location + ' leading-space mismatch');
    if (src.endsWith(' ') !== zh.endsWith(' ')) warnings.push(location + ' trailing-space mismatch');
    if (zh.includes('"')) warnings.push(location + ' ASCII double quote');
    if (zh === src && meaningful.test(src)) {
      if (!args['allow-identical']) warnings.push(location + ' untranslated: ' + src.slice(0, 60));
      if (kind === 'dialogue') errors.push(location + ' untranslated dialogue');
    }
  }
  console.log('units: %d  errors: %d  warnings: %d', units.length, errors.length, warnings.length);
  for (const error of errors.slice(0, 40)) console.log('ERROR', error);
  for (const warning of warnings.slice(0, 40)) console.log('WARN', warning);
  return errors.length || (args.strict && warnings.length) ? 1 : 0;
}

export function memory(argv) {
  const args = options(argv, { ...tl, out: tm, merge: false });
  if (!args) return;
  const { units } = translations(args.tl);
  const merged = args.merge ? loadMemory(args.out) : new Map();
  const current = new Map();
  const conflicts = new Set();
  for (const unit of units) {
    if (!unit.src || !unit.zh) continue;
    const unitKey = key(unit.kind, unit.src);
    if (!current.has(unitKey)) current.set(unitKey, metadata(unit));
    else if (current.get(unitKey).zh !== unit.zh) conflicts.add(unitKey);
  }
  if (conflicts.size) {
    console.warn('Conflicting translations for the same source: %d (keeping the first current translation)', conflicts.size);
    for (const conflict of Array.from(conflicts).slice(0, 10)) console.warn(conflict);
  }
  for (const [unitKey, unit] of current) merged.set(unitKey, unit);
  writeJsonl(args.out, Array.from(merged.values()));
  const currentKeys = new Set(units.map(unit => key(unit.kind, unit.src)));
  console.log('units: %d  tm entries: %d  obsolete kept: %d',
    units.length, merged.size, Array.from(merged.keys()).filter(item => !currentKeys.has(item)).length);
  console.log('output:', args.out);
}

export function exportUnits(argv) {
  const args = options(argv, { tl: null, out: '' });
  if (!args) return;
  const { units } = translations(args.tl);
  if (args.out) writeJsonl(args.out, units.map(metadata));
  console.log('units: %d  empty translations: %d', units.length, units.filter(unit => !unit.zh.trim()).length);
}

export function splitPending(argv) {
  const args = options(argv, { input: pendingPath, outdir: workspacePath('batches'), size: '40', prefix: 'batch' });
  if (!args) return;
  const size = Number(args.size);
  if (!Number.isSafeInteger(size) || size < 1) throw new Error('--size must be a positive integer');
  if (!args.prefix || basename(args.prefix) !== args.prefix || /[:\\/]/.test(args.prefix)) throw new Error('Invalid batch prefix');
  const rows = readJsonl(args.input);
  if (!rows.length) throw new Error('No records in ' + args.input);
  const count = Math.ceil(rows.length / size);
  const width = Math.max(3, String(count).length);
  for (let i = 0; i < count; i++) {
    const name = args.prefix + '_' + String(i + 1).padStart(width, '0') + '.jsonl';
    const path = join(args.outdir, name);
    writeJsonl(path, rows.slice(i * size, (i + 1) * size));
    console.log(path);
  }
  console.log('records: %d  batches: %d  size: %d', rows.length, count, size);
}

export function checkBatch(argv) {
  const args = options(argv, { pending: pendingPath, translated: translatedPath, 'allow-empty': false });
  if (!args) return;
  const pending = new Set(readJsonl(args.pending).map(row => key(row.kind ?? 'dialogue', row.src)));
  const seen = new Map();
  const errors = [];
  for (const { kind = 'dialogue', src, zh } of readJsonl(args.translated)) {
    const unitKey = key(kind, src);
    if (!pending.has(unitKey)) {
      errors.push('Unknown source or kind: ' + unitKey);
      continue;
    }
    if (seen.has(unitKey) && seen.get(unitKey) !== zh) errors.push('Conflicting duplicate: ' + unitKey);
    seen.set(unitKey, zh);
    if (typeof zh !== 'string' || (!zh.trim() && !args['allow-empty'])) errors.push('Empty translation: ' + unitKey);
    else for (const issue of translationIssues(src, zh)) errors.push(issue + ': ' + unitKey);
  }
  for (const unitKey of pending) if (!seen.has(unitKey)) errors.push('Missing translation: ' + unitKey);
  console.log('pending: %d  translated: %d', pending.size, seen.size);
  for (const error of errors.slice(0, 40)) console.log(error);
  console.log('problems:', errors.length);
  return errors.length ? 1 : 0;
}

export function localizeNames(argv) {
  const args = options(argv, { in: tm, out: '', names: 'names.json', check: false });
  if (!args) return;
  const map = JSON.parse(readText(args.names));
  if (!map || typeof map !== 'object' || Array.isArray(map) || !Object.keys(map).length) {
    throw new Error('Name map must be a non-empty JSON object');
  }
  const names = Object.entries(map).sort(([a], [b]) => b.length - a.length);
  const rows = readJsonl(args.in);
  let matches = 0;
  let changed = 0;
  for (const row of rows) {
    const before = row.zh ?? '';
    let after = before;
    for (const [source, target] of names) {
      if (!source || typeof target !== 'string') throw new Error('Invalid name mapping: ' + source);
      if (args.check) {
        if (before.includes(source)) {
          matches++;
          if (matches <= 40) console.log(row.id ?? '', source);
        }
        continue;
      }
      after = after.replaceAll(source, (match, offset, text) => {
        const left = cjk.test(text[offset - 1] ?? '') ? ' ' : '';
        const right = cjk.test(text[offset + match.length] ?? '') ? ' ' : '';
        return left + target + right;
      });
    }
    after = after.replace(/） +(?=[\u4e00-\u9fff])/g, '）');
    if (before !== after) {
      row.zh = after;
      changed++;
    }
  }
  if (args.check) {
    console.log('units: %d  leftovers: %d', rows.length, matches);
    return matches ? 1 : 0;
  }
  const output = args.out || args.in;
  writeJsonl(output, rows);
  console.log('units: %d  changed: %d  -> %s', rows.length, changed, output);
}
