// Styles (girls / boys / neutral), the 3D product page and the live product camera. Loaded before app.js,
// which adds these screens and calls these functions.

// ---------- girls / boys / neutral look ----------
const THEMES = { girls: 'Girls', boys: 'Boys', neutral: 'Neutral' };
const themeKey = () => `nova-theme-${state.user ? state.user.userId : 'GUEST'}`;  // each person has their own
const savedTheme = () => { const t = localStorage.getItem(themeKey()); return THEMES[t] ? t : null; };
function saveTheme(t) { localStorage.setItem(themeKey(), t); applyTheme(); }
function applyTheme() { state.theme = (state.user && savedTheme()) || null; document.body.dataset.theme = state.theme || 'neutral'; }

// ---------- turning a 3D product ----------
let grab = null;
function setRotating(id) { state.rotating = id; grab = null; updateViewer(); }
function updateViewer() {
  const v = document.querySelector('.viewer');
  if (!v) return;
  v.classList.toggle('turning', !!state.rotating);
  v.querySelector('.viewer-hint > span:last-child').textContent = state.rotating
    ? 'Pinch and drag to turn · twist your hand to roll · fist to finish' : 'Pinch here to turn it · or drag with the mouse';
}
function rotateByHand(msg) {
  // Pinched fingers hold the model: moving the hand turns it, twisting the hand rolls it. Open the fingers to let go.
  if (msg.pose !== 'pinch' || !msg.landmarks) { grab = null; return; }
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

// ---------- finding products with the camera ----------
let scanning = false;
function startOrStopScan() {
  const want = state.route === 'camera';
  if (want) { state.scan ||= { status: 'starting', cat: null }; renderScanResults(); }
  if (want !== scanning && send({ type: 'command', cmd: want ? 'scan_start' : 'scan_stop' }) !== false) scanning = want;
}
function onScan(msg) {
  if (state.route !== 'camera') return;
  const boxes = msg.boxes || [], cat = msg.cat || null, status = msg.error ? 'error' : 'on';
  if (msg.image) {
    document.querySelector('.scan-view').src = `data:image/jpeg;base64,${msg.image}`;
    document.querySelector('.scan').classList.add('live');
  }
  document.querySelector('.scan-boxes').innerHTML = boxes.map((b) =>
    `<div class="scan-box" style="left:${b.box[0] * 100}%;top:${b.box[1] * 100}%;width:${(b.box[2] - b.box[0]) * 100}%;height:${(b.box[3] - b.box[1]) * 100}%"><span>${b.label} · ${Math.round(b.score * 100)}%</span></div>`).join('');
  const found = cat && CATEGORIES.find((c) => c.id === cat);
  document.querySelector('.scan-status').textContent = msg.error ? 'Not available' : found ? `${found.name} found` : 'Searching…';
  const changed = status !== state.scan.status || msg.error !== state.scan.error || cat !== state.scan.cat;
  Object.assign(state.scan, { status, error: msg.error, cat });
  if (changed) renderScanResults();
}
function renderScanResults() {
  const box = document.querySelector('.scan-results');
  if (!box) return;
  const { status, error, cat } = state.scan;
  const target = product(state.params.id), c = CATEGORIES.find((x) => x.id === cat);
  const matches = c ? PRODUCTS.filter((p) => p.cat === cat).sort((a, b) => (b === target) - (a === target)) : [];
  const keep = focused && focused.dataset.action;
  let body;
  if (status === 'error') {
    body = `<div class="note warning">${icon('warning')}<div><p class="t-label">Product camera not available</p><p class="t-caption" style="color:var(--warning)">${error}</p></div></div>`;
  } else if (!c) {
    body = `<p class="t-headline">Looking for a product…</p><p class="muted">Hold it steady in the middle of the picture, with good light, and keep your hand from covering it.</p>
      ${target ? `<div class="scan-target">${view3d(target.id, 'width:84px;height:74px')}<div><p class="t-caption">You are looking for</p><p class="t-label">${target.name}</p></div></div>` : ''}`;
  } else {
    const wrong = target && target.cat !== cat;
    body = `<p class="t-headline">${wrong ? `That looks like: ${c.name}` : `${c.name} found`}</p>
      <p class="t-caption">${wrong ? `It is not the ${target.name} you opened. ` : ''}${matches.length ? 'The camera sees the kind of product, not the exact model. Point at yours, then pinch.' : `NOVA has no ${c.name.toLowerCase()} in stock right now.`}</p>
      <div class="stack gap-8">${matches.map((p) => `<button class="scan-match" data-focus data-action="confirm:${p.id}" data-label="${p.name}">${view3d(p.id, 'width:66px;height:54px;flex:none')}<span><b>${p.name}</b><small>${p.summary}</small></span><em>${egp(p.price)}</em></button>`).join('')}</div>`;
  }
  box.innerHTML = `<div class="row">${readout('Recognition result')}${badge(status === 'error' ? 'warning' : c ? 'action' : 'neutral', status === 'error' ? 'Off' : c ? 'Found' : 'Searching')}</div>${body}
    ${btn('Cancel · Closed fist', 'fist', { style: 'secondary', action: 'back', fist: true, block: true, size: 'md' })}`;
  if (!focused || !document.contains(focused)) {
    const items = [...box.querySelectorAll('[data-focus]')];
    setFocus(items.find((e) => e.dataset.action === keep && keep !== 'back') || items[0], true);
  }
}

// ---------- screens ----------
const FEATURE_SCREENS = {
  // 01D · Choose a look (asked once, remembered for this person)
  style: {
    hint: 'Point at a look · Pinch to choose',
    render() {
      const look = { girls: ['samsung-galaxy-buds-fe', 'Soft pinks, round shapes and a little sparkle'], boys: ['razer-blackshark-v2-x', 'Dark, sharp and neon, like a gaming setup'], neutral: ['headphones', 'The classic NOVA look'] };
      return `<div class="screen stack gap-24" style="justify-content:center;align-items:center">
        <div style="text-align:center" class="stack gap-8">${readout('Make NOVA yours')}<h1 class="t-title">Which style do you like?</h1><p class="muted">Pick one now. You can change it any time with the Style button at the top.</p></div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:24px;width:1180px">${Object.entries(THEMES).map(([k, name]) => `<button class="look" data-look="${k}" data-focus data-action="theme:${k}" data-label="${name}">
          ${view3d(look[k][0], 'width:240px;height:210px')}<span class="look-name">${name}</span><span class="look-sub">${look[k][1]}</span><span class="look-go">${icon('pinch')}${state.theme === k ? 'Your style now' : 'Pinch to choose'}</span></button>`).join('')}</div></div>`;
    },
  },

  // 05 · Product Details / Focus
  product: {
    hint: 'Point at the 3D model · Pinch to turn it',
    render({ id }) {
      const p = product(id);
      const list = (items, ic) => items.map((t) => `<li>${icon(ic)}<span>${t}</span></li>`).join('');
      return `<div class="screen"><div class="breadcrumb" style="margin-bottom:10px">${icon('arrow-left')}Home / ${CATEGORIES.find((c) => c.id === p.cat).name} / ${p.name}</div>
        <div class="pdp">
          <div class="stack gap-12">
            <div class="viewer" data-model="${p.id}" data-focus data-action="rotate:${p.id}" data-label="3D view">
              <div class="floor"></div>${view3d(p.id, 'position:absolute;inset:0;width:100%;height:100%', { big: true })}
              <span class="viewer-tag">${badge('live', 'In stock')}</span><span class="viewer-axes">3D · any angle</span>
              <div class="viewer-hint">${icon('pinch')}<span></span></div>
            </div>
            <div class="facts">${p.facts.map(([v, k]) => `<div class="fact"><b>${v}</b><span>${k}</span></div>`).join('')}</div>
            <div class="inbox">${icon('bag')}<p class="t-caption"><b>In the box:</b> ${p.box}</p></div>
          </div>
          <div class="stack gap-12">
            <div class="stack gap-4">${readout(`${p.brand} / ${p.type}`)}<h1 class="t-title">${p.name}</h1><p class="muted">${p.overview}</p></div>
            <div class="row price-row"><span class="price">${egp(p.price)}</span>${badge('live', 'Free shipping')}</div>
            <div class="grid-2" style="gap:12px">
              <div class="panel good"><p class="t-label">Great for</p><ul>${list(p.good, 'check')}</ul></div>
              <div class="panel mind"><p class="t-label">Good to know</p><ul>${list(p.mind, 'warning')}</ul></div></div>
            <div class="specs">${p.specs.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join('')}</div>
            <div class="grid-2" style="gap:12px">${btn('Select · Pinch', 'pinch', { action: `select:${p.id}` })}${btn('Find with camera', 'camera', { style: 'secondary', action: `camera:${p.id}` })}</div>
          </div></div></div>`;
    },
  },

  // 06 · Camera / Object Tracking (live: the gesture service looks for products with YOLO)
  camera: {
    hint: 'Hold a product up to the camera',
    render() {
      return `<div class="screen">${titleBlock('Home / Camera recognition', 'Find a product', 'Hold headphones, a keyboard, a monitor or a laptop up to your camera.')}
        <div style="display:grid;grid-template-columns:808px 1fr;gap:24px">
          <div class="scan"><img class="scan-view" alt=""><div class="scan-wait">${icon('camera')}<p>Starting the product camera…</p></div><div class="scan-boxes"></div>
            <div class="chip-night" style="position:absolute;left:28px;top:26px"><span class="rec-dot"></span>Live on this computer · Not recorded</div>
            <div class="chip-night scan-status" style="position:absolute;right:28px;top:26px">Searching…</div></div>
          <div class="card pad stack gap-12 scan-results" style="align-self:start"></div></div></div>`;
    },
    enter() { state.scan = { status: 'starting', cat: null }; },
  },
};
