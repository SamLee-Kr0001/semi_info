import {
  applyFinalTokens,
  assignSpeakerLetters,
  buildView,
  emptyTranscript,
  formatTime,
  namespaceSpeakers,
  splitTokens,
} from './transcript.js';
import { LANGUAGES, languageName } from './languages.js';
import { SonioxSession } from './soniox.js';
import { Mic, MIC_SAMPLE_RATE } from './mic.js';
import { DemoPlayer } from './demo.js';
import { localMinutes, minutesToMarkdown, requestMinutes, transcriptLines } from './minutes.js';

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') n.className = v;
    else if (k === 'text') n.textContent = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) n.append(c);
  return n;
};

/* ------------------------------------------------------------------ */
/* 저장소                                                              */
/* ------------------------------------------------------------------ */
const store = {
  get(key, fallback) {
    try {
      const v = localStorage.getItem(`mt/${key}`);
      return v ? { ...fallback, ...JSON.parse(v) } : fallback;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`mt/${key}`, JSON.stringify(value));
    } catch {
      /* 저장 공간 부족 등 */
    }
  },
};
const settings = store.get('settings', { langs: ['ko', 'en', 'ja', 'zh'], target: 'ko', terms: '', devKey: '', demo: false });
const saveSettings = () => store.set('settings', settings);

function loadHistory() {
  try {
    return JSON.parse(localStorage.getItem('mt/history') || '[]');
  } catch {
    return [];
  }
}
function saveHistory(list) {
  try {
    localStorage.setItem('mt/history', JSON.stringify(list.slice(0, 20)));
  } catch {
    /* ignore */
  }
}

let serverCfg = { reachable: false, stt: false, minutes: false };

/* ------------------------------------------------------------------ */
/* 공통 UI                                                             */
/* ------------------------------------------------------------------ */
function showView(name) {
  for (const v of ['home', 'live', 'minutes']) $(`view-${v}`).hidden = v !== name;
  document.querySelector('.toast')?.remove();
  window.scrollTo(0, 0);
}

let toastTimer;
function toast(msg, ms = 3200) {
  document.querySelector('.toast')?.remove();
  const t = el('div', { class: 'toast', role: 'status', text: msg });
  document.body.append(t);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.remove(), ms);
}

function openSheet(id) {
  $(id).hidden = false;
}
function closeSheet(id) {
  $(id).hidden = true;
}
for (const sheet of document.querySelectorAll('.sheet-backdrop')) {
  sheet.addEventListener('click', (e) => {
    if (e.target === sheet || e.target.closest('[data-close]')) closeSheet(sheet.id);
  });
}

const fmtDate = (ts) =>
  new Date(ts).toLocaleString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' });
const fmtDuration = (ms) => {
  const min = Math.max(1, Math.round(ms / 60000));
  return min >= 60 ? `${Math.floor(min / 60)}시간 ${min % 60}분` : `${min}분`;
};

/* ------------------------------------------------------------------ */
/* 홈                                                                  */
/* ------------------------------------------------------------------ */
function renderHomeLangs() {
  const box = $('home-langs');
  box.replaceChildren(
    ...Object.entries(LANGUAGES).map(([code, name]) =>
      el('button', {
        type: 'button',
        class: 'chip',
        'aria-pressed': String(settings.langs.includes(code)),
        text: name,
        onclick: () => {
          settings.langs = settings.langs.includes(code) ? settings.langs.filter((c) => c !== code) : [...settings.langs, code];
          saveSettings();
          renderHomeLangs();
        },
      }),
    ),
  );
}

function renderRecent() {
  const list = loadHistory();
  $('recent-title').textContent = list.length ? '지난 회의를 다시 보세요.' : '회의가 끝나면 여기에 모입니다.';
  $('features').hidden = list.length > 0;
  $('recent-list').replaceChildren(
    ...list.map((rec) =>
      el(
        'li',
        {},
        el(
          'button',
          { type: 'button', onclick: () => openRecord(rec) },
          el('div', { class: 'meta' }, el('strong', { text: rec.title }), el('span', { class: 'caption', text: `${fmtDate(rec.createdAt)} · ${fmtDuration(rec.durationMs)} · ${rec.attendeeCount}명` })),
          el('span', { class: 'chev', text: '›' }),
        ),
      ),
    ),
  );
}

