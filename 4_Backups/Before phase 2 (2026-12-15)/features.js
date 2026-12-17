// Styles (girls / boys / neutral), turning 3D products and the live product camera. Used by app.js and simple.js.

// ---------- girls / boys / neutral look ----------
const THEMES = { girls: 'Girl', boys: 'Boy', neutral: 'Neutral' };
// Asked every time NOVA is opened (a new tab); a refresh of the same tab keeps the answer.
function saveTheme(t) { sessionStorage.setItem('nova-theme', t); applyTheme(); tellStyle(); }
function tellStyle() { if (state.theme) send({ type: 'activity', what: 'style', style: state.theme }); }
const tellActivity = (what, products) => send({ type: 'activity', what, products });  // for the context service
function applyTheme() {
  const t = sessionStorage.getItem('nova-theme');
  state.theme = THEMES[t] ? t : null;
  document.body.dataset.theme = state.theme || 'neutral';
}
const plain = (text) => String(text || '').replace(/[<>&"'`]/g, '');

// ---------- turning a 3D product ----------
let grab = null, letGoAt = 0;
const LET_GO = 350;  // ms without a pinch before the model is released (a shorter flicker does not drop it)
function setRotating(id) { state.rotating = id; grab = null; letGoAt = 0; updateViewer(); }
function updateViewer() {
  const v = document.querySelector('.viewer');
  if (!v) return;
  v.classList.toggle('turning', !!state.rotating);
  v.querySelector('.viewer-hint > span:last-child').textContent = state.rotating
    ? 'Keep pinching and move your hand · open your fingers to let go' : 'Pinch and hold to turn it · or drag with the mouse';
}
function rotateByHand(msg) {
  // Pinched fingers hold the model: moving the hand turns it, twisting the hand rolls it. Opening the fingers lets go.
  if (msg.pose !== 'pinch' || !msg.landmarks) {
    grab = null;
    letGoAt ||= performance.now();
    if (performance.now() - letGoAt > LET_GO) setRotating(null);
    return;
  }
  letGoAt = 0;
  const w = msg.landmarks[0], m = msg.landmarks[9];
  const now = { x: m[0], y: m[1], a: Math.atan2((m[1] - w[1]) * 3, (m[0] - w[0]) * 4) };
  if (grab) {
    const d = now.a - grab.a, twist = Math.atan2(Math.sin(d), Math.cos(d));
    Nova3D.rotate(state.rotating, (now.x - grab.x) * 7, (now.y - grab.y) * 6, Math.abs(twist) > 0.015 ? -twist * 1.4 : 0);
  }
  grab = now;
}
function turnByKey(key) {
  const k = key.toLowerCase(), s = 0.15;
  if (k === 'r') return Nova3D.reset(state.rotating);
  Nova3D.rotate(state.rotating, { arrowleft: -s, arrowright: s }[k] || 0, { arrowup: -s, arrowdown: s }[k] || 0, { q: s, e: -s }[k] || 0);
}

// ---------- facial expression (face_watcher.py) ----------
// A smile or a frown on a product page is remembered by the context service and changes the page at once.
// It only suggests: nothing is selected or bought without a pinch.
const MOODS = { happy: 'happy', unhappy: 'unsure', neutral: 'neutral' };
function react(id) {
  if (state.mood === 'happy' || state.mood === 'unhappy') tellActivity(state.mood === 'happy' ? 'liked' : 'disliked', [id]);
}
function moodNote(id) {
  if (state.mood === 'happy') return `<p class="mood happy">${icon('check')}You seem to like this one.</p>`;
  if (state.mood !== 'unhappy') return '';
  const others = ((state.context || {}).order || PRODUCTS.map((p) => p.id)).filter((x) => x !== id).slice(0, 2).map(product).filter(Boolean);
  return `<div class="pairs"><p>Not quite right? Try</p>${others.map((x) => `<button class="pair" data-focus data-action="product:${x.id}" data-label="${x.name}">${view3d(x.id)}<b>${x.name}</b></button>`).join('')}</div>`;
}
function showMood() {
  const note = document.querySelector('.mood-note');
  if (note) note.innerHTML = moodNote(state.params.id);  // simple.css also lights up "Add to cart" on a smile
}
// Face ID only on its sign-in screen, expressions only on product pages: they are heavy and slow the hand down.
let faceMode = null;
function syncFace() {
  const want = JSON.stringify({ id: state.route === 'face' && !state.user, mood: state.route === 'product' && !!state.user });
  if (want === faceMode) return;
  if (!JSON.parse(want).mood) state.mood = null;
  if (send({ type: 'command', cmd: 'face_mode', ...JSON.parse(want) }) !== false) faceMode = want;
}
// A registered phone signs in by itself only after the user chose "With my phone".
let btAuto = null;
function syncPhone() {
  const want = state.route === 'welcome' && !state.user;
  if (want !== btAuto && send({ type: 'command', cmd: 'bt_auto', on: want }) !== false) btAuto = want;
}
function onMood(msg) {
  state.mood = msg.mood;
  if (state.route === 'product') { react(state.params.id); showMood(); }
  renderHeader();
}

// ---------- finding products with the camera ----------
// A hand that holds a product looks like a fist or a pinch. So on the camera page the hand does nothing until it
// shows an open palm, which an empty hand can do and a full one cannot. Returns true while it must be ignored.
function handIsBusy(msg) {
  if (state.route !== 'camera' || !state.scan) return false;
  const s = state.scan, now = performance.now();
  if (msg && msg.type === 'frame') {
    if (msg.landmarks) s.seenAt = now;
    else if (now - (s.seenAt || 0) > 800) s.handOn = false;
    s.palmAt = msg.pose === 'palm' ? s.palmAt || now : 0;
    if (s.palmAt && now - s.palmAt > 600) s.handOn = true;
    const tip = document.querySelector('.scan-hand');
    if (tip) tip.textContent = s.handOn ? 'Hand control is ON: point, then pinch' : 'Hand control is off. To use it: put the product down and show an open palm';
    document.querySelector('.scan')?.classList.toggle('hand-on', !!s.handOn);
  }
  return !s.handOn;
}

// $1 for objects: the object finder recognizes the path of the product you hold (object_gesture).
const MOVES = { circle: 'circle', swipe_left: 'moved left', swipe_right: 'moved right', swipe_up: 'moved up', swipe_down: 'moved down' };
function onObjectMove(msg) {
  const p = product(msg.cat);
  if (state.route !== 'camera' || !p || !MOVES[msg.name]) return;
  if (msg.name !== 'circle') return toast('neutral', 'camera', `${p.name} ${MOVES[msg.name]}`, 'Draw a circle with it to open its page.');
  toast('action', 'camera', 'Circle recognized', `Opening the ${p.name}. Make a fist to come back.`);
  go('product', { id: p.id });
}

let scanning = false;
function startOrStopScan() {
  const want = state.route === 'camera';
  if (want) { state.scan ||= { status: 'starting', cat: null }; renderScanResults(); }
  if (want !== scanning && send({ type: 'command', cmd: want ? 'scan_start' : 'scan_stop' }) !== false) scanning = want;
}
function onScan(msg) {
  if (state.route !== 'camera') return;
  const boxes = msg.boxes || [], cat = msg.cat || state.scan.cat, status = msg.error ? 'error' : 'on';
  if (msg.image) {
    document.querySelector('.scan-view').src = `data:image/jpeg;base64,${msg.image}`;
    document.querySelector('.scan').classList.add('live');
  }
  document.querySelector('.scan-boxes').innerHTML = boxes.map((b) =>
    `<div class="scan-box" style="left:${b.box[0] * 100}%;top:${b.box[1] * 100}%;width:${(b.box[2] - b.box[0]) * 100}%;height:${(b.box[3] - b.box[1]) * 100}%"><span>${b.label} · ${Math.round(b.score * 100)}%</span></div>`).join('');
  if (msg.cat && !state.scan.live) state.scan.handOn = false;  // a product was just picked up
  state.scan.live = msg.cat || null;
  const found = cat && CATEGORIES.find((c) => c.id === cat);
  document.querySelector('.scan-status').textContent = msg.error ? 'Not available' : found ? `${found.name} found` : 'Searching…';
  const changed = status !== state.scan.status || msg.error !== state.scan.error || cat !== state.scan.cat;
  Object.assign(state.scan, { status, error: msg.error, cat });
  if (changed) renderScanResults();
}
