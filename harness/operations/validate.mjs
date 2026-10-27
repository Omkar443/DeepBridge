// Parse staged JavaScript without executing code or loading its dependencies.
import {readFileSync,realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import vm from 'node:vm';
const [root,id]=process.argv.slice(2);
if(!/^[a-f0-9]{64}$/.test(id||''))throw Error('Invalid release');
const release=join(root,id),files=JSON.parse(readFileSync(join(release,'manifest.json'),'utf8')).files;
let count=0;
for(const file of Object.keys(files)) {
  if(!/\.(?:mjs|js)$/.test(file))continue;
  if(++count>500)throw Error('Native code inventory exceeds validation budget');
  const path=join(release,'source',file);
  if(realpathSync(path)!==resolve(path))throw Error('Linked staged JavaScript');
  const text=readFileSync(path,'utf8');
  if(file.endsWith('.mjs'))new vm.SourceTextModule(text,{identifier:file});else new vm.Script(text,{filename:file});
}
process.stdout.write(JSON.stringify({state:'passed',files:count}));