function renderServerNote() {
  const note = $('server-note');
  if (settings.demo) {
    note.hidden = false;
    note.textContent = '데모 모드가 켜져 있습니다. 설정에서 끌 수 있어요.';
  } else if (!serverCfg.stt && !settings.devKey) {
    note.hidden = false;
    note.textContent =
      location.protocol === 'file:'
        ? '설정에서 Soniox API 키를 입력하면 실제 회의에 쓸 수 있어요. 지금은 데모로 체험할 수 있습니다.'
        : '음성 인식 서버가 아직 연결되지 않았습니다. 지금은 데모로 체험할 수 있어요.';
  } else {
    note.hidden = true;
  }
}

/* ------------------------------------------------------------------ */
/* 설정 시트                                                           */
/* ------------------------------------------------------------------ */
function renderSettings() {
  $('target-lang').replaceChildren(
    ...['ko', 'en', 'ja', 'zh'].map((code) =>
      el('button', {
        type: 'button',
        'aria-pressed': String(settings.target === code),
        text: LANGUAGES[code],
        onclick: () => {
          settings.target = code;
          saveSettings();
          renderSettings();
        },
      }),
    ),
  );
  $('terms').value = settings.terms;
  $('dev-key').value = settings.devKey;
  $('demo-toggle').checked = settings.demo;
}
$('open-settings').onclick = () => {
  renderSettings();
  openSheet('sheet-settings');
};
$('terms').oninput = (e) => {
  settings.terms = e.target.value;
  saveSettings();
};
$('dev-key').oninput = (e) => {
  settings.devKey = e.target.value.trim();
  saveSettings();
  renderServerNote();
};
$('demo-toggle').onchange = (e) => {
  settings.demo = e.target.checked;
  saveSettings();
  renderServerNote();
};

/* ------------------------------------------------------------------ */
/* 회의 진행                                                           */
/* ------------------------------------------------------------------ */
const MAX_RECONNECTS = 5;
let m = null; // 진행 중인 회의 상태

function newMeeting(demo) {
  return {
    title: $('meeting-title').value.trim() || `${new Date().toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })} 회의`,
    createdAt: Date.now(),
    demo,
    status: 'starting', // starting | recording | paused | stopping | done
    final: emptyTranscript(),
    nonFinal: [],
    view: [],
    letters: new Map(),
    names: {},
    sessionIdx: 0,
    reconnects: 0,
    session: null,
    mic: null,
    player: null,
    clock: { base: 0, since: null },
    wakeLock: null,
    filterLang: null,
    filterSpeaker: null,
    mode: 'both',
    rendered: new Map(), // seg.id → { seg, node }
    renderKey: '',
  };
}

function elapsed() {
  if (!m) return 0;
  return m.clock.base + (m.clock.since ? Date.now() - m.clock.since : 0);
}

function setStatus(status) {
  m.status = status;
  if (status === 'recording' && m.clock.since === null) m.clock.since = Date.now();
  if (status !== 'recording' && m.clock.since !== null) {
    m.clock.base += Date.now() - m.clock.since;
    m.clock.since = null;
  }
  const label = { starting: '연결 중', recording: '받아쓰는 중', paused: '일시정지', stopping: '마무리 중', done: '종료' }[status];
  $('live-status').textContent = m.demo ? `${label} · 데모` : label;
  $('live-dot').classList.toggle('pulse', status === 'recording');
  $('icon-pause').hidden = status === 'paused';
  $('icon-play').hidden = status !== 'paused';
  $('pause-btn').setAttribute('aria-label', status === 'paused' ? '계속' : '일시정지');
  $('pause-btn').disabled = !(status === 'recording' || status === 'paused');
  $('end-btn').disabled = status === 'stopping' || status === 'done';
}

setInterval(() => {
  if (m && !$('view-live').hidden) $('live-timer').textContent = formatTime(elapsed());
}, 500);

async function requestWakeLock() {
  try {
    if (m && 'wakeLock' in navigator && document.visibilityState === 'visible') m.wakeLock = await navigator.wakeLock.request('screen');
  } catch {
    /* 지원 안 함 */
  }
}
document.addEventListener('visibilitychange', () => {
  if (m && (m.status === 'recording' || m.status === 'paused') && document.visibilityState === 'visible') requestWakeLock();
});

