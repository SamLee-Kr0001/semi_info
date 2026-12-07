#!/usr/bin/env node
/**
 * public/ 의 HTML·CSS·JS 를 하나의 HTML 파일로 묶는다 → dist/meeting-interpreter.html
 *
 * 서버 없이 파일만으로 동작:
 *  - 데모 모드 (항상)
 *  - 실시간 받아쓰기/번역: 설정에서 Soniox API 키 입력 시
 *  - 회의록: 기본 회의록 (AI 회의록은 서버 필요)
 */
import { readFile, writeFile, mkdir } from 'node:fs/promises';

const root = new URL('../public/', import.meta.url);
const read = (p) => readFile(new URL(p, root), 'utf8');

// 의존 순서대로
const MODULES = ['js/languages.js', 'js/transcript.js', 'js/soniox.js', 'js/mic.js', 'js/demo.js', 'js/minutes.js', 'js/app.js'];

function stripModuleSyntax(src) {
  return src
    .replace(/^import\s[\s\S]*?\sfrom\s+['"][^'"]+['"];?[ \t]*\n/gm, '')
    .replace(/^export\s+(?=(async\s+)?(function|class|const|let)\b)/gm, '');
}

const worklet = await read('js/pcm-worklet.js');
let js = `const __PCM_WORKLET_URL = URL.createObjectURL(new Blob([${JSON.stringify(worklet)}], { type: 'text/javascript' }));\n`;
for (const m of MODULES) {
  let src = stripModuleSyntax(await read(m));
  if (m === 'js/mic.js') {
    src = src.replace("new URL('./pcm-worklet.js', import.meta.url)", '__PCM_WORKLET_URL');
    if (!src.includes('__PCM_WORKLET_URL')) throw new Error('worklet URL 치환 실패');
  }
  if (/^\s*(import|export)\s/m.test(src)) throw new Error(`${m}: import/export 가 남아 있습니다`);
  js += `\n// ---- ${m} ----\n${src}`;
}

const css = await read('styles.css');
let html = await read('index.html');
html = html.replace('<link rel="stylesheet" href="./styles.css" />', () => `<style>\n${css}\n</style>`);
html = html.replace('<script type="module" src="./js/app.js"></script>', () => `<script type="module">\n${js.replace(/<\/script/gi, '<\\/script')}\n</script>`);
if (html.includes('./styles.css') || html.includes('./js/app.js')) throw new Error('인라인 치환 실패');

await mkdir(new URL('../dist/', import.meta.url), { recursive: true });
const out = new URL('../dist/meeting-interpreter.html', import.meta.url);
await writeFile(out, html);
console.log(`${out.pathname} (${(html.length / 1024).toFixed(1)} KB)`);
