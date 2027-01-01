// Page the Python renderer drives: init(config) once, then frame(i) -> JPEG data URL.
import * as THREE from './three.module.js';
import { V, clamp, ss, mix, loadBin, Moves, Player } from './player.js';
import { Arena } from './arena.js';
import { Stage, PLAYS } from './plays.js';
import { bake } from './motion.js';
import { drawOverlay, drawCover, jumbo, setLang } from './overlay.js';

const W = 1080, H = 1920;
const out = document.getElementById('out'), ctx = out.getContext('2d', { alpha: false });
let R, scene, cam, arena, stage, cast, cfg, plays = {};

function darken(hex, k) { const c = new THREE.Color(hex); c.multiplyScalar(k); return '#' + c.getHexString(); }

window.init = async (config) => {
  cfg = config; setLang(cfg.lang); await document.fonts.load('900 100px Heebo', 'אבAB8'); await document.fonts.load('700 100px Heebo', 'אבAB8');
  const gl = document.createElement('canvas'); 
  R = new THREE.WebGLRenderer({ canvas: gl, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  const k = cfg.scale || .8; R.setSize(Math.round(W * k), Math.round(H * k), false); R.shadowMap.enabled = true; R.shadowMap.type = THREE.PCFShadowMap;
  R.toneMapping = THREE.ACESFilmicToneMapping; R.toneMappingExposure = 1.02;
  scene = new THREE.Scene(); cam = new THREE.PerspectiveCamera(45, W / H, .08, 90);
  const T = cfg.theme; arena = new Arena(scene, R, T, k);
  const [hero, rival, mv] = await Promise.all([loadBin(cfg.theme.model || 'hero'), loadBin('rival'), loadBin('moves')]), extra = cfg.theme.model && cfg.theme.model !== 'hero' ? await loadBin('hero') : hero;
  const moves = new Moves(mv);
  const rv = { jersey: T.rival, trim: T.rivalTrim, ink: T.rivalInk, word: '' };
  cast = {
    hero: new Player(hero, moves, { jersey: T.jersey, trim: T.trim, ink: T.ink, num: T.number, name: T.name, word: T.word }, scene),
    mate: new Player(rival, moves, { jersey: T.jersey, trim: T.trim, ink: T.ink, num: '24', name: '', word: T.word }, scene),
    riv1: new Player(rival, moves, { ...rv, num: '11', skin: '#ffffff' }, scene),
    riv2: new Player(extra, moves, { ...rv, num: '32', skin: '#e2c3ae', hair: '#c08a55' }, scene),
  };
  stage = new Stage(moves, arena, cast);
  // small light studio for reflections on skin, ball and rim
  const env = new THREE.Scene(); env.background = new THREE.Color('#0b0d16');
  for (const [x, y, z, s, c] of [[0, 6, 0, 3, '#fff6e6'], [6, 3, 4, 1.6, '#ffd9b0'], [-6, 3, 4, 1.6, '#a9c8ff'], [0, 3, -7, 2, '#dfe8ff']]) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(s * 2, s * .5, s), new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(6) })); m.position.set(x, y, z); env.add(m); }
  const fl = new THREE.Mesh(new THREE.BoxGeometry(20, .1, 20), new THREE.MeshBasicMaterial({ color: '#6b4526' })); fl.position.y = -2; env.add(fl);
  scene.environment = new THREE.PMREMGenerator(R).fromScene(env, .03).texture; scene.environmentIntensity = .55;
  // plan the shots of every scene
  let f0 = 0, threes = 0;
  for (const s of cfg.scenes) if (s.play === 'three' && s.opt?.lead === 'catch') s.opt = { ...s.opt, view: threes++ % 3 };   // never the same picture for two threes in a row
  for (const [i, s] of cfg.scenes.entries()) { s.f0 = f0; f0 += s.frames; s.plan = plan(s, i); }
  cfg.total = f0;
  return { total: f0, events: events() };
};

