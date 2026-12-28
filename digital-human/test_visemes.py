"""口型规则的检查：开口按人头的实际毫米数算，不看相对数值。运行：.venv\\Scripts\\python -m pytest -q"""
from pathlib import Path

import numpy as np
import pytest

import moods
import visemes
from mouth_gap import Mouth

FACE = Path(__file__).parent / "faces/default"
needs_face = pytest.mark.skipif(not FACE.with_suffix(".zip").exists(), reason="没有人头文件")


def syllables(text, start=.3, each=.18, pause_after="，", pause=.4):
    words, t = [], start
    for c in text:
        if c == pause_after:
            t += pause
            continue
        words.append((c, t, t + each))
        t += each
    return words, t


def fake_voice(units, late, length, sr=16000):
    """按每个音该有的响度合成一段“人声”，late(时刻) 是声音比时间表晚多少秒。"""
    t = np.arange(int(length * sr)) / sr
    loud = np.zeros(len(t))
    for s, e, _, keys in units:
        d = late(s)
        w = (t >= s + d) & (t < e + d)
        level = [max(.02, visemes.LOUDNESS[c]) for _, c in keys]
        loud[w] = np.interp(t[w] - d, [k for k, _ in keys], level)
    noise = np.random.default_rng(0).standard_normal(len(t)) * .001
    return .3 * loud * np.sign(np.sin(2 * np.pi * 140 * t)) + noise


def shape(units):
    return "".join(c for u in units for _, c in u[3])


def test_pinyin_follows_context():
    assert shape(visemes.to_units([("银", 0, .2), ("行", .2, .4)])).endswith("GaG")      # háng
    assert shape(visemes.to_units([("行", 0, .2), ("走", .2, .4)])).startswith("SiG")    # xíng


def test_mixed_text_all_speaks():
    units = visemes.to_units([("AI", 0, .03), ("涨了", .3, .6), ("80%", .6, 1.), ("iPhone,", 1., 1.4), ("，", 1.4, 1.5)])
    assert [u[2] for u in units] == ["AI", "涨", "了", "八", "零", "iPhone"]
    assert all(u[3] for u in units)
    assert units[0][1] > .2  # 时间过短的缩写要延长


@needs_face
def test_openings_in_millimetres():
    words, end = syllables("爸妈怕，机器去，打开手")
    units = visemes.to_units(words)
    track, report = visemes.build(units, fake_voice(units, lambda s: 0, end + .3))
    gap, _ = Mouth(FACE.with_suffix(".zip"), FACE.with_suffix(".json")).measure(track["names"], track["frames"])
    peak = {c: gap[int(a * 30):int(b * 30) + 1].max() for c, a, b in report["chars"]}
    for t in report["closures"]:
        assert gap[round(t * 30) - 1:round(t * 30) + 2].min() < .4, f"{t:.2f} 秒没闭嘴"
    assert all(7 < peak[c] < 15 for c in "爸妈怕打"), peak
    assert all(peak[c] < 6 for c in "机器去"), peak      # 牙齿几乎合着的音，不能张着嘴
    assert gap[:6].max() < .8 and gap[-3:].max() < .8, "开口前、说完后要闭嘴"


def test_offset_changes_along_long_audio():
    """拼接的长配音：前半段声音晚 40 毫秒，后半段早 60 毫秒，两段都要对上。"""
    words, end = syllables("今天我们来聊一个大家都关心的话，" * 2 + "如果你也觉得有用就点个关注吧，" * 2)
    units = visemes.to_units(words)
    middle = units[30][0] - .2  # 第三句开头
    pcm = fake_voice(units, lambda s: .04 if s < middle else -.06, end + .5)
    found, corr = visemes.timing_offsets(units, *visemes.voice(pcm))
    truth = np.array([.04 if u[0] < middle else -.06 for u in units])
    assert corr > .5
    assert np.abs(found - truth).max() <= .025, (found * 1000).round()


