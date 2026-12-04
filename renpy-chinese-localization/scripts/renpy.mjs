#!/usr/bin/env node
import { buildApk, extractApk, packApk, verifyApk } from './archives.mjs';
import { makeProject, patchProject } from './project.mjs';
import { decompile, sdk, setup } from './sdk.mjs';
import { check, checkBatch, exportUnits, localizeNames, memory, splitPending, sync } from './translations.mjs';

const commands = new Map([
  ['setup', [setup, 'Download or unpack selected versions of Ren’Py SDK and unrpyc']],
  ['sdk', [sdk, 'Run the selected Ren’Py SDK']],
  ['decompile', [decompile, 'Run unrpyc with the selected SDK’s Python']],
  ['make-project', [makeProject, 'Copy and normalize extracted game files']],
  ['patch-project', [patchProject, 'Apply optional fonts and language/UI patches']],
  ['units', [exportUnits, 'Inspect or export Ren’Py translations']],
  ['sync', [sync, 'Apply the TM and report pending and fuzzy matches']],
  ['check', [check, 'Validate translation files']],
  ['tm', [memory, 'Build or merge the translation memory']],
  ['split', [splitPending, 'Split pending JSONL into batches']],
  ['check-batch', [checkBatch, 'Validate batches before applying them']],
  ['localize-names', [localizeNames, 'Apply a project’s optional name mapping']],
  ['extract-apk', [extractApk, 'Extract an APK into a new directory']],
  ['pack-apk', [packApk, 'Inject translation files into an unsigned APK']],
  ['verify-apk', [verifyApk, 'Check injected APK files against the project']],
  ['build-apk', [buildApk, 'Compile, inject, align, sign and verify an APK']],
]);

const [command, ...args] = process.argv.slice(2);
if (!command || ['--help', '-h'].includes(command)) {
  console.log('Usage: node scripts/renpy.mjs <command> [options]');
  for (const [name, [, description]] of commands) console.log('  ' + name.padEnd(16) + description);
  console.log('\nUse <command> --help for its options.');
} else {
  try {
    if (!commands.has(command)) throw new Error('Unknown command: ' + command);
    process.exitCode = (await commands.get(command)[0](args)) ?? 0;
  } catch (error) {
    console.error('Error:', error.message);
    if (error.cause?.message && !error.message.includes(error.cause.message)) console.error(error.cause.message);
    process.exitCode = 1;
  }
}
