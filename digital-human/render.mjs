// node render.mjs <表情.json> <输出.mp4> [--face default] [--size 1920x1080] [--fov 17] [--drop 0.115] [--bg c9cacd] [--frames n]
// 逐帧渲染无声画面；由 speak.py 调用。
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { createServer } from 'vite';

const root = fileURLToPath(new URL('.', import.meta.url)), [track, out, ...rest] = process.argv.slice(2), opt = { face: 'default', size: '1920x1080', fov: '17', drop: '0.115', bg: 'c9cacd', frames: '' };
for (let i = 0; i < rest.length; i += 2) opt[rest[i].slice(2)] = rest[i + 1];
const [width, height] = opt.size.split('x').map(Number), data = JSON.parse(readFileSync(track, 'utf8')), total = Math.min(data.frames.length, Number(opt.frames) || Infinity);

function browser() { // 无界面的外壳版缺显卡编译组件，要用完整版
  const base = join(root, '.browsers'), dir = existsSync(base) && readdirSync(base).filter((d) => /^chromium-\d+$/.test(d)).sort().at(-1), exe = dir && join(base, dir, 'chrome-win64', 'chrome.exe');
  if (!exe || !existsSync(exe)) throw new Error('缺浏览器：先在 digital-human 里运行 setup.ps1'); return exe;
}
const server = await createServer({ root: join(root, 'web'), logLevel: 'error', configFile: false, server: { host: '127.0.0.1', port: 0, fs: { allow: [join(root, '..')] } }, plugins: [{ name: 'faces', configureServer(s) { s.middlewares.use('/faces', (req, res) => { const f = join(root, 'faces', decodeURIComponent(req.url.split('?')[0])); if (!existsSync(f)) { res.statusCode = 404; res.end(); return; } res.setHeader('Content-Type', f.endsWith('.json') ? 'application/json' : 'application/zip'); res.end(readFileSync(f)); }); } }] });
let b; try {
  await server.listen(); const { port } = server.httpServer.address();
  b = await chromium.launch({ executablePath: browser(), headless: true, args: ['--enable-gpu', '--use-angle=d3d11', '--force_high_performance_gpu', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: width + 16, height: height + 16 } }), errors = []; p.on('pageerror', (e) => errors.push(String(e)));
  // 时间由录制控制，随机数固定：同样的输入出同样的画面
  await p.addInitScript(() => {
    const now = performance.now.bind(performance), d0 = Date.now(), t0 = now(), raf = requestAnimationFrame.bind(window); let seed = 1; Math.random = () => ((seed = (seed * 48271) % 2147483647) / 2147483647);
    window.clock = null; performance.now = () => window.clock ?? now(); Date.now = () => d0 + ((window.clock ?? now()) - t0); window.realFrame = raf; window.requestAnimationFrame = (f) => raf((t) => f(window.clock ?? t));
  });
  await p.goto(`http://127.0.0.1:${port}/?face=${encodeURIComponent(opt.face)}&bg=${opt.bg}`); await p.waitForFunction(() => window.ready || window.failed, null, { timeout: 60000 });
  const failed = await p.evaluate(() => window.failed); if (failed) throw new Error(`人头没载入：${failed}`); await p.waitForTimeout(2500);
  await p.evaluate(([d, fov, drop]) => { window.track = d; window.view(fov, drop); window.t0 = window.clock = performance.now(); }, [data, Number(opt.fov), Number(opt.drop)]); await p.waitForTimeout(300);
  const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-framerate', String(data.fps), '-c:v', 'mjpeg', '-i', '-', '-vf', `crop=${width}:${height}:8:8`, '-c:v', 'libx264', '-crf', '16', '-preset', 'fast', '-pix_fmt', 'yuv420p', out], { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = 0; i < total; i++) {
    await p.evaluate(([i, fps]) => new Promise((done) => { window.frame = i; window.clock = window.t0 + (i * 1000) / fps; let n = 0; const f = () => (++n < 5 ? window.realFrame(f) : done()); f(); }), [i, data.fps]);
    if (!ff.stdin.write(await p.screenshot({ type: 'jpeg', quality: 95 }))) await once(ff.stdin, 'drain');
    if (i % 150 === 149) console.log(`画面 ${i + 1}/${total}`);
  }
  ff.stdin.end(); const [code] = await once(ff, 'close'); if (code) throw new Error(`ffmpeg 退出码 ${code}`); if (errors.length) throw new Error(errors[0]);
} finally { await b?.close(); await server.close(); }
