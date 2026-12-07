/**
 * Soniox 실시간 WebSocket 세션.
 * (첫 오디오) → 임시 키 발급 → 연결 → 설정 JSON → PCM s16le 바이너리 스트리밍
 * → 응답 토큰 수신 → 종료 시 빈 프레임("") → finished 응답 후 종료.
 * 참고: https://soniox.com/docs/api-reference/stt/websocket-api
 */
export const SONIOX_WS_URL = 'wss://stt-rt.soniox.com/transcribe-websocket';

export class SonioxSession {
  /**
   * @param {{ getApiKey: () => Promise<string>, config: object, sampleRate: number,
   *   onResponse: (r: any) => void, onError: (msg: string, fatal: boolean) => void,
   *   onOpen?: () => void, onClose: (expected: boolean) => void, url?: string }} opts
   */
  constructor(opts) {
    this.opts = opts;
    this.ws = null;
    this.state = 'idle'; // idle | connecting | open | finishing | closed
    this.queue = [];
    this.queuedBytes = 0;
    this.lastSendAt = 0;
    this.keepAliveTimer = null;
    this.finishTimer = null;
    this.stopRequested = false;
  }

  get isActive() {
    return this.state === 'connecting' || this.state === 'open' || this.state === 'finishing';
  }

  /** @param {ArrayBuffer} chunk PCM s16le mono */
  sendAudio(chunk) {
    if (this.state === 'closed' || this.state === 'finishing') return;
    if (this.state === 'idle') this.connect();
    if (this.state === 'open') {
      this.ws.send(chunk);
      this.lastSendAt = Date.now();
      return;
    }
    // 연결 전: 최대 ~30초 분량까지 버퍼링
    const max = this.opts.sampleRate * 2 * 30;
    this.queue.push(chunk);
    this.queuedBytes += chunk.byteLength;
    while (this.queuedBytes > max && this.queue.length > 1) this.queuedBytes -= this.queue.shift().byteLength;
  }

  /** 진행 중인 미확정 토큰을 즉시 확정 */
  finalize() {
    this.sendJson({ type: 'finalize' });
  }

  stop(timeoutMs = 8000) {
    this.stopRequested = true;
    if (this.state === 'idle') return this.teardown(true);
    if (this.state === 'connecting') {
      this.state = 'finishing';
      return;
    }
    if (this.state !== 'open') return;
    this.state = 'finishing';
    this.ws.send('');
    this.finishTimer = setTimeout(() => this.teardown(true), timeoutMs);
  }

  cancel() {
    this.stopRequested = true;
    this.teardown(true);
  }

  sendJson(msg) {
    if (this.state === 'open' && this.ws) {
      this.ws.send(JSON.stringify(msg));
      this.lastSendAt = Date.now();
    }
  }

  async connect() {
    this.state = 'connecting';
    let apiKey;
    try {
      apiKey = await this.opts.getApiKey();
    } catch (e) {
      this.opts.onError(`음성 인식 키를 받지 못했습니다: ${e.message ?? e}`, true);
      return this.teardown(false);
    }
    if (this.stopRequested && this.state !== 'finishing') return this.teardown(true);

    const ws = new WebSocket(this.opts.url ?? SONIOX_WS_URL);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;

    ws.onopen = () => {
      ws.send(
        JSON.stringify({
          ...this.opts.config,
          api_key: apiKey,
          audio_format: 'pcm_s16le',
          sample_rate: this.opts.sampleRate,
          num_channels: 1,
        }),
      );
      const wasFinishing = this.state === 'finishing';
      this.state = 'open';
      for (const c of this.queue) ws.send(c);
      this.queue = [];
      this.queuedBytes = 0;
      this.lastSendAt = Date.now();
      this.keepAliveTimer = setInterval(() => {
        if (Date.now() - this.lastSendAt >= 5000) this.sendJson({ type: 'keepalive' });
      }, 5000);
      this.opts.onOpen?.();
      if (wasFinishing) this.stop();
    };

    ws.onmessage = (ev) => {
      let res;
      try {
        res = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (res.error_code) {
        this.opts.onError(`음성 인식 오류 ${res.error_code}: ${res.error_message ?? ''}`, true);
        return this.teardown(false);
      }
      this.opts.onResponse(res);
      if (res.finished) this.teardown(true);
    };

    ws.onclose = (ev) => {
      if (this.state === 'closed') return;
      const expected = this.stopRequested || this.state === 'finishing';
      if (!expected) this.opts.onError(`연결이 끊어졌습니다 (code ${ev.code}). 다시 연결합니다…`, false);
      this.teardown(expected, false);
    };
  }

  teardown(expected, closeSocket = true) {
    if (this.state === 'closed') return;
    this.state = 'closed';
    clearInterval(this.keepAliveTimer);
    clearTimeout(this.finishTimer);
    this.queue = [];
    this.queuedBytes = 0;
    const ws = this.ws;
    this.ws = null;
    if (ws && closeSocket) {
      ws.onopen = ws.onmessage = ws.onclose = null;
      try {
        ws.close();
      } catch {
        /* ignore */
      }
    }
    this.opts.onClose(expected);
  }
}