def test_unrelated_words_are_not_shifted():
    words, end = syllables("今天我们来聊一个大家都关心的话题")
    noise = np.random.default_rng(1).standard_normal(int((end + .5) * 16000)) * .1
    found, corr = visemes.timing_offsets(visemes.to_units(words), *visemes.voice(noise))
    assert corr < .25 and not found.any()


def test_head_moves_like_a_speaker():
    """头的幅度和快慢在真人演讲的范围里，开头结尾回正。"""
    words, end = syllables("今天我们来聊一个大家都关心的话，如果你也觉得有用就点个关注吧，" * 3)
    units = visemes.to_units(words)
    track, _ = visemes.build(units, fake_voice(units, lambda s: 0, end + .5))
    head = np.array(track["head"])
    speed = np.linalg.norm(np.diff(head, axis=0), axis=1) * track["fps"]
    assert np.abs(head).max() < 6 and .4 < head[:, 1].std() < 3
    assert 1 < np.median(speed) < 8 and speed.max() < 45
    assert np.abs(head[0]).max() < 1 and np.abs(head[-1]).max() < 1.5


@needs_face
def test_mouth_closes_between_syllables():
    """字和字之间要合得下来，嘴一直半张着看起来就像没在动。"""
    words, end = syllables("大家好这是他的家")
    units = visemes.to_units(words)
    track, report = visemes.build(units, fake_voice(units, lambda s: 0, end + .3))
    gap, _ = Mouth(FACE.with_suffix(".zip"), FACE.with_suffix(".json")).measure(track["names"], track["frames"])
    a, b = int(report["chars"][0][1] * 30), int(report["chars"][-1][2] * 30)
    assert np.percentile(gap[a:b], 10) < 3 and np.percentile(gap[a:b], 90) > 7


@needs_face
@pytest.mark.parametrize("style", ["calm", "lively"])
@pytest.mark.parametrize("mood", [m for m in moods.MOODS if moods.MOODS[m][1]])
def test_moods_show_but_never_spoil_the_mouth(mood, style):
    """加了表情，脸上要看得出来，但闭嘴音照样闭紧、嘴不会被撑大。"""
    words, end = syllables("爸妈怕麻烦，不要买门票")
    units = visemes.to_units(words)
    voice, mouth = fake_voice(units, lambda s: 0, end + .3), Mouth(FACE.with_suffix(".zip"), FACE.with_suffix(".json"))
    plain, _ = visemes.build(units, voice)
    track, report = visemes.build(units, voice, [(mood, words[0][1], end)], style)
    gap, _ = mouth.measure(track["names"], track["frames"])
    before, _ = mouth.measure(plain["names"], plain["frames"])
    for t in report["closures"]:
        assert gap[round(t * 30) - 1:round(t * 30) + 2].min() < .4, f"{t:.2f} 秒没闭嘴"
    assert gap.max() < before.max() + 2
    upper = [i for i, n in enumerate(track["names"]) if n.startswith(("brow", "eyeSquint", "eyeWide", "cheek", "nose"))]
    assert np.array(track["frames"])[:, upper].max() > .15
    assert np.array(track["frames"]).max() <= 1


def test_phrases_follow_punctuation():
    words = [("半夜", 0, .3), ("发闷，", .3, .6), ("你", .8, .9), ("去", .9, 1.), ("吗？", 1., 1.2)]
    assert moods.phrases(words) == [("半夜发闷，", 0, .6), ("你去吗？", .8, 1.2)]


