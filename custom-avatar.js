import * as T from './assets/three.module.min.js';
import { GLTFLoader } from './assets/GLTFLoader.js';
import { MMDLoader } from './assets/MMDLoader.js';
import { MMDAnimationHelper } from './assets/MMDAnimationHelper.js';

// Real 3D character pipeline (.glb / .gltf / .vrm / MMD .pmx / .pmd / .zip / folder + optional .vmd).
// Handles zero-dependency ZIP unpacking (UTF-8 / GB18030 / Shift-JIS), recursive folder drops,
// IndexedDB persistence, auto-scaling to 1.68m, bind-pose-aware MMD/Humanoid/VRM locomotion,
// secondary hair/skirt/ribbon spring sway, and natural MMD facial blinking.
const DB_NAME = 'henu-campus-avatar-v1', STORE = 'models', KEY = 'custom';
const MODEL_RE = /\.(glb|gltf|vrm|pmx|pmd)$/i;
const PACKAGE_RE = /\.(glb|gltf|vrm|pmx|pmd|zip)$/i;
const VMD_RE = /\.vmd$/i;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));

// Tiny 1x1 white PNG fallback for optional missing MMD sub-textures (avoids 404 console spam)
const WHITE_PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jG1sAAAAASUVORK5CYII=';

export function isSupportedAvatarFile(name = '') {
  return PACKAGE_RE.test(name) || VMD_RE.test(name);
}

function openDb() {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null);
  return new Promise(resolve => {
    try {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => { if (!req.result.objectStoreNames.contains(STORE)) req.result.createObjectStore(STORE); };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch { resolve(null); }
  });
}

export async function saveCachedModel(record) {
  const db = await openDb();
  if (!db) return;
  return new Promise(resolve => {
    try {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).put(record, KEY);
      tx.oncomplete = tx.onerror = () => resolve();
    } catch { resolve(); }
  });
}

export async function loadCachedModel() {
  const db = await openDb();
  if (!db) return null;
  return new Promise(resolve => {
    try {
      const tx = db.transaction(STORE, 'readonly');
      const req = tx.objectStore(STORE).get(KEY);
      req.onsuccess = () => resolve(req.result ?? null);
      req.onerror = () => resolve(null);
    } catch { resolve(null); }
  });
}

export async function clearCachedModel() {
  const db = await openDb();
  if (!db) return;
  return new Promise(resolve => {
    try {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).delete(KEY);
      tx.oncomplete = tx.onerror = () => resolve();
    } catch { resolve(); }
  });
}

function normalizePath(p) {
  const parts = [];
  for (const seg of String(p || '').replace(/\\/g, '/').split('/')) {
    if (!seg || seg === '.') continue;
    if (seg === '..') { if (parts.length) parts.pop(); }
    else parts.push(seg);
  }
  return parts.join('/');
}

function stripExt(name = '') {
  return String(name).split(/[\\/]/).pop().replace(/\.[^.]+$/, '') || '自定义角色';
}

function decodeZipName(bytes, isUtf8) {
  const names = [];
  if (isUtf8) {
    try { names.push(new TextDecoder('utf-8').decode(bytes)); } catch {}
    return names;
  }
  try {
    names.push(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
    return names;
  } catch {}
  // Non-UTF8 archives from Chinese AplayBox (GB18030) or Japanese MMD sites (Shift-JIS):
  // decode both and keep both as lookup aliases so PMX UTF-16LE texture paths always resolve!
  const candidates = [];
  for (const enc of ['gb18030', 'shift-jis']) {
    try {
      const s = new TextDecoder(enc).decode(bytes);
      const bad = (s.match(/\uFFFD/g) || []).length;
      candidates.push({ enc, s, bad });
    } catch {}
  }
  candidates.sort((a, b) => a.bad - b.bad);
  for (const c of candidates) if (!names.includes(c.s)) names.push(c.s);
  if (!names.length) names.push(new TextDecoder('latin1').decode(bytes));
  return names;
}

async function inflateRaw(compressed) {
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('当前浏览器不支持原生 ZIP 解压，请先解压文件夹后直接拖入整个文件夹');
  }
  const ds = new DecompressionStream('deflate-raw');
  const writer = ds.writable.getWriter();
  const writePromise = writer.write(compressed).then(() => writer.close());
  const chunks = [];
  const reader = ds.readable.getReader();
  let total = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    chunks.push(value);
    total += value.byteLength;
  }
  await writePromise;
  const out = new Uint8Array(total);
  let off = 0;
  for (const ch of chunks) { out.set(ch, off); off += ch.byteLength; }
  return out.buffer;
}

