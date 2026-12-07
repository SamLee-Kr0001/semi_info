/** 마이크 캡처: getUserMedia → AudioWorklet(16kHz PCM s16le) → onChunk(ArrayBuffer) */
export const MIC_SAMPLE_RATE = 16000;

export class Mic {
  constructor(onChunk, onLevel) {
    this.onChunk = onChunk;
    this.onLevel = onLevel;
    this.ctx = null;
    this.stream = null;
    this.node = null;
    this.analyser = null;
    this.raf = 0;
  }

  async start() {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('이 브라우저는 마이크를 지원하지 않습니다. HTTPS 주소로 접속했는지 확인하세요.');
    }
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = this.ctx.createMediaStreamSource(this.stream);
    try {
      await this.ctx.audioWorklet.addModule(new URL('./pcm-worklet.js', import.meta.url));
      this.node = new AudioWorkletNode(this.ctx, 'pcm-processor');
      this.node.port.onmessage = (e) => this.onChunk(e.data);
    } catch {
      // 파일로 연 페이지(file://) 등 워클릿을 못 쓰는 환경: ScriptProcessor 로 대체
      const resampler = new Resampler(this.ctx.sampleRate, (buf) => this.onChunk(buf));
      this.node = this.ctx.createScriptProcessor(4096, 1, 1);
      this.node.onaudioprocess = (e) => resampler.push(e.inputBuffer.getChannelData(0));
    }
    src.connect(this.node);
    // 출력은 무음으로 연결해야 일부 브라우저에서 process()가 계속 호출된다.
    const mute = this.ctx.createGain();
    mute.gain.value = 0;
    this.node.connect(mute).connect(this.ctx.destination);

    if (this.onLevel) {
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 512;
      src.connect(this.analyser);
      const data = new Uint8Array(this.analyser.fftSize);
      const tick = () => {
        this.analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (const v of data) sum += (v - 128) ** 2;
        this.onLevel(Math.min(1, Math.sqrt(sum / data.length) / 40));
        this.raf = requestAnimationFrame(tick);
      };
      tick();
    }
    if (this.ctx.state === 'suspended') await this.ctx.resume();
  }

  async pause() {
    this.stream?.getTracks().forEach((t) => (t.enabled = false));
    await this.ctx?.suspend();
  }

  async resume() {
    this.stream?.getTracks().forEach((t) => (t.enabled = true));
    await this.ctx?.resume();
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.node?.disconnect();
    this.ctx?.close().catch(() => {});
    this.ctx = this.stream = this.node = this.analyser = null;
    this.onLevel?.(0);
  }
}

/** pcm-worklet.js 와 같은 16kHz 선형 보간 리샘플러 (메인 스레드용) */
class Resampler {
  constructor(inputRate, onChunk) {
    this.ratio = inputRate / MIC_SAMPLE_RATE;
    this.onChunk = onChunk;
    this.pos = 0;
    this.last = 0;
    this.out = new Int16Array(1600);
    this.outLen = 0;
  }

  push(ch) {
    const n = ch.length;
    while (this.pos < n - 1) {
      const i = Math.floor(this.pos);
      const frac = this.pos - i;
      const a = i < 0 ? this.last : ch[i];
      const v = Math.max(-1, Math.min(1, a + (ch[i + 1] - a) * frac));
      this.out[this.outLen++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.outLen === this.out.length) {
        this.onChunk(this.out.buffer.slice(0));
        this.outLen = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= n;
    this.last = ch[n - 1];
  }
}
