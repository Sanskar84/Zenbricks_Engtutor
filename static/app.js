/* Every asynchronous callback checks the current request before changing the UI. */
const $ = (id) => document.getElementById(id);
const welcomeTemplate = $('welcome').cloneNode(true);
const emptyNotesTemplate = $('corrections').querySelector('.empty-note').cloneNode(true);
let socket, currentId = 0, ready = false, configured = false;
let recording = null, audio = null, audioUrl = null, startedAt = 0;
let audioLatency = null, summaryData = null, topic = 'Everyday conversation';
let hasReply = false, turnCount = 0, latestTranscriptId = null;

function status(text, active = false) {
  $('status').textContent = text;
  $('status-dot').classList.toggle('active', active);
}
function error(text) {
  $('error').textContent = text;
  $('error').hidden = !text;
}
function updateControls() {
  document.querySelectorAll('.topic, #record, #send, #begin').forEach((b) => { b.disabled = !ready || !configured; });
  $('summary-button').disabled = !ready || !configured || !turnCount;
  $('reset').disabled = !ready;
  $('stop').disabled = !ready;
  $('retry-audio').disabled = !ready || !configured || !hasReply;
  $('text-input').disabled = !ready || !configured;
}
function send(message) {
  if (!ready || socket.readyState !== WebSocket.OPEN) {
    error('The connection was lost. Reload the page to start a fresh session.');
    return false;
  }
  socket.send(JSON.stringify(message));
  return true;
}
function clearAudio() {
  if (audio) { audio.onended = null; audio.onplaying = null; audio.pause(); audio.removeAttribute('src'); audio.load(); }
  audio = null;
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = null;
  $('audio-controls').hidden = true;
}
function stopRecording(discard = false) {
  if (!recording) return;
  const item = recording;
  recording = null;
  item.discard = discard;
  clearTimeout(item.timer);
  if (item.recorder.state !== 'inactive') item.recorder.stop();
  item.stream.getTracks().forEach((track) => track.stop());
  $('record').classList.remove('recording');
  $('record').querySelector('span').textContent = 'Tap to speak';
}
function nextRequest(type, data = {}) {
  stopRecording(true);
  clearAudio();
  error('');
  currentId += 1;
  startedAt = performance.now();
  audioLatency = null;
  send({ type, request_id: currentId, ...data });
  return currentId;
}
function addBubble(text, who) {
  $('welcome')?.remove();
  const bubble = document.createElement('div');
  bubble.className = `bubble ${who}`;
  const speaker = document.createElement('span');
  speaker.className = 'speaker';
  speaker.textContent = who === 'learner' ? 'YOU' : 'TUTOR';
  bubble.append(speaker, document.createTextNode(text));
  $('chat').append(bubble);
  $('chat').scrollTop = $('chat').scrollHeight;
}
function correctionCard(correction) {
  const card = document.createElement('div');
  card.className = 'correction';
  const label = document.createElement('small');
  label.textContent = 'A MORE NATURAL WAY';
  card.append(label);
  for (const [key, className] of [['original', 'original'], ['corrected', 'corrected'], ['explanation_hi', 'explanation']]) {
    const line = document.createElement('div');
    line.className = className;
    line.textContent = correction[key];
    if (key === 'explanation_hi') line.lang = 'hi';
    card.append(line);
  }
  return card;
}
function showMetrics(metrics) {
  turnCount = metrics.turns;
  $('turn-count').textContent = `${turnCount} exchange${turnCount === 1 ? '' : 's'}`;
  $('level').textContent = metrics.level;
  $('latency').textContent = metrics.average_latency_ms === null ? 'Playback latency: —' : `Avg. playback: ${(metrics.average_latency_ms / 1000).toFixed(1)}s · ${metrics.latency_samples} samples`;
  updateControls();
}
async function playAudio() {
  const rid = currentId;
  const player = audio;
  if (!player) return;
  try {
    await player.play();
    if (rid !== currentId || player !== audio) { player.pause(); return; }
    status('Your tutor is speaking · you can interrupt', true);
    $('play').textContent = '↺ Replay tutor response';
  } catch {
    if (rid === currentId) {
      status('Your response is ready');
      $('play').textContent = '▶ Play tutor response';
    }
  }
}
function receiveAudio(message) {
  clearAudio();
  const bytes = Uint8Array.from(atob(message.audio), (c) => c.charCodeAt(0));
  audioUrl = URL.createObjectURL(new Blob([bytes], { type: message.mime }));
  audio = new Audio(audioUrl);
  const rid = currentId;
  audio.onplaying = () => {
    if (rid === currentId && audioLatency === null) audioLatency = performance.now() - startedAt;
  };
  audio.onended = () => {
    if (rid !== currentId) return;
    status('Your turn. Take your time.');
    send({ type: 'played', request_id: rid, latency_ms: audioLatency });
  };
  audio.onerror = () => {
    if (rid === currentId) { error('This audio could not be played. Use Retry voice or read the reply.'); status('Written reply available'); }
  };
  $('audio-controls').hidden = false;
  $('play').hidden = false;
  playAudio();
}
function displaySummary(message) {
  summaryData = message;
  const root = $('summary-content');
  root.replaceChildren();
  const paragraph = (text, className = '') => {
    const p = document.createElement('p'); p.textContent = text; p.className = className; root.append(p);
  };
  const heading = (text) => { const h = document.createElement('h3'); h.textContent = text; root.append(h); };
  paragraph(`${message.metrics.turns} exchanges · ${message.metrics.level} (indicative estimate)`, 'summary-meta');
  paragraph(message.summary.overview);
  heading('Useful corrections');
  if (!message.corrections.length) paragraph('No meaningful corrections were recorded this time.');
  message.corrections.forEach((c) => root.append(correctionCard(c)));
  heading('Three things to practise');
  const list = document.createElement('ol');
  message.summary.practice.forEach((text) => { const item = document.createElement('li'); item.textContent = text; list.append(item); });
  root.append(list);
  heading('Your progress'); paragraph(message.summary.progress);
  if (message.transitions.length) paragraph(message.transitions.join('\n'));
  const avg = message.metrics.average_latency_ms;
  paragraph(avg === null ? 'No completed audio-playback latency samples yet.' : `Average response-to-playback latency: ${(avg / 1000).toFixed(1)} seconds (${message.metrics.latency_samples} completed audio samples).`, 'summary-meta');
  $('summary-dialog').showModal();
  status('Your practice notes are ready');
}
function connect() {
  socket = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws`);
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type === 'connected') {
      ready = true; configured = message.configured;
      $('connection').textContent = configured ? '● Connected' : '○ Setup needed';
      $('setup').hidden = configured; updateControls(); return;
    }
    if (message.request_id !== currentId) return;
    if (message.type === 'status') status(message.status, message.status !== 'Ready when you are');
    if (message.type === 'transcript') {
      if (latestTranscriptId !== currentId) addBubble(message.text, 'learner');
      latestTranscriptId = currentId;
    }
    if (message.type === 'reply') {
      hasReply = true;
      addBubble(message.reply.spoken_reply, 'tutor');
      if (message.reply.correction) {
        $('corrections').querySelector('.empty-note')?.remove();
        $('corrections').prepend(correctionCard(message.reply.correction));
      }
      if (message.transition) { $('adaptation').hidden = false; $('adaptation').textContent = message.transition; }
      showMetrics(message.metrics);
    }
    if (message.type === 'audio') receiveAudio(message);
    if (message.type === 'audio_error') {
      error(message.message); status('Written reply available');
      $('audio-controls').hidden = false; $('play').hidden = true;
    }
    if (message.type === 'error') { error(message.message); status('Ready to try again'); }
    if (message.type === 'metrics') showMetrics(message);
    if (message.type === 'summary') displaySummary(message);
    if (message.type === 'reset') {
      $('chat').replaceChildren(welcomeTemplate.cloneNode(true));
      $('corrections').replaceChildren(emptyNotesTemplate.cloneNode(true));
      bindBegin();
      $('text-input').value = ''; latestTranscriptId = null;
      $('summary-content').replaceChildren(); $('summary-dialog').close();
      $('adaptation').hidden = true; hasReply = false; summaryData = null;
      topic = 'Everyday conversation'; selectTopic(topic); showMetrics(message);
      status('A fresh start. Choose a topic or say hello.');
    }
  };
  socket.onclose = () => {
    ready = false; currentId += 1; stopRecording(true); clearAudio(); updateControls();
    $('connection').textContent = '○ Disconnected';
    status('Connection closed');
    error('Your connection closed. Session history is not saved on the server. Reload to start again.');
  };
  socket.onerror = () => error('Could not connect to the tutor server. Check that it is running.');
}
function selectTopic(value) {
  topic = value;
  $('topic-title').textContent = value;
  document.querySelectorAll('.topic').forEach((button) => {
    const selected = button.dataset.topic === value;
    button.classList.toggle('selected', selected); button.setAttribute('aria-pressed', String(selected));
  });
}
document.querySelectorAll('.topic').forEach((button) => {
  button.addEventListener('click', () => { selectTopic(button.dataset.topic); nextRequest('topic', { topic }); });
});
function bindBegin() {
  $('begin').addEventListener('click', () => nextRequest('topic', { topic }));
}
bindBegin();
$('text-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const text = $('text-input').value.trim();
  if (!text || !configured || !ready) return;
  nextRequest('turn', { text }); $('text-input').value = ''; status('Thinking of a helpful reply', true);
});
$('record').addEventListener('click', async () => {
  if (recording) { stopRecording(false); return; }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    error('Microphone recording needs a supported browser on localhost or HTTPS. You can type below.'); return;
  }
  const rid = nextRequest('cancel');
  status('Allow microphone access to begin');
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    if (rid !== currentId || !ready) { stream.getTracks().forEach((t) => t.stop()); return; }
    const mime = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find((type) => MediaRecorder.isTypeSupported(type));
    if (!mime) throw new Error('unsupported');
    const recorder = new MediaRecorder(stream, { mimeType: mime });
    const item = { recorder, stream, discard: false, chunks: [], timer: null };
    recording = item;
    recorder.ondataavailable = (event) => { if (event.data.size) item.chunks.push(event.data); };
    recorder.onstop = async () => {
      const recordingEndedAt = performance.now();
      clearTimeout(item.timer); stream.getTracks().forEach((t) => t.stop());
      if (recording === item) recording = null;
      if (item.discard || rid !== currentId) return;
      const blob = new Blob(item.chunks, { type: mime });
      if (!blob.size || blob.size > 8 * 1024 * 1024) { error('Please record a short answer and try again.'); return; }
      const reader = new FileReader();
      reader.onload = () => {
        if (rid !== currentId) return;
        nextRequest('turn', { audio: String(reader.result).split(',')[1], mime });
        startedAt = recordingEndedAt;
        status('Listening to your words', true);
      };
      reader.onerror = () => { if (rid === currentId) error('Could not read this recording. Please try again.'); };
      reader.readAsDataURL(blob);
    };
    recorder.onerror = () => {
      if (rid !== currentId || recording !== item) return;
      stopRecording(true); error('Recording failed. Please try again.'); status('Recording stopped');
    };
    recorder.start();
    item.timer = setTimeout(() => { if (recording === item) stopRecording(false); }, 60_000);
    $('record').classList.add('recording'); $('record').querySelector('span').textContent = 'Send recording';
    status('Listening… tap again to send', true);
  } catch {
    stream?.getTracks().forEach((t) => t.stop());
    if (rid === currentId) { error('Microphone unavailable. Allow microphone access in your browser, or type your answer.'); status('Ready when you are'); }
  }
});
$('stop').addEventListener('click', () => { nextRequest('cancel'); status('Stopped. Ask something new.'); });
$('summary-button').addEventListener('click', () => nextRequest('summary'));
$('reset').addEventListener('click', () => nextRequest('reset'));
$('retry-audio').addEventListener('click', () => nextRequest('retry_audio'));
$('play').addEventListener('click', playAudio);
$('close-summary').addEventListener('click', () => $('summary-dialog').close());
$('download').addEventListener('click', () => {
  if (!summaryData) return;
  const s = summaryData;
  const notes = ['# English Practice notes', '', s.summary.overview, '', '## Corrections',
    ...s.corrections.map((c) => `${c.original}\n→ ${c.corrected}\n${c.explanation_hi}\n`),
    '## Three things to practise', ...s.summary.practice.map((p, i) => `${i + 1}. ${p}`),
    '', '## Progress', s.summary.progress, ...s.transitions, '', '## Measured session metrics', JSON.stringify(s.metrics, null, 2)].join('\n');
  const url = URL.createObjectURL(new Blob([notes], { type: 'text/markdown;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = 'english-practice-notes.md'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
window.addEventListener('pagehide', () => { stopRecording(true); clearAudio(); socket?.close(); });
updateControls(); connect();