// Zero-dependency ZIP reader supporting stored (0) and deflate (8) entries + UTF-8/GB18030/Shift-JIS names.
export async function extractZip(arrayBuffer) {
  const bytes = new Uint8Array(arrayBuffer);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let eocd = -1;
  const minPos = Math.max(0, bytes.length - 65558);
  for (let i = bytes.length - 22; i >= minPos; i--) {
    if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('无效的 ZIP 压缩包');
  const cdSize = view.getUint32(eocd + 12, true);
  const cdOffset = view.getUint32(eocd + 16, true);
  const entries = [];
  let pos = cdOffset;
  const end = Math.min(bytes.length, cdOffset + cdSize);
  while (pos + 46 <= end && view.getUint32(pos, true) === 0x02014b50) {
    const flags = view.getUint16(pos + 8, true);
    const method = view.getUint16(pos + 10, true);
    const compSize = view.getUint32(pos + 20, true);
    const nameLen = view.getUint16(pos + 28, true);
    const extraLen = view.getUint16(pos + 30, true);
    const commentLen = view.getUint16(pos + 32, true);
    const localOffset = view.getUint32(pos + 42, true);
    const nameBytes = bytes.subarray(pos + 46, pos + 46 + nameLen);
    pos += 46 + nameLen + extraLen + commentLen;
    if (flags & 0x01) continue; // encrypted entry
    const decoded = decodeZipName(nameBytes, Boolean(flags & 0x0800));
    const primary = normalizePath(decoded[0]);
    if (!primary || primary.endsWith('/') || primary.startsWith('__MACOSX/') || primary.split('/').some(s => s.startsWith('._'))) continue;
    if (localOffset + 30 > bytes.length || view.getUint32(localOffset, true) !== 0x04034b50) continue;
    const lNameLen = view.getUint16(localOffset + 26, true);
    const lExtraLen = view.getUint16(localOffset + 28, true);
    const dataStart = localOffset + 30 + lNameLen + lExtraLen;
    if (dataStart + compSize > bytes.length) continue;
    const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
    let buffer;
    if (method === 0) buffer = rawSlice.slice().buffer;
    else if (method === 8) buffer = await inflateRaw(rawSlice);
    else continue;
    const aliases = decoded.map(normalizePath).filter(Boolean);
    entries.push({ path: primary, aliases, buffer });
  }
  return entries;
}

// Collect files from a DragEvent DataTransfer (supports whole folders via webkitGetAsEntry AND plain files)
export async function collectDroppedFiles(dataTransfer) {
  const results = [];
  const items = [...(dataTransfer?.items ?? [])];
  const entries = items.map(it => it.webkitGetAsEntry?.()).filter(Boolean);
  if (entries.length) {
    const readEntry = (entry, prefix = '') => new Promise(resolve => {
      if (entry.isFile) {
        entry.file(file => {
          results.push({ path: normalizePath(prefix + file.name), file });
          resolve();
        }, () => resolve());
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        const batch = [];
        const next = () => reader.readEntries(async list => {
          if (!list.length) {
            for (const child of batch) await readEntry(child, prefix + entry.name + '/');
            resolve();
          } else {
            batch.push(...list);
            next();
          }
        }, () => resolve());
        next();
      } else resolve();
    });
    for (const entry of entries) await readEntry(entry, '');
  } else {
    for (const file of [...(dataTransfer?.files ?? [])]) {
      results.push({ path: normalizePath(file.webkitRelativePath || file.name), file });
    }
  }
  return results.filter(r => !r.path.startsWith('__MACOSX/') && !r.path.split('/').some(s => s.startsWith('._')));
}

export async function packageAvatarFiles(fileEntries) {
  if (!fileEntries?.length) throw new Error('未检测到模型文件');
  // Single ZIP archive
  const zipEntry = fileEntries.find(e => /\.zip$/i.test(e.path));
  if (zipEntry && fileEntries.length === 1) {
    const buffer = zipEntry.buffer ?? await zipEntry.file.arrayBuffer();
    return { kind: 'zip', name: stripExt(zipEntry.path), buffer };
  }
  // Single self-contained .glb / .vrm
  if (fileEntries.length === 1 && /\.(glb|vrm)$/i.test(fileEntries[0].path)) {
    const buffer = fileEntries[0].buffer ?? await fileEntries[0].file.arrayBuffer();
    const ext = fileEntries[0].path.split('.').pop().toLowerCase();
    return { kind: 'single', ext, name: stripExt(fileEntries[0].path), buffer };
  }
  // Multi-file bundle (folder with .pmx + textures, or .gltf + .bin + textures, or single .pmx)
  const files = [];
  for (const e of fileEntries) {
    const buffer = e.buffer ?? await e.file.arrayBuffer();
    files.push({ path: normalizePath(e.path), aliases: e.aliases ?? [normalizePath(e.path)], buffer });
  }
  const entry = pickPrimaryModel(files);
  if (!entry) throw new Error('文件夹中未找到 .pmx / .pmd / .glb / .gltf / .vrm 模型文件');
  const vmd = files.find(f => VMD_RE.test(f.path));
  return { kind: 'bundle', name: stripExt(entry.path), entryPath: entry.path, vmdPath: vmd?.path ?? null, files };
}

function pickPrimaryModel(files) {
  const models = files.filter(f => MODEL_RE.test(f.path));
  if (!models.length) return null;
  // Prefer .pmx > .glb/.vrm > .gltf > .pmd, then largest file (main character mesh vs accessories)
  const rank = p => /\.pmx$/i.test(p) ? 4 : /\.(glb|vrm)$/i.test(p) ? 3 : /\.gltf$/i.test(p) ? 2 : 1;
  models.sort((a, b) => (rank(b.path) - rank(a.path)) || (b.buffer.byteLength - a.buffer.byteLength));
  return models[0];
}

function sniffMime(path, buf) {
  const b = new Uint8Array(buf, 0, Math.min(12, buf.byteLength));
  if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4E && b[3] === 0x47) return 'image/png';
  if (b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF) return 'image/jpeg';
  if (b[0] === 0x42 && b[1] === 0x4D) return 'image/bmp';
  if (b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46 && b[8] === 0x57) return 'image/webp';
  if (/\.json|\.gltf$/i.test(path)) return 'application/json';
  return 'application/octet-stream';
}

function createBundleResolver(files, entryPath) {
  const blobUrls = [];
  const exactMap = new Map();
  const baseMap = new Map();
  const stemMap = new Map();
  const baseDir = entryPath.includes('/') ? entryPath.slice(0, entryPath.lastIndexOf('/') + 1) : '';

  for (const f of files) {
    let url = null;
    const getUrl = () => {
      if (!url) {
        url = URL.createObjectURL(new Blob([f.buffer], { type: sniffMime(f.path, f.buffer) }));
        blobUrls.push(url);
      }
      return url;
    };
    const allPaths = new Set([f.path, ...(f.aliases ?? [])]);
    for (const p of allPaths) {
      const norm = normalizePath(p).toLowerCase();
      exactMap.set(norm, getUrl);
      if (baseDir && norm.startsWith(baseDir.toLowerCase())) {
        exactMap.set(norm.slice(baseDir.length), getUrl);
      }
      const base = norm.split('/').pop();
      if (base && !baseMap.has(base)) baseMap.set(base, getUrl);
      const stem = base.replace(/\.[^.]+$/, '');
      if (stem && !stemMap.has(stem)) stemMap.set(stem, getUrl);
    }
  }

  const manager = new T.LoadingManager();
  manager.setURLModifier(rawUrl => {
    if (/^(data:|blob:|https?:)/i.test(rawUrl)) return rawUrl;
    let clean = rawUrl;
    try { clean = decodeURIComponent(rawUrl); } catch {}
    clean = normalizePath(clean).toLowerCase();
    const joined = normalizePath(baseDir + clean).toLowerCase();
    const hit = exactMap.get(joined) ?? exactMap.get(clean)
      ?? baseMap.get(clean.split('/').pop())
      ?? stemMap.get(clean.split('/').pop().replace(/\.[^.]+$/, ''));
    if (hit) return hit();
    // Avoid 404 console spam when an optional texture in a user's MMD model is missing
    return WHITE_PNG;
  });

  return {
    manager,
    dispose() { for (const u of blobUrls) URL.revokeObjectURL(u); blobUrls.length = 0; }
  };
}

