// Broadcast graphics: score bug, headline, count-up numbers, word-by-word captions, replay tag, wipes.
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const out3 = x => 1 - (1 - cl(x)) ** 3;
const back = x => { x = cl(x); const c = 2.2; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2; };
const F = (px, w = 900) => `${w} ${px}px Heebo`;

// the words the graphics bring themselves, and the reading direction; everything else comes from the script
const TEXT = { en: { dir: 'ltr', final: 'FINAL', sub: 'SUBSCRIBE', done: 'SUBSCRIBED ✓', replay: 'REPLAY' }, he: { dir: 'rtl', final: 'סיום', sub: 'להירשם', done: 'נרשמת ✓', replay: 'הילוך חוזר' } };
let T_ = TEXT.en; const up_ = t => T_.dir === 'ltr' ? String(t).toUpperCase() : t;
export const setLang = l => { T_ = TEXT[l] || TEXT.en; };

function para(g, x, y, w, h, k, fill) { g.beginPath(); g.moveTo(x + k, y); g.lineTo(x + w + k, y); g.lineTo(x + w - k, y + h); g.lineTo(x - k, y + h); g.closePath(); g.fillStyle = fill; g.fill(); }
function fit(g, text, max, size, w = 900) { g.font = F(size, w); const m = g.measureText(text).width; if (m > max) { size = Math.floor(size * max / m); g.font = F(size, w); } return size; }
function lines(g, text, max) { const o = []; let c = ''; for (const w of text.split(/\s+/)) { const t = c ? c + ' ' + w : w; if (g.measureText(t).width > max && c) { o.push(c); c = w; } else c = t; } if (c) o.push(c); return o; }
const isNum = s => /^[\d+\-/.: ]+$/.test(s);

// readable text on a box in a team's colour, dark on light kits
const inkOn = (c) => { const v = parseInt(String(c).replace('#', ''), 16), f = (n) => ((v >> n & 255) / 255) ** 2.2; return .2126 * f(16) + .7152 * f(8) + .0722 * f(0) > .3 ? '#0b0d18' : '#fff'; };

function bug(g, W, cfg, a, s, d, hitAt) {
  const G = cfg.game; if (!G || !G.a) return;
  // in the closing plays the bug is live: the score of that moment and the running clock
  const L = s.bug, hit = L && d >= hitAt + .15, sa = L ? (hit ? L.a : L.a0) : G.a.score, sb = L ? (hit ? L.b : L.b0) : G.b.score;
  const w = L && L.clock != null ? 700 : 640, h = 82, x = (W - w) / 2, y = 118 - (1 - a) * 160, sw = 250; g.save(); g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 22;
  para(g, x, y, w, h, 12, '#0b0d18'); g.shadowBlur = 0;
  para(g, x, y, sw, h, 12, G.a.color); para(g, x + w - sw, y, sw, h, 12, G.b.color);
  g.direction = 'ltr'; g.textBaseline = 'middle'; g.textAlign = 'center'; const cy = y + h / 2 + 4, ia = inkOn(G.a.color), ib = inkOn(G.b.color);
  g.font = F(46, 800); g.fillStyle = ia; g.fillText(G.a.abbr, x + 70, cy); g.fillStyle = ib; g.fillText(G.b.abbr, x + w - 70, cy);
  const pop = hit ? 1 + .16 * Math.exp(-(d - hitAt - .15) * 7) : 1;
  g.font = F(58); g.save(); g.translate(x + 180, cy); g.scale(pop, pop); g.fillStyle = !hit ? ia : ia === '#fff' ? '#ffe27a' : '#c2410c'; g.fillText(sa, 0, 0); g.restore(); g.fillStyle = ib; g.fillText(sb, x + w - 180, cy);
  if (L && L.clock != null) { const c = Math.max(0, L.clock + (hitAt < 90 ? .9 * (1 - Math.min(d, hitAt) / hitAt) : 0)), txt = L.clock > 0 ? (c >= 59.95 ? Math.floor(c / 60) + ':' + String(Math.floor(c % 60)).padStart(2, '0') : c.toFixed(1)) : '0:00';
    g.fillStyle = '#ffd34d'; g.font = F(50); g.fillText(txt, W / 2, cy - 11); g.direction = T_.dir; g.font = F(30, 700); fit(g, up_(L.period || ''), 190, 30, 700); g.fillStyle = '#e6ebf8'; g.fillText(up_(L.period || ''), W / 2, cy + 25); }
  else { g.direction = T_.dir; const txt = up_(L ? L.period : T_.final); fit(g, txt, 132, 46, 700); g.fillStyle = '#ffd34d'; g.fillText(txt, W / 2, cy); }
  g.restore();
}

