/** 회의록: 전사 정리, 서버(Claude) 요청, 로컬 대체본, 마크다운 내보내기 */
import { formatTime } from './transcript.js';
import { languageName } from './languages.js';

/**
 * 표시/전송용 발화 목록
 * @returns {{ time: string, startMs?: number, speaker: string, name: string, language: string|null,
 *   original: string, translation: string, isTarget: boolean }[]}
 */
export function transcriptLines(segments, letters, names) {
  const out = [];
  for (const s of segments) {
    const original = (s.text + s.partialText).trim();
    const translation = (s.translation + s.partialTranslation).trim();
    if (!original && !translation) continue;
    const letter = (s.speaker && letters.get(s.speaker)) || '?';
    out.push({
      time: formatTime(s.startMs),
      startMs: s.startMs,
      speaker: letter,
      name: names[letter] || `화자 ${letter}`,
      language: s.language,
      original,
      translation: s.kind === 'original' ? translation : '',
      isTarget: s.kind === 'none',
    });
  }
  return out;
}

export function speakerStats(lines) {
  const map = new Map();
  for (const l of lines) {
    const st = map.get(l.speaker) ?? { speaker: l.speaker, name: l.name, count: 0, languages: new Set() };
    st.count += 1;
    if (l.language) st.languages.add(l.language);
    map.set(l.speaker, st);
  }
  return [...map.values()].map((s) => ({ ...s, languages: [...s.languages] }));
}

/** 서버에 회의록 생성 요청 (Claude). 실패 시 예외 */
export async function requestMinutes({ title, lines, durationMs }) {
  const res = await fetch('/api/minutes', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title,
      durationMs,
      transcript: lines.map(({ time, speaker, name, language, original, translation }) => ({
        time,
        speaker,
        name,
        language,
        original,
        translation,
      })),
    }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `회의록 서버 응답 ${res.status}`);
  return body.minutes;
}

/** AI 요약을 쓸 수 없을 때의 기본 회의록 */
export function localMinutes({ title, lines }) {
  const stats = speakerStats(lines);
  return {
    title: title || '회의',
    summary:
      'AI 요약을 사용할 수 없어 발화 기록을 기준으로 정리했습니다. 서버에 ANTHROPIC_API_KEY 를 설정하면 요약·결정 사항·액션 아이템이 자동으로 작성됩니다.',
    attendees: stats.map((s) => ({
      speaker: s.speaker,
      name: s.name,
      languages: s.languages.map(languageName),
      role: `발언 ${s.count}회`,
    })),
    topics: [],
    decisions: [],
    action_items: [],
    open_questions: [],
    next_steps: [],
  };
}

export function minutesToMarkdown(m, meta, lines) {
  const md = [];
  md.push(`# ${m.title}`, '');
  md.push(`- 일시: ${meta.date}`, `- 진행 시간: ${meta.duration}`);
  if (meta.languages?.length) md.push(`- 사용 언어: ${meta.languages.join(', ')}`);
  md.push('', '## 참석자');
  for (const a of m.attendees) md.push(`- **${a.name}** (화자 ${a.speaker})${a.languages?.length ? ` · ${a.languages.join(', ')}` : ''}${a.role ? ` — ${a.role}` : ''}`);
  md.push('', '## 요약', m.summary);
  if (m.topics.length) {
    md.push('', '## 주요 논의');
    for (const t of m.topics) {
      md.push(`### ${t.title}`);
      for (const p of t.points) md.push(`- ${p}`);
    }
  }
  const list = (h, arr) => arr.length && md.push('', `## ${h}`, ...arr.map((x) => `- ${x}`));
  list('결정 사항', m.decisions);
  if (m.action_items.length) {
    md.push('', '## 액션 아이템', '| 할 일 | 담당 | 기한 |', '|---|---|---|');
    for (const a of m.action_items) md.push(`| ${a.task} | ${a.owner || '-'} | ${a.due || '-'} |`);
  }
  list('미결 사항', m.open_questions);
  list('다음 단계', m.next_steps);
  md.push('', '## 전체 기록');
  for (const l of lines) {
    md.push(`**[${l.time}] ${l.name} · ${languageName(l.language)}**  `, l.original + (l.translation ? `  \n→ ${l.translation}` : ''), '');
  }
  return md.join('\n');
}
