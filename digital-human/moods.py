"""每句话配什么表情。先判断语气，再把表情按时间铺到每一帧上。"""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.request

import numpy as np

# 语气 → (给模型看的说明, 表情数值, 头部 [低头, 左右转, 歪头] 度)。实际力度再乘 STYLES。
MOODS = {
    "平静": ("平铺直叙、交代信息", {}, (0, 0, 0)),
    "担心": ("身体不舒服、处境不好、担忧、同情", dict(browInnerUp=.42, browDown=.08, eyeSquint=.08, mouthFrown=.14), (1.2, 0, 1.2)),
    "提问": ("提问、好奇、不确定", dict(browInnerUp=.35, browOuterUp=.45, eyeWide=.16), (-.8, 0, 2.2)),
    "肯定": ("强调、提醒、警告、下结论", dict(browDown=.32, eyeWide=.18, mouthPress=.05), (1.6, 0, 0)),
    "惊讶": ("意外、夸张、震惊的数字或事实", dict(browInnerUp=.55, browOuterUp=.65, eyeWide=.40), (-1.8, 0, 0)),
    "嫌弃": ("不情愿、不满、讽刺", dict(browDown=.35, eyeSquint=.28, noseSneer=.12, mouthFrown=.22), (.6, 2., -1.)),
    "调侃": ("卖关子、开玩笑、轻松", dict(browOuterUp=.40, browInnerUp=.12, cheekSquint=.30, eyeSquint=.12, mouthSmile=.34), (-.4, 1.4, 2.)),
}
STYLES = {"none": 0., "calm": 1.7, "lively": 3.4}  # 克制（像新闻主播）、生动（像朋友聊天）
LIMIT = dict(eyeWide=.85, mouthSmile=.40, mouthFrown=.24, noseSneer=.40, cheekSquint=.80, eyeSquint=.70)  # 再大就像面具
LEAN = {"调侃": dict(browOuterUp=(1.35, .55), mouthSmile=(1.2, .75)), "嫌弃": dict(noseSneer=(1.3, .6), mouthFrown=(1.15, .8))}  # 左右不对称才不像面具
ONE_SIDED = {"browInnerUp"}  # 其余数值都分左右


def phrases(words):
    """[(词, 开始, 结束)] → [(一小句文字, 开始, 结束)]，按标点和停顿断开。"""
    out, text, start = [], "", None
    for i, (w, s, e) in enumerate(words):
        start = s if start is None else start
        text += w
        last = i == len(words) - 1
        if last or re.search(r"[，。？！；：,.?!;:]$", w.strip()) or words[i + 1][1] - e > .25:
            if len(re.sub(r"\W", "", text)) < 3 and out and not last:
                continue
            out.append((text, start, e))
            text, start = "", None
    return out


HOST = "http://127.0.0.1:11434"
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 系统代理会拦住发给本机的请求


class LocalModel:
    """用的时候才开本机的 Ollama，用完关掉；本来就开着的不动它。"""

    def _up(self):
        try:
            DIRECT.open(HOST + "/api/version", timeout=2).read()
            return True
        except OSError:
            return False

    def __enter__(self):
        self.mine = None
        if self._up():
            return self
        if not shutil.which("ollama"):
            raise OSError("没装 Ollama")
        self.mine = subprocess.Popen(["ollama", "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            if self._up():
                return self
            time.sleep(.5)
        self.__exit__()
        raise OSError("Ollama 没启动起来")

    def __exit__(self, *_):
        if self.mine:
            self.mine.terminate()


def ask_model(texts, model="qwen3.5:latest", timeout=90):
    """用本机的大模型给每小句标语气。返回和 texts 一样长的列表。"""
    menu = "\n".join(f"- {k}：{v[0]}" for k, v in MOODS.items())
    body = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(texts))
    prompt = (f"下面是一段口播，按顺序分成了小句。假设你是主播，对着镜头念给观众听，给每一小句选一个最合适的语气。\n可选语气：\n{menu}\n\n"
              f"要求：看上下文；说到生病、难受、出事的场景用“担心”；日期、人名、机构这类纯交代的用“平静”；同一层意思的相邻小句用同一种语气。\n\n{body}")
    schema = dict(type="object", required=["moods"], properties=dict(moods=dict(type="array", minItems=len(texts), maxItems=len(texts), items=dict(type="string", enum=list(MOODS)))))
    req = dict(model=model, messages=[dict(role="user", content=prompt)], format=schema, stream=False, think=False, keep_alive=0, options=dict(temperature=0, num_ctx=8192))  # 用完就让出显存
    r = DIRECT.open(urllib.request.Request(HOST + "/api/chat", json.dumps(req).encode(), {"Content-Type": "application/json"}), timeout=timeout)
    moods = json.loads(json.loads(r.read())["message"]["content"])["moods"]
    if len(moods) != len(texts):
        raise ValueError(f"模型只标了 {len(moods)} 句，应该是 {len(texts)} 句")
    return moods


def _rise(tt, at, dur):
    u = np.clip((tt - at) / dur, 0, 1)
    return u ** 3 * (10 - 15 * u + 6 * u * u)


def layer(marks, tt, end, style, seed=7):
    """[(语气, 开始, 结束)] → (每个表情通道的曲线, 头部附加姿势)。表情比话早 0.2 秒到位，句中慢慢松一点。"""
    gain, rng = STYLES[style], np.random.default_rng(seed + 2)
    face, head = {}, np.zeros((len(tt), 3))
    merged = []
    for m, s, e in marks:
        if merged and merged[-1][0] == m and s - merged[-1][2] < .6:
            merged[-1][2] = e
        else:
            merged.append([m, s, e])
    for i, (m, s, e) in enumerate(merged):
        if not gain or not MOODS[m][1]:
            continue
        stop = merged[i + 1][1] - .2 if i + 1 < len(merged) else end + 1.
        up, down = rng.uniform(.32, .45), rng.uniform(.45, .65)
        hold = _rise(tt, s - .2 - up * .5, up) * (1 - _rise(tt, stop - .1, down))
        hold *= 1 - .25 * _rise(tt, s + .5, max(.8, e - s))  # 表情不会一直绷着
        power = gain * rng.uniform(.88, 1.08)
        for ch, x in MOODS[m][1].items():
            left, right = LEAN.get(m, {}).get(ch, (1, 1))
            names = [(ch, 1)] if ch in ONE_SIDED else [(ch + "Left", left), (ch + "Right", right)]
            for n, k in names:
                face[n] = face.get(n, 0) + hold * min(power * x * k, LIMIT.get(ch, 1.))
        head += hold[:, None] * (.5 + .35 * gain) * np.array(MOODS[m][2])
    return face, head