const getPlay = s => plays[s.play + JSON.stringify(s.opt || {})] ||= PLAYS[s.play](stage, s.opt || {});
// the same play after the motion clean-up, only prepared when it is drawn
const clean = s => { const p = getPlay(s); if (!p.clean || p.span < s.frames) { p.span = s.frames; p.clean = bake(p, cast, p.loop ? s.frames / cfg.fps + .5 : 60); } return p.clean; };

// Cut a play to the length of the narration: live action first, then a slow-motion replay from another angle.
function plan(s, i) {
  const p = getPlay(s), D = s.frames / cfg.fps, segs = [], n = p.alt || p.cams.length; let v = s.camera || 0;   // cams[alt] is a second way to film the run-up, never the finish
  if (p.loop) {
    // p.run: how long the floor lasts. A longer scene is cut into more shots and each one starts early enough to end before the basket
    const run = p.run || 1e9, cuts = n > 1 && D > 3.4 ? [0, D * .55, D] : [0, D];
    if (cuts.length > 2 && D * .55 > run) { const k = Math.ceil(D / run); cuts.length = 0; for (let j = 0; j <= k; j++) cuts.push(D * j / k); }
    for (let j = 0; j + 1 < cuts.length; j++) { const len = cuts[j + 1] - cuts[j]; segs.push({ d0: cuts[j], d1: cuts[j + 1], t0: Math.max(0, Math.min(cuts[j], run - len)), sp: 1, cam: (v + j) % n }); }
    return segs;
  }
  if (p.whole) return [{ d0: 0, d1: D, t0: 0, sp: Math.min(1, p.end / D), cam: v % n }];
  // the finish lands on the word that calls it (s.cue)
  const lead = p.hit - p.start, tail = Math.min(1.0, p.end - p.hit);
  let cue = clamp(s.cue ?? lead, Math.min(p.minCue || .45, D * .5), Math.max(.5, D - .35)); if (!i && p.open) cue = Math.min(cue, p.hit - p.open);   // the first picture of the video has the player clear of his man
  let t0 = p.hit - cue, sp = 1;
  if (cue > lead) { sp = Math.max(.72, lead / cue); cue = lead / sp; t0 = p.start; }
  if (p.pass != null && t0 > p.pass - .4) { sp = Math.min(1.25, (p.hit - p.pass + .4) / cue); t0 = p.hit - cue * sp; }   // the passer is on screen long enough to be seen
  let live = cue + tail; const rest = D - live;
  if (rest < .8) live = D;
  if (s.play === 'rebound') {   // never the angle that the last rebound was just shown from
    const last = cfg.scenes.slice(0, i).filter(q => q.play === s.play && q.plan).pop(); if (last && last.plan[last.plan.length - 1].cam === v % n) v++;
  }
  if (p.solo) v -= v % n;   // its own camera already cuts to the finish; the others are for the replay
  let cutIn = false; const c1 = cue - (p.late || .62) / sp;   // the other angles only frame the rim: follow the run-up with the tracking camera and cut to them for the finish
  const onWord = s.cuePass && p.pass != null && cue - s.cuePass < p.hit - p.pass - .3;   // the word for the pass comes too close to the word for the basket to play both in one go
  if (p.short != null && v % n && c1 <= .45) v = p.short;   // no time for two angles: the one that sees both the take-off and the rim, with nobody in the way
  if (p.preEnd != null && (onWord || cue < p.hit - p.preEnd + .5)) {   // too little time for the whole action: show the pass, cut, show the finish
    // the pass leaves the hands on the word that says so (s.cuePass)
    if (onWord) {   // pass on the word, then the shot from behind the shooter: release, flight and net in one take
      const hit = clamp(Math.max(cue + .5, s.cuePass + 1.6), 2.2, Math.max(D - .6, cue)), A = clamp(s.cuePass + .05, .8, hit - 1.55), q = Math.min(1.6, (p.hit - p.preEnd + .36) / (hit - A)); cue = hit; live = D;
      segs.push({ d0: 0, d1: A, t0: Math.max(p.start, p.pass + .15 - A), sp: 1, cam: 0 }); segs.push({ d0: A, d1: hit, t0: p.hit - (hit - A) * q, sp: q, cam: 3 });
      segs.push({ d0: hit, d1: D, t0: p.hit, sp: Math.min(1, (p.end - p.hit) / (D - hit)), cam: 3, cont: true }); return segs;
    }
    const A = cue - p.preCut; segs.push({ d0: 0, d1: A, t0: p.preEnd - A, sp: 1, cam: 0 }); segs.push({ d0: A, d1: cue, t0: p.hit - p.preCut, sp: 1, cam: v % n, cont: true });
  } else if (p.split != null && cue < p.hit - p.split + .8) {   // too little time for the whole flight: the release, cut, the ball drops in
    cue = Math.max(cue, Math.min(1.3, D - .5)); live = Math.max(live, cue + .5); if (D - live < .8) live = D; const A = cue * .62; cutIn = true;
    segs.push({ d0: 0, d1: A, t0: p.split + .12 - A, sp: 1, cam: 0 }); segs.push({ d0: A, d1: cue, t0: p.hit - (cue - A), sp: 1, cam: p.cut ?? 0, cont: true });
    segs.push({ d0: cue, d1: live, t0: p.hit, sp: Math.min(1, (p.end - p.hit) / (live - cue)), cam: p.cut ?? 0, cont: true });
  } else if (v % n && !['steal', 'cross', 'block'].includes(s.play) && c1 > .45) {
    segs.push({ d0: 0, d1: c1, t0, sp, cam: p.alt && v % 2 ? p.alt : 0 }); segs.push({ d0: c1, d1: cue, t0: t0 + c1 * sp, sp, cam: v % n, cont: true });
  } else segs.push({ d0: 0, d1: cue, t0, sp, cam: v % n });
  if (!cutIn) segs.push({ d0: cue, d1: live, t0: p.hit, sp: Math.min(1, (p.end - p.hit) / (live - cue)), cam: v % n, cont: true });
  if (live < D) {
    const k = rest > 4.2 && n > 2 ? 2 : 1;
    for (let j = 0; j < k; j++) { const len = rest / k, q = clamp((p.again ? 1.6 : 1.25) / len, .3, p.again ? 1 : .55), span = len * q, a = Math.max(p.start, Math.min(p.hit - Math.min(p.again || .55, span * (p.again ? .7 : .62)), p.end - span));   // p.again: how long before the finish the replay must start to be understood
      segs.push({ d0: live + j * len, d1: live + (j + 1) * len, t0: a, sp: q, cam: (v + 1 + j) % n, replay: true }); }
  }
  return segs;
}
function events() {
  const ev = [];
  cfg.scenes.forEach(s => {
    const p = getPlay(s), S0 = s.f0 / cfg.fps;
    s.plan.forEach((g, k) => { if (k && !g.cont) ev.push({ t: S0 + g.d0, type: 'whoosh', v: g.replay ? 1 : .6 });
      for (const e of p.ev) { const d = g.d0 + (e.t - g.t0) / g.sp; if (d >= g.d0 - 1e-6 && d < g.d1 - 1e-6 && !(g.replay && ['cheer', 'step', 'squeak', 'groan'].includes(e.type))) ev.push({ t: S0 + d, type: e.type, v: (e.v || 1) * (g.replay ? .7 : 1), slow: g.replay ? g.sp : 1, scene: s.i }); } });
  });
  return ev.sort((a, b) => a.t - b.t);
}
const noise = (t, k) => Math.sin(t * 1.7 + k) * .6 + Math.sin(t * 3.1 + k * 2.3) * .3 + Math.sin(t * 6.7 + k * 5.1) * .1;