async function getApiKey() {
  if (settings.devKey) return settings.devKey;
  const res = await fetch('/api/soniox-token', { method: 'POST' });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || !body.apiKey) throw new Error(body.error || `서버 응답 ${res.status}`);
  return body.apiKey;
}

function sttConfig() {
  const terms = settings.terms
    .split(/[,\n]/)
    .map((t) => t.trim())
    .filter(Boolean);
  return {
    model: serverCfg.sttModel || 'stt-rt-v5',
    language_hints: settings.langs,
    enable_speaker_diarization: true,
    enable_language_identification: true,
    enable_endpoint_detection: true,
    translation: { type: 'one_way', target_language: settings.target },
    ...(terms.length ? { context: { terms } } : {}),
  };
}

function handleResponse(res, idx) {
  if (!m) return;
  m.reconnects = 0;
  const tokens = namespaceSpeakers(res.tokens ?? [], idx);
  const { final, nonFinal } = splitTokens(tokens);
  m.final = applyFinalTokens(m.final, final);
  m.nonFinal = nonFinal;
  scheduleRender();
}

function promoteNonFinal() {
  if (!m || !m.nonFinal.length) return;
  m.final = applyFinalTokens(m.final, m.nonFinal.map((t) => ({ ...t, is_final: true })));
  m.nonFinal = [];
  scheduleRender();
}

function createSession() {
  const idx = ++m.sessionIdx;
  const meeting = m;
  const session = new SonioxSession({
    getApiKey,
    config: sttConfig(),
    sampleRate: MIC_SAMPLE_RATE,
    onResponse: (res) => handleResponse(res, idx),
    onError: (msg, fatal) => {
      toast(msg);
      if (fatal) meeting.reconnects = MAX_RECONNECTS;
    },
    onClose: (expected) => {
      if (meeting.session !== session) return;
      meeting.session = null;
      promoteNonFinal();
      meeting.onSessionClosed?.();
      if (!expected && (meeting.status === 'recording' || meeting.status === 'paused')) {
        meeting.reconnects += 1;
        if (meeting.reconnects > MAX_RECONNECTS) {
          toast('음성 인식에 연결할 수 없어 회의를 종료합니다.');
          finishMeeting();
        }
        // 그 외에는 다음 오디오 청크가 도착하면 새 세션이 자동으로 열린다.
      }
    },
  });
  m.session = session;
  return session;
}

function onAudioChunk(chunk) {
  if (!m || m.status !== 'recording') return;
  let s = m.session;
  if (!s || !s.isActive) {
    if (m.reconnects > MAX_RECONNECTS) return;
    s = createSession();
  }
  s.sendAudio(chunk);
}

const meterBars = [...document.querySelectorAll('#meter i')];
function onLevel(level) {
  meterBars.forEach((b, i) => {
    const shape = 0.45 + 0.55 * Math.sin(((i + 1) / (meterBars.length + 1)) * Math.PI);
    b.style.height = `${Math.max(4, Math.round(level * shape * 20))}px`;
  });
}

async function startMeeting(forceDemo = false) {
  let demo = forceDemo || settings.demo;
  const fallbackToDemo = !demo && !serverCfg.stt && !settings.devKey;
  if (fallbackToDemo) demo = true;
  m = newMeeting(demo);
  $('live-title').textContent = m.title;
  $('stream').replaceChildren();
  $('filters').hidden = true;
  $('live-empty').hidden = false;
  $('jump').hidden = true;
  setMode('both');
  showView('live');
  $('meter').hidden = demo;
  if (fallbackToDemo) toast('음성 인식 서버가 설정되지 않아 데모로 시작합니다.');
  setStatus('starting');
  renderLive();

  if (demo) {
    const idx = ++m.sessionIdx;
    m.player = new DemoPlayer(
      (res) => handleResponse(res, idx),
      () => {
        promoteNonFinal();
        if (m?.status === 'recording') {
          setStatus('paused');
          toast('데모 회의가 끝났습니다. ‘회의 종료’를 눌러 회의록을 만들어 보세요.', 5000);
        }
      },
      demoFrameMs,
    );
    setStatus('recording');
    m.player.start();
    return;
  }

  try {
    m.mic = new Mic(onAudioChunk, onLevel);
    await m.mic.start();
    setStatus('recording');
    requestWakeLock();
  } catch (e) {
    m.mic?.stop();
    m = null;
    showView('home');
    toast(e.name === 'NotAllowedError' ? '마이크 권한을 허용해 주세요.' : e.message || String(e), 5000);
  }
}

