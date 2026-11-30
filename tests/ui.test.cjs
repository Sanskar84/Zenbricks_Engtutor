// Unit harness for app.js callbacks. No microphone, browser, or paid API required.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

function harness(configured = true) {
  class Element {
    constructor(id = '', className = '') {
      this.id = id; this.className = className; this.children = []; this.handlers = {};
      this.hidden = false; this.disabled = false; this.textContent = ''; this.value = '';
      this.classList = { add() {}, remove() {}, toggle() {} };
    }
    append(...children) { children.forEach(c => { c.parent = this; this.children.push(c); }); }
    prepend(child) { child.parent = this; this.children.unshift(child); }
    replaceChildren(...children) { this.children = []; this.append(...children); }
    remove() { this.parent.children = this.parent.children.filter(c => c !== this); }
    cloneNode() {
      const copy = new Element(this.id, this.className);
      copy.append(...this.children.map(c => c.cloneNode())); return copy;
    }
    querySelector(selector) { return walk(this).find(e => selector === 'span' ? e.id === 'record-label' : e.className === selector.slice(1)); }
    addEventListener(name, fn) { this.handlers[name] = fn; }
    async click() { if (!this.disabled) await this.handlers.click?.({}); }
    setAttribute() {}
    close() { this.open = false; }
  }
  function walk(element) { return [element, ...element.children.flatMap(walk)]; }
  const root = new Element();
  const html = fs.readFileSync(path.join(__dirname, '../static/index.html'), 'utf8');
  const ids = [...html.matchAll(/id="([^"]+)"/g)].map(m => m[1]);
  const nodes = Object.fromEntries(ids.map(id => [id, new Element(id)]));
  root.append(...Object.values(nodes).filter(n => !['welcome', 'begin'].includes(n.id)));
  nodes.chat.append(nodes.welcome); nodes.welcome.append(nodes.begin);
  nodes.corrections.append(new Element('', 'empty-note'));
  nodes.record.append(new Element('record-label'));
  const get = id => walk(root).find(e => e.id === id);
  const sent = [], recorders = [], sockets = [];
  let micCalls = 0;
  class Socket {
    static OPEN = 1;
    constructor() { this.readyState = 1; sockets.push(this); }
    send(data) { sent.push(JSON.parse(data)); }
  }
  class Recorder {
    static isTypeSupported() { return true; }
    constructor() { this.state = 'inactive'; recorders.push(this); }
    start() { this.state = 'recording'; }
    stop() { this.state = 'inactive'; } // onstop deliberately deferred by test
  }
  const context = vm.createContext({
    document: { getElementById: get, createElement: () => new Element(), createTextNode: text => Object.assign(new Element(), {textContent: text}),
      querySelectorAll: selector => selector === '.topic' ? [] : ['record', 'send', 'begin'].map(get).filter(Boolean) },
    window: { addEventListener() {} }, location: {protocol: 'http:', host: 'localhost'},
    navigator: {mediaDevices: {getUserMedia: async () => { micCalls++; return {getTracks: () => [{stop() {}}]}; }}},
    WebSocket: Socket, MediaRecorder: Recorder, performance: {now: () => 100},
    setTimeout: () => 1, clearTimeout() {}, URL: {revokeObjectURL() {}}, Blob,
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8'), context);
  const receive = message => sockets[0].onmessage({data: JSON.stringify(message)});
  receive({type: 'connected', configured});
  return {get, sent, recorders, receive, micCalls: () => micCalls};
}
const metrics = {turns: 0, level: 'Beginner', average_latency_ms: null, latency_samples: 0};

test('cancel acknowledgement does not replace the explicit Stop message', async () => {
  const h = harness(); await h.get('stop').click();
  h.receive({type: 'cancelled', request_id: h.sent.at(-1).request_id});
  assert.equal(h.get('status').textContent, 'Stopped. Ask something new.');
});

test('repeated resets restore onboarding and a working begin button', async () => {
  const h = harness();
  for (let i = 0; i < 2; i++) {
    await h.get('begin').click();
    assert.equal(h.sent.at(-1).type, 'topic');
    h.receive({type: 'transcript', request_id: h.sent.at(-1).request_id, text: 'hello'});
    assert.equal(h.get('welcome'), undefined);
    h.get('corrections').replaceChildren();
    await h.get('reset').click();
    h.receive({type: 'reset', request_id: h.sent.at(-1).request_id, ...metrics});
    assert.ok(h.get('welcome')); assert.ok(h.get('begin'));
    assert.ok(h.get('corrections').querySelector('.empty-note'));
  }
  await h.get('begin').click(); assert.equal(h.sent.at(-1).type, 'topic');
});

test('speech timeout restores the retry control after it was hidden', async () => {
  const h = harness();
  await h.get('begin').click();
  h.receive({type: 'reply', request_id: h.sent.at(-1).request_id,
    reply: {spoken_reply: 'Hello', correction: null}, metrics});
  await h.get('retry-audio').click();
  assert.equal(h.get('audio-controls').hidden, true);
  h.receive({type: 'audio_error', request_id: h.sent.at(-1).request_id, message: 'Voice timed out'});
  assert.equal(h.get('audio-controls').hidden, false);
  assert.equal(h.get('retry-audio').disabled, false);
});

test('cancel then record starts a new recording before old onstop; old errors cannot stop it', async () => {
  const h = harness(); await h.get('record').click();
  const old = h.recorders[0]; await h.get('stop').click();
  await h.get('record').click();
  assert.equal(h.micCalls(), 2); assert.equal(h.recorders[1].state, 'recording');
  old.onerror(); await old.onstop();
  assert.equal(h.recorders[1].state, 'recording');
  assert.equal(h.sent.some(m => m.type === 'turn'), false);
});

test('missing configuration disables both input and send', () => {
  const h = harness(false);
  assert.equal(h.get('text-input').disabled, true);
  assert.equal(h.get('send').disabled, true);
});
