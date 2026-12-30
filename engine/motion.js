// Clean-up stage between the plays and the picture. A play is sampled at 60 fps once, then:
// joints are smoothed over time, planted feet stay where they landed, and the arms are solved again
// with the limits of a real elbow and wrist, so a hand can never face the wrong way.
import * as THREE from './three.module.js';
import { V, clamp, ss, mix } from './player.js';

const FPS = 60, ARM = ['Shoulder', 'Arm', 'ForeArm', 'Hand'], LEG = ['UpLeg', 'Leg', 'Foot', 'ToeBase'];
const kernel = s => { const r = Math.ceil(s * 2.6), k = []; for (let i = -r; i <= r; i++) k.push(Math.exp(-i * i / (2 * s * s))); return { r, k }; };

// gaussian over time; get(i) -> array of numbers, or null where the player is not on the floor
function smooth(n, get, set, sigma, quat = false) {
  const { r, k } = kernel(sigma), src = Array.from({ length: n }, (_, i) => get(i));
  for (let i = 0; i < n; i++) {
    const c = src[i]; if (!c) continue;
    const o = c.map(() => 0); let W = 0;
    for (let j = -r; j <= r; j++) {
      const q = src[clamp(i + j, 0, n - 1)]; if (!q) continue;
      let w = k[j + r]; if (quat) { let d = 0; for (let a = 0; a < 4; a++) d += q[a] * c[a]; if (d < 0) w = -w; }
      for (let a = 0; a < o.length; a++) o[a] += q[a] * w; W += k[j + r];
    }
    if (quat) { const l = Math.hypot(...o); set(i, o.map(x => x / l)); } else set(i, o.map(x => x / W));
  }
}

// An arm turns fast in a throw, but not faster than a person can: the moments above the limit are spread over their neighbours.
const LIMIT = .3;   // radians per frame, about 1000 degrees a second
function calm(fr, n, joints) {
  for (let pass = 0; pass < 6; pass++) {
    const over = fr.map((f, i) => { const g = fr[i - 1]; return [f && g ? Math.max(...joints.map(a => f.pose.q[a].angleTo(g.pose.q[a]))) > LIMIT ? 1 : 0 : 0]; });
    if (!over.some(o => o[0])) return;
    const w = over.map((_, i) => { let m = 0; for (let j = -7; j <= 7; j++) if (over[i + j]?.[0]) m = Math.max(m, 1 - ss(2, 8, Math.abs(j))); return m; });
    for (const a of joints) {
      const keep = fr.map(f => f && f.pose.q[a].clone()), soft = [];
      smooth(n, i => fr[i] && fr[i].pose.q[a].toArray(), (i, v) => soft[i] = v, 3, true);
      fr.forEach((f, i) => { if (f && w[i] && soft[i]) f.pose.q[a].copy(keep[i].slerp(new THREE.Quaternion(...soft[i]), w[i])); });
    }
  }
}

function plantFeet(pl, fr, n) {
  const rest = pl.J[pl.i.LeftToeBase].y;
  for (const s of ['Left', 'Right']) {
    const toe = pl.i[s + 'ToeBase'], P = fr.map(f => { if (!f) return null; pl.set(f.pose); return pl.pos[toe].clone(); });
    const on = P.map((p, i) => { const a = P[Math.max(0, i - 1)], b = P[Math.min(n - 1, i + 1)]; return !!(p && a && b) && p.y < rest + .045 && Math.hypot(b.x - a.x, b.z - a.z) * FPS / 2 < 1.5; });
    for (let i = 1; i < n - 1; i++) if (!on[i] && on[i - 1] && (on[i + 1] || on[i + 2])) on[i] = true;
    const seg = [];
    for (let i = 0; i < n; i++) if (on[i]) { let j = i; while (j + 1 < n && on[j + 1]) j++; if (j - i >= 3) seg.push([i, j]); i = j; }
    const off = Array.from({ length: n }, () => V());
    const at = seg.map(([a, b]) => {
      // one spot for a short contact; a long one may creep, slowly
      const c = V(); for (let i = a; i <= b; i++) c.add(P[i]); c.multiplyScalar(1 / (b - a + 1));
      for (let i = a; i <= b; i++) { off[i].set(c.x - P[i].x, 0, c.z - P[i].z); if (off[i].length() > .22) off[i].setLength(.22); }
      return [a, b];
    });
    const gap = (a, b, A, B) => { for (let i = a + 1; i < b; i++) off[i].lerpVectors(A, B, ss(a, b, i)); };
    if (at.length) { gap(-1, at[0][0], V(), off[at[0][0]]); for (let k = 0; k + 1 < at.length; k++) gap(at[k][1], at[k + 1][0], off[at[k][1]], off[at[k + 1][0]]); gap(at.at(-1)[1], n, off[at.at(-1)[1]], V()); }
    smooth(n, i => off[i].toArray(), (i, v) => off[i].fromArray(v), 1.5);
    // a swinging foot clears the floor, it does not skim it
    const clear = P.map((p, i) => { if (!p) return [0]; const a = P[Math.max(0, i - 1)] || p, b = P[Math.min(n - 1, i + 1)] || p, v = Math.hypot(b.x - a.x, b.z - a.z) * FPS / 2; return [on[i] ? 0 : .055 * ss(1.2, 3.5, v)]; });
    smooth(n, i => clear[i], (i, v) => clear[i] = v, 2);
    fr.forEach((f, i) => { if (!f) return; const lift = Math.max(0, rest - .012 + clear[i][0] - P[i].y); if (off[i].lengthSq() > 1e-7 || lift) { pl.set(f.pose); pl.leg(s, V(off[i].x, lift, off[i].z)); } });
  }
}