function makeShadowDisk() {
  const n = 48, bytes = new Uint8Array(n * n * 4);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const r = Math.max(0, 1 - Math.hypot((x + .5) * 2 / n - 1, (y + .5) * 2 / n - 1)), i = (y * n + x) * 4;
    bytes.set([38, 34, 54, Math.round(255 * r * r * (3 - 2 * r))], i);
  }
  const tex = new T.DataTexture(bytes, n, n, T.RGBAFormat);
  tex.needsUpdate = true; tex.magFilter = T.LinearFilter;
  const shadow = new T.Mesh(new T.PlaneGeometry(.88, .66), new T.MeshBasicMaterial({
    map: tex, transparent: true, opacity: .34, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2
  }));
  shadow.geometry.rotateX(-Math.PI / 2);
  shadow.position.y = .032;
  return shadow;
}

function findBone(scene, patterns) {
  const list = [];
  scene.traverse(obj => { if (obj.name && (obj.isBone || obj.type === 'Bone' || obj.type === 'Object3D')) list.push(obj); });
  // Prefer actual THREE.Bone objects first, in pattern priority order
  for (const re of patterns) {
    const boneHit = list.find(o => o.isBone && re.test(o.name));
    if (boneHit) return boneHit;
  }
  for (const re of patterns) {
    const objHit = list.find(o => re.test(o.name));
    if (objHit) return objHit;
  }
  return null;
}

// Compute bind-pose-aware anatomical rotation helper so MMD, VRM, Mixamo, and Blender rigs all
// rotate cleanly in model space (+X = character left, +Y = up, +Z = character forward).
function createBoneDriver(model) {
  model.updateMatrixWorld(true);
  const invModelQ = new T.Quaternion();
  model.getWorldQuaternion(invModelQ).invert();
  const restData = new Map();
  const tmpEuler = new T.Euler(0, 0, 0, 'YXZ');
  const tmpQ = new T.Quaternion();
  const tmpDelta = new T.Quaternion();

  function register(bone) {
    if (!bone || restData.has(bone)) return;
    const worldQ = new T.Quaternion();
    bone.getWorldQuaternion(worldQ);
    const modelQ = invModelQ.clone().multiply(worldQ);
    restData.set(bone, {
      restQ: bone.quaternion.clone(),
      restPos: bone.position.clone(),
      modelQ,
      invModelQ: modelQ.clone().invert()
    });
  }

  function setModelAngles(bone, rx = 0, ry = 0, rz = 0) {
    if (!bone) return;
    const d = restData.get(bone);
    if (!d) return;
    tmpEuler.set(rx, ry, rz, 'YXZ');
    tmpQ.setFromEuler(tmpEuler);
    // Conjugate model-space rotation into the bone's local rest frame: qLocal = qRest * (W^-1 * M * W)
    tmpDelta.copy(d.invModelQ).multiply(tmpQ).multiply(d.modelQ);
    bone.quaternion.copy(d.restQ).multiply(tmpDelta);
  }

  function resetAll() {
    for (const [b, d] of restData) {
      b.quaternion.copy(d.restQ);
      b.position.copy(d.restPos);
    }
  }

  function measureArmDrop(armBone, childBone, sideSign) {
    // sideSign: +1 for left arm (+X), -1 for right arm (-X). Returns radians needed to relax arm to ~24° from vertical.
    if (!armBone || !childBone) return .42;
    const a = new T.Vector3(), b = new T.Vector3();
    armBone.getWorldPosition(a);
    childBone.getWorldPosition(b);
    const v = b.sub(a).applyQuaternion(invModelQ);
    const horiz = Math.abs(v.x), down = -v.y;
    const fromVertical = Math.atan2(horiz, Math.max(.001, down)); // 90° (~1.57) for T-pose, ~36° (.63) for A-pose
    return clamp(fromVertical - .46, 0, 1.10);
  }

  return { register, setModelAngles, resetAll, measureArmDrop, restData };
}

let _animeRamp = null;
function getAnimeToonRamp() {
  if (_animeRamp) return _animeRamp;
  // Crisp 3-step studio anime cel ramp (preserves delicate skirt fold depth without grey mud!)
  const vals = [148, 212, 255];
  const data = new Uint8Array(vals.length * 4);
  vals.forEach((v, i) => { data[i * 4] = data[i * 4 + 1] = data[i * 4 + 2] = v; data[i * 4 + 3] = 255; });
  const tex = new T.DataTexture(data, vals.length, 1, T.RGBAFormat);
  tex.minFilter = tex.magFilter = T.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  _animeRamp = tex;
  return tex;
}

