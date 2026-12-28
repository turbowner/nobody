"""逐字时间 + 真实声音 → 每帧的嘴型、眨眼和眉毛（52 个标准表情数值里用到的那些）。"""
import re

import cmudict
import numpy as np
from pypinyin import Style, lazy_pinyin

import moods

FPS = 30
RATE = 120  # 内部计算的精度（每秒点数）

# 每个音的嘴型。jaw 是下巴张开量（1 ≈ 38 毫米），其余是各块嘴唇的用力。
# 改这里就能调某个音；改完跑 test_visemes.py，它会按毫米检查开口。
SHAPES = {
    "a": dict(jaw=.30, low=.05, stretch=.03),            # 啊
    "A": dict(jaw=.28, low=.06, up=.03, stretch=.08),     # 安、哎
    "E": dict(jaw=.17, low=.08, up=.04, stretch=.14),     # 诶
    "e": dict(jaw=.17, low=.05, stretch=.03),             # 鹅
    "o": dict(jaw=.145, pucker=.32, funnel=.12),          # 哦
    "i": dict(jaw=.045, low=.09, up=.05, stretch=.20, smile=.12),  # 衣
    "u": dict(jaw=.045, pucker=.48, funnel=.09),          # 乌
    "v": dict(jaw=.03, pucker=.48, funnel=.11),           # 鱼
    "r": dict(jaw=.11, pucker=.18, funnel=.06),           # 儿
    "S": dict(jaw=0., low=.05, up=.03, stretch=.10),      # z c s j q x：牙几乎合着
    "H": dict(jaw=0., low=.04, up=.03, pucker=.18, funnel=.09),  # zh ch sh r
    "D": dict(jaw=.012, low=.03),                         # d t n l
    "G": dict(jaw=.03, low=.02),                          # g k h
    "M": dict(jaw=0.),                                    # b p m：闭嘴
    "F": dict(jaw=.012, up=.03),                           # f：咬下唇
    "X": dict(jaw=.004),                                  # 停顿
}
JAW_PULL = 1.5  # 辅音把下巴拉回去的力度：越大，字和字之间合得越清楚
CHANNELS = ["jaw", "low", "up", "stretch", "smile", "pucker", "funnel"]
EYE_DEGREES = 30.  # 眼睛表情数值为 1 时转过的角度
VOWELS = set("aAEeoiuvr")

INITIALS = {"b": "M", "p": "M", "m": "M", "f": "F", "d": "D", "t": "D", "n": "D", "l": "D", "g": "G", "k": "G", "h": "G",
            "j": "S", "q": "S", "x": "S", "z": "S", "c": "S", "s": "S", "zh": "H", "ch": "H", "sh": "H", "r": "H"}
FINALS = {"a": "a", "ai": "Ai", "ao": "ao", "an": "AD", "ang": "aG", "o": "o", "ou": "ou", "ong": "uG", "e": "e", "ei": "Ei",
          "en": "eD", "eng": "eG", "er": "er", "i": "i", "ia": "ia", "ie": "iE", "iao": "iao", "iou": "iou", "ian": "iED",
          "iang": "iaG", "in": "iD", "ing": "iG", "iong": "voG", "u": "u", "ua": "ua", "uo": "uo", "uai": "uAi", "uei": "uEi",
          "uan": "uAD", "uang": "uaG", "uen": "ueD", "ueng": "ueG", "v": "v", "ve": "vE", "van": "vED", "vn": "vD", "ê": "E",
          "m": "M", "n": "D", "ng": "G"}
PHONES = {"AA": "a", "AE": "A", "AH": "e", "AO": "o", "AW": "au", "AY": "ai", "EH": "E", "ER": "r", "EY": "Ei", "IH": "i",
          "IY": "i", "OW": "ou", "OY": "oi", "UH": "u", "UW": "u", "B": "M", "P": "M", "M": "M", "F": "F", "V": "F", "W": "u",
          "R": "r", "L": "D", "D": "D", "T": "D", "N": "D", "TH": "D", "DH": "D", "S": "S", "Z": "S", "SH": "H", "ZH": "H",
          "CH": "H", "JH": "H", "K": "G", "G": "G", "NG": "G", "HH": "G", "Y": "i"}
LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", (
    "EY1|B IY1|S IY1|D IY1|IY1|EH1 F|JH IY1|EY1 CH|AY1|JH EY1|K EY1|EH1 L|EH1 M|EH1 N|OW1|P IY1|K Y UW1|AA1 R|EH1 S|T IY1|"
    "Y UW1|V IY1|D AH1 B AH0 L Y UW0|EH1 K S|W AY1|Z IY1").split("|")))
DIGITS = "零一二三四五六七八九"
_dict = None


def _hanzi(s, e, pinyin):
    """一个汉字 → [(时刻, 音)]。声母占开头一小段，韵母平分剩下的时间。"""
    initial, final = pinyin
    d, t0, out = e - s, s, []
    shape = FINALS.get(final, "e")
    if final == "i" and initial in ("zh", "ch", "sh", "r"):
        shape = "H"
    if final == "i" and initial in ("z", "c", "s"):
        shape = "S"
    if initial:
        out.append((s + .012, INITIALS[initial]))
        t0 = s + min(.07, .35 * d)
    return out + [(t0 + (e - t0) * (i + .5) / len(shape), c) for i, c in enumerate(shape)]


def _english(s, e, word):
    """一个英文词（或缩写）→ [(时刻, 音)]，元音分得久一些。"""
    global _dict
    _dict = _dict or cmudict.dict()
    phones = []
    for part in re.split(r"[^a-z']+", word.lower()):
        if part:
            known = _dict.get(part) if not (word.isupper() and len(part) <= 4) else None
            phones += known[0] if known else [p for c in part if c in LETTERS for p in LETTERS[c].split()]
    weight = [(1.9 if len(PHONES[re.sub(r"\d", "", p)]) > 1 else 1.5) if p[-1].isdigit() else .8 for p in phones]
    out, t = [], s
    for p, w in zip(phones, weight):
        d, shape = (e - s) * w / sum(weight), PHONES[re.sub(r"\d", "", p)]
        out += [(t + d * (i + .5) / len(shape), c) for i, c in enumerate(shape)]
        t += d
    return out


def to_units(words):
    """[(词, 开始, 结束)] → [(开始, 结束, 显示文字, [(时刻, 音)])]，中英文混排、数字都拆开。"""
    # 有的配音给英文缩写的结束时间过早（只剩 0.03 秒）：延到下一个词开始前
    fixed = []
    for i, (w, s, e) in enumerate(words):
        need = .07 * max(1, len(re.findall(r"[A-Za-z]", w)))
        if re.search(r"[A-Za-z]", w) and e - s < need:
            e = max(e, min(s + 1.6 * need, words[i + 1][1] - .02 if i + 1 < len(words) else s + 1.6 * need))
        fixed.append((w, s, e))
    # 拼音要看上下文（多音字），所以整句一起查
    pieces = []
    for w, s, e in fixed:
        text = re.sub(r"\d", lambda m: DIGITS[int(m.group())], w) if not re.search(r"[A-Za-z]", w) else w
        parts = re.findall(r"[\u4e00-\u9fff]|[A-Za-z][A-Za-z'\-]*", text)
        size = [1 if len(p) == 1 and not p.isascii() else max(1, len(p) / 2.5) for p in parts]
        t = s
        for p, z in zip(parts, size):
            d = (e - s) * z / sum(size)
            pieces.append((p, t, t + d))
            t += d
    han = "".join(p if not p.isascii() else "，" for p, _, _ in pieces)
    ini = lazy_pinyin(han, style=Style.INITIALS, strict=True, errors=list)
    fin = lazy_pinyin(han, style=Style.FINALS, strict=True, errors=list)
    return [(s, e, p, _english(s, e, p) if p.isascii() else _hanzi(s, e, (ini[i], fin[i].replace("ü", "v"))))
            for i, (p, s, e) in enumerate(pieces)]


