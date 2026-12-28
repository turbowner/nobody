/** 渲染用的本机页面服务。只交出页面代码和这次选中的人头，别的文件一律拿不到。 */
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

export const root = fileURLToPath(new URL('.', import.meta.url));

export async function serve(face) {
  if (!/^[\p{L}\p{N}_-]+$/u.test(face)) throw new Error(`人头名只能用文字、数字、- 和 _：${face}`);
  const files = new Map([[`/${face}.zip`, 'application/zip'], [`/${face}.json`, 'application/json']].map(([url, type]) => [url, { type, path: join(root, 'faces', url) }]));
  for (const { path } of files.values()) if (!existsSync(path)) throw new Error(`没有这个人头文件：${path}`);
  const plugin = { name: 'face', configureServer: (s) => { s.middlewares.use('/faces', (req, res) => {
    const f = files.get(decodeURI(req.url.split('?')[0])); if (!f) { res.statusCode = 404; res.end(); return; } res.setHeader('Content-Type', f.type); res.end(readFileSync(f.path));
  }); } };
  const s = await createServer({ root: join(root, 'web'), logLevel: 'error', configFile: false, plugins: [plugin], server: { host: '127.0.0.1', port: 0, fs: { strict: true, allow: [join(root, 'web'), join(root, 'node_modules'), join(root, '../src')] } } });
  await s.listen(); return { url: `http://127.0.0.1:${s.httpServer.address().port}`, close: () => s.close() };
}