async function togglePause() {
  if (!m) return;
  if (m.status === 'recording') {
    setStatus('paused');
    if (m.player) m.player.pause();
    else {
      await m.mic?.pause();
      m.session?.finalize(); // 말하던 문장을 확정. 세션은 keepalive 로 유지되어 화자 구분이 이어진다.
    }
  } else if (m.status === 'paused') {
    setStatus('recording');
    if (m.player) m.player.resume();
    else await m.mic?.resume();
  }
}

/** 받아쓰기를 끝내고 남은 결과를 모두 받는다 */
async function finishMeeting() {
  if (!m || m.status === 'stopping' || m.status === 'done') return;
  setStatus('stopping');
  m.player?.stop();
  m.mic?.stop();
  m.wakeLock?.release?.().catch(() => {});
  if (m.session?.isActive) {
    await new Promise((resolve) => {
      m.onSessionClosed = resolve;
      m.session.stop();
      setTimeout(resolve, 9000);
    });
  }
  promoteNonFinal();
  setStatus('done');
  await buildMinutes();
}

/* ------------------------------------------------------------------ */
/* 실시간 화면 렌더링                                                  */
/* ------------------------------------------------------------------ */
let renderQueued = false;
function scheduleRender() {
  if (renderQueued) return;
  renderQueued = true;
  requestAnimationFrame(() => {
    renderQueued = false;
    renderLive();
  });
}

const nameOf = (letter) => (m?.names[letter] ? m.names[letter] : `화자 ${letter}`);

function nearBottom() {
  return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 160;
}

function renderLive() {
  if (!m) return;
  m.view = buildView(m.final, m.nonFinal);
  assignSpeakerLetters(m.view, m.letters);
  const segs = m.view.filter((s) => s.text || s.partialText || s.translation || s.partialTranslation);

  // 필터 칩
  const langCount = new Map();
  const speakers = [];
  for (const s of segs) {
    if (s.language) langCount.set(s.language, (langCount.get(s.language) ?? 0) + 1);
    const L = s.speaker && m.letters.get(s.speaker);
    if (L && !speakers.includes(L)) speakers.push(L);
  }
  speakers.sort();
  // 필터/이름이 바뀌면 카드를 전부 다시 그리고, 칩 목록만 바뀌면 칩만 다시 그린다.
  const chipsKey = JSON.stringify([[...langCount], speakers]);
  const layoutKey = JSON.stringify([m.filterLang, m.filterSpeaker, m.names]);
  const key = chipsKey + layoutKey;
  if (key !== m.renderKey) {
    const structural = layoutKey !== m.layoutKey;
    m.renderKey = key;
    m.layoutKey = layoutKey;
    renderFilters(langCount, speakers);
    if (structural) {
      m.rendered.clear();
      $('stream').replaceChildren();
    }
  }
  $('filters').hidden = segs.length === 0;
  $('live-empty').hidden = segs.length > 0;
  $('live-sub').textContent = `화자 ${speakers.length}명 · 발화 ${segs.length}개${langCount.size ? ` · ${[...langCount.keys()].map(languageName).join(', ')}` : ''}`;

  const visible = segs.filter(
    (s) => (!m.filterLang || s.language === m.filterLang) && (!m.filterSpeaker || m.letters.get(s.speaker) === m.filterSpeaker),
  );

  const stick = nearBottom();
  const stream = $('stream');
  const keep = new Set();
  let prev = null;
  for (const s of visible) {
    keep.add(s.id);
    let entry = m.rendered.get(s.id);
    if (!entry || entry.seg !== s) {
      const node = utteranceNode(s);
      if (entry) entry.node.replaceWith(node);
      entry = { seg: s, node };
      m.rendered.set(s.id, entry);
    }
    const expectedPos = prev ? prev.nextSibling : stream.firstChild;
    if (entry.node !== expectedPos) stream.insertBefore(entry.node, expectedPos);
    prev = entry.node;
  }
  for (const [id, entry] of m.rendered) {
    if (!keep.has(id)) {
      entry.node.remove();
      m.rendered.delete(id);
    }
  }
  if (stick) window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' });
  else $('jump').hidden = visible.length === 0;
}

