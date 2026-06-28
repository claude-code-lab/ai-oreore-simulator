/* ===== Language ===== */
let lang = 'ja';

function toggleLang() {
  lang = lang === 'ja' ? 'en' : 'ja';
  document.getElementById('btn-lang').textContent = lang === 'ja' ? 'EN' : 'JP';
  applyLang();
}

function applyLang() {
  document.querySelectorAll('[data-ja]').forEach(el => {
    const text = el.getAttribute(`data-${lang}`);
    if (text) el.innerHTML = text;
  });
  document.querySelectorAll('[data-ja-placeholder]').forEach(el => {
    el.placeholder = el.getAttribute(`data-${lang}-placeholder`) || el.placeholder;
  });
}

/* ===== Screen navigation ===== */
function showScreen(id) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById(id).classList.add('active');
}

function showScenarioSelect() {
  loadScenarios();
  showScreen('screen-scenario');
}

/* ===== Scenarios ===== */
async function loadScenarios() {
  const list = document.getElementById('scenario-list');
  list.innerHTML = '';
  try {
    const res = await fetch('/api/scenarios');
    const scenarios = await res.json();
    scenarios.forEach(s => {
      const diffLabel = { easy: 'かんたん', medium: 'ふつう', hard: 'むずかしい' };
      const diffLabelEn = { easy: 'Easy', medium: 'Medium', hard: 'Hard' };
      const diffClass = { easy: 'diff-easy', medium: 'diff-medium', hard: 'diff-hard' };
      const card = document.createElement('div');
      card.className = 'scenario-card';
      card.innerHTML = `
        <div class="scenario-card-info">
          <div class="scenario-name">${s.name}</div>
          <div class="scenario-desc">${s.description}</div>
        </div>
        <span class="difficulty-badge ${diffClass[s.difficulty]}"
              data-ja="${diffLabel[s.difficulty]}"
              data-en="${diffLabelEn[s.difficulty]}">
          ${lang === 'ja' ? diffLabel[s.difficulty] : diffLabelEn[s.difficulty]}
        </span>`;
      card.onclick = () => { unlockAudio(); startSession(s.id); };
      list.appendChild(card);
    });
  } catch (e) {
    list.innerHTML = '<p style="color:#ef4444">シナリオの読み込みに失敗しました。サーバーを確認してください。</p>';
  }
}

/* ===== Session & Call ===== */
let sessionId = null;
let ws = null;
let timerInterval = null;
let timerSec = 0;
let isWaiting = false;
let recognition = null;
let _requiredCheckpoints = 0;
let _detectedCheckpoints = new Set();

async function startSession(scenarioId) {
  // Reset all call state from any previous session
  if (ws) { try { ws.close(); } catch (_) {} ws = null; }
  if (recognition) { try { recognition.stop(); } catch (_) {} recognition = null; }
  _abQueue.length = 0;
  _audioPlaying = false;
  _resetStream();
  isWaiting = false;
  _requiredCheckpoints = 0;
  _detectedCheckpoints = new Set();
  document.getElementById('player-input').disabled = false;
  document.querySelector('.btn-send').disabled = false;
  document.querySelector('.btn-hangup').disabled = true;  // locked until checkpoints met
  document.getElementById('call-status-text').textContent = '通話中';
  document.querySelector('.call-dot').style.background = '';
  document.querySelector('.call-dot').style.animation = '';
  const cpPanel = document.getElementById('checkpoint-panel');
  if (cpPanel) cpPanel.style.display = 'none';
  const cpList = document.getElementById('checkpoint-list');
  if (cpList) cpList.innerHTML = '';
  const cpHint = document.getElementById('checkpoint-hint');
  if (cpHint) cpHint.textContent = '';

  try {
    const res = await fetch('/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scenario_id: scenarioId }),
    });
    const data = await res.json();
    sessionId = data.session_id;

    document.getElementById('caller-name').textContent = data.scammer_name;
    document.getElementById('chat-area').innerHTML = '';
    showScreen('screen-call');
    startTimer();
    initCheckpoints(data.required_checkpoints || 0);

    // Connect WebSocket
    const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${protocol}://${location.host}/ws/${sessionId}`);
    ws.onmessage = handleWsMessage;
    ws.onclose = () => { /* handled in game_over */ };

    // Play opening line
    appendBubble('scammer', data.opening_line, data.opening_emotion);
    playOpeningAudio(sessionId);

  } catch (e) {
    alert('サーバーに接続できませんでした。');
  }
}

async function playOpeningAudio(sid) {
  try {
    const res = await fetch(`/api/session/${sid}/audio_opening`);
    if (!res.ok) return;
    const blob = await res.blob();
    playAudioBlob(blob);
  } catch (_) { /* TTS optional */ }
}

