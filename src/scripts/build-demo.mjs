// A single file that works on file:// with no server, footage, or private data.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { build } from 'vite';

const root = resolve(import.meta.dirname, '../apps/web');
const result = await build({
  configFile: false,
  root,
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false,
    lib: { entry: resolve(root, 'standalone.tsx'), name: 'CourtVisionDemo', formats: ['iife'] },
    cssCodeSplit: false,
  },
});
const files = [result].flat().flatMap(bundle => bundle.output);
const scripts = files.filter(f => f.type === 'chunk');
const styles = files.filter(f => f.type === 'asset' && f.fileName.endsWith('.css'));
if (files.length !== 2 || scripts.length !== 1 || styles.length !== 1) {
  throw new Error('离线演示必须只包含一份脚本与一份样式');
}
const notice = await readFile(resolve(root, '../../../node_modules/react/LICENSE'), 'utf8');
const html = [
  '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
  '<!-- React, React DOM & Scheduler\n', notice, '-->',
  '<meta name="viewport" content="width=device-width, initial-scale=1">',
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data:">',
  '<title>CourtVision · 双打回放 · 模拟演示</title><style>',
  styles[0].source, '</style></head><body><div id="app"></div><script>',
  scripts[0].code.replace(/<\/script/gi, '<\\/script'), '</script></body></html>',
].join('');
const delivery = resolve(root, '../../../local-data/delivery');
await mkdir(delivery, { recursive: true });
const output = resolve(delivery, 'CourtVision-demo.html');
await writeFile(output, html, 'utf8');
console.log(output);