function upgradeAnimeToonMaterials(meshes) {
  const isAnime = meshes.some(m => {
    const mats = Array.isArray(m.material) ? m.material : [m.material];
    return mats.some(mt => /^Mat_(Face|Outline_Skin|Outline_Hair|Sheer)$/.test(mt?.name || ''));
  });
  if (!isAnime) return false;
  const ramp = getAnimeToonRamp();
  // Soft colored anime ink outlines (miHoYo style: warm rose-plum / berry-rose / pastel violet — NEVER harsh black!)
  const outlineColors = {
    Mat_Outline_Skin: '#854e66',
    Mat_Outline_Hair: '#a84778',
    Mat_Outline_Dress: '#755ca4'
  };
  for (const mesh of meshes) {
    const srcMats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    const nextMats = srcMats.map(m => {
      if (!m) return m;
      const n = m.name || '';
      if (n.startsWith('Mat_Outline')) {
        mesh.castShadow = false;
        mesh.receiveShadow = false;
        const out = new T.MeshBasicMaterial({
          color: new T.Color(outlineColors[n] || '#7c4e6c'),
          side: T.FrontSide,
          toneMapped: false
        });
        out.name = n;
        m.dispose?.();
        return out;
      }
      if (n === 'Mat_Sheer') {
        mesh.castShadow = false;
        const sheer = new T.MeshToonMaterial({
          color: new T.Color('#dcd4f0'),
          map: m.map ?? null,
          gradientMap: ramp,
          transparent: true,
          opacity: .90,
          depthWrite: false,
          side: T.DoubleSide,
          emissive: new T.Color('#ffffff'),
          emissiveMap: m.map ?? null,
          emissiveIntensity: .32
        });
        sheer.name = n;
        m.dispose?.();
        return sheer;
      }
      // Use emissiveMap (multiplied by actual texture!) instead of flat white emissive so
      // dark eyelashes, sparkling violet irises, nose/smile ink lines & gold embroidery stay 100% razor-crisp!
      const preset = {
        Mat_Face:    { col: '#cfc6c8', ei: .34, side: T.FrontSide },
        Mat_Skin:    { col: '#e2ccc6', ei: .16, side: T.FrontSide },
        Mat_Body:    { col: '#d4cad0', ei: .22, side: T.FrontSide },
        Mat_Hair:    { col: '#d2c2cc', ei: .28, side: T.DoubleSide },
        Mat_Dress:   { col: '#cec8dc', ei: .22, side: T.DoubleSide },
        Mat_Violet:  { col: '#9e7ce2', ei: .18, side: T.DoubleSide },
        Mat_Crystal: { col: '#dff0ff', ei: .26, side: T.DoubleSide },
        Mat_Gold:    { col: '#ecc672', ei: .24, side: T.FrontSide },
      }[n];
      if (!preset) return m;
      const hasMap = Boolean(m.map);
      const toon = new T.MeshToonMaterial({
        color: new T.Color(preset.col),
        map: m.map ?? null,
        gradientMap: ramp,
        side: preset.side,
        emissive: new T.Color(hasMap ? '#ffffff' : preset.col),
        emissiveMap: m.map ?? null,
        emissiveIntensity: preset.ei
      });
      toon.name = n;
      m.dispose?.();
      return toon;
    });
    mesh.material = Array.isArray(mesh.material) ? nextMats : nextMats[0];
  }
  return true;
}

function classifySecondaryBone(bone, depth) {
  const n = bone.name.toLowerCase();
  const phase = (bone.name.length * .73 + depth * .68) % (Math.PI * 2);
  let kind = 'back', side = 0;
  if (/skirt_fl/.test(n)) { kind = 'skirt_front'; side = 1; }
  else if (/skirt_fr/.test(n)) { kind = 'skirt_front'; side = -1; }
  else if (/skirt_f/.test(n)) { kind = 'skirt_front'; side = 0; }
  else if (/skirt_l/.test(n)) { kind = 'skirt_side'; side = 1; }
  else if (/skirt_r/.test(n)) { kind = 'skirt_side'; side = -1; }
  else if (/skirt_bl/.test(n)) { kind = 'skirt_back'; side = 1; }
  else if (/skirt_br/.test(n)) { kind = 'skirt_back'; side = -1; }
  else if (/skirt_b/.test(n)) { kind = 'skirt_back'; side = 0; }
  else if (/ribbon_train_l/.test(n)) { kind = 'train'; side = 1; }
  else if (/ribbon_train_r/.test(n)) { kind = 'train'; side = -1; }
  else if (/veil_l/.test(n)) { kind = 'veil'; side = 1; }
  else if (/veil_r/.test(n)) { kind = 'veil'; side = -1; }
  else if (/hair_side_l/.test(n)) { kind = 'hair_side'; side = 1; }
  else if (/hair_side_r/.test(n)) { kind = 'hair_side'; side = -1; }
  else if (/hair_back_l/.test(n)) { kind = 'hair_back'; side = 1; }
  else if (/hair_back_r/.test(n)) { kind = 'hair_back'; side = -1; }
  else if (/hair_back/.test(n)) { kind = 'hair_back'; side = 0; }
  return { bone, depth, phase, kind, side };
}

function collectSecondaryBones(model, coreSet) {
  const secondary = [];
  const pat = /髪|hair|ツイン|テール|ポニ|ロング|もみあげ|前髪|後髪|横髪|裙|スカート|skirt|リボン|ribbon|train|マント|cape|veil|ベール|袖|sleeve|飘带|帯|フリル|lace|coat|尾|wing|羽|飾り|アクセ|花|bow/i;
  const exclude = /腕|ひじ|手|指|足|ひざ|肩|腰|胸|首|頭|目|眉|mouth|eye|brow|ik|つま先|センター|グルーブ|全ての親|spine|hips|pelvis|leg|thigh|calf|arm|hand|finger|foot|toe|neck|head/i;
  model.traverse(obj => {
    if (!obj.isBone || !obj.name || coreSet.has(obj)) return;
    if (pat.test(obj.name) && !exclude.test(obj.name)) {
      let depth = 0, p = obj.parent;
      while (p && p.isBone && pat.test(p.name || '')) { depth++; p = p.parent; }
      secondary.push(classifySecondaryBone(obj, Math.min(depth, 5)));
    }
  });
  return secondary.slice(0, 64);
}

function findMorphIndex(mesh, patterns) {
  const dict = mesh?.morphTargetDictionary;
  if (!dict) return -1;
  const keys = Object.keys(dict);
  for (const re of patterns) {
    const hit = keys.find(k => re.test(k));
    if (hit !== undefined) return dict[hit];
  }
  return -1;
}