/* ===== Streaming state ===== */
let _streamBubble = null;   // live bubble element being typed into
let _streamText = '';       // accumulated text for the current turn

function _getOrCreateStreamBubble() {
  if (_streamBubble) return _streamBubble;
  hideTypingIndicator();
  const area = document.getElementById('chat-area');
  const el = document.createElement('div');
  el.className = 'bubble bubble-scammer';
  const callerName = document.getElementById('caller-name').textContent || '詐欺師';
  el.innerHTML = `<div class="bubble-label">${callerName}</div><div class="bubble-text stream-text"></div>`;
  area.appendChild(el);
  area.scrollTop = area.scrollHeight;
  _streamBubble = el;
  return el;
}

function _resetStream() {
  _streamBubble = null;
  _streamText = '';
}

function handleWsMessage(evt) {
  const msg = JSON.parse(evt.data);

  // ── Live token streaming ──────────────────────────────────────────────
  if (msg.type === 'token') {
    _streamText += msg.text;   // accumulate raw (tags included)
    const el = _getOrCreateStreamBubble();
    // Strip complete [tag] patterns and hide any partial tag at end of buffer
    const display = _streamText
      .replace(/\[\w+\]/g, '')   // complete tags like [calm], [urgent]
      .replace(/\[\w*$/, '');    // partial tag at buffer tail e.g. "[cal"
    el.querySelector('.stream-text').textContent = display;
    document.getElementById('chat-area').scrollTop = 99999;
    return;
  }

  // ── Audio chunk: pass HTTP URL directly to <audio> (no blob conversion) ─
  if (msg.type === 'audio_chunk') {
    enqueueUrl(msg.url);
    return;
  }

  // ── Turn complete ─────────────────────────────────────────────────────
  if (msg.type === 'message_done') {
    // Finalize the streaming bubble (add emotion tag if needed)
    if (_streamBubble) {
      const emoLabel = emotionLabel[msg.emotion]?.[lang] || '';
      if (emoLabel) {
        const tag = document.createElement('div');
        tag.className = 'emotion-tag';
        tag.textContent = emoLabel;
        _streamBubble.appendChild(tag);
      }
    }
    _resetStream();
    enableInput();
    return;
  }

  // ── Legacy fallback (non-streaming message) ───────────────────────────
  if (msg.type === 'message') {
    hideTypingIndicator();
    _resetStream();
    appendBubble('scammer', msg.message, msg.emotion);
    enableInput();
    return;
  }

  if (msg.type === 'checkpoint_detected') {
    addCheckpoint(msg.id, msg.label, msg.detected, msg.required);
    return;
  }

  if (msg.type === 'thinking') {
    showTypingIndicator();
    return;
  }

  if (msg.type === 'game_over') {
    _resetStream();
    endCall();
    showResult(msg.result, msg.info);
    return;
  }

  if (msg.type === 'error') {
    hideTypingIndicator();
    _resetStream();
    appendSystemMsg('エラー: ' + msg.message);
    enableInput();
  }
}

function sendMessage() {
  const input = document.getElementById('player-input');
  const text = input.value.trim();
  if (!text || isWaiting || !ws) return;

  appendBubble('player', text);
  input.value = '';
  disableInput();

  ws.send(JSON.stringify({ text }));
}

function playerHangup() {
  if (_detectedCheckpoints.size < _requiredCheckpoints) return;
  appendSystemMsg(lang === 'ja' ? '電話を切りました。' : 'You hung up.');
  endCall();
  showResult('player_hangup', {
    rating: 3,
    label: lang === 'ja' ? '詐欺を見破った！' : 'Scam Detected!',
    message: lang === 'ja'
      ? `${_detectedCheckpoints.size}個の怪しい点を見つけて電話を切りました！`
      : `You found ${_detectedCheckpoints.size} red flags and hung up!`,
    explanation: lang === 'ja'
      ? '怪しい点を確認してから電話を切るのは正しい判断です。家族や警察に相談しましょう。'
      : 'Confirming suspicious signs before hanging up is the right call. Consult family or police.',
  });
}

/* ===== Timer ===== */
function startTimer() {
  timerSec = 0;
  clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    timerSec++;
    const m = Math.floor(timerSec / 60);
    const s = timerSec % 60;
    document.getElementById('call-timer').textContent = `${m}:${String(s).padStart(2, '0')}`;
  }, 1000);
}

function endCall() {
  clearInterval(timerInterval);
  if (ws) { ws.close(); ws = null; }
  document.getElementById('call-status-text').textContent = lang === 'ja' ? '通話終了' : 'Call Ended';
  document.querySelector('.call-dot').style.background = '#ef4444';
  document.querySelector('.call-dot').style.animation = 'none';
  disableInput(true);
}

