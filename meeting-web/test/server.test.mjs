import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';

// 외부 키 없이 서버 동작을 확인한다 (Soniox/Claude 미설정 상태)
delete process.env.SONIOX_API_KEY;
delete process.env.ANTHROPIC_API_KEY;
delete process.env.ANTHROPIC_AUTH_TOKEN;
delete process.env.ACCESS_PASSWORD;

const { server, MinutesSchema } = await import('../server.mjs');
let base;

before(async () => {
  await new Promise((r) => server.listen(0, r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('정적 페이지와 설정 API', async () => {
  const html = await fetch(`${base}/`);
  assert.equal(html.status, 200);
  assert.match(html.headers.get('content-type'), /text\/html/);
  assert.match(await html.text(), /회의 통역/);

  const js = await fetch(`${base}/js/app.js`);
  assert.equal(js.status, 200);
  assert.match(js.headers.get('content-type'), /javascript/);

  const cfg = await (await fetch(`${base}/api/config`)).json();
  assert.deepEqual({ stt: cfg.stt, minutes: cfg.minutes }, { stt: false, minutes: false });
});

test('경로 탈출 차단 & 없는 파일', async () => {
  const r = await fetch(`${base}/..%2fserver.mjs`);
  assert.ok([403, 404].includes(r.status));
  assert.equal((await fetch(`${base}/nope.js`)).status, 404);
});

test('키가 없으면 토큰/회의록 API 는 503', async () => {
  assert.equal((await fetch(`${base}/api/soniox-token`, { method: 'POST' })).status, 503);
  const r = await fetch(`${base}/api/minutes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ transcript: [] }),
  });
  assert.equal(r.status, 503);
});

test('회의록 스키마가 기대한 형태를 검증한다', () => {
  const ok = MinutesSchema.safeParse({
    title: 't',
    summary: 's',
    attendees: [{ speaker: 'A', name: '화자 A', languages: ['영어'], role: '진행' }],
    topics: [{ title: 'x', points: ['y'] }],
    decisions: [],
    action_items: [{ task: 'a', owner: '', due: '' }],
    open_questions: [],
    next_steps: [],
  });
  assert.ok(ok.success);
  assert.equal(MinutesSchema.safeParse({ title: 't' }).success, false);
});