const glow = document.createElement('canvas'); glow.width = 135; glow.height = 240; const gx = glow.getContext('2d', { alpha: false });
let vign;
function finish(time) {
  ctx.globalCompositeOperation = 'source-over'; ctx.imageSmoothingQuality = 'high'; ctx.drawImage(R.domElement, 0, 0, W, H);
  gx.globalCompositeOperation = 'source-over'; gx.filter = 'brightness(1.25) contrast(2.6) blur(3px)'; gx.drawImage(R.domElement, 0, 0, 135, 240); gx.filter = 'none';
  ctx.globalCompositeOperation = 'screen'; ctx.globalAlpha = .3; ctx.drawImage(glow, 0, 0, W, H);
  ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
  if (!vign) { vign = document.createElement('canvas'); vign.width = W; vign.height = H; const v = vign.getContext('2d');
    const g = v.createRadialGradient(W / 2, H * .42, H * .28, W / 2, H * .45, H * .68); g.addColorStop(0, 'rgba(4,5,14,0)'); g.addColorStop(1, 'rgba(4,5,14,.72)'); v.fillStyle = g; v.fillRect(0, 0, W, H);
    const b = v.createLinearGradient(0, H * .62, 0, H); b.addColorStop(0, 'rgba(4,5,14,0)'); b.addColorStop(1, 'rgba(4,5,14,.55)'); v.fillStyle = b; v.fillRect(0, 0, W, H); }
  ctx.drawImage(vign, 0, 0);
}

