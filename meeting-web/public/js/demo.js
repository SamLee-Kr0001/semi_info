/**
 * 데모 모드: 마이크·서버 없이 Soniox 응답과 같은 형식의 토큰 스트림을 재생.
 */
const SCRIPT = [
  { speaker: '1', language: 'en', text: "Good morning everyone. Let's start with the HBM4 qualification status.", translation: '안녕하세요 여러분. HBM4 퀄 테스트 현황부터 시작하겠습니다.' },
  { speaker: '2', language: 'ko', text: '네, 이번 주에 12단 샘플 신뢰성 테스트를 마쳤습니다.' },
  { speaker: '3', language: 'ja', text: 'ありがとうございます。歩留まりはどのくらいですか?', translation: '감사합니다. 수율은 어느 정도인가요?' },
  { speaker: '2', language: 'ko', text: '목표 대비 조금 낮지만 다음 달에는 개선될 것으로 봅니다.' },
  { speaker: '1', language: 'en', text: 'Okay. Can we get the TSV defect data by Friday?', translation: '알겠습니다. 금요일까지 TSV 결함 데이터를 받을 수 있을까요?' },
  { speaker: '4', language: 'zh', text: '没问题,我们会在周五之前发送报告。', translation: '문제없습니다. 금요일 전까지 보고서를 보내드리겠습니다.' },
  { speaker: '3', language: 'ja', text: '次回の会議は来週の火曜日にしましょう。', translation: '다음 회의는 다음 주 화요일로 하죠.' },
];

const pieces = (text, spaced) => (spaced ? text.split(/(?=\s)/) : Array.from(text));

function* utteranceFrames(u, t0) {
  const spaced = !['ja', 'zh'].includes(u.language);
  const p = pieces(u.text, spaced);
  const status = u.translation ? 'original' : 'none';
  const tok = (text, i, is_final) => ({
    text,
    is_final,
    speaker: u.speaker,
    language: u.language,
    translation_status: status,
    start_ms: t0 + i * 250,
    end_ms: t0 + i * 250 + 200,
  });
  const step = spaced ? 1 : 3;
  let finalized = 0;
  for (let i = step; i <= p.length + step - 1; i += step) {
    const upto = Math.min(i, p.length);
    const newFinal = Math.max(0, upto - 2 * step);
    const tokens = [];
    for (let k = finalized; k < newFinal; k++) tokens.push(tok(p[k], k, true));
    finalized = Math.max(finalized, newFinal);
    for (let k = finalized; k < upto; k++) tokens.push(tok(p[k], k, false));
    yield { tokens };
  }
  const rest = [];
  for (let k = finalized; k < p.length; k++) rest.push(tok(p[k], k, true));
  rest.push({ text: '<end>', is_final: true });
  yield { tokens: rest };

  if (u.translation) {
    const tp = pieces(u.translation, true);
    const tr = (text, is_final) => ({
      text,
      is_final,
      speaker: u.speaker,
      language: 'ko',
      source_language: u.language,
      translation_status: 'translation',
    });
    yield { tokens: tp.slice(0, Math.ceil(tp.length / 2)).map((w) => tr(w, false)) };
    yield { tokens: tp.map((w) => tr(w, false)) };
    yield { tokens: tp.map((w) => tr(w, true)) };
  }
}

export class DemoPlayer {
  constructor(onResponse, onDone, frameMs = 200) {
    this.onResponse = onResponse;
    this.onDone = onDone;
    this.frameMs = frameMs;
    this.frames = null;
    this.timer = null;
    this.paused = false;
  }

  start() {
    this.frames = (function* () {
      let t = 0;
      for (const u of SCRIPT) {
        yield* utteranceFrames(u, t);
        t += 6000;
      }
    })();
    this.paused = false;
    this.tick();
  }

  pause() {
    this.paused = true;
    clearTimeout(this.timer);
  }

  resume() {
    if (!this.frames || !this.paused) return;
    this.paused = false;
    this.tick();
  }

  stop() {
    clearTimeout(this.timer);
    this.frames = null;
  }

  tick = () => {
    if (!this.frames || this.paused) return;
    const next = this.frames.next();
    if (next.done) {
      this.frames = null;
      this.onDone();
      return;
    }
    this.onResponse(next.value);
    this.timer = setTimeout(this.tick, this.frameMs);
  };
}
