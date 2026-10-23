// Hash explicitly mapped workspace files locally; send hashes, never source or credentials.
import {realpath, readFile, lstat} from 'node:fs/promises';
import {resolve, relative, isAbsolute, sep} from 'node:path';
import {createHash} from 'node:crypto';
const privatePath = /(^|\/)(\.env(?:\..*)?|\.git|\.aws|\.data|node_modules|\.venv|.*\.(?:pem|key|p12|pfx))($|\/)/i;

export async function sourceSnapshot(cwd, manifest) {
  if (!cwd || !manifest || !Array.isArray(manifest.checks) || !manifest.checks.length)
    throw new Error('Snapshot needs an owning workspace and checks manifest');
  const root = await realpath(cwd);
  const sources = {};
  const files = [...new Set([...(manifest.files || []), ...manifest.checks.flatMap(c => c.files || [])])];
  if (files.length > 10000) throw new Error('Too many snapshot files');
  for (const path of files) {
    if (typeof path !== 'string' || isAbsolute(path) || path.includes('\\') || path.includes(':') ||
        path.split('/').some(p => !p || p === '.' || p === '..') ||
        privatePath.test(path))
      throw new Error('Snapshot path is outside source-only policy');
    const candidate = resolve(root, path);
    try {
      const actual = await realpath(candidate);
      const rel = relative(root, actual);
      if (rel === '..' || rel.startsWith('..' + sep) || isAbsolute(rel))
        throw new Error('Snapshot path leaves the workspace');
      if (privatePath.test(rel.split(sep).join('/')))
        throw new Error('Snapshot symlink resolves to private state');
      const stat = await lstat(actual);
      if (!stat.isFile() || stat.size > 16 * 1024 * 1024) throw new Error('Invalid source file');
      sources[path] = createHash('sha256').update(await readFile(actual)).digest('hex');
    } catch (error) {
      if (error.code === 'ENOENT') continue; // Missing files represent deletions in the next snapshot.
      throw error;
    }
  }
  return {sources, files, checks: manifest.checks};
}
