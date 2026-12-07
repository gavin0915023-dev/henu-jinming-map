// node scripts/blender/preview_elysia.mjs [input.glb] [output-directory]
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {dirname,resolve,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const here=dirname(fileURLToPath(import.meta.url)),root=resolve(here,'../..');
const dir=resolve(process.argv[3]??join(root,'verification/elysia-reference'));
const glb=await readFile(resolve(process.argv[2]??join(dir,'Elysia-Ego.glb')));
if(glb.subarray(0,4).toString()!=='glTF'||glb.readUInt32LE(8)!==glb.length)throw Error('Incomplete GLB');
const sources=await Promise.all(['three.module.min.js','GLTFLoader.js','OrbitControls.js'].map(n=>readFile(join(root,'assets',n),'utf8')));
sources[1]=sources[1].replace("'./three.module.min.js'","'three'");
const imports=Object.fromEntries(sources.map((s,i)=>[['three','gltf-loader','orbit-controls'][i],'data:text/javascript;base64,'+Buffer.from(s).toString('base64')]));
const version=createHash('sha256').update(glb).digest('hex');
const template=await readFile(join(here,'preview-template.html'),'utf8');
const license=await readFile(join(root,'THREE-LICENSE.txt'),'utf8');
await mkdir(dir,{recursive:true});
const out=join(dir,'Elysia-Viewer.html');
await writeFile(out,template.replace('<!--license-->',()=> '<!--\n'+license+'\n-->').replace('/*IMPORTS*/',()=>JSON.stringify({imports})).replace('/*GLB*/',()=>glb.toString('base64')).replace('/*SHA256*/',()=>version));
console.log(out+'  GLB SHA256: '+version);
