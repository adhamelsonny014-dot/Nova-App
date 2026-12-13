// NOVA signature: the 21 tracked hand landmarks drawn live as a constellation.
// Amber fingertips (thumb + index) = pinch-ready; when they meet, the "nova" flare shows.
const HAND_LINKS = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [0, 17], [17, 18], [18, 19], [19, 20]];

function drawHand(canvas, landmarks, pose) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!landmarks) return;

  // Fit the hand's bounding box into the canvas, keeping its proportions (camera is 4:3).
  const pts = landmarks.map(([x, y]) => [x * 4, y * 3]);
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const minX = Math.min(...xs), minY = Math.min(...ys);
  const bw = Math.max(...xs) - minX || 1, bh = Math.max(...ys) - minY || 1;
  const s = Math.min((w * 0.82) / bw, (h * 0.82) / bh);
  const ox = (w - bw * s) / 2, oy = (h - bh * s) / 2;
  const P = pts.map(([x, y]) => [ox + (x - minX) * s, oy + (y - minY) * s]);

  ctx.lineWidth = 2.5; ctx.strokeStyle = 'rgba(161,144,255,.95)'; ctx.lineCap = 'round';
  for (const [a, b] of HAND_LINKS) { ctx.beginPath(); ctx.moveTo(...P[a]); ctx.lineTo(...P[b]); ctx.stroke(); }
  P.forEach(([x, y], i) => {
    const tip = i === 4 || i === 8;
    if (tip) { ctx.fillStyle = 'rgba(255,178,56,.28)'; ctx.beginPath(); ctx.arc(x, y, 15, 0, 7); ctx.fill(); }
    ctx.fillStyle = tip ? '#ffb238' : '#ffffff';
    ctx.beginPath(); ctx.arc(x, y, tip ? 8 : i === 0 ? 8 : 5, 0, 7); ctx.fill();
  });

  if (pose === 'pinch') {  // the nova flare: the only moment that confirms
    const cx = (P[4][0] + P[8][0]) / 2, cy = (P[4][1] + P[8][1]) / 2;
    ctx.fillStyle = 'rgba(255,178,56,.35)'; ctx.beginPath(); ctx.arc(cx, cy, 24, 0, 7); ctx.fill();
    ctx.fillStyle = '#ffb238'; ctx.beginPath(); ctx.arc(cx, cy, 10, 0, 7); ctx.fill();
    ctx.strokeStyle = '#ffb238'; ctx.lineWidth = 3;
    for (let k = 0; k < 8; k++) {
      const a = (k * Math.PI) / 4;
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * 32, cy + Math.sin(a) * 32); ctx.lineTo(cx + Math.cos(a) * 44, cy + Math.sin(a) * 44); ctx.stroke();
    }
  }
}