function buildAvatarRig({ model, label, isMmd = false, isVrm0 = false, clips = [], vmdClip = null, onDispose = null }) {
  const root = new T.Group();
  root.name = 'Custom Avatar · ' + label;
  const body = new T.Group();
  body.name = 'custom body';
  root.add(body);
  const shadow = makeShadowDisk();
  root.add(shadow);

  const meshes = [];
  model.traverse(obj => {
    if (obj.isMesh) {
      obj.frustumCulled = false;
      obj.castShadow = true;
      obj.receiveShadow = false; // Avoid harsh self-shadow acne across anime faces & costumes
      meshes.push(obj);
    }
  });
  const isAnimeToon = upgradeAnimeToonMaterials(meshes);

  // Normalize height to 1.68m, center X/Z, and plant soles cleanly at y = 0.
  model.updateMatrixWorld(true);
  const box = new T.Box3().setFromObject(model);
  const size = new T.Vector3(); box.getSize(size);
  const center = new T.Vector3(); box.getCenter(center);
  const scale = size.y > .01 ? 1.68 / size.y : 1;
  const holder = new T.Group();
  const orient = new T.Group();
  // MMD PMX, glTF, and VRM 1.0 face +Z -> rotate 180° to face campus forward (-Z).
  // VRM 0.x natively faces -Z -> rotation.y = 0.
  model.scale.setScalar(scale);
  model.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
  orient.rotation.y = isVrm0 ? 0 : Math.PI;
  orient.add(model);
  holder.add(orient);
  body.add(holder);

  // Optional VMD playback via MMDAnimationHelper (with CCDIK enabled, Ammo physics disabled)
  let mmdHelper = null;
  function attachVmd(clip) {
    if (!isMmd || !clip) return false;
    driver.resetAll();
    mmdHelper = new MMDAnimationHelper({ afterglow: 0, resetPhysicsOnLoop: false });
    mmdHelper.add(model, { animation: clip, physics: false });
    return true;
  }
  function loadVmd(vmdBuffer) {
    if (!isMmd) return false;
    const loader = new MMDLoader();
    const clip = loader.parseAnimation(vmdBuffer, model);
    return attachVmd(clip);
  }
  function clearVmd() {
    mmdHelper = null;
    driver.resetAll();
  }

  // Embedded glTF AnimationClips (if exported with idle/walk/run/jump)
  const mixer = !mmdHelper && clips.length ? new T.AnimationMixer(model) : null;
  const pickClip = re => clips.find(c => re.test(c.name.toLowerCase()));
  const actions = mixer ? {
    idle: pickClip(/idle|stand|wait|待机/) ?? clips[0],
    walk: pickClip(/walk|jog|走|步/) ?? null,
    run: pickClip(/run|sprint|dash|跑/) ?? null,
    jump: pickClip(/jump|air|fall|跳/) ?? null
  } : null;
  let activeAction = null;
  const actionCache = new Map();
  function playClip(clip, rate = 1) {
    if (!mixer || !clip) return;
    let act = actionCache.get(clip);
    if (!act) { act = mixer.clipAction(clip); actionCache.set(clip, act); }
    act.timeScale = rate;
    if (activeAction === act) return;
    act.reset().play();
    if (activeAction) act.crossFadeFrom(activeAction, .18, false);
    activeAction = act;
  }

  // Procedural MMD / VRM / Mixamo / Humanoid skeleton driver
  const driver = createBoneDriver(model);
  const faceSign = isVrm0 ? -1 : 1;
  const setBone = (bone, rx = 0, ry = 0, rz = 0) => driver.setModelAngles(bone, rx * faceSign, ry, rz * faceSign);
  const bones = {
    center: findBone(model, [/^センター$/, /^グルーブ$/, /hips|pelvis|root.?hip|腰|センター/i]),
    spine: findBone(model, [/^上半身$/, /^spine$/i, /upper.?body(?!2)|j_bip_c_spine$|mixamorig.*spine$/i, /上半身/]),
    chest: findBone(model, [/^上半身2$/, /^chest$|^spine1$/i, /j_bip_c_chest|j_bip_c_upperchest|mixamorig.*spine2/i]),
    neck: findBone(model, [/^首$/, /^neck$/i, /j_bip_c_neck|mixamorig.*neck/i]),
    head: findBone(model, [/^頭$/, /^head$/i, /j_bip_c_head|mixamorig.*head/i]),
    lShoulder: findBone(model, [/^左肩$/, /left.?shoulder|j_bip_l_shoulder|mixamorig.*leftshoulder/i]),
    rShoulder: findBone(model, [/^右肩$/, /right.?shoulder|j_bip_r_shoulder|mixamorig.*rightshoulder/i]),
    lArm: findBone(model, [/^左腕$/, /left.?upper.?arm|^left.?arm$|j_bip_l_upperarm|mixamorig.*leftarm$/i, /左腕/]),
    rArm: findBone(model, [/^右腕$/, /right.?upper.?arm|^right.?arm$|j_bip_r_upperarm|mixamorig.*rightarm$/i, /右腕/]),
    lFore: findBone(model, [/^左ひじ$/, /left.?fore.?arm|left.?lower.?arm|j_bip_l_lowerarm|mixamorig.*leftforearm/i, /左ひじ/]),
    rFore: findBone(model, [/^右ひじ$/, /right.?fore.?arm|right.?lower.?arm|j_bip_r_lowerarm|mixamorig.*rightforearm/i, /右ひじ/]),
    lLeg: findBone(model, [/^左足$/, /left.?up.?leg|l.?thigh|j_bip_l_upperleg|mixamorig.*leftupleg/i, /^左足(?!首|先|ＩＫ|IK)/i]),
    rLeg: findBone(model, [/^右足$/, /right.?up.?leg|r.?thigh|j_bip_r_upperleg|mixamorig.*rightupleg/i, /^右足(?!首|先|ＩＫ|IK)/i]),
    lKnee: findBone(model, [/^左ひざ$/, /left.?lower.?leg|^left.?leg$|l.?calf|j_bip_l_lowerleg|mixamorig.*leftleg$/i, /左ひざ/]),
    rKnee: findBone(model, [/^右ひざ$/, /right.?lower.?leg|^right.?leg$|r.?calf|j_bip_r_lowerleg|mixamorig.*rightleg$/i, /右ひざ/]),
    lFoot: findBone(model, [/^左足首$/, /left.?foot|l.?ankle|j_bip_l_foot|mixamorig.*leftfoot/i, /左足首/]),
    rFoot: findBone(model, [/^右足首$/, /right.?foot|r.?ankle|j_bip_r_foot|mixamorig.*rightfoot/i, /右足首/])
  };
  const coreSet = new Set(Object.values(bones).filter(Boolean));
  for (const b of coreSet) driver.register(b);
  const secondary = collectSecondaryBones(model, coreSet);
  for (const s of secondary) driver.register(s.bone);

  // Auto-detect bind-pose arm relaxation angle (0.35 rad for MMD A-pose, ~1.05 rad for T-pose)
  const armDropL = driver.measureArmDrop(bones.lArm, bones.lFore, 1);
  const armDropR = driver.measureArmDrop(bones.rArm, bones.rFore, -1);
  if (vmdClip) attachVmd(vmdClip);

  // Locate MMD / VRM facial blink & gentle smile morphs
  const faceMorphs = [];
  for (const m of meshes) {
    if (!m.morphTargetInfluences) continue;
    const blink = findMorphIndex(m, [/^まばたき$/, /^blink$/i, /fcl_eye_close/i, /eye.?close|眨眼/i]);
    const smile = findMorphIndex(m, [/^にこり$/, /^微笑み$/, /^smile$/i, /fcl_all_joy|fcl_mth_fun/i]);
    if (blink >= 0 || smile >= 0) faceMorphs.push({ mesh: m, blink, smile });
  }

  let fps = false, time = 0, phase = 0, motion = 0, run = 0, swayBack = 0, swaySide = 0, blinkClock = 2.6;
  function setFirstPerson(value) {
    fps = Boolean(value);
    body.visible = !fps;
  }
  function reset() {
    time = phase = motion = run = swayBack = swaySide = 0;
    driver.resetAll();
    holder.position.set(0, 0, 0);
    holder.rotation.x = holder.rotation.z = 0;
  }
  function update(p) {
    const dt = clamp(p.dt ?? 0, 0, .16);
    if (!p.still) time += dt;
    root.position.set(p.x, p.groundY, p.z);
    root.rotation.y = -(p.yaw ?? 0);
    body.position.y = p.jumpY ?? 0;
    shadow.scale.setScalar(Math.max(.52, 1 - (p.jumpY ?? 0) * .24));
    shadow.material.opacity = .34 / (1 + (p.jumpY ?? 0) * .74);
    if (fps) return;

    const speed = p.speed ?? 0;
    const grounded = p.grounded !== false;
    motion += (clamp(speed / 1.4) - motion) * Math.min(1, dt * 10);
    run += ((p.sprinting || speed > 10 ? 1 : 0) - run) * Math.min(1, dt * 8);
    const stride = 1.25 + .6 * run;
    if (grounded && speed > .05) phase = (phase + clamp(p.distance ?? speed * dt, 0, .6) / stride) % 1;

    if (mmdHelper) {
      mmdHelper.update(dt);
      return;
    }

    if (mixer) {
      const clip = !grounded && actions.jump ? actions.jump
        : run > .5 && actions.run ? actions.run
        : motion > .2 && actions.walk ? actions.walk
        : actions.idle;
      playClip(clip, motion > .2 ? (1 + .35 * run) : 1);
      mixer.update(dt);
    } else {
      const w = Math.sin(phase * Math.PI * 2), c = Math.cos(phase * Math.PI * 2);
      const amp = motion * (grounded ? 1 : .22);
      const air = grounded ? 0 : 1;
      const idleBreath = Math.sin(time * 2.1);
      const bob = grounded ? Math.abs(w) * (.032 + .034 * run) * amp : 0;

      // Root vertical bob, forward lean & banking on turns (in campus frame; orient handles 180° flip)
      holder.position.y = bob + (p.landDip ?? 0) * .38;
      holder.rotation.x = -(0.04 + 0.09 * run) * amp;
      holder.rotation.z = clamp(-(p.turnRate ?? 0) * .045, -.16, .16) * amp;

      // Model-space right-handed conventions (faceSign flips X/Z automatically for VRM 0.x -Z forward):
      // rotX < 0 swings hanging limb FORWARD; rotX > 0 bends knee / swings limb BACKWARD
      // rotZ < 0 drops LEFT arm toward -Y; rotZ > 0 drops RIGHT arm toward -Y
      const legFwd = (.46 + .38 * run) * amp;
      const legBack = (.38 + .32 * run) * amp;
      const lThighX = grounded ? (w > 0 ? -w * legFwd : -w * legBack) : -.38;
      const rThighX = grounded ? (w < 0 ? w * legFwd : w * legBack) : .22;
      const lKneeX = grounded ? Math.max(0, -c) * (.56 + .52 * run) * amp + .05 * amp : .72;
      const rKneeX = grounded ? Math.max(0, c) * (.56 + .52 * run) * amp + .05 * amp : .44;
      const lFootX = grounded ? -lThighX * .28 - lKneeX * .32 : .24;
      const rFootX = grounded ? -rThighX * .28 - rKneeX * .32 : .18;

      const armSwing = (.38 + .36 * run) * amp;
      const idlePoise = (1 - amp) * (1 - air);
      const lArmX = grounded ? (w * armSwing - .07 * idlePoise) : -.42;
      const rArmX = grounded ? (-w * armSwing - .04 * idlePoise) : -.42;
      const lElbowX = -.18 - .14 * idlePoise - Math.max(0, -w) * (.32 + .42 * run) * amp - .25 * air;
      const rElbowX = -.18 - .10 * idlePoise - Math.max(0, w) * (.32 + .42 * run) * amp - .25 * air;
      const armSpread = .08 * amp + .18 * air + .04 * Math.sin(time * 1.4) * idlePoise;

      // Lively contrapposto idle weight shift + gentle curious head tilt + natural breathing
      const hipShift = Math.sin(time * 1.1) * .028 * idlePoise;
      setBone(bones.center, (.03 * run * amp), w * .06 * amp + hipShift * .8, w * .025 * amp + hipShift);
      setBone(bones.spine, .024 * idleBreath * idlePoise + (.04 + .08 * run) * amp, -w * .08 * amp - hipShift * .6, -hipShift * .65);
      setBone(bones.chest, .020 * idleBreath * idlePoise, -w * .05 * amp, -hipShift * .35);
      setBone(bones.neck, -.012 * idleBreath * idlePoise, 0, 0);
      setBone(bones.head, -.022 * idleBreath * idlePoise - .05 * run * amp, Math.sin(time * .62) * .085 * idlePoise, (.038 + Math.sin(time * .46) * .032) * idlePoise);

      setBone(bones.lShoulder, 0, 0, -.05 * (1 - air));
      setBone(bones.rShoulder, 0, 0, .05 * (1 - air));
      setBone(bones.lArm, lArmX, .08 * idlePoise, -(armDropL - armSpread));
      setBone(bones.rArm, rArmX, -.08 * idlePoise, (armDropR - armSpread));
      setBone(bones.lFore, lElbowX, -.16, 0);
      setBone(bones.rFore, rElbowX, .16, 0);

      setBone(bones.lLeg, lThighX, 0, -.022);
      setBone(bones.rLeg, rThighX, 0, .022);
      setBone(bones.lKnee, lKneeX, 0, 0);
      setBone(bones.rKnee, rKneeX, 0, 0);
      setBone(bones.lFoot, lFootX, 0, 0);
      setBone(bones.rFoot, rFootX, 0, 0);

      // Lively directional cloth, petal skirt, gossamer train, veil & hair wave physics!
      const fallLift = clamp(Math.max(0, -(p.velY ?? 0)) * .045 + air * .12, 0, .48);
      const targetBack = clamp((.20 + .36 * run) * amp + fallLift * .5, 0, .68);
      const targetSide = clamp((p.turnRate ?? 0) * .15, -.42, .42);
      const k = Math.min(1, dt * 8);
      swayBack += (targetBack - swayBack) * k;
      swaySide += (targetSide - swaySide) * k;

      const lFwdLift = Math.max(0, -lThighX);
      const rFwdLift = Math.max(0, -rThighX);
      const maxFwdLift = Math.max(lFwdLift, rFwdLift);

      for (const s of secondary) {
        const chainGain = .58 + s.depth * .24;
        // Travelling breeze wave down every cloth/hair chain -> visibly airy & lively even at rest!
        const breezeWave = Math.sin(time * 2.35 - s.depth * .85 + s.phase);
        const breezeSub = Math.cos(time * 1.45 - s.depth * .55 + s.phase * 1.3);
        const strideWave = Math.sin(phase * Math.PI * 2 - s.depth * .75 + s.phase) * (.07 + .05 * run) * amp;

        if (s.kind === 'skirt_front') {
          const legClear = (s.side > 0 ? lFwdLift : s.side < 0 ? rFwdLift : maxFwdLift) * .78;
          const liftOut = -(legClear + fallLift * .55 + (.045 + .035 * breezeWave) * (1 - amp * .3)) * chainGain;
          setBone(s.bone, liftOut, 0, (swaySide * .5 + s.side * (.04 + .03 * breezeSub)) * chainGain);
        } else if (s.kind === 'skirt_side') {
          const bloom = s.side * (.06 + .08 * amp + fallLift * .55 + .045 * breezeWave) * chainGain;
          setBone(s.bone, (swayBack * .45 + strideWave) * chainGain, 0, bloom + swaySide * .8 * chainGain);
        } else if (s.kind === 'skirt_back') {
          const flare = (swayBack * .85 + fallLift * .55 + .065 + .048 * breezeWave + strideWave) * chainGain;
          setBone(s.bone, flare, 0, (swaySide * .8 + s.side * .04 * breezeSub) * chainGain);
        } else if (s.kind === 'train' || s.kind === 'veil') {
          const flutter = (.085 * breezeWave + .042 * breezeSub) * (1 + .55 * amp) * chainGain;
          const trail = (swayBack * 1.15 + fallLift * .65 + .05 + strideWave) * chainGain;
          setBone(s.bone, trail + flutter, .04 * breezeSub * chainGain, (swaySide * 1.05 + .055 * breezeSub + s.side * .04 * amp) * chainGain);
        } else if (s.kind === 'hair_side') {
          const sway = (.045 * breezeWave + swayBack * .55) * chainGain;
          setBone(s.bone, sway, 0, (swaySide * .7 + s.side * (.03 + .03 * breezeSub)) * chainGain);
        } else {
          // Flowing wavy back hair chains
          const hairWave = (.055 * breezeWave + .028 * breezeSub) * (1 + .45 * amp) * chainGain;
          setBone(s.bone, (swayBack * .95 + fallLift * .55 + strideWave) * chainGain + hairWave, 0, (swaySide * .95 + .04 * breezeSub) * chainGain);
        }
      }
    }

    // Natural eye blink every ~3.8s + subtle gentle smile on MMD/VRM morphs
    if (faceMorphs.length && !p.still) {
      blinkClock -= dt;
      let blinkVal = 0;
      if (blinkClock <= 0) {
        const t = -blinkClock / .16;
        if (t < 1) blinkVal = Math.sin(t * Math.PI);
        else blinkClock = 3.2 + (Math.sin(time * 7.3) * .5 + .5) * 2.4;
      }
      for (const fm of faceMorphs) {
        if (fm.blink >= 0) fm.mesh.morphTargetInfluences[fm.blink] = blinkVal;
        if (fm.smile >= 0) fm.mesh.morphTargetInfluences[fm.smile] = .26;
      }
    }
  }

  return {
    root, meshes, label, isCustom: true, isMmd, isAnimeToon,
    setFirstPerson, reset, update, loadVmd, clearVmd,
    hasVmd() { return Boolean(mmdHelper); },
    setVisible(v) { root.visible = Boolean(v); },
    dispose() {
      onDispose?.();
      root.traverse(o => {
        if (o.isMesh) {
          o.geometry?.dispose?.();
          const mats = Array.isArray(o.material) ? o.material : [o.material];
          for (const m of mats) {
            if (!m) continue;
            for (const key of ['map', 'matcap', 'gradientMap', 'normalMap', 'emissiveMap', 'alphaMap']) {
              if (m[key] && m[key] !== _animeRamp) m[key].dispose?.();
            }
            m.dispose?.();
          }
        }
      });
    }
  };
}

