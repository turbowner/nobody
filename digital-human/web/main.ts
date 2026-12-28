/** 数字人页面：载入人头，每帧按 window.frame 取表情。录制时由 render.mjs 一帧一帧地推。 */
import * as LAM from 'gaussian-splat-renderer-for-lam';
import { headControl } from './head.ts';
import { fitMouth, type FaceData } from './mouth.ts';

const w = window as any, q = new URLSearchParams(location.search), face = q.get('face') ?? 'default', bg = q.get('bg') ?? 'c9cacd';
w.frame = 0; w.track = { names: [], frames: [[]], head: [[0, 0, 0]] };

async function start(): Promise<void> {
  let update: ((e: Record<string, number>) => void) | null = null, turn: ((pose: number[]) => void) | null = null;
  const expression = (): Record<string, number> => {
    const { names, frames, head } = w.track, i = Math.max(0, Math.min(w.frame, frames.length - 1)), f = frames[i], e: Record<string, number> = {};
    turn?.(head[i]);
    names.forEach((n: string, k: number) => { e[n] = f[k]; }); update?.(e); return e;
  };
  const r = await (LAM as any).GaussianSplatRenderer.getInstance(document.getElementById('stage'), `/faces/${face}.zip`, { getChatState: () => 'Responding', getExpressionData: expression, backgroundColor: `0x${bg}`, alpha: 1 });
  r.motioncfg = null; // 它会把下巴再放大 1.2 倍，牙齿和嘴唇就错开了
  turn = headControl(r);
  const data: FaceData = await (await fetch(`/faces/${face}.json`)).json(); update = fitMouth(r.viewer, data);
  w.view = (fov: number, drop: number) => { const { camera: c, controls } = r.viewer, y = c.position.y - drop; c.fov = fov; c.updateProjectionMatrix(); controls?.target.set(0, y, 0); controls?.update?.(); c.lookAt(0, y, 0); };
  w.ready = true;
}
start().catch((e) => { w.failed = String(e?.stack ?? e); });
