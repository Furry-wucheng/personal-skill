import {
  copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, statSync,
} from 'node:fs';
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { options, relativePath, writeAtomic } from './cli.mjs';
import { quote } from './units.mjs';

function contains(parent, child) {
  const rel = relative(parent, child);
  return rel === '' || (!isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + sep));
}

export function makeProject(argv) {
  const args = options(argv, { src: null, dst: null, keep: false, 'no-prefix': false });
  if (!args) return;
  const src = realpathSync(args.src);
  const dst = resolve(args.dst);
  if (!statSync(src).isDirectory()) throw new Error('Not a directory: ' + src);
  if (existsSync(dst) && !args.keep) throw new Error('Use a new destination, or pass --keep to merge: ' + dst);
  let ancestor = dst;
  while (!existsSync(ancestor)) ancestor = dirname(ancestor);
  const actualDst = join(realpathSync(ancestor), relative(ancestor, dst));
  if (contains(src, actualDst) || contains(actualDst, src)) throw new Error('--src and --dst overlap');

  const strip = name => !args['no-prefix'] && name.startsWith('x-') ? relativePath(name.slice(2)) : name;
  let copied = 0;
  function copy(from, to, topLevel = false) {
    mkdirSync(to, { recursive: true });
    for (const entry of readdirSync(from, { withFileTypes: true })) {
      const name = strip(entry.name);
      if (entry.isDirectory()) {
        if (topLevel && ['cache', 'saves'].includes(name)) continue;
        copy(join(from, entry.name), join(to, name));
      } else if (entry.isFile() && !/\.(rpyc|rpymc|rpyb)$/.test(name) && !['shaders.txt', 'build_info.json'].includes(name)) {
        copyFileSync(join(from, entry.name), join(to, name));
        copied++;
      }
    }
  }
  copy(src, dst, true);
  console.log('copied files:', copied);
}

function editFile(path, edit) {
  const original = readFileSync(path, 'utf8');
  const bom = original.startsWith('\uFEFF') ? '\uFEFF' : '';
  const newline = original.includes('\r\n') ? '\r\n' : '\n';
  const text = original.slice(bom.length).replaceAll('\r\n', '\n');
  const edited = edit(text);
  if (text !== edited) writeAtomic(path, bom + edited.replaceAll('\n', newline));
}

const fontDefinitions = ['text_font', 'name_text_font', 'interface_text_font'];

function guiPatch(text, font, bold) {
  const found = new Set();
  const patched = text.replace(/^define gui\.(\w+)\s*=\s*([^\n]+)$/gm, (line, name, value) => {
    if (!fontDefinitions.includes(name)) return line;
    found.add(name);
    if (value.includes('FontGroup')) return line;
    const definition = /^("(?:[^"\\]|\\.)*")( *#.*)?\s*$/.exec(value);
    if (!definition) throw new Error('Unsupported font definition: ' + line);
    const fallback = quote(name === 'interface_text_font' ? bold : font);
    return 'define gui.' + name + ' = FontGroup().add(' + definition[1] + ', None, None)'
      + '.add(' + fallback + ', 0x2000, 0x206F).add(' + fallback + ', 0x2E80, 0xFFFF)' + (definition[2] ?? '');
  });
  const missing = fontDefinitions.filter(name => !found.has(name));
  if (missing.length) throw new Error('Missing gui.rpy font definitions: ' + missing.join(', '));
  return patched;
}