function tuneMmdMaterials(mesh) {
  const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  for (const m of mats) {
    if (!m) continue;
    m.fog = true;
    // Semi-transparent overlays (blush / sheer veil / lace) shouldn't occlude eyes or skin behind them
    if (m.transparent && m.opacity < .95) m.depthWrite = false;
  }
}

async function loadFromBundle(files, entryPath, label, vmdPath = null) {
  const entry = files.find(f => f.path === entryPath) ?? pickPrimaryModel(files);
  if (!entry) throw new Error('未在模型包中找到 .pmx / .pmd / .glb / .gltf / .vrm 文件');
  const resolver = createBundleResolver(files, entry.path);
  try {
    if (/\.(pmx|pmd)$/i.test(entry.path)) {
      const loader = new MMDLoader(resolver.manager);
      const mesh = loader.parse(entry.buffer, '');
      tuneMmdMaterials(mesh);
      let vmdClip = null;
      const vmdFile = vmdPath ? files.find(f => f.path === vmdPath) : files.find(f => VMD_RE.test(f.path));
      if (vmdFile) {
        try { vmdClip = loader.parseAnimation(vmdFile.buffer, mesh); } catch {}
      }
      return buildAvatarRig({ model: mesh, label, isMmd: true, vmdClip, onDispose: resolver.dispose });
    }
    const loader = new GLTFLoader(resolver.manager);
    const gltf = await new Promise((resolve, reject) => loader.parse(entry.buffer, '', resolve, reject));
    const isVrm0 = Boolean(gltf.parser?.json?.extensions?.VRM && !gltf.parser?.json?.extensions?.VRMC_vrm);
    return buildAvatarRig({ model: gltf.scene, label, isVrm0, clips: gltf.animations ?? [], onDispose: resolver.dispose });
  } catch (err) {
    resolver.dispose();
    throw err;
  }
}