function utteranceNode(s) {
  const letter = (s.speaker && m.letters.get(s.speaker)) || '?';
  const isTarget = s.kind === 'none';
  const orig = s.text.trimStart();
  const origPartial = orig ? s.partialText : s.partialText.trimStart();
  const tr = s.translation.trimStart();
  const trPartial = tr ? s.partialTranslation : s.partialTranslation.trimStart();
  const hasTr = !!(tr || trPartial);
  const live = !!(s.partialText || s.partialTranslation) || (!s.closed && !hasTr && !isTarget && m.status === 'recording');

  return el(
    'li',
    { class: `utt${isTarget ? ' target' : ''}` },
    el(
      'div',
      { class: 'utt-head' },
      el('button', { type: 'button', class: 'avatar', 'aria-label': `${nameOf(letter)} 이름 바꾸기`, text: letter, onclick: () => openRename(letter) }),
      el('div', { class: 'who' }, el('strong', { text: nameOf(letter) }), el('span', { class: 'caption', text: `${languageName(s.language)} · ${formatTime(s.startMs)}` })),
      live ? el('i', { class: 'live-dot pulse', 'aria-label': '진행 중' }) : null,
    ),
    orig || origPartial ? el('p', { class: 'orig' }, orig, origPartial ? el('span', { class: 'partial', text: origPartial }) : null) : null,
    isTarget
      ? null
      : hasTr
        ? el('p', { class: 'tr' }, tr, trPartial ? el('span', { class: 'partial', text: trPartial }) : null)
        : el('p', { class: 'pending', text: '번역 중…' }),
  );
}

function renderFilters(langCount, speakers) {
  const chip = (label, pressed, onclick, avatar) =>
    el('button', { type: 'button', class: 'chip', 'aria-pressed': String(pressed), onclick }, avatar ? el('span', { class: 'avatar sm', text: avatar }) : null, label);
  $('lang-filter').replaceChildren(
    chip('모든 언어', !m.filterLang, () => setFilter('filterLang', null)),
    ...[...langCount].map(([code, n]) =>
      chip(el('span', {}, languageName(code), ' ', el('span', { class: 'count', text: n })), m.filterLang === code, () =>
        setFilter('filterLang', m.filterLang === code ? null : code),
      ),
    ),
  );
  $('speaker-filter').replaceChildren(
    chip('모든 화자', !m.filterSpeaker, () => setFilter('filterSpeaker', null)),
    ...speakers.map((L) => chip(nameOf(L), m.filterSpeaker === L, () => setFilter('filterSpeaker', m.filterSpeaker === L ? null : L), L)),
  );
}

function setFilter(k, v) {
  m[k] = v;
  renderLive();
}

function setMode(mode) {
  if (m) m.mode = mode;
  $('stream').classList.toggle('mode-tr', mode === 'tr');
  for (const b of $('view-mode').querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
}
$('view-mode').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-mode]');
  if (b) setMode(b.dataset.mode);
});

$('jump').onclick = () => {
  $('jump').hidden = true;
  window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' });
};
window.addEventListener('scroll', () => {
  if (nearBottom()) $('jump').hidden = true;
});

/* ------------------------------------------------------------------ */
/* 화자 이름 바꾸기 (실시간/회의록 공용)                               */
/* ------------------------------------------------------------------ */
let renameTarget = null; // { letter, names, after }
function openRename(letter, names = m?.names, after = () => renderLive()) {
  if (!names) return;
  renameTarget = { letter, names, after };
  $('rename-avatar').textContent = letter;
  $('rename-title').textContent = `화자 ${letter} 이름`;
  $('rename-input').value = names[letter] ?? '';
  openSheet('sheet-rename');
  setTimeout(() => $('rename-input').focus(), 250);
}
function saveRename() {
  if (!renameTarget) return;
  const v = $('rename-input').value.trim();
  if (v) renameTarget.names[renameTarget.letter] = v;
  else delete renameTarget.names[renameTarget.letter];
  closeSheet('sheet-rename');
  renameTarget.after();
  renameTarget = null;
}
$('rename-save').onclick = saveRename;
$('rename-input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.isComposing) saveRename();
});

/* ------------------------------------------------------------------ */
/* 회의록                                                              */
/* ------------------------------------------------------------------ */
let current = null; // 표시 중인 회의록 레코드

