import { createReadStream, createWriteStream, existsSync, mkdirSync, readdirSync, realpathSync, renameSync, statSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { pipeline } from 'node:stream/promises';
import yauzl from './vendor/yauzl/index.js';
import yazl from './vendor/yazl/index.js';
import { options, relativePath } from './cli.mjs';
import { run, runSdk, sdkOptions, staging } from './sdk.mjs';
import { check } from './translations.mjs';

const payloadOptions = {
  project: null, language: 'chinese', scripts: '', fonts: '', 'apk-root': '',
  'path-prefix': { type: 'string' }, extra: { type: 'string', multiple: true, default: [] },
};

function openArchive(path) {
  return new Promise((resolveArchive, reject) => {
    yauzl.open(path, { lazyEntries: true, autoClose: false, strictFileNames: true }, (error, archive) => {
      if (error) reject(error);
      else resolveArchive(archive);
    });
  });
}

function readEntries(archive) {
  return new Promise((resolveEntries, reject) => {
    const entries = new Map();
    archive.once('error', reject);
    archive.once('end', () => resolveEntries(entries));
    archive.on('entry', entry => {
      if (entries.has(entry.fileName)) reject(new Error('Duplicate ZIP entry: ' + entry.fileName));
      else {
        entries.set(entry.fileName, entry);
        archive.readEntry();
      }
    });
    archive.readEntry();
  });
}

async function archiveWithEntries(path, work) {
  const archive = await openArchive(path);
  try {
    return await work(archive, await readEntries(archive));
  } finally {
    archive.close();
  }
}

function inputStream(archive, entry) {
  return new Promise((resolveStream, reject) => archive.openReadStream(entry, (error, stream) => {
    if (error) reject(error);
    else resolveStream(stream);
  }));
}

function signature(name) {
  return /^META-INF\/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC)|SIG-[^/]*)$/i.test(name);
}

function commaList(text) {
  return text.split(',').map(item => item.trim()).filter(Boolean);
}

function compiledFiles(path, prefix) {
  return readdirSync(path, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))
    .flatMap(entry => {
      const relative = prefix + '/' + entry.name;
      if (entry.isDirectory()) return compiledFiles(join(path, entry.name), relative);
      return entry.isFile() && entry.name.endsWith('.rpyc') ? [relative] : [];
    });
}

function filesToInject(args) {
  if (!/^[a-zA-Z0-9_]+$/.test(args.language)) throw new Error('Invalid language code: ' + args.language);
  const game = resolve(args.project, 'game');
  const folder = 'tl/' + args.language;
  const translations = compiledFiles(join(game, folder), folder);
  if (!translations.length) throw new Error('No compiled translations in ' + join(game, folder) + '; compile the project first');
  const relativeFiles = [...commaList(args.scripts), ...commaList(args.fonts).map(name => 'font/' + name), ...translations];
  const files = new Map(relativeFiles.map(path => {
    const validPath = relativePath(path);
    return [validPath, join(game, validPath)];
  }));
  for (const extra of args.extra) {
    const separator = extra.indexOf('=');
    if (separator < 1 || separator === extra.length - 1) throw new Error('Expected --extra game/relative/path=local/path: ' + extra);
    files.set(relativePath(extra.slice(0, separator)), resolve(extra.slice(separator + 1)));
  }
  for (const file of files.values()) if (!statSync(file).isFile()) throw new Error('Not a file: ' + file);
  return files;
}

function layout(entries, args) {
  let root = args['apk-root'] && relativePath(args['apk-root'].replace(/[\\/]$/, ''));
  if (!root) {
    const names = Array.from(entries.keys());
    root = ['assets/x-game', 'assets/game'].find(candidate => names.some(name => name.startsWith(candidate + '/')));
    if (!root) {
      for (const name of names) {
        if (!name.endsWith('/gui.rpyc') && !name.endsWith('/x-gui.rpyc')) continue;
        const parts = name.split('/');
        const index = parts.findIndex(part => part === 'game' || part === 'x-game');
        if (index !== -1) {
          root = parts.slice(0, index + 1).join('/');
          break;
        }
      }
    }
  }
  if (!root) throw new Error('Could not find the game directory in the APK; pass --apk-root');
  const prefix = args['path-prefix'] ?? (root.split('/').at(-1) === 'x-game' ? 'x-' : '');
  if (/[:\\/\0]/.test(prefix)) throw new Error('Invalid APK path prefix');
  return path => root + '/' + path.split('/').map(part => prefix + part).join('/');
}

function sameFile(a, b) {
  if (resolve(a) === resolve(b)) return true;
  if (!existsSync(a) || !existsSync(b)) return false;
  const first = statSync(a, { bigint: true });
  const second = statSync(b, { bigint: true });
  return first.dev === second.dev && first.ino === second.ino;
}