async function loadFromUrl(url, label, vmdUrl = null) {
  if (/\.zip(\?|$)/i.test(url)) {
    const res = await fetch(url);
    if (!res.ok) throw new Error('无法加载模型压缩包：' + url);
    const files = await extractZip(await res.arrayBuffer());
    const entry = pickPrimaryModel(files);
    if (!entry) throw new Error('压缩包内未找到 .pmx / .pmd / .glb / .vrm 模型');
    return loadFromBundle(files, entry.path, label || stripExt(entry.path));
  }
  if (/\.(pmx|pmd)(\?|$)/i.test(url)) {
    const manager = new T.LoadingManager();
    manager.setURLModifier(u => u.replace(/\\/g, '/'));
    const loader = new MMDLoader(manager);
    const mesh = await new Promise((resolve, reject) => loader.load(url, resolve, undefined, reject));
    tuneMmdMaterials(mesh);
    let vmdClip = null;
    if (vmdUrl) {
      try {
        vmdClip = await new Promise((resolve, reject) => loader.loadAnimation(vmdUrl, mesh, resolve, undefined, reject));
      } catch {}
    }
    return buildAvatarRig({ model: mesh, label: label || stripExt(url), isMmd: true, vmdClip });
  }
  const loader = new GLTFLoader();
  const gltf = await loader.loadAsync(url);
  const isVrm0 = Boolean(gltf.parser?.json?.extensions?.VRM && !gltf.parser?.json?.extensions?.VRMC_vrm);
  return buildAvatarRig({ model: gltf.scene, label: label || stripExt(url), isVrm0, clips: gltf.animations ?? [] });
}

