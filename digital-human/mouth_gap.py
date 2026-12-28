"""用人头自己的三维数据，算每一帧嘴唇张开多少毫米、嘴宽变化多少，拿来检查口型。"""
import json
import struct
import zipfile

import numpy as np

TYPES = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}
WIDTH = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}


class Mouth:
    def __init__(self, face_zip, face_json):
        z = zipfile.ZipFile(face_zip)
        glb = z.read(next(n for n in z.namelist() if n.endswith("skin.glb") and "__MACOSX" not in n))
        size = struct.unpack("<I", glb[12:16])[0]
        self.j, self.b = json.loads(glb[20:20 + size]), glb[28 + size:]
        mesh = self.j["meshes"][0]
        prim, names = mesh["primitives"][0], mesh["extras"]["targetNames"]
        P = self._read(prim["attributes"]["POSITION"])
        self.morph = {n: self._read(t["POSITION"]) for n, t in zip(names, prim["targets"])}
        jaw, lip = self.morph["jawOpen"][:, 1], np.array(json.loads(open(face_json, encoding="utf8").read())["yer"])
        near = (abs(P[:, 0]) < .003) & (abs(P[:, 1] - lip[1]) < .009) & (P[:, 2] > lip[2] - .0025)
        self.up, self.low = np.where(near & (jaw > -.008))[0], np.where(near & (jaw < -.03))[0]
        side = (abs(P[:, 1] - lip[1]) < .004) & (P[:, 2] > .05) & (jaw > -.03) & (jaw < -.008)
        self.left, self.right = [np.where(side & (abs(P[:, 0] - x) < .004))[0] for x in (.024, -.024)]
        self.P = P

    def _view(self, view, offset, kind, count, width):
        v = self.j["bufferViews"][view]
        return np.frombuffer(self.b, kind, count * width, v.get("byteOffset", 0) + offset).reshape(-1, width)

    def _read(self, i):
        a = self.j["accessors"][i]
        kind, w = TYPES[a["componentType"]], WIDTH[a["type"]]
        x = self._view(a["bufferView"], a.get("byteOffset", 0), kind, a["count"], w).copy() if "bufferView" in a \
            else np.zeros((a["count"], w), kind)
        if s := a.get("sparse"):
            at = self._view(s["indices"]["bufferView"], s["indices"].get("byteOffset", 0),
                            TYPES[s["indices"]["componentType"]], s["count"], 1)[:, 0]
            x[at] = self._view(s["values"]["bufferView"], s["values"].get("byteOffset", 0), kind, s["count"], w)
        return x

    def measure(self, names, frames):
        """→ (唇缝毫米, 嘴宽变化毫米)，以静止闭嘴为 0。"""
        F = np.asarray(frames, float)

        def move(ix, axis):
            return sum(F[:, [k]] * self.morph[n][ix, axis] for k, n in enumerate(names) if n in self.morph)

        gap = (self.P[self.up, 1] + move(self.up, 1)).min(1) - (self.P[self.low, 1] + move(self.low, 1)).max(1)
        rest = self.P[self.up, 1].min() - self.P[self.low, 1].max()
        width = move(self.left, 0).mean(1) - move(self.right, 0).mean(1)
        return (gap - rest) * 1e3, width * 1e3