/* ===== Chat Bubbles ===== */
const emotionEmoji = { calm: '', urgent: '😰', angry: '😡', pleading: '😢' };
const emotionLabel = {
  calm: { ja: '', en: '' },
  urgent: { ja: '（焦り）', en: '(urgent)' },
  angry:  { ja: '（怒り）', en: '(angry)' },
  pleading: { ja: '（懇願）', en: '(pleading)' },
};

function appendBubble(who, text, emotion = 'calm') {
  const area = document.getElementById('chat-area');
  const el = document.createElement('div');
  el.className = `bubble bubble-${who}`;

  const label = who === 'scammer'
    ? (document.getElementById('caller-name').textContent || '詐欺師')
    : (lang === 'ja' ? 'あなた' : 'You');

  const emoLabel = emotionLabel[emotion]?.[lang] || '';
  el.innerHTML = `
    <div class="bubble-label">${label}</div>
    <div class="bubble-text">${escHtml(text)}</div>
    ${emoLabel ? `<div class="emotion-tag">${emoLabel}</div>` : ''}
  `;
  area.appendChild(el);
  area.scrollTop = area.scrollHeight;
}

function appendSystemMsg(text) {
  const area = document.getElementById('chat-area');
  const el = document.createElement('div');
  el.style.cssText = 'text-align:center;color:#64748b;font-size:12px;padding:8px;';
  el.textContent = text;
  area.appendChild(el);
  area.scrollTop = area.scrollHeight;
}

let typingEl = null;
let typingTimer = null;

function showTypingIndicator() {
  if (typingEl) return;
  const area = document.getElementById('chat-area');
  typingEl = document.createElement('div');
  typingEl.className = 'bubble bubble-scammer bubble-typing';
  typingEl.innerHTML = `
    <div class="bubble-label">${document.getElementById('caller-name').textContent}</div>
    <div class="bubble-text" id="typing-text">${lang === 'ja' ? '…入力中' : '…typing'}</div>`;
  area.appendChild(typingEl);
  area.scrollTop = area.scrollHeight;

  // After 15s, show a hint that it's taking a while
  typingTimer = setTimeout(() => {
    const t = document.getElementById('typing-text');
    if (t) t.textContent = lang === 'ja' ? '…（少々お待ちください）' : '…(please wait)';
  }, 15000);
}

function hideTypingIndicator() {
  if (typingTimer) { clearTimeout(typingTimer); typingTimer = null; }
  if (typingEl) { typingEl.remove(); typingEl = null; }
}

/* ===== Input helpers ===== */
function disableInput(permanent = false) {
  isWaiting = true;
  document.getElementById('player-input').disabled = true;
  document.querySelector('.btn-send').disabled = true;
  if (permanent) document.querySelector('.btn-hangup').disabled = true;
}
function enableInput() {
  isWaiting = false;
  document.getElementById('player-input').disabled = false;
  document.querySelector('.btn-send').disabled = false;
  document.getElementById('player-input').focus();
}

/* ===== Result Screen ===== */
const ratingStars = ['', '⭐', '⭐⭐', '⭐⭐⭐'];

function showResult(resultKey, info) {
  document.getElementById('result-rating').textContent = ratingStars[info.rating] || '💀';
  document.getElementById('result-label').textContent = info.label;
  document.getElementById('result-message').textContent = info.message;

  const lossEl = document.getElementById('result-loss');
  if (info.fake_loss) {
    lossEl.style.display = '';
    lossEl.textContent = lang === 'ja'
      ? `想定被害額：¥${info.fake_loss.toLocaleString()}`
      : `Estimated loss: ¥${info.fake_loss.toLocaleString()}`;
  } else {
    lossEl.style.display = 'none';
  }

  document.getElementById('result-explanation').textContent = info.explanation;
  setTimeout(() => showScreen('screen-result'), 800);
}

/* ===== Voice Input ===== */
function toggleMic() {
  if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
    alert(lang === 'ja' ? 'このブラウザは音声入力に対応していません。' : 'Speech recognition not supported.');
    return;
  }
  const btn = document.getElementById('btn-mic');
  if (recognition) {
    recognition.stop();
    recognition = null;
    btn.classList.remove('active');
    return;
  }
  const SRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new SRec();
  recognition.lang = 'ja-JP';
  recognition.continuous = false;
  recognition.interimResults = false;
  recognition.onresult = e => {
    const txt = e.results[0][0].transcript;
    document.getElementById('player-input').value = txt;
    btn.classList.remove('active');
    recognition = null;
    sendMessage();
  };
  recognition.onerror = () => { btn.classList.remove('active'); recognition = null; };
  recognition.onend = () => { btn.classList.remove('active'); recognition = null; };
  recognition.start();
  btn.classList.add('active');
}

