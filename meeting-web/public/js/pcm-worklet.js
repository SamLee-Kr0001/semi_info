/**
 * AudioWorklet: 마이크 Float32 → 16kHz mono PCM s16le, 약 100ms 단위로 메인 스레드에 전달.
 * iOS Safari 등은 AudioContext 샘플레이트를 바꿀 수 없으므로 여기서 선형 보간으로 리샘플한다.
 */
const TARGET_RATE = 16000;
const CHUNK_SAMPLES = 1600; // 100ms @16kHz

class PcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / TARGET_RATE;
    this.pos = 0; // 다음 출력 샘플의 입력 위치 (현재 블록 기준)
    this.last = 0; // 이전 블록의 마지막 샘플 (보간용)
    this.out = new Int16Array(CHUNK_SAMPLES);
    this.outLen = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0) return true;
    const ch = input[0];
    const n = ch.length;
    // 위치 p 의 값: p<0 이면 이전 블록 마지막 샘플과 보간
    while (this.pos < n - 1) {
      const i = Math.floor(this.pos);
      const frac = this.pos - i;
      const a = i < 0 ? this.last : ch[i];
      const b = ch[i + 1];
      let v = a + (b - a) * frac;
      v = Math.max(-1, Math.min(1, v));
      this.out[this.outLen++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.outLen === CHUNK_SAMPLES) {
        const buf = this.out.buffer.slice(0);
        this.port.postMessage(buf, [buf]);
        this.outLen = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= n;
    this.last = ch[n - 1];
    return true;
  }
}

registerProcessor('pcm-processor', PcmProcessor);