async function buildMinutes() {
  const lines = transcriptLines(m.view, m.letters, m.names);
  const durationMs = elapsed();
  if (!lines.length) {
    m = null;
    goHome();
    toast('기록된 발화가 없어 회의록을 만들지 않았습니다.');
    return;
  }
  showView('minutes');
  $('minutes-loading').hidden = false;
  $('minutes-body').hidden = true;
  $('minutes-bar').hidden = true;
  $('minutes-sub').textContent = m.title;

  const rec = {
    id: String(m.createdAt),
    title: m.title,
    createdAt: m.createdAt,
    durationMs,
    names: { ...m.names },
    lines,
    attendeeCount: new Set(lines.map((l) => l.speaker)).size,
    languages: [...new Set(lines.map((l) => l.language).filter(Boolean))],
    minutes: null,
    generatedBy: 'local',
  };
  m = null;
  await generateInto(rec);
  saveHistory([rec, ...loadHistory().filter((r) => r.id !== rec.id)]);
  showRecord(rec);
}

async function generateInto(rec) {
  if (serverCfg.minutes) {
    try {
      rec.minutes = await requestMinutes({ title: rec.title, lines: rec.lines, durationMs: rec.durationMs });
      rec.generatedBy = 'ai';
      return;
    } catch (e) {
      toast(`AI 회의록 작성 실패: ${e.message}. 기본 회의록으로 대신합니다.`, 5000);
    }
  }
  rec.minutes = localMinutes({ title: rec.title, lines: rec.lines });
  rec.generatedBy = 'local';
}

function openRecord(rec) {
  showView('minutes');
  showRecord(rec);
}

function applyNames(rec) {
  for (const l of rec.lines) l.name = rec.names[l.speaker] || `화자 ${l.speaker}`;
  for (const a of rec.minutes.attendees) if (rec.names[a.speaker]) a.name = rec.names[a.speaker];
}

function showRecord(rec) {
  current = rec;
  applyNames(rec);
  const mm = rec.minutes;
  $('minutes-loading').hidden = true;
  $('minutes-body').hidden = false;
  $('minutes-bar').hidden = false;
  $('minutes-sub').textContent = fmtDate(rec.createdAt);

  $('m-eyebrow').textContent = rec.generatedBy === 'ai' ? '회의록 · AI 정리' : '회의록 · 기본 정리';
  $('m-title').textContent = mm.title || rec.title;
  $('m-meta').replaceChildren(
    el('span', { text: fmtDate(rec.createdAt) }),
    el('span', { text: fmtDuration(rec.durationMs) }),
    el('span', { text: `참석 ${rec.attendeeCount}명` }),
    rec.languages.length ? el('span', { text: rec.languages.map(languageName).join(' · ') }) : null,
  );
  $('m-summary').textContent = mm.summary;

  $('m-attendees').replaceChildren(
    ...mm.attendees.map((a) =>
      el(
        'div',
        { class: 'card person' },
        el('span', { class: 'avatar lg', text: a.speaker }),
        el(
          'div',
          { class: 'info' },
          el('strong', { text: a.name || `화자 ${a.speaker}` }),
          el('span', { class: 'caption', text: [a.languages?.join(', '), a.role].filter(Boolean).join(' · ') }),
        ),
        el('button', {
          type: 'button',
          class: 'rename',
          text: '이름',
          onclick: () =>
            openRename(a.speaker, rec.names, () => {
              saveHistory(loadHistory().map((r) => (r.id === rec.id ? rec : r)));
              showRecord(rec);
              if (serverCfg.minutes) toast('바뀐 이름을 요약에도 반영하려면 아래 ‘다시 작성’을 누르세요.', 4000);
            }),
        }),
      ),
    ),
    serverCfg.minutes
      ? el('button', { type: 'button', class: 'btn btn-ghost', style: 'justify-self:start', text: '회의록 다시 작성', onclick: () => regenerate(rec) })
      : null,
  );

  $('m-topics-tile').hidden = mm.topics.length === 0;
  $('m-topics').replaceChildren(
    ...mm.topics.map((t) => el('div', { class: 'topic' }, el('h3', { text: t.title }), el('ul', { class: 'bullets' }, ...t.points.map((p) => el('li', { text: p }))))),
  );

  const bullets = (id, arr, empty) =>
    $(id).replaceChildren(...(arr.length ? arr.map((x) => el('li', { text: x })) : [el('p', { class: 'section-empty', text: empty })]));
  bullets('m-decisions', mm.decisions, '확정된 결정 사항이 없습니다.');
  $('m-actions').replaceChildren(
    ...(mm.action_items.length
      ? mm.action_items.map((a) =>
          el(
            'div',
            { class: 'card action' },
            el('strong', { text: a.task }),
            el('div', { class: 'caption' }, el('span', { text: `담당 ${a.owner || '미정'}` }), el('span', { text: `기한 ${a.due || '미정'}` })),
          ),
        )
      : [el('p', { class: 'section-empty', text: '정리된 액션 아이템이 없습니다.' })]),
  );
  $('m-next-tile').hidden = !mm.open_questions.length && !mm.next_steps.length;
  bullets('m-open', mm.open_questions, '없음');
  bullets('m-next', mm.next_steps, '없음');

  $('m-transcript').replaceChildren(
    ...rec.lines.map((l) =>
      el(
        'div',
        { class: 't-line' },
        el('div', { class: 'head' }, el('span', { class: 'avatar sm', text: l.speaker }), el('strong', { text: l.name }), el('span', { class: 'caption', text: `${languageName(l.language)} · ${l.time}` })),
        el('p', { text: l.original }),
        l.translation ? el('p', { class: 'tr', text: l.translation }) : null,
      ),
    ),
  );
}

