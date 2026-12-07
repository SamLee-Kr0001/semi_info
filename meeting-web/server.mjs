#!/usr/bin/env node
/**
 * 회의 통역 웹 서버 (Node 20+)
 *
 *   GET  /                    모바일 웹페이지 (public/)
 *   GET  /api/config          사용 가능한 기능 { stt, minutes }
 *   POST /api/soniox-token    Soniox 임시 API 키 발급 (브라우저가 Soniox 에 직접 연결)
 *   POST /api/minutes         전사 기록 → Claude 로 한국어 회의록(JSON) 작성
 *
 * 환경 변수
 *   SONIOX_API_KEY     실시간 받아쓰기/번역 (없으면 데모 모드만)
 *   ANTHROPIC_API_KEY  회의록 작성 (없으면 기본 회의록)
 *   ACCESS_PASSWORD    설정 시 사이트 전체에 Basic 인증 (아이디 아무거나)
 *   PORT               기본 8080
 */
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { timingSafeEqual } from 'node:crypto';
import Anthropic from '@anthropic-ai/sdk';
import { betaZodOutputFormat } from '@anthropic-ai/sdk/helpers/beta/zod';
import { z } from 'zod';

const PORT = Number(process.env.PORT ?? 8080);
const PUBLIC_DIR = fileURLToPath(new URL('./public/', import.meta.url));
const SONIOX_API_KEY = process.env.SONIOX_API_KEY ?? '';
const SONIOX_MODEL = process.env.SONIOX_MODEL ?? 'stt-rt-v5';
const ACCESS_PASSWORD = process.env.ACCESS_PASSWORD ?? '';
const CLAUDE_MODEL = process.env.CLAUDE_MODEL ?? 'claude-opus-5-5';
const hasClaude = Boolean(process.env.ANTHROPIC_API_KEY || process.env.ANTHROPIC_AUTH_TOKEN);
const anthropic = hasClaude ? new Anthropic() : null;

/* ------------------------------------------------------------------ */
/* 회의록 스키마 & 프롬프트                                            */
/* ------------------------------------------------------------------ */
export const MinutesSchema = z.object({
  title: z.string().describe('회의 내용을 잘 나타내는 짧은 제목'),
  summary: z.string().describe('회의 전체 요약 (3~5문장)'),
  attendees: z.array(
    z.object({
      speaker: z.string().describe('화자 글자 (A, B, C …)'),
      name: z.string().describe('이름이 주어졌으면 그 이름, 아니면 "화자 A" 형식'),
      languages: z.array(z.string()).describe('사용한 언어 (한국어 이름)'),
      role: z.string().describe('회의에서의 역할/입장 한 줄 (추정이면 추정이라고 표기)'),
    }),
  ),
  topics: z.array(z.object({ title: z.string(), points: z.array(z.string()) })).describe('주요 논의 주제와 핵심 내용'),
  decisions: z.array(z.string()).describe('확정된 결정 사항'),
  action_items: z.array(
    z.object({
      task: z.string(),
      owner: z.string().describe('담당 화자 이름, 불명확하면 빈 문자열'),
      due: z.string().describe('기한, 언급 없으면 빈 문자열'),
    }),
  ),
  open_questions: z.array(z.string()).describe('결론이 나지 않은 사항'),
  next_steps: z.array(z.string()),
});

const SYSTEM_PROMPT = `당신은 다국어 비즈니스 회의의 회의록을 작성하는 전문 서기입니다.
입력은 음성 인식으로 받아쓴 회의 기록입니다. 각 발화에는 시각, 화자(A, B, C…), 언어, 원문, 그리고 한국어 번역이 있습니다.

작성 원칙:
- 모든 내용은 자연스러운 한국어로 씁니다. 고유명사·제품명·기술 용어는 원문 표기를 살립니다.
- 원문과 번역이 다르면 원문을 기준으로 판단합니다. 음성 인식 오류로 보이는 부분은 문맥으로 보정하되, 기록에 없는 사실을 지어내지 않습니다.
- 화자는 주어진 이름이 있으면 그 이름으로, 없으면 "화자 A"처럼 부릅니다.
- 결정 사항은 실제로 합의된 것만, 액션 아이템은 누가 무엇을 하기로 한 것만 적습니다. 해당 내용이 없으면 빈 배열로 둡니다.
- 요약은 회의의 목적, 핵심 결론, 남은 과제가 드러나게 3~5문장으로 씁니다.`;

