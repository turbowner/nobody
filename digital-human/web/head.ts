/** 头部动作：关掉渲染库自带的循环晃动，按 [低头, 左右转, 歪头]（度）把转动分给脖子和头。 */
import * as T from 'three';

/** 从下往上，每节骨头分到的份量（累计） */
const SHARE: [string, number][] = [['neckLower', .2], ['neckUpper', .5], ['head', 1]];
const RAD = Math.PI / 180;

export function headControl(r: any): (pose: number[]) => void {
  r.mixer.stopAllAction(); r.mixer.update = () => {}; const skeleton = r.viewer.skinModel.skeleton; r.viewer.avatarMesh.updateMatrixWorld(true);
  const world = (b: any): T.Quaternion => { const p = new T.Vector3(), q = new T.Quaternion(), s = new T.Vector3(); new T.Matrix4().fromArray(b.matrixWorld.elements).decompose(p, q, s); return q; };
  const joints = SHARE.map(([name, share]) => { const bone = skeleton.bones.find((b: any) => b.name === name); return { bone, share, rest: world(bone), parent: world(bone.parent) }; });
  return ([down, turn, tilt]) => {
    let before = new T.Quaternion(); // 上一节已经转过的量
    for (const { bone, share, rest, parent } of joints) {
      const total = new T.Quaternion().setFromEuler(new T.Euler(down * RAD * share, turn * RAD * share, -tilt * RAD * share, 'YXZ'));
      const q = before.clone().multiply(parent).invert().multiply(total).multiply(rest); bone.quaternion.set(q.x, q.y, q.z, q.w); before = total;
    }
  };
}