const outward = pl => { const X = pl.p('LeftArm').clone().sub(pl.p('RightArm')).setY(0).normalize(); return { X, F: V(-X.z, 0, X.x) }; };
function swingOut(pl, s, a) {
  const { F } = outward(pl), q = new THREE.Quaternion().setFromAxisAngle(F, s === 'Left' ? a : -a);
  for (const b of ['Arm', 'ForeArm', 'Hand']) pl.q(s + b).premultiply(q); pl.fk();
}
// the least sideways lift (radians) that keeps the forearm and the hand off the trunk and the thighs
function clearHip(pl, s) {
  const { X, F } = outward(pl), A = pl.p(s + 'Arm').clone(), E = pl.p(s + 'ForeArm').clone(), H = pl.p(s + 'Hand').clone(), hip = pl.p('Hips').clone(), tip = H.clone().lerp(E, -.55), pts = [H.clone().lerp(E, .6), H.clone().lerp(E, .3), H, tip];
  const legs = ['Left', 'Right'].map(l => [pl.p(l + 'UpLeg').clone(), pl.p(l + 'Leg').clone()]);
  for (let a = 0; a < .9; a += .03) {
    const q = new THREE.Quaternion().setFromAxisAngle(F, s === 'Left' ? a : -a);
    if (pts.every(p0 => { const p = p0.clone().sub(A).applyQuaternion(q).add(A), d = p.clone().sub(hip);
      if (d.y > -.12 && d.y < .4 && Math.hypot(d.dot(X) / .21, d.dot(F) / .17) < 1) return false;
      return legs.every(([u, k]) => { const D = k.clone().sub(u), t = clamp(p.clone().sub(u).dot(D) / D.lengthSq()); return p.distanceTo(u.clone().addScaledVector(D, t)) > .15; }); })) return a;
  }
  return 0;
}

