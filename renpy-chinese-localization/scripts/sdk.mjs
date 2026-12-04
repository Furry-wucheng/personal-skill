import { createReadStream, createWriteStream, existsSync, mkdirSync, mkdtempSync, readdirSync, renameSync, rmSync, statSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { options, workspacePath } from './cli.mjs';

const toolsDirectory = workspacePath('renpy-tools');
export const sdkOptions = {
  sdk: '', 'sdk-version': '', 'tools-dir': toolsDirectory, python: '',
};

export function run(program, argv, extra = {}) {
  const result = spawnSync(program, argv, { stdio: 'inherit', ...extra });
  if (result.error) throw new Error('Could not start ' + program + ': ' + result.error.message, { cause: result.error });
  if (result.status !== 0) throw new Error(program + ' failed (' + (result.signal ?? result.status) + ')');
}

export async function staging(parent, work) {
  const directory = resolve(parent);
  mkdirSync(directory, { recursive: true });
  const temporary = mkdtempSync(join(directory, '.renpy-skill-'));
  try {
    return await work(temporary);
  } finally {
    rmSync(temporary, { recursive: true, force: true });
  }
}

function version(value) {
  if (!/^\d+\.\d+\.\d+(?:\.\d+)?$/.test(value)) throw new Error('Use a numbered release version: ' + value);
  return value;
}

function installed({ parent, selection, env, pick, marker, description }) {
  let directory = selection || env;
  if (!directory && existsSync(parent)) {
    const found = readdirSync(parent, { withFileTypes: true })
      .filter(entry => entry.isDirectory() && pick.test(entry.name) && existsSync(join(parent, entry.name, marker)));
    if (found.length === 1) directory = join(parent, found[0].name);
    if (found.length > 1) throw new Error('More than one ' + description + ' found in ' + parent + '; select a path or version');
  }
  if (!directory) throw new Error(description + ' location required; see setup --help or specify an existing installation');
  return resolve(directory);
}

function sdkDirectory(args) {
  const parent = args['tools-dir'];
  const selection = args.sdk || (args['sdk-version'] && join(parent, 'renpy-' + version(args['sdk-version']) + '-sdk'));
  const directory = installed({
    parent, selection, env: process.env.RENPY_SDK, pick: /^renpy-.*-sdk$/, marker: 'renpy.py', description: 'Ren’Py SDK',
  });
  const entry = join(directory, 'renpy.py');
  if (!existsSync(entry)) throw new Error('Ren’Py SDK entry not found: ' + entry);
  return directory;
}

function bundledPython(directory, override) {
  if (override) return resolve(override);
  const architecture = { x64: 'x86_64', ia32: 'i686', arm64: 'aarch64', arm: 'armv7l' }[process.arch] ?? process.arch;
  const variants = process.platform === 'darwin' ? ['mac-universal', 'mac-' + architecture, 'darwin-' + architecture, 'darwin-x86_64']
    : process.platform === 'win32' ? ['windows-' + architecture, 'windows-x86_64', 'windows-i686']
    : ['linux-' + architecture];
  const executable = process.platform === 'win32' ? 'python.exe' : 'python';
  for (const prefix of ['py3-', 'py2-', '']) {
    for (const flavor of variants) {
      const path = join(directory, 'lib', prefix + flavor, executable);
      if (existsSync(path)) return path;
    }
  }
  throw new Error('SDK Python not found for this platform in ' + directory + '; use a compatible SDK or pass --python');
}

function forwarded(argv) {
  const separator = argv.indexOf('--');
  return separator === -1 ? [argv, []] : [argv.slice(0, separator), argv.slice(separator + 1)];
}

export function runSdk(args, argv) {
  const directory = sdkDirectory(args);
  const launcher = join(directory, 'renpy.sh');
  if (!args.python && process.platform !== 'win32' && existsSync(launcher)) {
    run('sh', [launcher, ...argv]);
  } else {
    run(bundledPython(directory, args.python), [join(directory, 'renpy.py'), ...argv]);
  }
}

export function sdk(argv) {
  const [own, target] = forwarded(argv);
  const args = options(own, sdkOptions);
  if (!args) {
    console.log('  -- <project-path> <Ren’Py command> [arguments]');
    return;
  }
  if (!target.length) throw new Error('Pass SDK arguments after --');
  runSdk(args, target);
}

export function decompile(argv) {
  const [own, extra] = forwarded(argv);
  const args = options(own, {
    ...sdkOptions, unrpyc: '', 'unrpyc-version': '', src: { type: 'string', multiple: true, default: [] },
  });
  if (!args) {
    console.log('  Repeat --src as needed. Pass unrpyc arguments after --.');
    return;
  }
  if (!args.src.length) throw new Error('Required option: --src');
  const parent = args['tools-dir'];
  const path = installed({
    parent, selection: args.unrpyc || (args['unrpyc-version'] && join(parent, 'unrpyc-' + version(args['unrpyc-version']))),
    env: process.env.UNRPYC, pick: /^unrpyc-/, marker: 'unrpyc.py', description: 'unrpyc',
  });
  const script = statSync(path).isDirectory() ? join(path, 'unrpyc.py') : path;
  if (!existsSync(script)) throw new Error('unrpyc.py not found: ' + script);
  const python = args.python ? resolve(args.python) : bundledPython(sdkDirectory(args));
  const paths = args.src.map(input => resolve(input));
  for (const input of paths) statSync(input);
  run(python, [script, ...extra, ...paths]);
}

function downloadLocation(url) {
  const { origin, pathname } = new URL(url);
  return origin + pathname;
}

async function fetchDownload(url, timeout = 10 * 60_000) {
  const response = await fetch(url, { signal: AbortSignal.timeout(timeout) });
  if (!response.ok) throw new Error('Download failed (' + response.status + ') for ' + downloadLocation(url));
  return response;
}

async function sha256(path) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

async function download(url, path, timeout) {
  console.log('Downloading', downloadLocation(url));
  const response = await fetchDownload(url, timeout);
  await pipeline(Readable.fromWeb(response.body), createWriteStream(path, { flags: 'wx' }));
}

async function downloadArchive(url, temporary, mirror) {
  const primary = join(temporary, 'download');
  try {
    await download(url, primary, mirror ? 30_000 : undefined);
    return primary;
  } catch (error) {
    if (!mirror) throw error;
    console.warn('GitHub download failed. Trying the configured mirror.');
    const fallback = join(temporary, 'mirror-download');
    try {
      await download(mirror, fallback);
      return fallback;
    } catch (mirrorError) {
      throw new Error(`GitHub and mirror downloads failed. ${error.message} ${mirrorError.message}`, { cause: mirrorError });
    }
  }
}

async function installArchive(destination, marker, source, url, { checksumBase, mirror, checksum } = {}) {
  if (existsSync(destination)) {
    if (!existsSync(join(destination, marker))) throw new Error('Existing directory is incomplete: ' + destination);
    console.log('Using', destination);
    return;
  }
  const parent = resolve(destination, '..');
  await staging(parent, async temporary => {
    const archive = source ? resolve(source) : await downloadArchive(url, temporary, mirror);
    let expected = checksum;
    if (!source && checksumBase) {
      const listing = await (await fetchDownload(checksumBase + '/checksums.txt')).text();
      const file = new URL(url).pathname.split('/').at(-1);
      expected = listing.split(/\r?\n/).map(line => /^([a-f\d]{64})\s+\*?(\S+)$/i.exec(line.trim()))
        .find(match => match?.[2] === file)?.[1];
      if (!expected) throw new Error('Official SHA-256 not found for ' + file + '. Pass a verified local copy with --sdk-archive.');
    }
    if (expected && await sha256(archive) !== expected.toLowerCase()) {
      throw new Error('SHA-256 mismatch for ' + basename(destination));
    }
    const extracted = join(temporary, 'extracted');
    mkdirSync(extracted);
    run('tar', ['-xf', archive, '-C', extracted]);
    const candidates = [extracted, ...readdirSync(extracted, { withFileTypes: true })
      .filter(entry => entry.isDirectory()).map(entry => join(extracted, entry.name))];
    const root = candidates.find(candidate => existsSync(join(candidate, marker)));
    if (!root) throw new Error('Archive does not contain ' + marker);
    renameSync(root, destination);
  });
  console.log('Ready:', destination);
}

export async function setup(argv) {
  const args = options(argv, {
    'sdk-version': '', 'sdk-archive': '', 'with-unrpyc': false, 'unrpyc-version': '',
    'unrpyc-archive': '', 'unrpyc-mirror': '', 'unrpyc-sha256': '', 'tools-dir': toolsDirectory,
  });
  if (!args) return;
  const sdkVersion = args['sdk-version'] && version(args['sdk-version']);
  const mirror = args['unrpyc-mirror'];
  const checksum = args['unrpyc-sha256'];
  const decompiler = args['with-unrpyc'] || args['unrpyc-version'] || args['unrpyc-archive'] || mirror;
  if (!sdkVersion && !decompiler) throw new Error('Select --sdk-version and/or --unrpyc-version');
  if (args['sdk-archive'] && !sdkVersion) throw new Error('--sdk-archive also needs --sdk-version');
  if (mirror && new URL(mirror).protocol !== 'https:') throw new Error('--unrpyc-mirror needs an HTTPS archive URL');
  if (checksum && !/^[a-f\d]{64}$/i.test(checksum)) throw new Error('--unrpyc-sha256 must be a SHA-256 hex digest');
  const parent = resolve(args['tools-dir']);
  if (sdkVersion) {
    const sdkName = 'renpy-' + sdkVersion + '-sdk';
    const directory = 'https://www.renpy.org/dl/' + sdkVersion;
    const suffix = process.platform === 'win32' ? '.zip'
      : process.platform === 'linux' && ['arm', 'arm64'].includes(process.arch) ? 'arm.tar.bz2' : '.tar.bz2';
    await installArchive(join(parent, sdkName), 'renpy.py', args['sdk-archive'], directory + '/' + sdkName + suffix, { checksumBase: directory });
  }
  if (decompiler) {
    const tag = version(args['unrpyc-version'] || (sdkVersion && Number(sdkVersion.split('.')[0]) < 8 ? '1.3.2' : '2.0.4'));
    const url = 'https://codeload.github.com/CensoredUsername/unrpyc/tar.gz/refs/tags/v' + tag;
    await installArchive(join(parent, 'unrpyc-' + tag), 'unrpyc.py', args['unrpyc-archive'], url, { mirror, checksum });
  }
}
