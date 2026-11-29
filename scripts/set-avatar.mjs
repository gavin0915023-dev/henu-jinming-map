// Scan assets/avatar/ for a local .pmx / .pmd / .glb / .gltf / .vrm / .zip model
// (and optional .vmd motion) and write assets/avatar/manifest.json automatically.
import { readdir, stat, writeFile } from 'node:fs/promises';
import { dirname, join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const avatarDir = join(root, 'assets', 'avatar');
const MODEL_RE = /\.(pmx|pmd|glb|gltf|vrm|zip)$/i;
const VMD_RE = /\.vmd$/i;

async function walk(dir, out = []) {
  for (const name of await readdir(dir)) {
    if (name.startsWith('.') || name === '__MACOSX') continue;
    const full = join(dir, name);
    const info = await stat(full);
    if (info.isDirectory()) await walk(full, out);
    else out.push({ rel: relative(avatarDir, full).split(sep).join('/'), size: info.size });
  }
  return out;
}

const files = await walk(avatarDir);
const rank = p => /\.pmx$/i.test(p) ? 5 : /\.(glb|vrm)$/i.test(p) ? 4 : /\.zip$/i.test(p) ? 3 : /\.gltf$/i.test(p) ? 2 : 1;
const models = files.filter(f => MODEL_RE.test(f.rel)).sort((a, b) => (rank(b.rel) - rank(a.rel)) || (b.size - a.size));
const vmd = files.find(f => VMD_RE.test(f.rel))?.rel ?? null;
const picked = models[0]?.rel ?? null;
const label = picked ? picked.split('/').pop().replace(/\.[^.]+$/, '') : null;

const manifest = { model: picked, vmd, label };
await writeFile(join(avatarDir, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n', 'utf8');
console.log(picked
  ? `已配置默认角色模型：assets/avatar/${picked}${vmd ? `（动作：${vmd}）` : ''}`
  : '未在 assets/avatar/ 中发现 .pmx / .pmd / .glb / .vrm / .zip 模型，已重置 manifest.json 为默认角色。');
