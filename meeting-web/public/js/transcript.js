/**
 * Soniox 토큰 스트림 → 화면에 표시할 "발화(세그먼트)" 목록.
 *
 * - 확정(final) 토큰은 한 번만 오므로 상태에 누적한다.
 * - 미확정(non-final) 토큰은 매 응답마다 새로 오므로 상태에 저장하지 않고
 *   확정 상태 위에 덧씌운 "뷰"로만 계산한다 (buildView).
 * - 화자나 언어가 바뀌거나 엔드포인트(<end>/<fin>)가 오면 새 세그먼트.
 * - 번역 토큰(translation_status === 'translation')은 원문 세그먼트에 붙인다.
 *
 * @typedef {{ text: string, is_final: boolean, speaker?: string, language?: string,
 *   source_language?: string, translation_status?: 'original'|'translation'|'none',
 *   start_ms?: number, end_ms?: number }} Token
 * @typedef {{ id: number, speaker: string|null, language: string|null,
 *   kind: 'original'|'none', text: string, partialText: string,
 *   translation: string, partialTranslation: string,
 *   startMs?: number, endMs?: number, closed: boolean }} Segment
 * @typedef {{ segments: Segment[], nextId: number }} TranscriptState
 */

const CONTROL_TOKENS = new Set(['<end>', '<fin>']);
const TRANSLATION_LOOKBACK = 8;

/** @returns {TranscriptState} */
export const emptyTranscript = () => ({ segments: [], nextId: 1 });

class Builder {
  /** @param {TranscriptState} state @param {boolean} partial */
  constructor(state, partial) {
    this.partial = partial;
    this.segs = state.segments.slice();
    this.nextId = state.nextId;
    this.touched = new Set();
  }

  /** copy-on-write: 바뀌는 세그먼트만 복제 (이전 렌더 상태 보존) */
  mut(idx) {
    const s = this.segs[idx];
    if (this.touched.has(s.id)) return s;
    const copy = { ...s };
    this.segs[idx] = copy;
    this.touched.add(copy.id);
    return copy;
  }

  create(init) {
    const seg = {
      id: this.nextId++,
      speaker: null,
      language: null,
      kind: 'original',
      text: '',
      partialText: '',
      translation: '',
      partialTranslation: '',
      closed: false,
      ...init,
    };
    this.segs.push(seg);
    this.touched.add(seg.id);
    return this.segs.length - 1;
  }

  closeCurrent() {
    const idx = this.segs.length - 1;
    if (idx >= 0 && !this.segs[idx].closed) this.mut(idx).closed = true;
  }

  /** @param {Token} tok */
  addOriginal(tok) {
    const lastIdx = this.segs.length - 1;
    const cur = lastIdx >= 0 ? this.segs[lastIdx] : undefined;
    const speaker = tok.speaker ?? cur?.speaker ?? null;
    const language = tok.language ?? cur?.language ?? null;
    const kind = tok.translation_status === 'original' ? 'original' : 'none';

    const idx =
      !cur || cur.closed || cur.speaker !== speaker || cur.language !== language
        ? this.create({ speaker, language, kind })
        : lastIdx;
    const seg = this.mut(idx);
    if (kind === 'original') seg.kind = 'original';
    if (this.partial) seg.partialText += tok.text;
    else seg.text += tok.text;
    if (seg.startMs === undefined && tok.start_ms !== undefined) seg.startMs = tok.start_ms;
    if (tok.end_ms !== undefined) seg.endMs = tok.end_ms;
  }

  /** @param {Token} tok */
  addTranslation(tok) {
    let idx = this.findTranslationTarget(tok);
    if (idx < 0) idx = this.create({ speaker: tok.speaker ?? null, language: tok.source_language ?? null });
    const target = this.mut(idx);
    if (this.partial) target.partialTranslation += tok.text;
    else target.translation += tok.text;
  }

