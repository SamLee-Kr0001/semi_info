import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  applyFinalTokens,
  assignSpeakerLetters,
  buildView,
  emptyTranscript,
  letterFor,
  namespaceSpeakers,
  splitTokens,
} from '../public/js/transcript.js';
import { DemoPlayer } from '../public/js/demo.js';
import { localMinutes, minutesToMarkdown, transcriptLines } from '../public/js/minutes.js';

const orig = (text, speaker, language, is_final = true) => ({
  text,
  speaker,
  language,
  is_final,
  translation_status: language === 'ko' ? 'none' : 'original',
});
const tr = (text, speaker, source_language, is_final = true) => ({
  text,
  speaker,
  language: 'ko',
  source_language,
  is_final,
  translation_status: 'translation',
});
const end = () => ({ text: '<end>', is_final: true });

test('화자/언어가 바뀌면 새 발화가 생긴다', () => {
  const s = applyFinalTokens(emptyTranscript(), [
    orig('Hello', '1', 'en'),
    orig(' world', '1', 'en'),
    orig('안녕', '2', 'ko'),
    orig('하세요', '2', 'ko'),
    orig('こんにちは', '2', 'ja'),
  ]);
  assert.deepEqual(
    s.segments.map((x) => [x.speaker, x.language, x.text, x.kind]),
    [
      ['1', 'en', 'Hello world', 'original'],
      ['2', 'ko', '안녕하세요', 'none'],
      ['2', 'ja', 'こんにちは', 'original'],
    ],
  );
});

test('번역은 해당 원문 발화에 붙는다', () => {
  let s = applyFinalTokens(emptyTranscript(), [orig('Good', '1', 'en'), orig(' morning', '1', 'en'), end()]);
  s = applyFinalTokens(s, [tr('좋은', '1', 'en'), tr(' 아침', '1', 'en')]);
  assert.equal(s.segments.length, 1);
  assert.equal(s.segments[0].translation, '좋은 아침');
  assert.equal(s.segments[0].closed, true);
});

test('<end> 뒤 늦게 온 번역은 이전 발화로 간다', () => {
  let s = applyFinalTokens(emptyTranscript(), [orig('First.', '1', 'en'), end(), orig(' Second', '1', 'en')]);
  s = applyFinalTokens(s, [tr('첫째.', '1', 'en')]);
  assert.equal(s.segments[0].translation, '첫째.');
  assert.equal(s.segments[1].translation, '');
  s = applyFinalTokens(s, [tr('둘째', '1', 'en')]);
  assert.equal(s.segments[1].translation, '둘째');
});

test('다른 화자가 끼어들어도 번역은 원래 화자에게', () => {
  let s = applyFinalTokens(emptyTranscript(), [orig('How are you', '1', 'en'), orig('元気です', '2', 'ja')]);
  s = applyFinalTokens(s, [tr('어떻게 지내세요', '1', 'en'), tr('잘 지내요', '2', 'ja')]);
  assert.equal(s.segments[0].translation, '어떻게 지내세요');
  assert.equal(s.segments[1].translation, '잘 지내요');
});

test('미확정 토큰은 뷰에만, 바뀌지 않은 발화는 같은 객체', () => {
  const s = applyFinalTokens(emptyTranscript(), [orig('Hello', '1', 'en')]);
  const view = buildView(s, [orig(' there', '1', 'en', false), orig('네', '2', 'ko', false), tr('안녕', '1', 'en', false)]);
  assert.equal(s.segments[0].partialText, '');
  assert.equal(view.length, 2);
  assert.equal(view[0].partialText, ' there');
  assert.equal(view[0].partialTranslation, '안녕');
  assert.equal(view[1].partialText, '네');
  const s2 = applyFinalTokens(s, [orig('네', '2', 'ko')]);
  assert.equal(buildView(s2, [orig('?', '2', 'ko', false)])[0], s.segments[0]);
});

test('화자는 등장 순서대로 A, B, C… (재연결 화자도 새 글자)', () => {
  assert.deepEqual([0, 1, 25, 26, 27].map(letterFor), ['A', 'B', 'Z', 'AA', 'AB']);
  const tokens = [orig('a', '2', 'en'), orig('b', '1', 'ko'), ...namespaceSpeakers([orig('c', '1', 'ja')], 2)];
  const segs = applyFinalTokens(emptyTranscript(), tokens).segments;
  const map = assignSpeakerLetters(segs, new Map());
  assert.deepEqual([...map], [['2', 'A'], ['1', 'B'], ['2-1', 'C']]);
  // 이미 있는 매핑은 유지
  assignSpeakerLetters([{ speaker: '3' }, { speaker: '2' }], map);
  assert.equal(map.get('2'), 'A');
  assert.equal(map.get('3'), 'D');
});

test('splitTokens', () => {
  const { final, nonFinal } = splitTokens([orig('a', '1', 'en'), orig('b', '1', 'en', false)]);
  assert.equal(final.length, 1);
  assert.equal(nonFinal.length, 1);
});

async function runDemo() {
  let state = emptyTranscript();
  let nonFinal = [];
  await new Promise((resolve) => {
    new DemoPlayer(
      (res) => {
        const sp = splitTokens(res.tokens);
        state = applyFinalTokens(state, sp.final);
        nonFinal = sp.nonFinal;
      },
      resolve,
      0,
    ).start();
  });
  return { state, nonFinal };
}

test('데모 스트림 전체: 화자·언어별 발화와 번역이 정확히 만들어진다', async () => {
  const { state, nonFinal } = await runDemo();
  assert.equal(nonFinal.length, 0);
  const segs = state.segments;
  assert.deepEqual(
    segs.map((s) => `${s.speaker}:${s.language}`),
    ['1:en', '2:ko', '3:ja', '2:ko', '1:en', '4:zh', '3:ja'],
  );
  for (const s of segs) {
    if (s.kind === 'original') assert.ok(s.translation.trim(), `번역 누락: ${s.text}`);
    else assert.equal(s.translation, '');
  }
  assert.equal(segs[2].translation.trim(), '감사합니다. 수율은 어느 정도인가요?');
});

test('회의록 도우미: 전사 정리, 기본 회의록, 마크다운', async () => {
  const { state } = await runDemo();
  const letters = assignSpeakerLetters(state.segments, new Map());
  const lines = transcriptLines(state.segments, letters, { A: 'Mr. Smith' });
  assert.equal(lines.length, 7);
  assert.deepEqual([...new Set(lines.map((l) => l.speaker))], ['A', 'B', 'C', 'D']);
  assert.equal(lines[0].name, 'Mr. Smith');
  assert.equal(lines[1].name, '화자 B');
  assert.equal(lines[1].translation, ''); // 한국어 발화는 번역 없음

  const mm = localMinutes({ title: '주간 회의', lines });
  assert.equal(mm.attendees.length, 4);
  assert.equal(mm.attendees[0].role, '발언 2회');

  const md = minutesToMarkdown(mm, { date: '12월 7일', duration: '5분', languages: ['영어'] }, lines);
  assert.match(md, /^# 주간 회의/);
  assert.match(md, /\*\*Mr\. Smith\*\* \(화자 A\)/);
  assert.match(md, /→ 감사합니다\. 수율은 어느 정도인가요\?/);
});