async function repack(args) {
  if (sameFile(args.src, args.out)) throw new Error('Input and output APK must be different files');
  const payload = filesToInject(args);
  await staging(dirname(resolve(args.out)), temporary => archiveWithEntries(args.src, async (archive, entries) => {
    const name = layout(entries, args);
    const inject = new Map(Array.from(payload, ([path, file]) => [name(path), file]));
    const staged = join(temporary, 'unsigned.apk');
    const output = new yazl.ZipFile();
    output.on('error', error => output.outputStream.destroy(error));
    const completed = pipeline(output.outputStream, createWriteStream(staged, { flags: 'wx' }));

    try {
      for (const [path, entry] of entries) {
        if (signature(path)) continue;
        if (inject.has(path)) {
          output.addFile(inject.get(path), path, { compress: entry.compressionMethod !== 0 });
          inject.delete(path);
        } else if (path.endsWith('/')) {
          output.addEmptyDirectory(path);
        } else {
          output.addReadStreamLazy(path, {
            size: entry.uncompressedSize, compress: entry.compressionMethod !== 0,
            mtime: entry.getLastModDate(),
          }, callback => archive.openReadStream(entry, (error, stream) => {
            if (stream) stream.on('error', failure => output.emit('error', failure));
            callback(error, stream);
          }));
        }
      }
      for (const [path, file] of inject) output.addFile(file, path, { compress: true });
      output.end();
      await completed;
    } catch (error) {
      output.outputStream.destroy(error);
      await completed.catch(() => {});
      throw error;
    }
    renameSync(staged, args.out);
  }));
  console.log('injected files: %d  output: %s', payload.size, args.out);
}

async function hash(stream) {
  const value = createHash('sha256');
  for await (const chunk of stream) value.update(chunk);
  return value.digest('hex');
}

async function verify(args) {
  const payload = filesToInject(args);
  return archiveWithEntries(args.apk, async (archive, entries) => {
    const name = layout(entries, args);
    let problems = 0;
    for (const [path, file] of payload) {
      const apkName = name(path);
      const entry = entries.get(apkName);
      if (!entry) {
        console.error('MISSING:', apkName);
        problems++;
      } else if (await hash(await inputStream(archive, entry)) !== await hash(createReadStream(file))) {
        console.error('STALE:', apkName);
        problems++;
      }
    }
    console.log('checked %d injected files, problems: %d', payload.size, problems);
    return problems ? 1 : 0;
  });
}

export async function extractApk(argv) {
  const args = options(argv, { apk: null, dst: null });
  if (!args) return;
  const dest = resolve(args.dst);
  if (existsSync(dest)) throw new Error('Use a new destination directory: ' + dest);
  await staging(dirname(dest), async temporary => {
    const extracted = join(temporary, 'contents');
    mkdirSync(extracted);
    await archiveWithEntries(args.apk, async (archive, entries) => {
      for (const [path, entry] of entries) {
        const directory = path.endsWith('/');
        const target = join(extracted, relativePath(directory ? path.slice(0, -1) : path));
        if (directory) mkdirSync(target, { recursive: true });
        else {
          mkdirSync(dirname(target), { recursive: true });
          await pipeline(await inputStream(archive, entry), createWriteStream(target, { flags: 'wx' }));
        }
      }
      console.log('extracted %d entries to %s', entries.size, dest);
    });
    renameSync(extracted, dest);
  });
}

export async function packApk(argv) {
  const args = options(argv, { ...payloadOptions, src: null, out: null });
  if (args) await repack(args);
}

export async function verifyApk(argv) {
  const args = options(argv, { ...payloadOptions, apk: null });
  if (args) return verify(args);
}

function signingOptions(args) {
  const flags = ['--ks', resolve(args.keystore)];
  if (args['key-alias']) flags.push('--ks-key-alias', args['key-alias']);
  for (const key of ['ks-pass-env', 'key-pass-env']) {
    const env = args[key];
    if (!env) continue;
    if (!/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(env) || !process.env[env]) throw new Error('Missing password environment variable for --' + key);
    flags.push('--' + key.slice(0, -4), 'env:' + env);
  }
  return flags;
}

export async function buildApk(argv) {
  const args = options(argv, {
    ...payloadOptions, ...sdkOptions, src: null, out: null, 'build-tools': null, keystore: null,
    'key-alias': '', 'ks-pass-env': '', 'key-pass-env': '', java: '',
  });
  if (!args) return;
  if (sameFile(args.src, args.out)) throw new Error('Input and output APK must be different files');
  if (!/^[a-zA-Z0-9_]+$/.test(args.language)) throw new Error('Invalid language code: ' + args.language);
  const tools = resolve(args['build-tools']);
  const javaExecutable = process.platform === 'win32' ? 'java.exe' : 'java';
  const java = args.java ? resolve(args.java) : process.env.JAVA_HOME ? join(process.env.JAVA_HOME, 'bin', javaExecutable) : javaExecutable;
  const zipalign = join(tools, process.platform === 'win32' ? 'zipalign.exe' : 'zipalign');
  const signer = join(tools, 'lib', 'apksigner.jar');
  for (const path of [zipalign, signer, args.keystore, args.src]) {
    if (!statSync(path).isFile()) throw new Error('Not a file: ' + path);
  }
  const signing = signingOptions(args);
  runSdk(args, [resolve(args.project), 'compile']);
  if (check(['--tl', join(args.project, 'game', 'tl', args.language)])) throw new Error('Translation check failed');
  await staging(dirname(resolve(args.out)), async temporary => {
    const unsigned = join(temporary, 'unsigned.apk');
    const aligned = join(temporary, 'aligned.apk');
    const signed = join(temporary, 'signed.apk');
    await repack({ ...args, out: unsigned });
    run(zipalign, ['-f', '-P', '16', '4', unsigned, aligned]);
    run(java, ['-jar', signer, 'sign', ...signing, '--out', signed, aligned]);
    run(zipalign, ['-c', '-P', '16', '4', signed]);
    run(java, ['-jar', signer, 'verify', signed]);
    if (await verify({ ...args, apk: signed })) throw new Error('APK payload verification failed');
    console.log('SHA-256:', await hash(createReadStream(signed)));
    renameSync(signed, args.out);
  });
  console.log('output:', args.out);
}