function transcriptToPrompt({ title, durationMs, transcript }) {
  const minutes = Math.max(1, Math.round((Number(durationMs) || 0) / 60000));
  const speakers = [...new Map(transcript.map((t) => [t.speaker, t.name])).entries()]
    .map(([s, n]) => (n && n !== `화자 ${s}` ? `화자 ${s} = ${n}` : `화자 ${s}`))
    .join(', ');
  const body = transcript
    .map((t) => {
      const who = t.name && t.name !== `화자 ${t.speaker}` ? `${t.name}(화자 ${t.speaker})` : `화자 ${t.speaker}`;
      const lang = t.language ?? '?';
      return `[${t.time}] ${who} [${lang}] ${t.original}${t.translation ? `\n    → ${t.translation}` : ''}`;
    })
    .join('\n');
  return `회의 제목(사용자 입력): ${title || '(없음)'}
진행 시간: 약 ${minutes}분
화자: ${speakers}

<transcript>
${body}
</transcript>

위 기록으로 회의록을 작성하세요.`;
}

const TranscriptInput = z.object({
  title: z.string().max(200).optional().default(''),
  durationMs: z.number().nonnegative().optional().default(0),
  transcript: z
    .array(
      z.object({
        time: z.string().max(16),
        speaker: z.string().max(8),
        name: z.string().max(100).optional().default(''),
        language: z.string().max(16).nullable().optional(),
        original: z.string().max(20000),
        translation: z.string().max(20000).optional().default(''),
      }),
    )
    .min(1)
    .max(5000),
});

async function createMinutes(input) {
  const response = await anthropic.beta.messages.parse({
    model: CLAUDE_MODEL,
    max_tokens: 16000,
    // 안전 분류기가 요청을 거절하면 서버 측에서 다른 모델로 자동 재시도
    betas: ['server-side-fallback-2026-07-01'],
    fallbacks: 'default',
    output_config: { effort: 'medium', format: betaZodOutputFormat(MinutesSchema) },
    system: SYSTEM_PROMPT,
    messages: [{ role: 'user', content: transcriptToPrompt(input) }],
  });
  if (response.stop_reason === 'refusal') {
    const err = new Error('회의록 작성 요청이 거절되었습니다.');
    err.status = 422;
    throw err;
  }
  if (response.stop_reason === 'max_tokens' || !response.parsed_output) {
    const err = new Error('회의록 결과를 해석하지 못했습니다.');
    err.status = 502;
    throw err;
  }
  return response.parsed_output;
}

/* ------------------------------------------------------------------ */
/* HTTP                                                                */
/* ------------------------------------------------------------------ */
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.webmanifest': 'application/manifest+json',
};

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'microphone=(self)',
};

function sendJson(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...SECURITY_HEADERS });
  res.end(JSON.stringify(body));
}

async function readJson(req, limit = 4 * 1024 * 1024) {
  let size = 0;
  const chunks = [];
  for await (const c of req) {
    size += c.length;
    if (size > limit) throw Object.assign(new Error('요청이 너무 큽니다.'), { status: 413 });
    chunks.push(c);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
  } catch {
    throw Object.assign(new Error('잘못된 JSON 입니다.'), { status: 400 });
  }
}

function authorized(req) {
  if (!ACCESS_PASSWORD) return true;
  const h = req.headers.authorization ?? '';
  if (!h.startsWith('Basic ')) return false;
  const pass = Buffer.from(h.slice(6), 'base64').toString('utf8').split(':').slice(1).join(':');
  const a = Buffer.from(pass);
  const b = Buffer.from(ACCESS_PASSWORD);
  return a.length === b.length && timingSafeEqual(a, b);
}

// IP 별 간단한 요청 제한
const hits = new Map();
function rateLimited(req, bucket, perMinute) {
  const key = `${bucket}:${req.socket.remoteAddress}`;
  const now = Date.now();
  const arr = (hits.get(key) ?? []).filter((t) => now - t < 60_000);
  arr.push(now);
  hits.set(key, arr);
  return arr.length > perMinute;
}

