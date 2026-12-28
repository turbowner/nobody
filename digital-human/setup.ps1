# 换电脑或重装时运行一次：装好 speak 需要的东西（另需 uv、Node 和 ffmpeg）
$ErrorActionPreference = 'Stop'; Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { uv venv --python 3.11 .venv }
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
npm install --no-audit --no-fund
$env:PLAYWRIGHT_BROWSERS_PATH = "$PSScriptRoot\.browsers"; npx playwright-core install --no-shell chromium
if (-not (Test-Path faces\default.zip)) { Write-Warning '还缺人头：把 default.zip 和 default.json 放进 faces' }