@needs_face
@pytest.mark.parametrize("mood", [m for m in moods.MOODS if any(k.startswith("mouth") for k in moods.MOODS[m][1])])
def test_mood_keeps_lip_corners_calm_and_round(mood):
    """连着几个闭嘴音，嘴角不能跟着抖；圆唇音在笑的时候也要收圆。"""
    words, end = syllables("怕麻烦怕麻烦，多说多做我都不服")
    units = visemes.to_units(words)
    voice, mouth = fake_voice(units, lambda s: 0, end + .3), Mouth(FACE.with_suffix(".zip"), FACE.with_suffix(".json"))
    plain, _ = visemes.build(units, voice)
    track, report = visemes.build(units, voice, [(mood, words[0][1], end)], "lively")
    for corner in ("mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight"):
        if corner in track["names"]:
            x = np.array(track["frames"])[:, track["names"].index(corner)]
            if corner in plain["names"]:
                x = x - np.array(plain["frames"])[:, plain["names"].index(corner)]
            six = [round(t * 30) for t in report["closures"][:4]]
            assert np.abs(np.diff(x)).max() < .09, f"{corner} 一帧跳了 {np.abs(np.diff(x)).max():.2f}"
            assert np.ptp(x[six[1]:six[3]]) < .08, f"{corner} 在闭嘴音之间来回动"
    _, width = mouth.measure(track["names"], track["frames"])
    for c, a, b in report["chars"]:
        if c in "多我":
            assert width[int(a * 30):int(b * 30) + 1].min() < -3, f"“{c}”没有收圆"


@needs_face
def test_no_holes_or_white_specks_in_the_mouth(tmp_path):
    """真的渲染一遍：任何表情配任何开口，嘴里不能透出背景（用纯绿检查），嘴角的暗处也不能有白碎片。"""
    import json
    import subprocess
    root = Path(__file__).parent
    jaws, rows = (.05, .15, .30, .40), []
    for g in ("calm", "lively"):
        for m in moods.MOODS:
            face, _ = moods.layer([(m, 1., 2.)], np.arange(0, 3, 1 / 30), 3, g)
            for jaw in jaws:
                rows.append({"jawOpen": jaw, **{k: float(x[42]) for k, x in face.items()}})
    poses = [[0, 0, 0], [4, 5, 3], [-3, -5, -3]]
    names = sorted({k for r in rows for k in r})
    frames, head = [[r.get(n, 0) for n in names] for r in rows for _ in poses], [p for _ in rows for p in poses]
    (tmp_path / "t.json").write_text(json.dumps(dict(names=names, frames=frames, head=head, fps=30, lead=0)))
    subprocess.run(["node", str(root / "render.mjs"), str(tmp_path / "t.json"), str(tmp_path / "t.mp4"), "--size", "480x480", "--fov", "3.4", "--drop", "0.186", "--bg", "00ff00"], check=True, capture_output=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "t.mp4"), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    im = np.frombuffer(raw, np.uint8).reshape(-1, 480, 480, 3).astype(int)
    green = ((im[..., 1] > im[..., 0] + 40) & (im[..., 1] > im[..., 2] + 40)).sum((1, 2))
    assert len(im) == len(frames)
    assert green.max() < 6, f"第 {green.argmax()} 帧嘴里透出背景 {green.max()} 个点：{rows[green.argmax() // 3]}，头 {head[green.argmax()]}"
    # 看穿到后脑勺时露出的是浅肉色，不是背景色：找四个方向 14 点以内都是暗处、自己却发亮的点（中间的牙除外）
    light = im.sum(3) / 3
    for f, picture in enumerate(light):
        dark = picture < 80
        cols = np.where(dark)[1]
        if rows[f // 3]["jawOpen"] < .1 or len(cols) < 150:
            continue
        near = [np.any([np.roll(dark, s * k, axis) for k in range(1, 15)], axis=0) for axis in (0, 1) for s in (1, -1)]
        speck = (picture > 120) & np.all(near, axis=0)
        left, right = np.percentile(cols, [1, 99])
        third = (right - left) * .3
        speck[:, int(left + third):int(right - third)] = False
        assert speck.sum() < 5, f"第 {f} 帧嘴角有 {speck.sum()} 个亮点：{rows[f // 3]}，头 {head[f]}"
