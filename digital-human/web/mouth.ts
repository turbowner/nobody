/** 给 LAM 人头装上口腔和眼皮衬底。LAM 自己没有牙齿和舌头，皮肤又是半透明的点，所以靠几层看不见的遮挡来保证前后关系。 */
import * as T from 'three';
import { DIL0, dilAg } from '../../src/agiz/dil.ts';
import { agizKur } from '../../src/agiz/kur.ts';

export interface FaceData {
  /** 上下唇相接的点（米） */ yer: number[]; /** jawOpen = 1 时下巴转的角度和转轴 [y, z] */ aci: number; mer: number[];
  /** 嘴周围的皮肤三角（嘴缝除外） */ ucgen: number[]; /** 眼皮三角、每点颜色和贴合皮肤的位移 */ kapak: number[]; renk: number[]; ofs: number[];
}

const TEETH = { tohum: 77, yas: 27, erkek: 1 }; // yas：牙齿的年龄
const COLOR: Record<number, number[]> = { 0: [.86, .82, .74], 1: [.62, .30, .29], 2: [.45, .20, .19], 3: [.62, .29, .29], 4: [.40, .17, .16], 5: [.05, .02, .02] };
const ease = (a: number, b: number, x: number): number => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const LID_GAP = .0022;

/** 一块口腔网格：原项目每点 16 个数（毫米位置、随下巴的份量、法线、种类、……、离邻牙的距离）。 */
function part(v: ArrayLike<number>, index: ArrayLike<number>, tongue: boolean, lip: number[]) {
  const n = v.length / 16, base = new Float32Array(3 * n), color = new Float32Array(3 * n), follow = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const k = 16 * i, x = v[k], y = v[k + 1], z = v[k + 2], jaw = v[k + 3], kind = tongue ? 3 : Math.round(v[k + 7]), tooth = kind === 0;
    base.set([x * .95e-3 + lip[0], (y + 55 - 4 * jaw) * 1e-3 + lip[1], (z - 3.2) * 1e-3], 3 * i); follow[i] = jaw;
    const facing = Math.max(0, .93 * v[k + 6] + .3 * v[k + 5] + .15 * v[k + 4]), light = tooth ? .38 + .62 * facing ** 1.5 : .3 + .7 * facing;
    let shade = light * (.2 + .8 * ease(44, 88, z)) * (1 - (tooth ? .85 : .5) * ease(13, tooth ? 21 : 27, Math.abs(x))), c = COLOR[kind] ?? COLOR[1];
    if (tooth) { // 后牙在脸颊的影子里；越靠牙龈越黄，牙缝和嘴唇下面偏暗
      const upper = jaw < .5, root = upper ? ease(-50, -44, y) : ease(-60, -66, y); c = [c[0] - .05 * root, c[1] - .1 * root, c[2] - .16 * root];
      shade *= .92 * (.8 + .2 * ease(0, .8, v[k + 15])) * (upper ? 1 - .45 * ease(-57.5, -50.5, y) : 1 - .15 * ease(-58, -53.5, y));
    }
    for (let a = 0; a < 3; a++) color[3 * i + a] = (c[a] * shade) ** 2.2;
  }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(base.slice(), 3)); g.setAttribute('color', new T.BufferAttribute(color, 3)); g.setIndex(new T.BufferAttribute(Uint32Array.from(index), 1));
  const mesh = new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide })); mesh.frustumCulled = false; mesh.matrixAutoUpdate = false; mesh.renderOrder = 2;
  return { mesh, base, follow };
}

/** 口腔底：垫在舌头和下排牙之间，跟着下巴动。原来的模型在舌头两侧有缝，张大嘴时会往下看到下巴里侧的皮肤，像一小块白碎片。 */
function floor(lip: number[]) {
  const xs = [-25, -12, 0, 12, 25], zs = [14, 34, 54, 76], base: number[] = [], color: number[] = [], index: number[] = []; // 毫米
  for (const z of zs) for (const x of xs) { base.push(x * 1e-3 + lip[0], -16e-3 + lip[1], z * 1e-3); const a = .1 + .9 * ease(20, 76, z); for (const c of [.22, .08, .075]) color.push((c * a) ** 2.2); }
  for (let i = 0; i < zs.length - 1; i++) for (let j = 0; j < xs.length - 1; j++) { const p = i * xs.length + j, q = p + xs.length; index.push(p, q, p + 1, q, q + 1, p + 1); }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(base, 3)); g.setAttribute('color', new T.Float32BufferAttribute(color, 3)); g.setIndex(index);
  const mesh = new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide })); mesh.frustumCulled = false; mesh.matrixAutoUpdate = false; mesh.renderOrder = 2;
  return { mesh, base: Float32Array.from(base), follow: new Float32Array(base.length / 3).fill(1) };
}