const hitTime = (s, p) => { const g = s.plan.find(q => !q.replay && p.hit <= q.t0 + (q.d1 - q.d0) * q.sp + 1e-3); return g ? g.d0 + (p.hit - g.t0) / g.sp : 1e9; };
window.pose = (sc, d, raw) => { // raw = {t, cam} for debugging
  const s = cfg.scenes[sc], p = clean(s), g = raw ? null : s.plan.find(q => d < q.d1) || s.plan.at(-1);
  const t = raw ? raw.t : g.t0 + (d - g.d0) * g.sp, ci = raw ? raw.cam : g.cam;
  Object.values(cast).forEach(c => { c.visible = false; c.pose = null; });
  const time = s.f0 / cfg.fps + d; arena.time.value = time;
  const vis = () => Object.values(cast).forEach(c => { c.visible = !!c.pose; });
  const r = p.at(t); const now = Object.values(cast).filter(c => c.pose).map(c => [c, c.p('Hips').clone()]);
  const hid = new Set(Object.values(cast).filter(c => c.pose && c._hide));
  p.at(t - .05); const vel = new Map(now.map(([c, h]) => [c, h.clone().sub(c.p('Hips')).multiplyScalar(20)]));
  const r2 = p.at(t); for (const [c] of now) { c.commit(vel.get(c)); }
  // the same finish can come from the wing: the players turn around the rim, the board stays
  const rot = (s.opt || {}).rot || 0, turn = v => rot ? v.applyAxisAngle(V(0, 1, 0), rot) : v;
  Object.values(cast).forEach(c => { c.group.rotation.y = rot; }); if (r2.ball) turn(r2.ball);
  vis(); if (['steal', 'cross', 'hero', 'celebrate'].includes(s.play)) { if (s.play === 'celebrate' || (s.play === 'cross' && ci === 1)) cast.riv1.visible = false; cast.riv2.visible = false; }
  const b = arena.ballM; b.visible = !!r2.ball; if (r2.ball) { b.position.copy(r2.ball); b.rotation.set(-t * 9, .6, t * 1.3); }
  arena.net(r2.net, r2.ball ? r2.ball.y : 0, r2.bend || 0); arena.hype.value = Math.max(.22, (r2.hype || 0) * (cfg.theme.centre ? .6 : 1));
  arena.led.color.set(r2.net != null && r2.net > 0 && r2.net < 1.6 ? '#ff2a18' : '#240303');
  arena.ribbons.forEach((q, i) => { q.offset.x = time * .05 * (i % 2 ? 1 : -1); });
  const c = p.cams[ci](t, rot ? r2.focus.clone() : r2.focus, r2.ball), side = Math.sign(c.pos.x) || 1; if (rot) { turn(c.pos); turn(c.look); turn(r2.focus); }
  if (c.pos.y < 3.4) c.pos.x = side * Math.max(side * c.pos.x, 1.5 * ss(1.1, 1.8, c.pos.z));   // a turned play must not put the camera inside the basket's post and pads
  if (s.kind === 'cta' && s.play === 'hero') { c.look.y += .5; c.fov += 3; }   // the face stays under the subscribe button
  if (s.kind === 'cta' && s.play === 'celebrate') { c.look.y += .12; c.fov += 10; }   // and so do the raised hands
  if (s.play === 'cross') { c.look.y += .55; c.fov += 5; }   // room for the number above the head
  const sinceHit = t - p.hit, shake = sinceHit > 0 && ['dunk', 'block', 'assist'].includes(s.play) ? Math.exp(-sinceHit * 6) * .05 : 0;
  cam.position.copy(c.pos).add(V(noise(time, 1) * .025 + Math.sin(time * 61) * shake, noise(time, 4) * .02 + Math.sin(time * 73) * shake, noise(time, 8) * .02));
  cam.fov = c.fov; cam.up.set(noise(time, 3) * .008, 1, 0); cam.lookAt(c.look.x + noise(time, 6) * .015, c.look.y + noise(time, 7) * .015, c.look.z);
  cam.updateProjectionMatrix(); cam.updateMatrixWorld();
  const f = r2.focus.clone(); if (r2.ball && p.split && t > p.split + .3) f.lerp(V(0, 0, 0), .5); arena.focus(f, cam);
  arena.jumboLayer(s.play === 'arena');
  return { s, d, t, time, g, sinceHit, hitAt: raw || p.loop || p.whole ? 1e9 : hitTime(s, p) };
};
window.draw = (info) => {
  arena.reflect(cam);
  // the stands are drawn small and soft first (lens depth of field, and much faster), the action goes on top in full quality
  cam.layers.set(1); scene.background = arena.dark; R.setRenderTarget(arena.bg); R.render(scene, cam); R.setRenderTarget(null);
  cam.layers.set(0); cam.layers.enable(2); scene.background = arena.bg.texture; R.render(scene, cam); scene.background = arena.dark; cam.layers.set(0); cam.layers.enable(1);
  finish(info.time);
};
window.frame = (i, q = .93) => {
  const s = cfg.scenes.find(x => i < x.f0 + x.frames), d = (i - s.f0) / cfg.fps;
  const info = window.pose(cfg.scenes.indexOf(s), d);
  // the board above the court shows the score of that moment
  const L = s.bug, hit = L && d >= info.hitAt + .15, sa = L ? (hit ? L.a : L.a0) : cfg.game?.a?.score, sb = L ? (hit ? L.b : L.b0) : cfg.game?.b?.score;
  if (window._jumbo !== sa + ':' + sb) { arena.drawJumbo((g, w, h) => jumbo(g, w, h, cfg, sa, sb)); window._jumbo = sa + ':' + sb; }
  window.draw(info);
  // punch on the cut and on the big hit
  drawOverlay(ctx, W, H, cfg, s, d, info);
  return out.toDataURL('image/jpeg', q);
};
window.debug = (play, opt, t, camI, q = .85) => {
  cfg.scenes[0].play = play; cfg.scenes[0].opt = opt; const info = window.pose(0, 0, { t, cam: camI }); arena.time.value = t + 3; window.draw(info); return out.toDataURL('image/jpeg', q);
};
// cover picture: the first finish of the video, frozen, with the title on top; a jump shot at its release, so that the player is in the picture
window.thumb = (text) => {
  const s = cfg.scenes.find(q => !getPlay(q).loop && !getPlay(q).whole) || cfg.scenes[0], p = getPlay(s), info = window.pose(cfg.scenes.indexOf(s), 0, { t: p.loop ? 1 : p.split != null ? p.split - .02 : p.hit - .04, cam: 0 });
  window.draw(info); drawCover(ctx, W, H, cfg, text); return out.toDataURL('image/jpeg', .93);
};
window._mo = { play: (n, o) => bake(PLAYS[n](stage, o), cast, 5), raw: (n, o) => PLAYS[n](stage, o), get cast() { return cast; }, reset: () => Object.values(cast).forEach(c => { c.pose = null; c.visible = false; }) };
window._dbg = { get R() { return R; }, get scene() { return scene; }, get cam() { return cam; }, get arena() { return arena; }, finish, out };
window.ready = true;
