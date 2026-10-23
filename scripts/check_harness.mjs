// Run in the same shell as dsh. Uses an isolated harness home and harmless reads.
import {readFileSync, mkdirSync, writeFileSync, existsSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {dirname, join, resolve, delimiter} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomBytes} from 'node:crypto';
import {createRequire} from 'node:module';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const patch = process.argv[2] ? resolve(process.argv[2]) : join(root, 'seekbridge.dsh.yml');
const provider = JSON.parse(readFileSync(patch, 'utf8'))[0].config.providers.seekbridge;
// Execute the JS entry directly on Windows: .cmd shims cannot use spawn without a shell.
let entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry && process.platform === 'win32') {
  const require = createRequire(import.meta.url);
  try { entry = join(dirname(require.resolve('@deepseek-ai/dsh/package.json')), 'lib/bin.js'); }
  catch {
    for (const directory of (process.env.PATH || '').split(delimiter)) {
      const candidate = join(directory, 'node_modules/@deepseek-ai/dsh/lib/bin.js');
      if (existsSync(candidate)) { entry = candidate; break; }
    }
  }
}
if (entry && !existsSync(entry)) throw new Error('Configured Harness JS entry is missing.');
if (!entry && process.platform === 'win32') throw new Error(
  'Install @deepseek-ai/dsh or set SEEKBRIDGE_DSH_ENTRY to its lib/bin.js.');
const command = entry ? process.execPath : 'dsh';
const commandPrefix = entry ? [entry] : [];
const home = process.env.SEEKBRIDGE_CHECK_HOME || join(root,
  process.platform === 'win32' ? '.data/dsh-validation-windows' : '.data/dsh-validation');
let key = process.env.SEEKBRIDGE_API_KEY;
if (!key) {
  try { key = readFileSync(join(root, '.data/seekbridge-api-key'), 'utf8').trim(); }
  catch { key = 'local'; }
}
const readiness = await fetch(provider.baseURL.replace(/\/v1$/, '/ready'), {
  headers: {Authorization: 'Bearer ' + key}, signal: AbortSignal.timeout(10000),
});
if (readiness.status !== 200) {
  // A busy healthy worker returns 503 readiness but accepts bounded queued work.
  // Do not mistake an active user turn for a broken API or bypass a control block.
  let state = {};
  try { state = await readiness.json(); } catch {}
  if (!(readiness.status === 503 && state.error === null && state.storage_ready === true))
    throw new Error('API not ready: HTTP ' + readiness.status);
}
mkdirSync(join(root, '.tmp'), {recursive: true});
const nonceA = 'CHECK_' + randomBytes(12).toString('hex');
const nonceB = 'CHECK_' + randomBytes(12).toString('hex');
writeFileSync(join(root, '.tmp/seekbridge-check.txt'), nonceA + '\n');
writeFileSync(join(root, '.tmp/seekbridge-check-second.txt'), nonceB + '\n');
const result = spawnSync(command, [...commandPrefix,
  '--profile', 'headless', '--patch', patch,
  'Use the read tool to read .tmp/seekbridge-check.txt and .tmp/seekbridge-check-second.txt ' +
  'in the current workspace. Then reply only with the first file\'s word, a slash, and ' +
  'the second file\'s word, with no spaces. Do not delegate and do not use other tools.',
], {cwd: root, encoding: 'utf8', timeout: Math.max(240000, (provider.timeoutMs ?? 240000) * 3),
  env: {...process.env, SEEKBRIDGE_API_KEY: key, DSH_HOME: home},
});
if (result.status !== 0 || result.stdout?.trim() !== nonceA + '/' + nonceB) {
  const errors = [...new Set((result.stderr || '').match(
    /Input\/output error|I\/O error|EIO|EACCES|ENOENT|ERR_[A-Z_]+|ENOMEM|ENOSPC|MODULE_NOT_FOUND/g
  ) || [])];
  const diagnostic = {exitCode: result.status, signal: result.signal,
    spawnError: result.error?.code || null, detectedErrors: errors,
    stdoutBytes: Buffer.byteLength(result.stdout || ''),
    stderrBytes: Buffer.byteLength(result.stderr || '')};
  // Save only metadata: no provider key or model output.
  writeFileSync(join(root, '.tmp/harness-check-diagnostic.json'), JSON.stringify(diagnostic, null, 2));
  console.error(JSON.stringify(diagnostic));
  console.error('Harness check failed. Inspect its isolated home: ' + home);
  process.exit(1);
}
console.log('PASS: authenticated API + dsh read tools/results returned both unpredictable file values.');