/* ===== Audio (Web Audio API only — no <audio> elements) ===== */
// Root cause of MEDIA_ERR_DECODE: macOS releases audio hardware after ~10 s
// of silence. Fix: keep an AudioContext alive with a sub-sonic oscillator
// (0.5 Hz, gain 0.00001 — completely inaudible) that never stops running.
// All TTS is decoded in JS via decodeAudioData → no HTMLMediaElement involved.

let _ctx = null;
const _abQueue = [];
let _audioPlaying = false;
let _audioUnlocked = false;

function _createCtx() {
  try {
    _ctx = new (window.AudioContext || window.webkitAudioContext)();
    const g = _ctx.createGain();
    g.gain.value = 0.00001;
    const o = _ctx.createOscillator();
    o.frequency.value = 0.5;   // sub-sonic: inaudible but keeps pipeline active
    o.connect(g);
    g.connect(_ctx.destination);
    o.start();
    _ctx.onerror = () => { console.warn('[audio] ctx error'); _ctx = null; };
  } catch (e) {
    console.warn('[audio] ctx init failed:', e.message);
    _ctx = null;
  }
}

function unlockAudio() {
  if (_audioUnlocked) return;
  _audioUnlocked = true;
  _createCtx();
}

async function _playArrayBuffer(ab) {
  if (!_ctx) _createCtx();
  if (!_ctx) return;
  try {
    if (_ctx.state === 'suspended') await _ctx.resume();
    const buf = await _ctx.decodeAudioData(ab);
    await new Promise((resolve) => {
      const src = _ctx.createBufferSource();
      src.buffer = buf;
      src.connect(_ctx.destination);
      src.onended = resolve;
      src.start(0);
    });
  } catch (e) {
    console.warn('[audio]', e.name, e.message);
    if (_ctx?.state === 'closed') _ctx = null;
  }
}

async function _drainQueue() {
  _audioPlaying = true;
  while (_abQueue.length > 0) {
    await _playArrayBuffer(_abQueue.shift());
  }
  _audioPlaying = false;
}

function _enqueue(ab) {
  _abQueue.push(ab);
  if (!_audioPlaying) _drainQueue();
}

function enqueueUrl(url) {
  fetch(url)
    .then(r => r.ok ? r.arrayBuffer() : Promise.reject(r.status))
    .then(ab => _enqueue(ab))
    .catch(e => console.warn('[audio] fetch failed:', url, e));
}

function playAudioBlob(blob) {
  blob.arrayBuffer().then(ab => _enqueue(ab)).catch(() => {});
}

/* ===== Keyboard ===== */
document.addEventListener('keydown', e => {
  // e.isComposing is true during Japanese IME composition — don't send then
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    const input = document.getElementById('player-input');
    if (document.activeElement === input) {
      e.preventDefault();
      sendMessage();
    }
  }
});

/* ===== Checkpoints ===== */
function initCheckpoints(required) {
  _requiredCheckpoints = required;
  _detectedCheckpoints = new Set();
  const panel = document.getElementById('checkpoint-panel');
  if (required === 0) {
    // No checkpoints: hangup always available
    document.querySelector('.btn-hangup').disabled = false;
    panel.style.display = 'none';
  } else {
    panel.style.display = '';
    _updateCheckpointUI();
  }
}

function addCheckpoint(id, label, detected, required) {
  if (_detectedCheckpoints.has(id)) return;
  _detectedCheckpoints.add(id);

  const list = document.getElementById('checkpoint-list');
  const item = document.createElement('div');
  item.className = 'checkpoint-item';
  item.textContent = label;
  list.appendChild(item);

  _updateCheckpointUI();
}

function _updateCheckpointUI() {
  const d = _detectedCheckpoints.size;
  const r = _requiredCheckpoints;
  const countEl = document.getElementById('checkpoint-count');
  const hintEl = document.getElementById('checkpoint-hint');
  const btn = document.querySelector('.btn-hangup');

  countEl.textContent = `${d} / ${r}`;
  if (d >= r) {
    countEl.classList.add('complete');
    hintEl.textContent = lang === 'ja' ? '📵 電話を切る準備ができました！' : '📵 Ready to hang up!';
    hintEl.classList.add('ready');
    btn.disabled = false;
  } else {
    countEl.classList.remove('complete');
    const left = r - d;
    hintEl.textContent = lang === 'ja'
      ? `あと${left}個の怪しい点を確認してください`
      : `Find ${left} more red flag${left > 1 ? 's' : ''} to hang up`;
    hintEl.classList.remove('ready');
    btn.disabled = true;
  }
}

/* ===== Utilities ===== */
function escHtml(t) {
  return t.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
