"""脚本不能弄丢东西，渲染用的本机服务不能多给文件。"""
import argparse
import json
import subprocess
from pathlib import Path

import pytest

import speak

HERE = Path(__file__).parent
WORDS = [("你好，", 0., .5), ("今天天气不错。", .8, 2.)]


def options(**kw):
    return argparse.Namespace(**{**dict(out=None, force=False, text=None, audio=Path("配音.mp3"), start=0., end=None), **kw})


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(speak, "ROOT", tmp_path / "digital-human")
    (tmp_path / "result").mkdir()
    return tmp_path


def test_clips_of_one_recording_never_overwrite_each_other(root):
    seen = set()
    for start, end in ((0., 11.), (11., 20.), (0., 11.), (5., None)):
        out = speak.output_path(options(start=start, end=end))
        assert out not in seen and not out.exists()
        out.write_bytes(b"x")
        seen.add(out)


def test_named_output_is_not_silently_replaced(root):
    out = root / "成片.mp4"
    out.write_bytes(b"x")
    with pytest.raises(SystemExit):
        speak.output_path(options(out=out))
    assert speak.output_path(options(out=out, force=True)) == out


@pytest.mark.parametrize("text", ["你猜怎么回? 真的:假的", "a/b\\c*\"<>|", "？！", "..."])
def test_any_line_makes_a_usable_file_name(root, text):
    speak.output_path(options(text=text, audio=None)).write_bytes(b"x")


@pytest.mark.parametrize("keep", [True, False])
def test_edited_moods_are_used_and_never_rewritten(tmp_path, monkeypatch, keep):
    monkeypatch.setattr(speak.moods, "ask_model", lambda *_: pytest.fail("有手改的文件就不该再问模型"))
    saved = tmp_path / "a.语气.json"
    saved.write_text(json.dumps([dict(mood="惊讶", text="你好，"), dict(mood="调侃", text="今天天气不错。")], ensure_ascii=False), encoding="utf8")
    before = saved.read_bytes()
    assert [m for m, *_ in speak.read_moods(WORDS, None, saved, keep)] == ["惊讶", "调侃"]
    assert saved.read_bytes() == before


def test_checking_only_leaves_no_files(tmp_path, monkeypatch):
    class Nothing:
        __enter__ = __exit__ = lambda *_: None
    monkeypatch.setattr(speak.moods, "LocalModel", Nothing)
    monkeypatch.setattr(speak.moods, "ask_model", lambda texts: ["平静"] * len(texts))
    speak.read_moods(WORDS, None, tmp_path / "a.语气.json", keep=False)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not (HERE / "node_modules").exists() or not (HERE / "faces/default.zip").exists(), reason="没装渲染环境或没有人头")
def test_page_server_only_gives_page_and_chosen_face():
    repo = HERE.parent.as_posix()
    urls = {"/": True, "/main.ts": True, "/faces/default.json": True, "/faces/other.json": False,
            "/faces/..%2f..%2f.git%2fconfig": False, "/faces/%2e%2e/speak.py": False, "/faces/..%5c..%5cREADME.md": False,
            f"/@fs/{repo}/.git/config": False, f"/@fs/{repo}/README.md": False, f"/@fs/{repo}/digital-human/speak.py": False,
            f"/@fs/{repo}/digital-human/local.json": False}
    code = f"""import {{ serve }} from {json.dumps((HERE / 'server.mjs').as_uri())}; import http from 'node:http';
const s = await serve('default'), out = {{}}, base = new URL(s.url);
for (const path of {json.dumps(list(urls))}) out[path] = await new Promise((ok) => http.get({{ host: base.hostname, port: base.port, path }}, (r) => {{ let t = ''; r.on('data', (d) => t += d); r.on('end', () => ok([r.statusCode, t.slice(0, 400)])); }}));
console.log(JSON.stringify(out)); await s.close(); await serve('../speak').then(() => console.log('BAD'), () => {{}});"""
    r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, encoding="utf8", check=True)
    got = json.loads(r.stdout.splitlines()[0])
    assert "BAD" not in r.stdout
    for path, allowed in urls.items():
        status, body = got[path]
        if allowed:
            assert status == 200, path
        else:  # 找不到的地址 Vite 会回首页，那不算泄露
            assert status != 200 or "<!doctype html>" in body.lower(), f"{path} 拿到了 {body[:80]!r}"