function headline(g, W, H, s, d, D, cfg, hitAt) {
  const miss = (s.opt || {}).miss, flat = miss && s.big;   // a miss: the ball comes off the rim, so its text is one line under the captions
  let low = !s.big && hitAt < 90 && ['rebound', 'putback', 'assist3'].includes(s.play);   // the ball is high in the picture: the text goes under the captions
  let side = s.big && !miss && hitAt < 90 && s.play === 'rebound';   // a number over a rebound stands on the left, away from the rim, and its words go under the captions
  // never over the finish: either gone before the take-off, or stamped in right after the ball is through
  if (hitAt < 90 && s.play !== 'cross' && !s.cut) {
    const rep = s.plan.find(q => q.replay), room = (rep && !(s.big && rep.d0 - hitAt < .9) ? rep.d0 : D) - hitAt - .22;   // and gone again before the replay, but a number stays long enough to be read
    if (room < (hitAt > 1.75 ? .6 : .9) && hitAt > .9) D = Math.min(D, hitAt - (hitAt > 1.75 ? .95 : .05)); else { d -= hitAt + .22; D = Math.min(room, 2.1); low = side = false; }
    if (miss) low = true;
  }
  if (d < 0 || d > D) return;
  const T = cfg.theme, tight = s.cut && s.kind === 'hook', y0 = tight ? 70 : low ? 1440 : 245, big = flat ? '' : String(s.big || ''), text = flat && !String(s.text || '').includes(s.big) ? `${s.big} ${s.text || ''}` : s.text || '';
  const o = s.kind === 'cta' ? 1 : 1 - cl((d - (D - .12)) / .12); g.save(); g.globalAlpha = o; g.textBaseline = 'middle'; g.textAlign = 'center'; g.lineJoin = 'round';
  let y = y0;
  if (big) {
    // count up when it is a plain number, otherwise stamp it in
    const m = big.match(/^([+-]?)(\d+)$/), k = back(d / .28), n = m ? m[1] + Math.round(+m[2] * (s.kind === 'hook' ? 1 : out3(d / .45))) : big;
    g.save(); g.translate(side ? W * .25 : W / 2, y + (tight ? 105 : s.kind === 'hook' ? 150 : 125)); g.transform(1, 0, -.12, 1, 0, 0); g.scale(k, k); g.direction = 'ltr';
    const sz = fit(g, big, 860, tight ? 220 : s.kind === 'hook' ? 330 : 270); g.shadowColor = 'rgba(0,0,0,.75)'; g.shadowBlur = 40; g.shadowOffsetY = 12;
    g.lineWidth = sz * .1; g.strokeStyle = '#0b0d18'; g.strokeText(n, 0, 0); g.shadowColor = 'transparent';
    const gr = g.createLinearGradient(0, -sz * .4, 0, sz * .4); gr.addColorStop(0, '#fff6c9'); gr.addColorStop(.5, '#ffcf3a'); gr.addColorStop(1, '#ff8a1c'); g.fillStyle = gr; g.fillText(n, 0, 0); g.restore();
    y += tight ? 215 : s.kind === 'hook' ? 320 : 262;
  }
  if (side) y = 1440;
  const same = big && ` ${text} `.includes(` ${big} `) || big && text.replace(/[^\d/+\-]/g, '') === big.replace(/[^\d/+\-]/g, '');
  const label = up_(same ? text.replace(big, '').trim() || text : text);
  if (label) {
    const k = out3((d - (big ? .12 : 0)) / .22); let sz = big ? 76 : low ? 74 : 98; g.font = F(sz); const L = lines(g, label, 860); if (L.length > 2) { sz = 74; g.font = F(sz); }
    else if (L.length === 2) { const one = Math.floor(sz * 860 / g.measureText(label).width); if (one >= (s.kind === 'cta' ? 40 : 66)) sz = one; g.font = F(sz); if (s.kind === 'cta') while (sz > 40 && lines(g, label, 860).length > 1) { sz -= 2; g.font = F(sz); } }   // one line keeps clear of the player's head
    const LL = lines(g, label, 860), lh = sz * 1.28; g.direction = T_.dir; g.globalAlpha *= Math.max(0, Math.min(1, k));   // fades in on the spot, never cut by the edge
    LL.forEach((ln, i) => { const w = g.measureText(ln).width + 74, x = (W - w) / 2 + (1 - k) * (i % 2 ? -60 : 60), yy = y + i * (lh + 10);
      g.shadowColor = 'rgba(0,0,0,.55)'; g.shadowBlur = 24; para(g, x, yy, w, lh, 14, i % 2 ? '#0b0d18' : T.jersey); g.shadowBlur = 0; para(g, x - 26, yy, 12, lh, 14, '#ffcf3a');
      g.fillStyle = i % 2 ? '#fff' : inkOn(T.jersey); g.fillText(ln, x + w / 2, yy + lh / 2 + sz * .05); });
  }
  g.restore();
}