export function bake(P, cast, span) {
  const T0 = P.start - .12, n = Math.ceil(((Math.min(P.end, P.start + (span || 60)) - T0) + .3) * FPS), all = Object.entries(cast), R = [];
  const tr = Object.fromEntries(all.map(([k]) => [k, []]));
  for (let i = 0; i < n; i++) {
    all.forEach(([, c]) => { c.pose = null; c._hide = false; c.log = []; c.free = {}; });
    const r = P.at(T0 + i / FPS); R.push({ ...r, ball: r.ball?.clone(), focus: r.focus.clone() });
    for (const [k, c] of all) {
      if (!c.pose) { tr[k].push(null); continue; }
      // the body as it was before the hands were put on the ball
      for (const s in c.free) ARM.forEach((b, a) => c.pose.q[c.i[s + b]] = c.free[s][a]);
      tr[k].push({ pose: { r: c.pose.r.clone(), q: c.pose.q.map(q => q.clone()) }, log: c.log, hide: c._hide });
    }
  }
  const err = R.map(() => [0, 0, 0]);
  for (const [k, pl] of all) {
    const fr = tr[k]; if (!fr.some(Boolean)) continue;
    pl.log = null;
    // toes: the capture is noisy there, keep them close to the foot
    for (const f of fr) if (f) for (const s of ['Left', 'Right']) { const F = f.pose.q[pl.i[s + 'Foot']], t = f.pose.q[pl.i[s + 'ToeBase']]; const a = F.angleTo(t); if (a > .45) t.copy(F.clone().slerp(t, .45 / a)); }
    pl.names.forEach((b, a) => smooth(n, i => fr[i] && fr[i].pose.q[a].toArray(), (i, v) => fr[i].pose.q[a].fromArray(v), /Toe/.test(b) ? 3 : /Foot|Leg/.test(b) ? 1.5 : 2.2, true));
    smooth(n, i => fr[i] && fr[i].pose.r.toArray(), (i, v) => fr[i].pose.r.fromArray(v), 1.8);
    plantFeet(pl, fr, n);
    for (const s of ['Left', 'Right']) {
      // a swinging arm passes beside the hip and the shorts, never through them: lift it sideways as much as it takes
      const need = fr.map(f => { if (!f) return [0]; pl.set(f.pose); return [clearHip(pl, s)]; }), wide = need.map((_, i) => [Math.max(...need.slice(Math.max(0, i - 3), i + 4).map(x => x[0]))]);
      if (need.some(x => x[0] > 0)) { smooth(n, i => wide[i], (i, v) => wide[i][0] = v[0], 3); fr.forEach((f, i) => { if (f && wide[i][0] > .004) { pl.set(f.pose); swingOut(pl, s, wide[i][0]); } }); }
      const sw = fr.map(() => [0]), W = fr.map(f => [f ? Math.max(0, ...f.log.filter(c => c.s === s).map(c => c.w)) : 0]);
      if (!W.some(w => w[0] > 0)) continue;
      const goal = fr.map((f, i) => { if (!f || !W[i][0]) return null; pl.set(f.pose); const g = pl.reachFor(s, f.log); sw[i][0] = g.swivel * W[i][0]; return g; });
      smooth(n, i => sw[i], (i, v) => sw[i][0] = v[0], 5);
      fr.forEach((f, i) => { if (goal[i]) { pl.set(f.pose); pl.settle(s, goal[i], sw[i][0], ss(0, 1, W[i][0])); } });
      for (const b of ARM) { const a = pl.i[s + b]; smooth(n, i => fr[i] && fr[i].pose.q[a].toArray(), (i, v) => fr[i].pose.q[a].fromArray(v), 1.6, true); }
      calm(fr, n, ARM.map(b => pl.i[s + b]));
    }
    // the ball sits in the hand that carries it
    fr.forEach((f, i) => {
      if (!f || !R[i].ball) return; pl.set(f.pose);
      const h = f.log.filter(c => c.k === 'hold' && c.w > .5).map(c => { const g = pl.palm(c.s); return [c.w, g, c.ball]; }).filter(h => h[2].distanceTo(R[i].ball) < .02);
      if (h.length) { const e = V(); let w = 0; for (const [a, g] of h) { e.addScaledVector(g.clone().sub(R[i].ball), a); w += a; } e.multiplyScalar(1 / w); if (e.length() > .24) e.setLength(.24); err[i] = e.multiplyScalar(ss(.5, 1, Math.max(...h.map(x => x[0])))).toArray(); }
    });
  }
  smooth(n, i => err[i], (i, v) => err[i] = v, 1.8);
  R.forEach((r, i) => { if (r.ball) { r.ball.add(V(...err[i])); if (r.ball.y < .12) r.ball.y = .12; } });
  smooth(n, i => R[i].focus.toArray(), (i, v) => R[i].focus.fromArray(v), 4);
  const L3 = (a, b, w) => a && b ? a.clone().lerp(b, w) : a || b;
  return { ...P, raw: P.at, at(t) {
    const x = clamp((t - T0) * FPS, 0, n - 1.001), i = Math.floor(x), w = x - i, a = R[i], b = R[i + 1];
    for (const [k, c] of all) {
      const f = tr[k][i], g = tr[k][i + 1] || f; c._hide = !!f?.hide;
      if (!f) { c.pose = null; continue; }
      c.set({ r: f.pose.r.clone().lerp(g.pose.r, w), q: f.pose.q.map((q, m) => q.clone().slerp(g.pose.q[m], w)) });
    }
    return { ball: L3(a.ball, b.ball, w), focus: L3(a.focus, b.focus, w), net: a.net == null ? null : b.net == null ? a.net : mix(a.net, b.net, w), bend: mix(a.bend || 0, b.bend || 0, w), hype: mix(a.hype || 0, b.hype || 0, w) };
  } };
}
