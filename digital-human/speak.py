"""一条命令，让数字人念一段配音。

  speak 配音.mp3                    同目录有逐字时间（alignment.json / alignment_el.json）就用，没有就自动听写
  speak 配音.mp3 --start 0 --end 11  只做其中一段
  speak --text "要说的话"            先用豆包配音（联网，按量计费），再出视频
  speak 配音.mp3 --close             近景，方便看嘴
  speak 配音.mp3 --style lively      表情：calm 克制，lively 生动，none 不加

做完会逐字检查：b/p/m 有没有闭嘴、“啊”有没有张开、声音和嘴有没有对齐。
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

import moods
import visemes
from mouth_gap import Mouth

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local.json"  # 只在本机的设置，不进仓库：{"doubao": "豆包配音脚本的路径"}


def run(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def read_audio(path, start=0., end=None):
    cut = ["-t", end - start] if end else []
    raw = run("ffmpeg", "-v", "error", "-ss", start, "-i", path, *cut, "-ac", 1, "-ar", 16000, "-f", "s16le", "-", capture_output=True).stdout
    return np.frombuffer(raw, np.int16) / 32768


def load_words(path):
    """豆包和 ElevenLabs 两种逐字时间 → ([(词, 开始, 结束)], 配音总长)。"""
    d = json.loads(Path(path).read_text(encoding="utf8"))
    if "words" in d:
        return [(w["word"], w["startTime"], w["endTime"]) for w in d["words"]], (d["bodyDurationSec"], d["totalDurationSec"])
    if "segments" in d:
        return [(w["word"], w["startSec"], w["endSec"]) for s in d["segments"] for w in s["words"]], (d["totalDurationSec"],)
    raise SystemExit(f"不认识这种逐字时间文件：{path}")


def listen(path):
    """没有逐字时间时自动听写。第一次用会下载约 0.5GB 的听写模型。"""
    from faster_whisper import WhisperModel
    print("没有逐字时间，自动听写……")
    segments, info = WhisperModel("small", device="cpu", compute_type="int8").transcribe(str(path), word_timestamps=True, beam_size=5)
    words = [(w.word.strip(), w.start, w.end) for s in segments for w in s.words]
    print(f"听到的内容（{info.language}）：" + ("" if info.language == "zh" else " ").join(w for w, *_ in words))
    return words


def find_words(audio, length):
    for name in ("alignment.json", "alignment_el.json"):
        f = audio.parent / name
        if f.exists():
            words, durations = load_words(f)
            if any(abs(length - d) < 1 for d in durations):
                return words, f
    return None, None


def doubao(text, folder):
    script = json.loads(LOCAL.read_text(encoding="utf8")).get("doubao") if LOCAL.exists() else None
    if not script or not Path(script).exists():
        raise SystemExit(f"--text 要用豆包配音脚本：在 {LOCAL} 里写上 {{\"doubao\": \"脚本路径\"}}，或者直接给配音文件")
    seg = folder / "segments.json"
    seg.write_text(json.dumps([dict(id="s1", sceneId="s1", text=text, ttsText=text)], ensure_ascii=False), encoding="utf8")
    run("python", script, "--segments-file", seg, "--out-dir", folder, "--no-outro")
    return folder / "voiceover_body.mp3", folder / "alignment.json"


def sound_start(video, pcm):
    """成片里声音实际从第几秒开始（拿原配音去比对，不信设定值）。"""
    ref, x = pcm[:16000 * 20], read_audio(video)
    x = x[:len(ref) + 32000]
    n = 1 << int(np.ceil(np.log2(len(x) + len(ref))))
    c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(ref, n)), n)[:32000]
    return int(np.argmax(c)) / 16000


def output_path(a):
    """成片放哪。自动取的名字带上起止时间，重名就加编号；自己指定的名字已经有了就停下来，不悄悄盖掉。"""
    if a.out:
        if a.out.exists() and not a.force:
            raise SystemExit(f"{a.out} 已经有了。换个名字，或者加 --force 覆盖")
        return a.out
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", a.text[:16] if a.text else a.audio.stem).strip("._") or "数字人"
    if a.start or a.end:
        name += f"_{a.start:g}-{a.end:g}秒" if a.end else f"_{a.start:g}秒起"
    folder, n = ROOT.parent / "result", 1
    while (out := folder / f"{name}{f'_{n}' if n > 1 else ''}.mp4").exists():
        n += 1
    return out


def read_moods(words, given, saved, keep=True):
    """每小句的语气 → [(语气, 开始, 结束)]。

    given 或已有的 saved（可能手改过）照用，从不改写；都没有才问本机模型。keep：把模型的判断存进 saved。
    """
    parts = moods.phrases(words)
    if not given and saved.exists():
        given = saved
        print(f"沿用已有的语气文件 {saved}")
    if given:
        rows = json.loads(given.read_text(encoding="utf8"))
        if [r["text"] for r in rows] != [p[0] for p in parts]:
            raise SystemExit(f"{given} 里的台词和这段配音对不上，删掉它重新生成")
        if wrong := {r["mood"] for r in rows} - set(moods.MOODS):
            raise SystemExit(f"没有这种语气：{'、'.join(wrong)}。可以用：{'、'.join(moods.MOODS)}")
        names = [r["mood"] for r in rows]
    else:
        with moods.LocalModel():
            names = moods.ask_model([p[0] for p in parts])
        if keep:
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text("[\n" + ",\n".join("  " + json.dumps(dict(mood=m, text=p[0]), ensure_ascii=False) for m, p in zip(names, parts)) + "\n]\n", encoding="utf8")
            print(f"语气存在 {saved}，改完用 --moods 指定它再跑一次")
    print("\n".join(f"  {m}  {p[0]}" for m, p in zip(names, parts)))
    return [(m, s, e) for m, (_, s, e) in zip(names, parts)]


def check(track, report, mouth):
    """→ 有问题的地方。开口按这个人头的实际毫米数算。"""
    gap, _ = mouth.measure(track["names"], track["frames"])
    at = lambda t: int(np.clip(round(t * track["fps"]), 0, len(gap) - 1))
    bad = [f"{t:.2f} 秒：b/p/m 没闭紧，还差 {g:.1f} 毫米" for t in report["closures"] if (g := gap[max(0, at(t) - 1):at(t) + 2].min()) > .4]
    if gap.max() > 16:
        bad.append(f"{gap.argmax() / track['fps']:.2f} 秒：嘴张到 {gap.max():.1f} 毫米，像在喊")
    if report["corr"] < .25:
        bad.append(f"文字和声音只有 {report['corr']:.2f} 的吻合度：台词、逐字时间和配音可能不是同一版")
    return gap, bad


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("audio", nargs="?", type=Path, help="配音文件")
    p.add_argument("--text", help="没有配音时，要说的话")
    p.add_argument("--words", type=Path, help="逐字时间文件（默认在配音旁边找）")
    p.add_argument("--start", type=float, default=0.)
    p.add_argument("--end", type=float)
    p.add_argument("-o", "--out", type=Path, help="输出视频（默认放在 result 里）")
    p.add_argument("--force", action="store_true", help="-o 指定的文件已存在时覆盖它")
    p.add_argument("--face", default="default", help="faces 里的人头名")
    p.add_argument("--close", action="store_true", help="近景")
    p.add_argument("--size", default="1920x1080", help="画面尺寸，竖屏用 1080x1920")
    p.add_argument("--style", choices=list(moods.STYLES), default="calm", help="表情力度")
    p.add_argument("--moods", type=Path, help="手改过的语气文件")
    p.add_argument("--no-video", action="store_true", help="只算嘴型并检查，不渲染")
    a = p.parse_args()
    if bool(a.audio) == bool(a.text):
        p.error("给一个配音文件，或者用 --text 给一段话")
    out = output_path(a) if not a.no_video or a.out is None else a.out  # 先定好名字，免得配完音才发现写不了
    zip_, json_ = ROOT / f"faces/{a.face}.zip", ROOT / f"faces/{a.face}.json"
    if not zip_.exists():
        raise SystemExit(f"没有这个人头：{zip_}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if a.text:
            a.audio, a.words = doubao(a.text, tmp)
        if not a.audio.exists():
            raise SystemExit(f"找不到配音：{a.audio}")
        whole = read_audio(a.audio)
        words, source = (load_words(a.words)[0], a.words) if a.words else find_words(a.audio.resolve(), len(whole) / 16000)
        words = words or listen(a.audio)
        end = min(a.end or 1e9, len(whole) / 16000)
        words = [(w, s - a.start, e - a.start) for w, s, e in words if s >= a.start - .01 and s < end - .02]
        pcm = whole[int(a.start * 16000):int(end * 16000)]
        units = visemes.to_units(words)
        if not units:
            raise SystemExit("这一段里没有字")
        marks = read_moods(words, a.moods, out.with_suffix(".语气.json"), keep=not a.no_video) if a.style != "none" else []
        track, report = visemes.build(units, pcm, marks, a.style, tail=.7 if marks and marks[-1][0] != "平静" else .35)
        gap, bad = check(track, report, Mouth(zip_, json_))
        print(f"逐字时间：{source or '自动听写'}；{len(units)} 个字词，和声音差 {min(report['shifts']) * 1000:.0f} 到 {max(report['shifts']) * 1000:.0f} 毫秒，已逐句校准（吻合度 {report['corr']:.2f}）")
        print(f"嘴型：最大张开 {gap.max():.1f} 毫米，{len(report['closures'])} 处 b/p/m")
        if not a.no_video:
            out.parent.mkdir(parents=True, exist_ok=True)
            (tmp / "track.json").write_text(json.dumps(track), encoding="utf8")
            view = ["--fov", 9, "--drop", .14] if a.close else ["--fov", 17, "--drop", .115]
            run("node", ROOT / "render.mjs", tmp / "track.json", tmp / "silent.mp4", "--face", a.face, "--size", a.size, *view)
            ms, dur = round(track["lead"] * 1000), len(track["frames"]) / track["fps"]
            cut = ["-t", end - a.start]
            run("ffmpeg", "-v", "error", "-y", "-i", tmp / "silent.mp4", "-ss", a.start, *cut, "-i", a.audio, "-filter_complex",
                f"[1:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}:all=1,apad=whole_dur={dur},atrim=0:{dur}[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out)
            late = sound_start(out, pcm) - track["lead"]
            print(f"成片：{out}（{dur:.1f} 秒）；声音起点偏差 {late * 1000:.0f} 毫秒")
            if abs(late) > .02:
                bad.append(f"声音和画面差了 {late * 1000:.0f} 毫秒")
    print("\n".join(["需要看一下："] + [f"  {b}" for b in bad]) if bad else "检查通过")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