async function serveStatic(req, res, pathname) {
  let rel = decodeURIComponent(pathname);
  if (rel.endsWith('/')) rel += 'index.html';
  const file = normalize(join(PUBLIC_DIR, rel));
  if (!file.startsWith(PUBLIC_DIR.endsWith(sep) ? PUBLIC_DIR : PUBLIC_DIR + sep)) return sendJson(res, 403, { error: 'forbidden' });
  try {
    const st = await stat(file);
    if (!st.isFile()) throw new Error('not file');
    const data = await readFile(file);
    res.writeHead(200, {
      'Content-Type': MIME[extname(file)] ?? 'application/octet-stream',
      'Cache-Control': extname(file) === '.html' ? 'no-cache' : 'public, max-age=300',
      ...SECURITY_HEADERS,
    });
    res.end(req.method === 'HEAD' ? undefined : data);
  } catch {
    sendJson(res, 404, { error: 'not found' });
  }
}

export const server = http.createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', 'http://localhost');
  const path = url.pathname;
  try {
    if (path === '/health') return sendJson(res, 200, { ok: true });
    if (!authorized(req)) {
      res.writeHead(401, { 'WWW-Authenticate': 'Basic realm="meeting", charset="UTF-8"' });
      return res.end();
    }

    if (req.method === 'GET' && path === '/api/config') {
      return sendJson(res, 200, { stt: Boolean(SONIOX_API_KEY), sttModel: SONIOX_MODEL, minutes: hasClaude });
    }

    if (req.method === 'POST' && path === '/api/soniox-token') {
      if (!SONIOX_API_KEY) return sendJson(res, 503, { error: '서버에 SONIOX_API_KEY 가 설정되지 않았습니다.' });
      if (rateLimited(req, 'token', 20)) return sendJson(res, 429, { error: '요청이 너무 많습니다.' });
      const r = await fetch('https://api.soniox.com/v1/auth/temporary-api-key', {
        method: 'POST',
        headers: { Authorization: `Bearer ${SONIOX_API_KEY}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ usage_type: 'transcribe_websocket', expires_in_seconds: 3600 }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !data.api_key) {
        console.error('Soniox temporary key error', r.status, data);
        return sendJson(res, 502, { error: '음성 인식 키 발급에 실패했습니다.' });
      }
      return sendJson(res, 200, { apiKey: data.api_key, expiresAt: data.expires_at });
    }

    if (req.method === 'POST' && path === '/api/minutes') {
      if (!anthropic) return sendJson(res, 503, { error: '서버에 ANTHROPIC_API_KEY 가 설정되지 않았습니다.' });
      if (rateLimited(req, 'minutes', 6)) return sendJson(res, 429, { error: '요청이 너무 많습니다. 잠시 후 다시 시도하세요.' });
      const parsed = TranscriptInput.safeParse(await readJson(req));
      if (!parsed.success) return sendJson(res, 400, { error: '회의 기록 형식이 올바르지 않습니다.' });
      const minutes = await createMinutes(parsed.data);
      return sendJson(res, 200, { minutes });
    }

    if (req.method === 'GET' || req.method === 'HEAD') return serveStatic(req, res, path);
    return sendJson(res, 405, { error: 'method not allowed' });
  } catch (e) {
    if (e instanceof Anthropic.RateLimitError) return sendJson(res, 429, { error: 'AI 사용량 한도에 도달했습니다. 잠시 후 다시 시도하세요.' });
    if (e instanceof Anthropic.AuthenticationError) return sendJson(res, 502, { error: 'AI 인증에 실패했습니다 (ANTHROPIC_API_KEY 확인).' });
    if (e instanceof Anthropic.APIConnectionError) return sendJson(res, 502, { error: 'AI 서버에 연결하지 못했습니다.' });
    if (e instanceof Anthropic.APIError) {
      console.error('Anthropic API error', e.status, e.message);
      return sendJson(res, 502, { error: `AI 오류 (${e.status ?? '알 수 없음'})` });
    }
    if (e.status) return sendJson(res, e.status, { error: e.message });
    console.error(e);
    return sendJson(res, 500, { error: '서버 오류' });
  }
});

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  server.listen(PORT, () => {
    console.log(`회의 통역 서버: http://localhost:${PORT}`);
    console.log(`  실시간 받아쓰기(Soniox): ${SONIOX_API_KEY ? '사용' : '미설정 → 데모 모드'}`);
    console.log(`  AI 회의록(Claude ${CLAUDE_MODEL}): ${hasClaude ? '사용' : '미설정 → 기본 회의록'}`);
    if (ACCESS_PASSWORD) console.log('  접근 비밀번호: 설정됨');
  });
}