  /**
   * 번역은 원문보다 늦게 온다. 같은 화자·같은 원문 언어의 가장 최근 세그먼트에 붙이되,
   * 그 앞의 같은 화자/언어 세그먼트가 이미 닫혔는데 번역이 하나도 없으면
   * (엔드포인트 직후 번역이 늦게 도착) 그쪽에 붙인다.
   */
  findTranslationTarget(tok) {
    const matches = [];
    const stop = Math.max(0, this.segs.length - TRANSLATION_LOOKBACK);
    for (let i = this.segs.length - 1; i >= stop && matches.length < 2; i--) {
      const s = this.segs[i];
      if (s.kind !== 'original') continue;
      if (tok.source_language && s.language && s.language !== tok.source_language) continue;
      if (tok.speaker && s.speaker && s.speaker !== tok.speaker) continue;
      matches.push(i);
    }
    if (matches.length === 0) {
      for (let i = this.segs.length - 1; i >= stop; i--) {
        const s = this.segs[i];
        if (s.kind === 'original' && (!tok.source_language || s.language === tok.source_language)) return i;
      }
      return -1;
    }
    const hasTr = (s) => (s.translation + s.partialTranslation).trim().length > 0;
    const [newest, older] = matches;
    if (older !== undefined && this.segs[older].closed && !hasTr(this.segs[older]) && !hasTr(this.segs[newest])) {
      return older;
    }
    return newest;
  }

  /** @param {Token[]} tokens */
  ingest(tokens) {
    for (const tok of tokens) {
      if (CONTROL_TOKENS.has(tok.text)) {
        this.closeCurrent();
        continue;
      }
      if (!tok.text) continue;
      if (tok.translation_status === 'translation') this.addTranslation(tok);
      else this.addOriginal(tok);
    }
  }
}

/** 확정 토큰을 상태에 누적 (불변 업데이트) */
export function applyFinalTokens(state, tokens) {
  if (!tokens.length) return state;
  const b = new Builder(state, false);
  b.ingest(tokens);
  return { segments: b.segs, nextId: b.nextId };
}

/** 확정 상태 + 현재 미확정 토큰 → 표시용 세그먼트 */
export function buildView(state, nonFinal) {
  if (!nonFinal.length) return state.segments;
  const b = new Builder(state, true);
  b.ingest(nonFinal);
  return b.segs;
}

export function splitTokens(tokens) {
  const final = [];
  const nonFinal = [];
  for (const t of tokens) (t.is_final ? final : nonFinal).push(t);
  return { final, nonFinal };
}

/** 재연결된 세션은 화자 번호가 1부터 다시 시작하므로 접두어로 구분 */
export function namespaceSpeakers(tokens, sessionIndex) {
  if (sessionIndex <= 1) return tokens;
  return tokens.map((t) => (t.speaker ? { ...t, speaker: `${sessionIndex}-${t.speaker}` } : t));
}

/** 0 → A, 1 → B, … 25 → Z, 26 → AA */
export function letterFor(index) {
  let s = '';
  let n = index;
  do {
    s = String.fromCharCode(65 + (n % 26)) + s;
    n = Math.floor(n / 26) - 1;
  } while (n >= 0);
  return s;
}

/**
 * 원시 화자 ID("1","2","2-1"…)를 등장 순서대로 A, B, C…로 매핑.
 * map 은 회의 동안 유지되어 같은 화자는 항상 같은 글자를 갖는다.
 * @param {Segment[]} segments @param {Map<string,string>} map
 */
export function assignSpeakerLetters(segments, map) {
  for (const s of segments) {
    if (s.speaker && !map.has(s.speaker)) map.set(s.speaker, letterFor(map.size));
  }
  return map;
}

export function formatTime(ms) {
  if (ms === undefined || ms === null || Number.isNaN(ms)) return '--:--';
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = String(Math.floor((total % 3600) / 60)).padStart(2, '0');
  const s = String(total % 60).padStart(2, '0');
  return h > 0 ? `${h}:${m}:${s}` : `${m}:${s}`;
}
