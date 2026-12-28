# 数字人：给一段配音，出一段说话的视频

```powershell
.\speak.cmd "配音.mp3"                      # 旁边有 alignment.json 就用，没有就自动听写
.\speak.cmd "配音.mp3" --start 0 --end 11   # 只做其中一段
.\speak.cmd --text "要说的话"               # 先用豆包配音（按量计费）
```

表情：`--style calm`（默认，克制）、`lively`（生动）、`none`（不加）。语气由本机 Ollama 的 qwen3.5 按小句判断，结果存成视频旁边的 `.语气.json`；手改后用 `--moods 那个文件` 再跑一次。

常用选项：`--close` 近景，`--size 1080x1920` 竖屏，`-o` 指定输出（已有同名文件时要加 `--force` 才覆盖），`--no-video` 只检查嘴型。第一次使用先运行 `setup.ps1`；`--text` 还要在 `local.json` 里写上 `{"doubao": "豆包配音脚本的路径"}`。

- 嘴型规则在 `visemes.py` 开头的 `SHAPES`：每个音一行，改完运行 `.venv\Scripts\python -m pytest -q`，它按毫米检查开口。
- `faces/` 里每个人头是一对 `名字.zip`、`名字.json`，用 `--face 名字` 选择。
- 表情在 `moods.py` 的 `MOODS`：每种语气一行，力度在 `STYLES`。
- 人头由 LAM 生成，权重和它依赖的 FLAME 只许非商业使用，所以 `faces/` 不进仓库，成片也不能直接商用。