function captions(g, W, H, s, d) {
  const found = (s.caps || []).find(c => d >= c.a && d < c.b); if (!found) return;
  const ltr = T_.dir === 'ltr', c = { ...found, words: found.words.map(w => ({ ...w, t: up_(w.t) })) };
  g.save(); g.direction = T_.dir; g.textAlign = 'right'; g.textBaseline = 'middle'; g.lineJoin = 'round';
  let sz = 108; g.font = F(sz); const sp = T_.dir === 'ltr' ? .4 : .35; const width = () => c.words.reduce((q, w) => q + g.measureText(w.t).width, 0) + (c.words.length - 1) * sz * sp;
  while (width() > W - 170 && sz > 50) { sz -= 4; g.font = F(sz); }
  const tot = width(), k = .86 + .14 * back((d - c.a) / .14), y = H * .705; g.translate(W / 2, y); g.scale(k, k); let x = ltr ? -tot / 2 : tot / 2;
  for (const w of c.words) {
    const ww = g.measureText(w.t).width, on = d >= w.a - .02 && d < w.b + .02, up = on ? 1 + (T_.dir === 'ltr' ? .05 : .07) * back((d - w.a + .02) / .1) : 1;
    g.save(); g.translate(ltr ? x + ww / 2 : x - ww / 2, 0); g.scale(up, up); g.textAlign = 'center'; g.shadowColor = 'rgba(0,0,0,.8)'; g.shadowBlur = 18; g.shadowOffsetY = 6;
    g.lineWidth = sz * .2; g.strokeStyle = '#07080f'; g.strokeText(w.t, 0, 0); g.shadowColor = 'transparent'; g.fillStyle = on ? '#ffd23c' : '#fff'; g.fillText(w.t, 0, 0); g.restore();
    x += (ltr ? 1 : -1) * (ww + sz * sp);
  }
  g.restore();
}

function cta(g, W, H, d) {
  const k = back(d / .35), press = d > .95 && d < 1.12 ? .93 : 1, done = d > 1.02, y = 470; g.save(); g.translate(W / 2, y); g.scale(k * press, k * press);
  g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 40; g.beginPath(); g.roundRect(-300, -84, 600, 168, 84); g.fillStyle = done ? '#2b2f3f' : '#ff1f3d'; g.fill(); g.shadowBlur = 0;
  g.fillStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.direction = T_.dir; fit(g, T_.done, 510, 92); g.fillText(done ? T_.done : T_.sub, 0, 8); g.restore();
  // pointer
  const p = out3((d - .45) / .5); if (d > .4) { g.save(); g.translate(W / 2 + 160 + (1 - p) * 420, y + 58 + (1 - p) * 420); g.scale(3.1, 3.1); g.beginPath(); [[0, 0], [0, 27], [6.5, 21], [11, 31], [16, 29], [11.5, 19.5], [20, 19]].forEach(([a, b], i) => i ? g.lineTo(a, b) : g.moveTo(a, b)); g.closePath(); g.fillStyle = '#fff'; g.strokeStyle = '#0b0d18'; g.lineWidth = 2.4; g.lineJoin = 'round'; g.fill(); g.stroke(); g.restore(); }
}