// Unified entrypoint: accepts URL string, ArrayBuffer (.glb/.vrm/.pmx/.zip), or packaged record { kind, ... }
export async function loadCustomAvatar(source, label = '自定义角色', options = {}) {
  if (typeof source === 'string') {
    return loadFromUrl(source, label || stripExt(source), options.vmdUrl ?? null);
  }
  if (source instanceof ArrayBuffer) {
    const magic = new Uint8Array(source, 0, Math.min(4, source.byteLength));
    // ZIP signature: PK\x03\x04
    if (magic[0] === 0x50 && magic[1] === 0x4B) {
      const files = await extractZip(source);
      const entry = pickPrimaryModel(files);
      if (!entry) throw new Error('ZIP 压缩包内未找到 .pmx / .pmd / .glb / .vrm 模型');
      return loadFromBundle(files, entry.path, label || stripExt(entry.path));
    }
    // PMX ("PMX ") or PMD ("Pmd")
    if ((magic[0] === 0x50 && magic[1] === 0x4D && magic[2] === 0x58) ||
        (magic[0] === 0x50 && magic[1] === 0x6D && magic[2] === 0x64)) {
      const ext = magic[1] === 0x4D ? 'pmx' : 'pmd';
      return loadFromBundle([{ path: `${label || 'model'}.${ext}`, buffer: source }], `${label || 'model'}.${ext}`, label);
    }
    // Default: glTF / GLB / VRM
    const loader = new GLTFLoader();
    const gltf = await new Promise((resolve, reject) => loader.parse(source, '', resolve, reject));
    const isVrm0 = Boolean(gltf.parser?.json?.extensions?.VRM && !gltf.parser?.json?.extensions?.VRMC_vrm);
    return buildAvatarRig({ model: gltf.scene, label, isVrm0, clips: gltf.animations ?? [] });
  }
  if (source && typeof source === 'object') {
    const name = source.name || label;
    if (source.kind === 'zip' && source.buffer) {
      const files = await extractZip(source.buffer);
      const entry = pickPrimaryModel(files);
      if (!entry) throw new Error('ZIP 压缩包内未找到 .pmx / .pmd / .glb / .vrm 模型');
      return loadFromBundle(files, entry.path, name || stripExt(entry.path));
    }
    if (source.kind === 'bundle' && Array.isArray(source.files)) {
      return loadFromBundle(source.files, source.entryPath, name, source.vmdPath ?? null);
    }
    if (source.buffer instanceof ArrayBuffer) {
      return loadCustomAvatar(source.buffer, name, options);
    }
  }
  throw new Error('不支持的模型输入格式');
}