/** 装好后返回每帧要调的函数，参数是这一帧的表情。 */
export function fitMouth(viewer: any, d: FaceData): (e: Record<string, number>) => void {
  const skin = viewer.skinModel, scene = viewer.threeScene, mouth = agizKur(TEETH), tongue = dilAg({ ...DIL0, cek: .7 }, { olcek: mouth.k.olcek, altKenar: mouth.k.altKenar });
  const parts = [part(mouth.kose, mouth.ucgen, false, d.yer), part(tongue.v.slice(), tongue.u.slice(), true, d.yer), floor(d.yer)]; for (const p of parts) scene.add(p.mesh);
  const names = Object.entries(skin.morphTargetDictionary as Record<string, number>);
  /** 跟着表情变形的皮肤副本 */
  const copy = (geometry: any, triangles: number[], material: T.Material, order: number): any => {
    geometry.setIndex(new T.BufferAttribute(Uint32Array.from(triangles), 1)); const m = new skin.constructor(geometry, material); m.bind(skin.skeleton, skin.bindMatrix); m.morphTargetInfluences = new Array(names.length).fill(0);
    m.frustumCulled = false; m.matrixAutoUpdate = false; m.renderOrder = order; scene.add(m); return m;
  };
  // 1 先画看不见的皮肤，牙齿只能从嘴缝露出来；2 画牙；3 把皮肤处的深度抹掉，免得皮肤自己的点缺一块
  const block = new T.MeshBasicMaterial({ side: T.DoubleSide, colorWrite: false }), erase = new T.MeshBasicMaterial({ side: T.DoubleSide, colorWrite: false, depthFunc: T.AlwaysDepth });
  erase.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace('#include <dithering_fragment>', '#include <dithering_fragment>\n gl_FragDepth = 1.0;'); }; erase.customProgramCacheKey = () => 'erase';
  const skins = [copy(skin.geometry.clone(), d.ucgen, block, 1), copy(skin.geometry.clone(), d.ucgen, erase, 3)];
  // 4 眼皮后面垫一层同肤色的底，闭眼时眼珠不会透出来
  const g = skin.geometry.clone(), p = g.getAttribute('position').clone(); for (let i = 0; i < p.count; i++) p.setXYZ(i, p.getX(i) + d.ofs[3 * i], p.getY(i) + d.ofs[3 * i + 1], p.getZ(i) + d.ofs[3 * i + 2] - LID_GAP);
  g.setAttribute('position', p); g.setAttribute('color', new T.BufferAttribute(Float32Array.from(d.renk, (v) => v ** 2.2), 3)); const lids = copy(g, d.kapak, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide }), 4); skins.push(lids);

  const head = skin.skeleton.bones.findIndex((b: any) => b.name === 'head'), m4 = new T.Matrix4(), t4 = new T.Matrix4(); let last = -1;
  return (e) => {
    lids.visible = (e.eyeBlinkLeft ?? 0) > .45; for (const m of skins) { for (const [n, i] of names) m.morphTargetInfluences[i] = Math.max(0, Math.min(1, e[n] ?? 0)); m.matrix.copy(skin.matrixWorld); m.matrixWorldNeedsUpdate = true; }
    m4.fromArray(skin.skeleton.bones[head].matrixWorld.elements).multiply(t4.fromArray(skin.skeleton.boneInverses[head].elements)).multiply(t4.fromArray(skin.bindMatrix.elements));
    const jaw = e.jawOpen ?? 0, c = Math.cos(d.aci * jaw), s = Math.sin(d.aci * jaw);
    for (const { mesh, base, follow } of parts) {
      mesh.matrix.copy(m4); mesh.matrixWorldNeedsUpdate = true; if (Math.abs(jaw - last) < 1e-5) continue;
      const a = mesh.geometry.getAttribute('position') as T.BufferAttribute, x = a.array as Float32Array;
      for (let i = 0; i < follow.length; i++) { const f = follow[i]; if (!f) continue; const k = 3 * i, y = base[k + 1] - d.mer[0], z = base[k + 2] - d.mer[1]; x[k + 1] = base[k + 1] + f * (c * y - s * z - y); x[k + 2] = base[k + 2] + f * (s * y + c * z - z); }
      a.needsUpdate = true;
    }
    last = jaw;
  };
}