async function regenerate(rec) {
  $('minutes-loading').hidden = false;
  $('minutes-body').hidden = true;
  $('minutes-bar').hidden = true;
  window.scrollTo(0, 0);
  await generateInto(rec);
  saveHistory(loadHistory().map((r) => (r.id === rec.id ? rec : r)));
  showRecord(rec);
}

function recordMarkdown(rec) {
  return minutesToMarkdown(
    rec.minutes,
    { date: fmtDate(rec.createdAt), duration: fmtDuration(rec.durationMs), languages: rec.languages.map(languageName) },
    rec.lines,
  );
}

$('copy-btn').onclick = async () => {
  if (!current) return;
  try {
    await navigator.clipboard.writeText(recordMarkdown(current));
    toast('회의록을 복사했습니다.');
  } catch {
    toast('복사할 수 없습니다. ‘저장’을 이용해 주세요.');
  }
};
$('download-btn').onclick = () => {
  if (!current) return;
  const blob = new Blob([recordMarkdown(current)], { type: 'text/markdown;charset=utf-8' });
  const a = el('a', { href: URL.createObjectURL(blob), download: `${current.title.replace(/[\\/:*?"<>|]/g, '_')}.md` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$('share-btn').onclick = async () => {
  if (!current) return;
  const text = recordMarkdown(current);
  if (navigator.share) {
    try {
      await navigator.share({ title: current.title, text });
    } catch {
      /* 사용자가 취소 */
    }
  } else $('copy-btn').click();
};

/* ------------------------------------------------------------------ */
/* 버튼 연결 & 초기화                                                  */
/* ------------------------------------------------------------------ */
function goHome() {
  renderRecent();
  renderServerNote();
  showView('home');
}

$('start-btn').onclick = () => startMeeting(false);
$('demo-btn').onclick = () => startMeeting(true);
$('pause-btn').onclick = togglePause;
$('end-btn').onclick = () => {
  if (!m) return;
  $('end-desc').textContent = `${formatTime(elapsed())} 동안의 받아쓰기를 마치고 회의록을 작성합니다.`;
  openSheet('sheet-end');
};
$('end-confirm').onclick = () => {
  closeSheet('sheet-end');
  finishMeeting();
};
$('new-meeting-btn').onclick = () => {
  $('meeting-title').value = '';
  goHome();
};
window.addEventListener('beforeunload', (e) => {
  if (m && m.status !== 'done') {
    e.preventDefault();
    e.returnValue = '';
  }
});

// ?demo=fast : 테스트/시연용 빠른 데모 재생
const params = new URLSearchParams(location.search);
const demoFrameMs = params.get('demo') === 'fast' ? 20 : 200;

async function init() {
  renderHomeLangs();
  renderRecent();
  if (location.protocol === 'file:') {
    renderServerNote(); // 파일로 연 경우: 서버 없음 (데모 / Soniox 키 직접 입력)
    return;
  }
  try {
    const res = await fetch('/api/config');
    if (res.ok) serverCfg = { reachable: true, ...(await res.json()) };
  } catch {
    /* 정적 호스팅: 서버 없음 → 데모/개발 키만 사용 */
  }
  renderServerNote();
}
init();
