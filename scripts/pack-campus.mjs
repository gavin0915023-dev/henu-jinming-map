// Package the same site as a portable HTML file for local, offline walkthroughs.
// ES modules keep their identities (including the single Three.js instance).
import {readFile,writeFile} from 'node:fs/promises';
import {resolve,dirname,join,relative,sep,extname,basename} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url)),base=resolve(root);
const out=resolve(process.argv[2]??'campus-offline.html');
const files=new Map(),imports={};
function id(file){
  if(!file.startsWith(base+sep)||extname(file)!=='.js')throw Error('Unexpected module '+file);
  const k='campus/'+relative(base,file).split(sep).join('/');files.set(k,file);return k;
}
const uri=(type,data)=>'data:'+type+';base64,'+Buffer.from(data).toString('base64');
const [html,css,data,leaflet,manifest]=await Promise.all(['index.html','viewer.css','assets/campus.json','assets/leaflet.js','assets/avatar/manifest.json'].map(p=>readFile(join(base,p),'utf8')));
const main=id(join(base,'main.js'));
for(const [k,f] of files){
  let code=await readFile(f,'utf8');
  code=code.replace(/(\bfrom\s*['"])(\.\.?\/[^'"]+|three)(['"])/g,(_,a,s,b)=>a+id(s==='three'?join(base,'assets/three.module.min.js'):resolve(dirname(f),s))+b);
  if(k===main)code=code.replace("'./assets/campus.json'",JSON.stringify(uri('application/json',data)))
    .replace("'./assets/leaflet.js'",JSON.stringify(uri('text/javascript',leaflet)));
  if(k==='campus/model.js')code=code.replace("'./assets/avatar/manifest.json'",JSON.stringify(uri('application/json',manifest)));
  imports[k]=uri('text/javascript',code);
}
const page=html.replace(/<link rel="stylesheet" href="\.\/viewer.css">/,()=>'<style>'+css+'</style>')
  .replace(/<script type="importmap">[^<]+<\/script>/,()=>'<script type="importmap">'+JSON.stringify({imports})+'</script>')
  .replace('<script src="./main.js" type="module"></script>',()=>'<script type="module">import '+JSON.stringify(main)+'</script>')
  .replace('class="brand" href="./"','class="brand" href="'+encodeURIComponent(basename(out))+'"');
await writeFile(out,page);console.log('Packed',files.size,'modules and campus map:',out,'('+Math.round(Buffer.byteLength(page)/1024)+' KiB)');