export function drawOverlay(g, W, H, cfg, s, d, info) {
  const D = s.frames / cfg.fps, T = cfg.theme;
  // white kick on the big moment
  const h = info.sinceHit; if (h > 0 && h < .1 && !info.g.replay && ['dunk', 'block', 'assist', 'three', 'layup'].includes(s.play)) { g.fillStyle = `rgba(255,245,225,${.12 * (1 - h / .1)})`; g.fillRect(0, 0, W, H); }
  if (s.kind !== 'hook' && s.kind !== 'cta') bug(g, W, cfg, s.bugIn ? out3(d / .4) : 1, s, d, info.hitAt);
  const tag = (s.opt || {}).replay;
  if (tag || (info.g.replay && s.play !== 'cross')) { const u = tag ? d : d - info.g.d0, k = out3(u / .2); g.save(); g.direction = T_.dir; g.font = F(44, 800); g.textAlign = 'center'; g.textBaseline = 'middle'; const w = 318, x = W - 60 - w + (1 - k) * 420, y = H * .60; para(g, x, y, w, 72, 10, '#ffcf3a'); g.fillStyle = '#0b0d18'; g.fillText(T_.replay, x + w / 2 - 22, y + 40);
    g.beginPath(); g.arc(x + w - 38, y + 36, 11 + 3 * Math.sin(u * 9), 0, 7); g.fillStyle = '#e0142c'; g.fill(); g.restore(); }
  // quick diagonal wipe into every replay, and into and out of the closing minutes; the other cuts are plain
  for (const g0 of s.plan) { if (g0.cont || (g0.d0 > 0 && !g0.replay) || (g0.d0 > 0 && s.play === 'cross')) continue; const u = d - g0.d0; if (u >= 0 && u < .26 && ((s.i > 0 && !s.cut && !cfg.scenes[s.i - 1]?.bug !== !s.bug) || g0.d0 > 0)) { const k = u / .26;
    // three ribbons sweep over the cut; they never fill the whole picture, which would read as a blank frame
    [[T.home || T.rival, 0, .2], ['#ffcf3a', .22, .1], [T.jersey, .34, .2]].forEach(([c, o, w]) => { const x = W * (.42 - k * 1.45 + o), L = W * w; g.save(); g.beginPath(); g.moveTo(x + 260, 0); g.lineTo(x + L + 260, 0); g.lineTo(x + L - 260, H); g.lineTo(x - 260, H); g.closePath(); g.globalAlpha = .96; g.fillStyle = c; g.fill(); g.restore(); }); } }
  // the words stay on top of the ribbons, so no letter is ever cut off
  headline(g, W, H, s, d, D, cfg, info.hitAt);
  if (s.kind === 'cta') cta(g, W, H, d);
  captions(g, W, H, s, d);
  // progress bar
  g.fillStyle = 'rgba(255,255,255,.18)'; g.fillRect(0, H - 10, W, 10); g.fillStyle = '#ffcf3a'; const p = (s.f0 / cfg.fps + d) / (cfg.total / cfg.fps); g.fillRect(T_.dir === 'ltr' ? 0 : W * (1 - p), H - 10, W * p, 10);
}

export function drawCover(g, W, H, cfg, text) {
  text = up_(text || '');
  g.save(); g.textAlign = 'center'; g.textBaseline = 'middle'; g.direction = T_.dir; g.lineJoin = 'round'; let sz = 190; g.font = F(sz);
  const wrap = () => { const p = text.split(/(?<=[.!?])\s+/); g.font = F(sz); return p.length > 1 && p.length < 4 && (sz > 130 || p.every(q => g.measureText(q).width < W - 120)) ? p : lines(g, text, W - 140); };
  let L = wrap(); while ((L.length > 3 || L.some(l => g.measureText(l).width > W - 120)) && sz > 90) { sz -= 8; g.font = F(sz); L = wrap(); }
  const y0 = H * .74 - (L.length - 1) * sz * .55;
  L.forEach((l, i) => { const y = y0 + i * sz * 1.1; g.shadowColor = 'rgba(0,0,0,.8)'; g.shadowBlur = 40; g.lineWidth = sz * .18; g.strokeStyle = '#07080f'; g.strokeText(l, W / 2, y); g.shadowBlur = 0; g.fillStyle = i % 2 ? '#fff' : '#ffd23c'; g.fillText(l, W / 2, y); });
  g.restore();
}

export function jumbo(g, w, h, cfg, sa = cfg.game?.a?.score, sb = cfg.game?.b?.score) {
  const G = cfg.game || {}; const gr = g.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, '#101a44'); gr.addColorStop(1, '#070a18'); g.fillStyle = gr; g.fillRect(0, 0, w, h); g.textBaseline = 'middle'; g.textAlign = 'center';
  if (G.a) { g.fillStyle = G.a.color; g.fillRect(0, 0, w / 2 - 6, 150); g.fillStyle = G.b.color; g.fillRect(w / 2 + 6, 0, w / 2 - 6, 150); g.fillStyle = inkOn(G.a.color); g.direction = 'ltr'; g.font = F(120); g.fillText(G.a.abbr, w / 4, 84); g.fillStyle = inkOn(G.b.color); g.fillText(G.b.abbr, w * .75, 84);
    g.font = F(250); g.fillStyle = '#ffd34d'; g.fillText(sa, w / 4, 330); g.fillText(sb, w * .75, 330); }
  g.direction = T_.dir; g.fillStyle = cfg.theme.jersey; g.fillRect(0, h - 130, w, 130); g.fillStyle = inkOn(cfg.theme.jersey); fit(g, cfg.theme.label, w - 60, 92); g.fillText(cfg.theme.label, w / 2, h - 60);
}