def _smooth(x, sigma):
    r = int(4 * sigma + 1)
    k = np.exp(-.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    return np.convolve(np.pad(x, r, mode="edge"), k / k.sum(), mode="valid")


def voice(pcm, sr=16000):
    """人声响度曲线（分贝，每秒 200 点）。"""
    n = len(pcm) // 80
    padded = np.pad(pcm, (200, 400))
    spec = np.abs(np.fft.rfft(np.stack([padded[k * 80:k * 80 + 400] * np.hanning(400) for k in range(n)]), axis=1)) ** 2
    f = np.fft.rfftfreq(400, 1 / sr)
    v = _smooth(10 * np.log10(spec[:, (f > 250) & (f < 3200)].sum(1) + 1e-6), 2.)
    return np.arange(n) / 200, np.clip(v, np.percentile(v, 15), None)


# 各个音有多响，用来和真实声音对位
LOUDNESS = dict(a=1, A=.95, E=.8, e=.75, o=.85, r=.6, i=.5, u=.4, v=.4, G=.2, D=.25, S=-.1, H=0, M=0, F=-.1)


def timing_offsets(units, t, v):
    """每个字的时间表比声音早多少秒 → (数组, 平均吻合度)。

    拼接的长配音每过一段会再偏约 50 毫秒，所以按停顿分句、逐句对位；相邻两句只在证据足够时才允许不同。
    """
    keys = sorted(k for u in units for k in u[3])
    expect = np.interp(t, [k[0] for k in keys], [LOUDNESS[k[1]] for k in keys])
    groups, first = [], 0
    for i in range(1, len(units) + 1):
        if i == len(units) or units[i][0] - units[i - 1][1] > .15:
            if i < len(units):
                expect[(t > units[i - 1][1] + .02) & (t < units[i][0] - .02)] = -.6
            groups.append((first, i))
            first = i
    expect[(t < units[0][0] - .02) | (t > units[-1][1] + .02)] = -.6
    lags = np.arange(-50, 51)  # 每格 5 毫秒
    fit = np.zeros((len(groups), len(lags)))
    for g, (i, j) in enumerate(groups):
        at = np.where((t > units[i][0] - .25) & (t < units[j - 1][1] + .25))[0]
        for n, k in enumerate(lags):
            m = at[(at + k >= 0) & (at + k < len(t))]
            fit[g, n] = np.corrcoef(expect[m], v[m + k])[0, 1] if len(m) > 30 else 0
    weight = np.array([units[j - 1][1] - units[i][0] for i, j in groups])[:, None]
    gain = np.nan_to_num(fit) * np.minimum(weight, 4) - .0004 * np.abs(lags)
    change = .03 * np.abs(lags[:, None] - lags[None])
    best, back = gain[0], []
    for g in gain[1:]:
        total = best[:, None] - change
        back.append(total.argmax(0))
        best = total.max(0) + g
    path = [int(best.argmax())]
    for b in reversed(back):
        path.append(int(b[path[-1]]))
    path.reverse()
    out = np.zeros(len(units))
    for (i, j), n in zip(groups, path):
        out[i:j] = lags[n] / 200
    corr = float(np.average([fit[g, n] for g, n in enumerate(path)], weights=weight[:, 0]))
    return (out, corr) if corr > .25 else (np.zeros(len(units)), corr)


def build(units, pcm, marks=(), style="none", lead=.5, tail=.35, seed=7):
    """返回 (每帧表情, 报告)。marks：[(语气, 开始, 结束)]；lead / tail：开口前、说完后留的秒数。"""
    t, v = voice(pcm)
    shifts, corr = timing_offsets(units, t, v)
    marks = [(m, s + (d := shifts[min(np.searchsorted([u[0] for u in units], s - .01), len(units) - 1)]), e + d) for m, s, e in marks]
    units = [(s + d, e + d, p, [(k + d, c) for k, c in ks]) for (s, e, p, ks), d in zip(units, shifts)]
    loud = np.median(v[v > np.percentile(v, 40)])
    keys = []
    for s, e, _, ks in units:
        w = (t >= s) & (t <= e)
        gain = np.clip(1 + .03 * (v[w].max() - loud), .85, 1.12) if w.any() else 1
        keys += [(k, c, gain) for k, c in ks]
    keys.sort()
    dur = lead + len(pcm) / 16000 + tail
    n = int(round(dur * RATE))
    tt = np.arange(n) / RATE - lead + .02  # 嘴略先于声音
    P = {}
    for ch in CHANNELS:
        num, den = np.full(n, .012 * SHAPES["X"].get(ch, 0)), np.full(n, .012)
        for t0, c, g in keys:
            if c in VOWELS:
                a = 1.
            elif c == "M":
                a = 1. if ch == "jaw" else .12   # 闭嘴音不改圆唇，嘴型提前带过去
            else:
                a = {"jaw": JAW_PULL, "low": 1., "up": 1., "pucker": .35, "funnel": .35}.get(ch, .5) if c != "H" else 1.
            w = slice(*np.searchsorted(tt, (t0 - .4, t0 + .4)))  # 远处影响为零，长配音也算得快
            d = a * np.exp(-(np.abs(tt[w] - t0) / (.044 if c in VOWELS else .034)) ** 1.6)
            num[w] += d * SHAPES[c].get(ch, 0) * (g if ch == "jaw" else 1)
            den[w] += d
        P[ch] = num / den
    close, bite = np.zeros(n), np.zeros(n)
    for t0, c, _ in keys:
        if c == "M":
            close = np.maximum(close, np.exp(-((tt - t0 + .004) / .046) ** 4))
        if c == "F":
            bite = np.maximum(bite, np.exp(-((tt - t0) / .038) ** 4))
    for ch, z in dict(jaw=1, low=1, up=1, stretch=.4, smile=0, pucker=.6, funnel=1).items():
        P[ch] = P[ch] * (1 - z * np.maximum(close, bite)) + SHAPES["F"].get(ch, 0) * bite
    P = {k: _smooth(x, RATE * .010) for k, x in P.items()}
    P["shut"] = _smooth(.04 * close, 1.7)
    P["press"], P["roll"] = _smooth(.22 * close, 1.7), _smooth(.10 * close + .5 * bite, 1.7)
    head, accents = _head(units, tt, t, v, seed)
    blink, brow = _face(units, tt, dur - lead, seed)
    mood, lean = moods.layer(marks, tt, units[-1][1], style, seed)
    if mood:
        head, brow = head + lean, .35 * brow + .07 * moods.STYLES[style] * sum(_move(tt, a - .16, .16) - _move(tt, a + .08, .4) for a in accents)
    idx = np.round(np.arange(0, dur, 1 / FPS) * RATE).astype(int)
    idx = idx[idx < n]
    out = {"jawOpen": P["jaw"], "mouthPucker": P["pucker"], "mouthFunnel": P["funnel"], "mouthClose": P["shut"], "mouthRollLower": P["roll"],
           "mouthRollUpper": P["press"] * .4, "browInnerUp": brow}
    for side in ("Left", "Right"):
        out |= {f"mouthLowerDown{side}": P["low"], f"mouthUpperUp{side}": P["up"], f"mouthStretch{side}": P["stretch"],
                f"mouthSmile{side}": P["smile"] + .04, f"mouthPress{side}": P["press"], f"eyeBlink{side}": blink,
                f"browOuterUp{side}": .6 * brow}
    # 表情牵动嘴角时：圆唇音要让位（不然“多”会咧着嘴），闭嘴音靠多抿一点来补，不让嘴角一松一紧地抖
    room = 1 - .85 * _smooth(np.clip(P["pucker"] / .40, 0, 1), RATE * .05)
    for k, x in mood.items():
        x = x * room if k.startswith("mouth") else x
        out[k] = out.get(k, 0) + x
        if k.startswith(("mouthSmile", "mouthFrown")):
            out["mouthClose"] = out["mouthClose"] + .02 * x * _smooth(close, 1.7)
    out |= _eyes_on_camera(head)
    names = list(out)
    frames = np.clip(np.stack([out[k][idx] for k in names], 1), 0, 1)
    return dict(names=names, frames=frames.round(4).tolist(), head=head[idx].round(3).tolist(), lead=lead, fps=FPS), dict(
        shifts=shifts.tolist(), corr=corr, closures=[t0 + lead for t0, c, _ in keys if c == "M"],
        chars=[(p, s + lead, e + lead) for s, e, p, _ in units])


def _move(tt, at, dur):
    """0 → 1 的平滑过渡，起止都不突兀。"""
    u = np.clip((tt - at) / dur, 0, 1)
    return u ** 3 * (10 - 15 * u + 6 * u * u)


def _head(units, tt, t, v, seed):
    """头部 [低头, 左右转, 歪头]（度），跟着这段话走：每句换一个小姿势，重音处轻点一下，停顿时回正。

    幅度按真人演讲的动作数据定：上下约 1.3 度、左右约 2 度，转动每秒 3–6 度。
    """
    rng = np.random.default_rng(seed + 1)
    pose, now = np.zeros((len(tt), 3)), np.zeros(3)
    phrases, first = [], 0
    for i in range(1, len(units) + 1):
        if i == len(units) or units[i][0] - units[i - 1][1] > .15:
            phrases.append((units[first][0], units[i - 1][1]))
            first = i
    side = rng.choice([-1, 1])
    for s, e in phrases:
        side = -side if rng.random() < .7 else side
        goal = np.array([rng.normal(0, .6), side * rng.uniform(1.2, 3.), side * rng.uniform(-.2, .9)])
        dur = rng.uniform(.6, .95)
        pose += _move(tt, s - .12, dur)[:, None] * (goal - now)
        now = goal
        if e - s > 2.2:  # 长句中间再换一次
            goal = now * rng.uniform(-.4, .3) + [rng.normal(0, .5), 0, 0]
            pose += _move(tt, s + (e - s) * rng.uniform(.45, .6), rng.uniform(.8, 1.2))[:, None] * (goal - now)
            now = goal
    if phrases:
        pose += _move(tt, phrases[-1][1] - .1, .8)[:, None] * -now
    # 重音：每 0.7 秒以上取一个附近最响的字，点头的最低点落在它最响的地方
    peaks = []
    for s, e, *_ in units:
        w = (t >= s) & (t <= e)
        if w.any():
            peaks.append((v[w].max(), t[w][v[w].argmax()]))
    loud, last, picked = np.percentile([p for p, _ in peaks], 60) if peaks else 0, -9, []
    for p, at in peaks:
        rival = max((q for q, x in peaks if abs(x - at) < .35), default=p)
        if p >= rival and p >= loud and at - last > .7:
            picked.append((at, 1 + .12 * min(p - loud, 6)))
            last = at
    for at, strength in picked:
        depth = strength * rng.uniform(1.1, 2.)
        pose[:, 0] += depth * (_move(tt, at - .20, .22) - _move(tt, at + .04, rng.uniform(.4, .6)))
    for a in range(3):  # 站着不动的人也有的极轻微漂移；两头多算 3 秒再裁掉，免得边缘跳
        d = _smooth(rng.standard_normal(len(tt) + 6 * RATE), RATE * .45)[3 * RATE:-3 * RATE]
        pose[:, a] += .22 * d / (d.std() + 1e-9)
    return pose, [at for at, _ in picked]


def _eyes_on_camera(head):
    """头转开时眼睛反着转，一直看着镜头。"""
    down, turn = head[:, 0] / EYE_DEGREES, head[:, 1] / EYE_DEGREES
    out = {}
    for side, sign in (("Left", 1), ("Right", -1)):
        out[f"eyeLookIn{side}"], out[f"eyeLookOut{side}"] = np.maximum(0, sign * turn), np.maximum(0, -sign * turn)
        out[f"eyeLookUp{side}"], out[f"eyeLookDown{side}"] = np.maximum(0, down), np.maximum(0, -down)
    return out


def _face(units, tt, end, seed):
    """眨眼放在停顿处，再按 2.5–4.5 秒补；眉毛在每句开头轻抬。"""
    rng = np.random.default_rng(seed)
    gaps = [(a[1] + .06, b[0]) for a, b in zip(units, units[1:]) if b[0] - a[1] > .15]
    blinks = [-.3]
    for g, _ in gaps:
        while g - blinks[-1] > 4.8:
            blinks.append(blinks[-1] + rng.uniform(2.6, 4.2))
        if g - blinks[-1] > 1.6:
            blinks.append(g)
    while end - blinks[-1] > 4.5:
        blinks.append(blinks[-1] + rng.uniform(2.6, 4.2))
    blink = np.zeros(len(tt))
    for b in blinks:
        u = tt - b
        blink = np.maximum(blink, .95 * np.clip(np.minimum(u / .07, 1 - (u - .10) / .14), 0, 1))
    brow = np.zeros(len(tt))
    starts = [units[0][0]] + [b for _, b in gaps] if units else []
    for b in starts:
        u = np.clip(np.minimum((tt - b + .1) / .3, 1 - (tt - b - .5) / .6), 0, 1)
        brow = np.maximum(brow, rng.uniform(.18, .42) * u * u * (3 - 2 * u))
    return blink, brow