function languageCode(code) {
  const unquoted = code.trim().replace(/^["']|["']$/g, '');
  if (/^none$/i.test(unquoted)) return null;
  if (!/^\w+$/.test(unquoted)) throw new Error('Invalid language code: ' + code);
  return unquoted;
}

function languageButtons(languages, indent) {
  return languages.map(({ label, code }) => {
    const value = code === null ? 'None' : quote(code);
    const selected = code === null ? ' is None' : ' == ' + value;
    return indent + 'textbutton ' + quote(label) + ' action Language(' + value + ') selected _preferences.language' + selected;
  });
}

function screensPatch(text, languages) {
  const lines = text.split('\n');
  const start = lines.findIndex(line => /^screen preferences\s*\(/.test(line));
  const next = lines.findIndex((line, i) => i > start && /^\S/.test(line) && !line.startsWith('#'));
  const end = next < 0 ? lines.length : next;
  const body = start < 0 ? [] : lines.slice(start + 1, end);
  if (body.some(line => line.includes('label _("Language")'))) return text;
  const anchor = body.findIndex(line => /^\s+null height \(4 \* gui\.pref_spacing\)\s*$/.test(line));
  if (anchor < 0) throw new Error('Unsupported preferences screen layout; add the language row manually');
  const indent = /^[ \t]+/.exec(body[anchor])[0];
  lines.splice(start + 1 + anchor, 0,
    indent + 'hbox:', indent + '    style_prefix "radio"', indent + '    vbox:',
    indent + '        label _("Language")', ...languageButtons(languages, indent + '        '), '');
  return lines.join('\n');
}

export function patchProject(argv) {
  const args = options(argv, {
    project: null, languages: '简体中文=chinese,English=None', 'default-language': '__first__',
    font: 'font/msyh.ttf', 'font-bold': 'font/msyhbd.ttf', 'font-source': '', 'extra-tl': '',
    'no-fontgroup': false, 'no-language-row': false, 'no-language-screen': false,
  });
  if (!args) return;
  const game = resolve(args.project, 'game');
  if (!existsSync(game) || !statSync(game).isDirectory()) throw new Error('Missing project game directory: ' + game);
  const languages = args.languages.split(',').filter(part => part.trim()).map(part => {
    const parts = /^([^=]+)=(.+)$/.exec(part);
    if (!parts || !parts[1].trim()) throw new Error('Expected label=code: ' + part);
    return { label: parts[1].trim(), code: languageCode(parts[2]) };
  });
  if (!languages.length) throw new Error('At least one language is required');
  const first = languages.find(language => language.code)?.code;
  const defaultLanguage = args['default-language'] === '__first__'
    ? first : languageCode(args['default-language'] || 'none');
  const fonts = [relativePath(args.font), relativePath(args['font-bold'])];
  const filesToCopy = new Map();
  if (args['font-source']) {
    for (const font of fonts) filesToCopy.set(join(game, font), resolve(args['font-source'], basename(font)));
  }
  if (args['extra-tl']) {
    if (!first) throw new Error('--extra-tl requires a target language');
    filesToCopy.set(join(game, 'tl', first, 'zz_extra.rpy'), resolve(args['extra-tl']));
  }
  for (const src of filesToCopy.values()) if (!statSync(src).isFile()) throw new Error('Not a file: ' + src);

  const edits = new Map();
  if (!args['no-fontgroup']) {
    for (const font of fonts) {
      const path = join(game, font);
      if (!filesToCopy.has(path) && !existsSync(path)) throw new Error('Missing fallback font: ' + path);
    }
    edits.set(join(game, 'gui.rpy'), text => guiPatch(text, ...fonts));
  }
  if (!args['no-language-row']) edits.set(join(game, 'screens.rpy'), text => screensPatch(text, languages));

  // Check both layouts before overwriting scripts or copying assets.
  for (const [path, edit] of edits) edit(readFileSync(path, 'utf8').replace(/^\uFEFF/, '').replaceAll('\r\n', '\n'));
  for (const [destination, src] of filesToCopy) {
    if (existsSync(destination) && realpathSync(destination) === realpathSync(src)) continue;
    mkdirSync(dirname(destination), { recursive: true });
    copyFileSync(src, destination);
    console.log('copied:', destination);
  }
  for (const [path, edit] of edits) {
    editFile(path, edit);
    console.log('checked:', path);
  }
  if (!args['no-language-screen']) {
    const screen = [
      '# Language selection', '',
      ...(defaultLanguage ? ['default preferences.language = ' + quote(defaultLanguage), ''] : []),
      'screen language():', '    tag menu', '',
      '    use game_menu(_("Language"), scroll="viewport"):',
      '        vbox:', '            style_prefix "radio"', '            label _("Language")',
      ...languageButtons(languages, '            '), '',
    ];
    writeAtomic(join(game, 'zz_chinese.rpy'), screen.join('\n'));
  }
}
