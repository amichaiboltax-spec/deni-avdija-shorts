// Basketball plays. Every play is a pure function of time, so frames can be rendered in any order.
// Rim centre = (0, 3.05, 0). Attack goes towards +Z.
import * as THREE from './three.module.js';
import { V, clamp, ss, mix, place, blend } from './player.js';

const PI = Math.PI, G = 9.81, RIM = V(0, 3.05, 0);
const lerp3 = (a, b, t) => a.clone().lerp(b, t);

// projectile from a to b in T seconds
const arc = (a, b, T, t) => V(mix(a.x, b.x, t / T), a.y + ((b.y - a.y) / T + .5 * G * T) * t - .5 * G * t * t, mix(a.z, b.z, t / T));

export class Stage {
  constructor(moves, arena, cast) { this.m = moves; this.a = arena; this.c = cast; this.stitch = {}; }
  st(key, ...args) { return this.stitch[key] ||= this.m.stitch(...args); }
  // run-up clip that flows into a finishing clip. t is time in the finishing clip (negative/early = run-up)
  into(runClip, ra, fin, rb, t, mirrorRun = false) {
    const s = this.st(runClip + fin + mirrorRun, runClip, ra, fin, rb, false);
    if (t >= s.b + .12) return this.m.sample(fin, t);
    const rt = s.a + (t - s.b), run = this.m.sample(runClip, Math.max(0, rt), mirrorRun);
    const e = this.m.sample(runClip, s.a, mirrorRun), f = this.m.sample(fin, s.b);
    run.r.x += f.r.x - e.r.x; run.r.z += f.r.z - e.r.z;
    if (rt < .3) { // longer run-up: a running loop that turns into the drive
      const k = this.m.sample(runClip, .3, mirrorRun), l = this.loopRun(rt - .3, 'runball', mirrorRun), v = this.pace();
      l.r.x = run.r.x; l.r.z = k.r.z + f.r.z - e.r.z + (rt - .3) * v; const own = run.r.z; run.r.z = mix(l.r.z, own, ss(.02, .3, rt));
      l.r.z = run.r.z; return blend(l, run, ss(.02, .3, rt));
    }
    return blend(run, this.m.sample(fin, Math.max(0, t)), ss(s.b - .12, s.b + .12, t));
  }
  // endless run without a seam: the end of the stride melts into the beginning
  loopRun(t, clip = 'runball', mirror = false) {
    const L = .56, F = .18, x = ((t % L) + L) % L, a = this.m.sample(clip, .2 + x, mirror); if (x <= L - F) { a.r.x = 0; a.r.z = 0; return a; }
    const p = blend(a, this.m.sample(clip, .2 + x - L, mirror), ss(L - F, L, x)); p.r.x = p.r.z = 0; return p;
  }
  // A one-legged leap out of a run, as in a floater on the move: the last strides shorten, the left foot pushes off at T0,
  // the right knee drives up, the body keeps travelling to the rim and he comes down on both feet. z0: where the hips leave the floor.
  leap(pl, t, T0, z0, x = 0, { h = .4, v1 = 2.5, v2 = 1.8, air = .56 } = {}) {
    const v = this.pace(), D = .35, u = t - T0, b = Math.max(0, -u), run = b < D ? v1 * b + (v - v1) * b * b / (2 * D) : v1 * D + (v - v1) * D / 2 + v * (b - D);
    if (this.push == null) { let best = -9; for (let k = 0; k < .56; k += .01) { pl.set(this.loopRun(k)); const e = pl.p('RightLeg').z - pl.p('LeftLeg').z + pl.p('RightLeg').y * .8 - pl.p('LeftFoot').y * 3; if (e > best) { best = e; this.push = k; } } }
    const p = this.loopRun(this.push - run / v + .05 * ss(0, .2, u)), up = this.m.sample('stand', .4), dn = this.m.sample('stand', .4), i = n => this.m.bones.indexOf(n);
    const turn = (n, a) => up.q[i(n)].premultiply(new THREE.Quaternion().setFromAxisAngle(V(1, 0, 0), a));
    turn('RightUpLeg', -1.25); turn('RightLeg', .3); turn('RightFoot', .5); turn('RightToeBase', .5); turn('LeftUpLeg', .12); turn('LeftLeg', .4); turn('LeftFoot', .85); turn('LeftToeBase', .7);
    for (const q of [up, dn]) q.r.x = q.r.z = 0;
    let q = blend(p, up, ss(-.05, .17, u)); q = blend(q, dn, ss(air - .2, air + .05, u));
    const c = air / 2, y = u > 0 && u < air ? h * (1 - ((u - c) / c) ** 2) : 0, sink = -.09 * ss(air - .02, air + .1, u) * (1 - ss(air + .15, air + .5, u));
    return place(q, 0, x, z0 - run + v2 * Math.min(Math.max(0, u), air) + (u > air ? v2 * .16 * (1 - Math.exp(-(u - air) / .16)) : 0), y + sink);
  }
  // speed at which the feet of a running clip do not slide
  pace(clip = 'runball') { return this['v' + clip] ||= (this.m.sample(clip, .76).r.z - this.m.sample(clip, .2).r.z) / .56; }
  // time that eases to a stop: normal until t0, then d more seconds of movement
  brake(t, t0, d) { return t < t0 ? t : t0 + d * (1 - Math.exp(-(t - t0) / d)); }
  // dribble: ball path and hand, relative to the player (facing yaw)
  dribble(pl, t, { hand = 'Right', yaw = 0, side = .34, ahead = .32, rate = 1.85, low = 0, w = 1, ph = 0 } = {}) {
    const s = hand === 'Right' ? -1 : 1, f = ((t * rate + ph) % 1 + 1) % 1, r = .12;
    const hip = pl.p('Hips'), c = Math.cos(yaw), n = Math.sin(yaw), sh = pl.p(hand + 'Arm').clone().sub(hip);
    // under the hand: outside the foot, never behind the shoulder of a player who leans into his drive
    const lx = s * Math.max(side, Math.abs(sh.x * c - sh.z * n) + .1), lz = Math.max(ahead, sh.x * n + sh.z * c + .16), top = Math.min(mix(1.0, .72, low), hip.y + sh.y - .4);
    const base = V(hip.x + lx * c + lz * n, 0, hip.z - lx * n + lz * c);
    let y; // hand contact 0-.36, down, bounce at .62, up
    if (f < .36) y = top + .09 * Math.sin(f / .36 * PI) - (f > .18 ? (f - .18) * .5 : 0);
    else if (f < .62) { const k = (f - .36) / .26; y = mix(top - .09, r, k * (.75 + .25 * k)); }
    else { const k = (f - .62) / .38; y = mix(r, top, k * (1.35 - .35 * k)); }
    const b = V(base.x, y, base.z), h = b.clone(); h.y = Math.max(y, top - .1 + .1 * Math.sin((f - .36) * PI));
    const fw = V(n, 0, c);
    pl.hold(hand, h, V(0, 1, 0).addScaledVector(fw, -.15).normalize(), fw.clone().add(V(0, .18, 0)), w);
    return b;
  }
  // both hands on the ball in front of the body
  carry(pl, b, fw, w = 1) {
    const side = V(fw.z, 0, -fw.x);
    pl.hold('Right', b, side.clone().multiplyScalar(-.92).addScaledVector(fw, -.35).normalize(), fw.clone().add(V(0, .7, 0)), w);
    pl.hold('Left', b, side.clone().multiplyScalar(.92).addScaledVector(fw, -.35).normalize(), fw.clone().add(V(0, .7, 0)), w);
  }
  bounceBeats(t0, t1, rate, ph = 0) { const o = []; for (let k = Math.ceil(t0 * rate + ph - .62); ; k++) { const t = (k + .62 - ph) / rate; if (t > t1) break; if (t >= t0) o.push({ t, type: 'bounce' }); } return o; }
  steps(t0, t1, gap = .29) { const o = []; for (let t = t0; t < t1; t += gap) o.push({ t, type: 'step' }); return o; }
  // a defender sliding / contesting
  defender(pl, t, x, z, yaw, jumpAt = null, reach = null, phase = 0) {
    let p;
    if (jumpAt != null) {
      const u = 1.1 + (t - jumpAt);
      p = blend(this.m.sample('defend', clamp(1.3 + t * .8 + phase, 0, 5.6)), this.m.sample('jump', clamp(u, 0, 2.05)), ss(.25, .55, u));
      p.r.x *= .3; p.r.z *= .3;
    } else p = this.m.sample('defend', clamp(.8 + t + phase, 0, 5.6));
    p.r.x -= jumpAt == null ? this.m.sample('defend', clamp(.8 + phase, 0, 5.6)).r.x : 0;
    pl.set(place(p, yaw, x, z));
    if (reach) { const u = t - jumpAt, w = ss(-.45, -.05, u) * (1 - ss(.35, .8, u)); 
      // the arm on the ball's side goes up for it, the other one stays on its own side: no arm crosses the body
      const lf = V(Math.cos(yaw), 0, -Math.sin(yaw)), k = reach.clone().sub(pl.p('Spine1')).dot(lf) > 0 ? 1 : -1, near = k > 0 ? 'Left' : 'Right', far = k > 0 ? 'Right' : 'Left';
      pl.arm(near, reach, w); pl.arm(far, pl.p(far + 'Arm').clone().addScaledVector(lf, -.14 * k).add(V(Math.sin(yaw) * .22, .34, Math.cos(yaw) * .22)), w * .8); }
    return pl;
  }
}

const cam = (pos, look, fov = 42) => ({ pos, look, fov });

// Each play: {start, hit, end, ev, cams, at(t)}. at(t) poses everybody and returns {ball, net, focus, bend, hype}
// a point in front of his chest as it is really turned, so a ball held there never pulls the far arm through his body
const chestFront = (pl, out, up) => { const sd = pl.p('LeftArm').clone().sub(pl.p('RightArm')).setY(0).normalize(); return pl.p('Spine1').clone().addScaledVector(V(-sd.z, 0, sd.x), out).addScaledVector(sd, -.03).add(V(0, up, 0)); };
export const PLAYS = {
  dunk(S, o = {}) {
    const HIT = 1.93, hero = S.c[o.who || 'hero'], d1 = S.c.riv1, d2 = S.c.riv2, X = .1;
    const base = t => S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t);
    const a0 = S.m.sample('layup', 1.88), offZ = -.62 - a0.r.z;
    const HANG = o.soft ? .04 : .55, G = o.soft ? 0 : 1;   // soft: laid in with two hands, he does not hang on the rim
    const at = t => {
      const ct = t < HIT ? t : t < HIT + HANG ? HIT : HIT + (t - HIT - HANG) * 1.0 + .02;
      const p = base(ct); const fly = ss(1.36, 1.85, t) * (1 - ss(HIT + HANG, HIT + HANG + .42, t));
      place(p, 0, X, offZ, fly * .27);
      const hang = ss(HIT, HIT + .1, t) * G * (1 - ss(HIT + HANG, HIT + HANG + .12, t));
      if (t > HIT + HANG) { p.r.z -= .18 * ss(HIT + HANG, HIT + HANG + .5, t); }
      p.r.y -= G * .19 * ss(HIT + .02, HIT + .2, t) * (1 - ss(HIT + HANG, HIT + HANG + .3, t));   // the arm straightens under his weight
      hero.set(p);
      if (hang > 0) { // swing from the rim
        const u = t - HIT, ang = -.14 * Math.sin(u * 5.6) * Math.exp(-u * .5) * hang, q = new THREE.Quaternion().setFromAxisAngle(V(1, 0, 0), ang);
        const piv = V(0, 3.05, -.2); hero.pose.r.sub(piv).applyQuaternion(q).add(piv); hero.pose.q.forEach(k => k.premultiply(q)); hero.fk();
        for (const s of ['Left', 'Right']) { hero.bend(s + 'Leg', new THREE.Quaternion().setFromAxisAngle(V(1, 0, 0), .5 * hang)); }
      }
      let ball, net = null, bend = 0;
      const dribbleEnd = o.lob ? 1.6 : 1.12;   // a lob is caught above the head, there is no dribble
      if (!o.lob && t < dribbleEnd) ball = S.dribble(hero, t, { rate: 1.9, ph: .055, w: 1 });
      const gather = V(hero.p('Spine1').x - .12, hero.p('Spine1').y - .02, hero.p('Spine1').z + .36);
      if (t >= dribbleEnd - .1 && t < HIT + .02) {
        // scoop -> cock back -> throw down
        const up = ss(1.12, 1.62, t), sh = hero.p('RightArm');
        const cock = V(sh.x - .12, sh.y + .62, sh.z - .06), top = V(0, 3.05 + .27, -.12);
        let tgt = lerp3(gather, cock, up).lerp(top, ss(1.62, HIT - .03, t));
        if (o.two) { const hd = hero.p('Head'); tgt = lerp3(gather.setX(hero.p('Spine1').x), V(hd.x, hd.y + .3, hd.z - .04), up).lerp(top, ss(1.62, HIT - .03, t)); }
        else if (up > 0 && up < 1) tgt.x -= Math.sin(up * PI) * .22;
        const from = lerp3(V(-.8, -.1, -.6), V(-.25, -.45, -.85), up).lerp(V(0, .35, -.94), ss(1.55, 1.78, t)).lerp(V(0, .93, -.36), ss(1.78, HIT, t)).normalize();
        const w = ss(dribbleEnd - .1, dribbleEnd + .1, t);
        const b2 = ball ? lerp3(ball, tgt, w) : tgt;
        if (o.two) for (const [h, k] of [['Right', -1], ['Left', 1]]) hero.hold(h, b2, V(k * .82, mix(-.1, .42, ss(1.5, HIT, t)), -.42).normalize(), V(0, .7, .7), w);
        else { hero.hold('Right', b2, from, V(0, .75, .6), w); hero.hold('Left', b2, V(.85, -.1, -.5).normalize(), V(0, .5, .8), w * (1 - ss(1.38, 1.62, t))); }
        ball = b2;
      }
      if (t >= HIT) {
        const u = t - HIT; ball = V(0, 3.05 + .2 - (o.soft ? 1.6 : 3.4) * u - .5 * 7 * u * u, -.02 + .5 * u);
        const land = .62; if (ball.y < .12 || u > land) { const k = u - land; ball = V(.18 * k, .12 + Math.abs(Math.sin(k * 5.2)) * .95 * Math.exp(-k * .9), -.02 + .5 * land + .5 * k); }
        net = u - .03; bend = .16 * Math.exp(-u * 3.4) * Math.cos(u * 21) * ss(0, .02, u) + .07 * hang;
        const gw = G * ss(HIT - .04, HIT + .05, t) * (1 - ss(HIT + HANG - .02, HIT + HANG + .3, t));
        const grip = V(-.13, 3.1, -.25);
        hero.arm('Right', grip.clone().add(V(0, .03, -.09)), gw); hero.aim('Right', V(0, -.25, 1), V(0, -1, -.25), gw);
        hero.arm('Left', V(.15, 3.13, -.34), gw * (o.two ? 1 : 0)); hero.aim('Left', V(0, -.25, 1), V(0, -1, -.25), o.two ? gw * ss(HIT + .05, HIT + .16, t) : 0);
        const roar = ss(HIT + 1.15, HIT + 1.5, t) * G;
        if (roar > 0) { // a flexed arm, on whichever side he has turned to
          const b = V(0, 0, 1).applyQuaternion(hero.q('Spine1')).setY(0).normalize(), out = V(-b.z, 0, b.x);
          hero.arm('Right', hero.p('RightArm').clone().addScaledVector(out, .2).addScaledVector(b, .3).add(V(0, .2 + .05 * Math.sin((t - HIT) * 9), 0)), roar); }
      }
      hero.look(t < HIT ? RIM : V(X, 2.1, 6), .6);
      S.defender(d1, t - .1, 1.05, -1.0, PI + .35, 1.72, V(.72, 2.72, -.6), .3);
      S.defender(d2, t, 2.75, -2.9 + .5 * ss(.6, 1.6, t), PI + .5, null, null, 1);
      return { ball, net, focus: hero.p('Hips').clone(), bend, hype: ss(HIT - .4, HIT + .15, t) };
    };
    const rb = S.bounceBeats(-1.2, 1.1, 1.9, .055);
    return { start: -.75, hit: HIT, end: 4.6, late: .42, short: 2, at, ev: [...rb, ...S.steps(-1, 1.3), { t: 1.38, type: 'squeak' }, { t: HIT, type: 'slam' }, { t: HIT + .1, type: 'cheer', v: 1 }, { t: HIT + .62, type: 'bounce' }, { t: HIT + 1.22, type: 'bounce', v: .6 }],
      cams: [
        (t, f) => cam(V(mix(-3.3, -2.5, ss(.2, HIT, t)), mix(1.3, 1.75, ss(1.2, HIT, t)), mix(f.z - 2.6, -3.7, ss(.6, 1.8, t))), V(f.x + .15, mix(1.35, 2.35, ss(1.1, 1.8, t)), f.z + mix(.9, .05, ss(1.0, 1.8, t))), 48),
        (t, f) => { const k = ss(1.35, 1.75, t); return cam(V(3.0, 1.0, mix(f.z + 1.4, .55, k)), V(mix(f.x, -.02, k), mix(1.6, 2.5, k), mix(f.z, -.5, k)), mix(50, 54, k)); },
        (t, f) => cam(V(-3.9, 2.3 + .1 * t, -.9), V(-.05, mix(1.6, 2.62, ss(1.25, 1.65, t)), mix(f.z, -.45, ss(1.35, 1.8, t))), mix(44, 50, ss(1.25, 1.65, t))),
        t => cam(V(.55, 4.7, 1.9), V(0, 2.5, -.5), 50)] };
  },

  // Every drive to the rim: the run-up is captured motion, the finish depends on the real play.
  // fin: glass (lay-up off the board), roll (finger roll), float (soft shot over the big man), euro (side step around him)
  // lead: dribble | cut (catches on the move) | break (alone in the open floor, a defender chasing)
  layup(S, o = {}) {
    const fin = o.fin || 'glass', lead = o.lead || 'dribble', far = fin === 'float' ? clamp((o.dist || 2.6) - .15, 1.3, 3.8) : 0, hero = S.c[o.who || 'hero'], d1 = S.c.riv1, d2 = S.c.riv2;
    const X = { glass: -.42, roll: -.2, float: -.12, euro: .3 }[fin], REL = { glass: 1.86, roll: 1.88, float: 1.76, euro: 1.88 }[fin], FL = { glass: .47, roll: .5, float: .6 + .08 * far, euro: .5 }[fin], HIT = REL + FL;
    const a0 = S.m.sample('layup', 1.88), offZ = { glass: -.62, roll: -.85, float: -far, euro: -.8 }[fin] - a0.r.z, brk = lead === 'break', cut = lead === 'cut';
    const r0 = { glass: V(-.27, 3.03, -.4), roll: V(-.1, 2.98, -.52), float: V(-.22, 3.0, -far + .14), euro: V(.1, 2.98, -.5) }[fin], bd = V(-.1, 3.42, .27);
    // a floater is let go on the move: he leaves the floor further out and comes down closer, never straight up like a jumper
    const near = far && far < 2.6, T0 = REL - .27, glide = t => far ? -.4 + .56 * ss(1.42, 2.25, t) : 0;
    const slide = t => fin === 'euro' ? -1.25 * (1 - ss(.95, 1.5, t)) : fin === 'roll' ? -.4 * ss(1.75, 2.3, t) : 0;   // the roll drifts past the rim, out of the way of the ball
    const at = t => {
      const p = near ? S.leap(hero, t, T0, -far - .78, X) : place(S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t), .1 * ss(.5, 1.5, t), X + slide(t), offZ + glide(t), .08 * ss(1.4, 1.8, t) * (1 - ss(1.95, 2.4, t)));
      hero.set(p);
      if (fin === 'euro') { const k = ss(.95, 1.2, t) * (1 - ss(1.35, 1.65, t)); for (const [b, a] of [['LowerBack', .05], ['Spine', .1], ['Spine1', .16], ['Neck', .1], ['Head', .04]]) hero.bend(b, new THREE.Quaternion().setFromAxisAngle(V(0, 0, 1), -a * k)); }
            let ball, net = null; const sp = hero.p('Spine1'), sh = hero.p('RightArm'), G = o.who ? chestFront(hero, .4, -.02) : V(sp.x - .1, sp.y - .02, sp.z + .36);
      const g0 = cut ? .82 : 1.02;
      if (!cut && t < 1.12) ball = S.dribble(hero, t, { rate: 1.9, ph: .055 });
      if (cut && t < g0) { const from = V(-2.7, 1.5, -1.1), u = clamp((t - .3) / (g0 - .3)); ball = t < .3 ? from : arc(from, G, g0 - .3, t - .3).lerp(G, ss(.8, 1, u) * .5); const w = ss(.35, g0, t); hero.arm('Right', G.clone().add(V(-.12, 0, -.06)), w * .9); hero.arm('Left', G.clone().add(V(.14, 0, -.04)), w * .9); }
      if (t >= g0 && t < REL) {
        const up = ss(1.15, REL - .1, t), top = fin === 'glass' ? V(sh.x + .1, sh.y + .66, sh.z + .3) : fin === 'float' ? V(sh.x + .03, sh.y + .62, sh.z + .16) : V(sh.x + .06, sh.y + .6, sh.z + .36);
        // the euro step swings the ball from hip to hip
        const mid = G.clone(); if (fin === 'euro') mid.add(V(-.04 + .26 * ss(1.05, 1.45, t), .12 * Math.sin(PI * ss(1.05, 1.45, t)), .05));
        const tgt = lerp3(mid, top, up).lerp(r0, ss(REL - .14, REL, t)), w = ss(g0, g0 + .18, t), b2 = ball ? lerp3(ball, tgt, w) : tgt;
        const under = fin === 'glass' ? V(0, -.75, -.6) : fin === 'float' ? V(-.05, -.7, -.7) : V(0, -.92, -.32);
        hero.hold('Right', b2, lerp3(V(-.7, 0, -.7), under, up).normalize(), lerp3(V(0, .6, .7), fin === 'glass' || fin === 'float' ? V(0, .9, .5) : V(0, .3, .95), up), cut ? 1 : w);
        hero.hold('Left', b2, V(.85, 0, -.5).normalize(), V(0, .7, .6), (cut ? 1 : w) * (1 - ss(1.42, 1.66, t))); ball = b2;
      }
      if (t >= REL) {
        const u = t - REL, fol = 1 - ss(.3, .7, u); hero.arm('Right', fin === 'float' ? sh.clone().add(V(.02, .64, .24)) : r0.clone().add(V(0, -.02, .02)), fol); hero.aim('Right', V(0, .1, 1), fin === 'glass' ? V(0, .3, 1) : V(0, 1, .1), fol * (fin === 'float' ? 0 : 1));
        if (fin === 'float') hero.aim('Right', V(0, -.4, 1), V(0, -1, -.4), fol * ss(0, .12, u));
        if (u >= FL) { const k = u - FL; const away = fin === 'euro' || fin === 'float' ? -1 : 1, s = ss(.05, .5, k), ax = fin === 'euro' ? 1.9 : .7, az = fin === 'euro' ? .35 : near ? .55 : 1.2; ball = V(away * (ax * s * k), 3.05 - 1.9 * k - 4 * k * k, az * s * k); net = k; if (ball.y < .12) { const q = k - .66; ball = V(away * (.66 * ax + .5 * q), .12 + Math.abs(Math.sin(q * 5)) * .6 * Math.exp(-q), .66 * az + az * .67 * q); }
          if (fin === 'glass') { const g = Math.max(0, k - .13); ball.x = 2.1 * g; ball.z = 1.25 * g; } }   // off the board it keeps its speed and leaves the net to the side, never onto his head
        else if (fin !== 'glass') ball = arc(r0, RIM, FL, u);
        else if (u < .2) ball = lerp3(r0, bd, u / .2).add(V(0, .06 * Math.sin(u / .2 * PI), 0));
        else { const k = (u - .2) / (FL - .2); ball = lerp3(bd, RIM, k); ball.y = mix(3.42, 3.05, k * k); }
      }
      const cel = ss(HIT + .1, HIT + .42, t), show = ss(HIT + .55, HIT + .9, t), rest = V(0, -.46, 0);
      if (cel > 0) { // arms down while the ball drops, then every finish is different: a fist, a finger to the crowd, or straight back on defence
        const b = V(0, 0, 1).applyQuaternion(hero.q('Spine1')).setY(0).normalize(), out = V(-b.z, 0, b.x), R = hero.p('RightArm').clone(), L = hero.p('LeftArm').clone(), sw = .1 * Math.sin((t - HIT) * 8);
        const low = R.clone().addScaledVector(out, .16).addScaledVector(b, .16 + sw).add(rest), high = fin === 'roll' || near ? R.addScaledVector(out, .3).addScaledVector(b, .28).add(V(0, .18 + sw * .5, 0)) : fin === 'euro' ? R.addScaledVector(out, .14).addScaledVector(b, .12).add(V(0, .52, 0)) : low;
        hero.arm('Right', lerp3(low, high, show), cel);
        hero.arm('Left', L.addScaledVector(out, -.16).addScaledVector(b, .16 - sw).add(rest), cel);
      }
      hero.look(cut && t < g0 ? ball : RIM, .6 * (1 - cel));
      if (cut && !o.who) { const p = S.m.sample('stand', .4); S.c.mate.set(place(p, -2.5, -2.95, -.8)); const w = 1 - ss(.5, .9, t), b = V(-2.72, 1.42, -1.1); S.c.mate.arm('Right', b.clone().add(V(-.1, 0, .1)), w); S.c.mate.arm('Left', b.clone().add(V(.12, 0, 0)), w); S.c.mate.look(hero.p('Head'), .7); }
      if (brk || (!o.who && (near || !far))) { // his man is beaten and hunts him down from behind: in the picture the driver never crosses him
        const z = Math.min(hero.p('Hips').z - 1.5 + .35 * ss(-1, 1.3, t), -1.7), zz = -1.9 - 3.6 * Math.max(0, 1.35 - t) * 1.05, q = S.loopRun(t + .2, 'run'); q.r.z = Math.min(z, zz + .2);
        const st = S.m.sample('stand', .4); st.r.x = st.r.z = 0; st.r.z = q.r.z; d1.set(place(blend(q, st, ss(1.5, 2.0, t)), 0, fin === 'euro' ? -2.2 : 1.6, 0)); d1.look(hero.p('Head'), .6);   // always on the side away from the camera
        if (fin === 'euro') S.defender(d2, t, 3.7, .7, PI + .5, null, null, 1.5);   // the second man waits by the baseline: never behind the driver, where the two would look like one body
      }
      else if (fin === 'float') { S.defender(d1, t, 1.2, -far + 1.6, PI + .5, 1.72, V(.8, 2.55, -far + 1.2), .2); }
      else if (o.who) { S.defender(d1, t, 1.3, -.95, PI + .5, 1.8, V(.3, 2.6, -.8), .2); S.defender(d2, t, cut ? 2.6 : 1.9, -3.6, PI - .3, null, null, 1.5); }
      return { ball, net, focus: t < REL + .2 || fin !== 'float' ? hero.p('Hips').clone() : lerp3(hero.p('Hips'), RIM, ss(REL + .2, HIT, t) * .6), hype: ss(HIT - .3, HIT + .2, t) };
    };
    const w = far ? .9 : 0, dr = cut ? [{ t: .3, type: 'pass' }, { t: .82, type: 'catch' }] : S.bounceBeats(brk ? -2.4 : -1.2, 1.0, 1.9, .055);
    return { start: brk ? -2.1 : cut ? .1 : -.75, ...(fin === 'euro' ? { open: 1.45 } : {}), hit: HIT, end: HIT + 1.0, split: far >= 2.6 ? REL : undefined, cut: 2, alt: 3, ...(near ? { solo: true } : {}), at, ev: [...dr, ...S.steps(brk ? -2.1 : -1, 1.3), { t: 1.35, type: 'squeak' }, fin === 'glass' ? { t: REL + .2, type: 'board' } : { t: REL, type: 'release' }, { t: HIT, type: 'swish' }, { t: HIT + .12, type: 'cheer', v: brk ? 1 : .8 }],
      cams: [
        // a soft one from close in: straight from the side, the man and the rim in one picture, so it is seen how near he is
        (t, f) => near ? cam(V(-4.7, 1.6, mix(f.z + .3, -far * .5 - .1, ss(1.2, 1.85, t))), V(0, mix(1.3, 2.15, ss(.9, 1.6, t)), mix(f.z + .5, -far * .5 - .1, ss(1.2, 1.85, t))), mix(48, 60, ss(.8, 1.4, t)))
          : cam(V((fin === 'euro' ? 1 : -1) * (3.4 + w * .4), 1.55, mix(f.z - 1.2, Math.min(-3.1, -far - 1.5), ss(.4, 1.7, t))), V(f.x * .6 + .1, mix(1.3, 2.25, ss(1.1, 1.9, t)), f.z + mix(.7, .25 + w * .7, ss(1, 1.8, t))), 47 + 5 * w),
        (t, f) => far ? cam(V(-3.5, 1.5, .9), V(f.x * .5, mix(1.3, 2.95, ss(1, 1.9, t)), mix(f.z, -far * .5, ss(.9, 1.8, t))), mix(50, 58, ss(1, 1.9, t)))   // from the side, the big man would hide him
          : cam(V(mix(2.9, 2.3, ss(0, 1.8, t)) * (fin === 'glass' ? -1.1 : 1), .85, fin === 'glass' ? 1.7 : 2.3), V(f.x * .6, mix(1.25, fin === 'glass' ? 2.75 : 2.3, ss(.9, 1.7, t)) - .3 * ss(HIT - .1, HIT + .4, t), mix(f.z, -.5, ss(.9, 1.8, t))), mix(brk ? 24 : 34, fin === 'glass' ? 53 : 46, ss(-.6, 1.6, t)) + (fin === 'glass' ? 4 : 9) * ss(HIT - .1, HIT + .4, t)),
        t => cam(V(2.7, 3.3, -2.7 - w), V(-.1, 2.5 - w * .2, -.35 - w * .8), 48),
        (t, f) => cam(V(fin === 'euro' ? -2.1 : -1.5, 1.15, f.z + mix(3.3, 3.8, ss(1, 1.6, t))), V(f.x + .1, mix(1.2, f.y + 1, ss(1, 1.5, t)), f.z + .2), mix(46, 54, ss(1, 1.6, t)))] };   // ahead of him, face on; it looks up with the jump
  },

  // Every jump shot. lead: dribble (stops and shoots) | catch | back (step back) | turn (back to the basket, turns and shoots)
  three(S, o = {}) {
    const lead = o.lead || 'dribble', D = o.dist || 7.4, ang = o.ang ?? .35, REL = 1.47, FL = clamp(.62 + .085 * D, .8, 1.35), HIT = REL + FL, hero = S.c[o.who || 'hero'];
    const yaw = -ang, px = Math.sin(ang) * D, pz = -Math.cos(ang) * D, fw = V(Math.sin(yaw), 0, Math.cos(yaw)), rt = V(-fw.z, 0, fw.x);
    const a = S.m.sample('jumpshot', 1.43), turn = lead === 'turn', back = lead === 'back';
    const spin = t => turn ? 2.5 * (1 - ss(.45, 1.12, t)) : 0, slip = t => back ? 1.15 * (1 - ss(.5, .98, t)) : turn ? .3 * (1 - ss(.9, 1.5, t)) : 0;
    const setPose = t => {
      let p = S.m.sample('jumpshot', clamp(t, 0, 3.25)); const y = yaw + spin(t), f = V(Math.sin(y), 0, Math.cos(y)), dx = p.r.x - a.r.x, dz = p.r.z - a.r.z; p.r.x = dx; p.r.z = dz;
      if (lead === 'catch' && t < 1.1) {   // set and square to the rim before the ball comes; the recorded shot starts from a run
        const k = ss(.55, 1.1, t), rd = blend(S.m.sample('defend', 1.2 + t * .5), S.m.sample('stand', .4), .5); rd.r.x = rd.r.z = 0; p.r.x *= .3; p.r.z *= .3; p = blend(rd, p, k);
      }
      const lift = .1 * ss(1.0, 1.4, t) * (1 - ss(1.5, 1.85, t)) + (back ? .07 * Math.sin(PI * ss(.55, .95, t)) : 0), s = slip(t); hero.set(place(p, y, px + fw.x * s, pz + fw.z * s, lift)); return f;
    };
    const relPt = V(px, 2.72, pz).addScaledVector(fw, .28).addScaledVector(rt, .1);
    const at = t => {
      const F = setPose(t), Rt = V(-F.z, 0, F.x); let ball, net = null, bend = 0;
      const chest = hero.p('Spine1').clone().addScaledVector(F, .36).add(V(0, .02, 0)), head = hero.p('Head');
      const set = head.clone().addScaledVector(F, .2).addScaledVector(Rt, .12).add(V(0, .3, 0)), CATCH = .5;
      if (lead === 'catch') { if (t < CATCH) { const from = V(px, 1.4, pz).addScaledVector(fw, 2.2).addScaledVector(rt, ang < 0 ? 4 : -4); ball = arc(from, chest, CATCH + .02, clamp(t + .02, 0, CATCH + .02)); const w = ss(.05, CATCH, t); hero.arm('Right', chest.clone().addScaledVector(Rt, .13).addScaledVector(F, -.05), w); hero.arm('Left', chest.clone().addScaledVector(Rt, -.13).addScaledVector(F, -.05), w); } }
      else if (t < .62) ball = S.dribble(hero, t, { yaw: yaw + spin(t), rate: 1.7, ph: .1 });
      if (t > .5 && t < REL) {
        const w = lead === 'catch' ? 1 : ss(.5, .68, t); let tgt = lerp3(chest, set, ss(.8, 1.18, t)).addScaledVector(F, .13 * Math.sin(PI * ss(.8, 1.18, t))).lerp(relPt, ss(1.22, REL, t));   // up in front of the face, not along it
        const b2 = ball ? lerp3(ball, tgt, w) : tgt, up = ss(.8, 1.2, t);
        hero.hold('Right', b2, lerp3(Rt.clone().multiplyScalar(.9).addScaledVector(F, -.4), V(0, -.62, 0).addScaledVector(F, -.78), up).normalize(), V(0, 1, 0).addScaledVector(F, -.2), w);
        hero.hold('Left', b2, Rt.clone().multiplyScalar(-.95).addScaledVector(F, -.2).normalize(), V(0, 1, 0).addScaledVector(F, .3), w * (1 - ss(REL - .08, REL, t))); ball = b2;
      }
      if (t >= REL) {
        const u = t - REL, fol = 1 - ss(.55, .95, u);
        const wr = hero.p('RightArm').clone().addScaledVector(fw, .3).add(V(0, .5, 0)); hero.arm('Right', wr, fol);
        hero.aim('Right', fw.clone().add(V(0, -.5, 0)), V(0, -1, 0).addScaledVector(fw, -.4), fol * ss(0, .12, u));
        const tgt = o.miss ? V(.05, 3.17, -.2) : RIM;
        if (u < FL) ball = arc(relPt, tgt, FL, u);
        else if (o.miss) { const k = u - FL; const sd = px > 0 ? -1 : 1;   // off the rim to the far side, not at the camera behind the shooter
          ball = arc(V(.05, 3.17, -.2), V(1.9 * sd, .12, -1.1), .95, Math.min(k, .95)); if (k > .95) ball = V((1.9 + 1.6 * (k - .95)) * sd, .12 + Math.abs(Math.sin((k - .95) * 5)) * .6, -1.1 - .6 * (k - .95)); bend = .05 * Math.exp(-k * 6) * Math.cos(k * 40); }
        else { const k = u - FL; ball = V(0, 3.05 - 2.6 * k - 4 * k * k, .1 * k); net = k; if (ball.y < .12) { const q = k - .6; ball = V(.1 * q, .12 + Math.abs(Math.sin(q * 5)) * .6 * Math.exp(-q), .06); } }
        const cel = o.miss ? 0 : ss(HIT + .12, HIT + .4, t); if (cel > 0) { const h = hero.p('Head'); hero.arm('Right', h.clone().addScaledVector(rt, .27).addScaledVector(fw, .16).add(V(0, -.2, 0)), cel);   // a fist at the shoulder: higher up, only a hand would stick into the picture of the rim
          hero.aim('Right', V(0, 1, 0), fw, cel); }
      }
      hero.look(t > REL && !o.miss && t > HIT + .5 ? V(px + 3, 1.8, pz + 2) : t > REL ? ball : RIM, .65 * (1 - .6 * clamp(spin(t))));
      const dp = V(px, 0, pz).addScaledVector(rt, turn ? 0 : (o.free ? 1.75 : .75) * ss(.4, 1.2, t)).addScaledVector(fw, back ? mix(2.35, 1.75, ss(.8, 1.4, t)) : lead === 'catch' ? o.free ? mix(4.3, 2.7, ss(.35, 1.4, t)) : mix(2.7, 1.45, ss(.35, 1.3, t)) : turn ? mix(1.55, 1.3, ss(.6, 1.2, t)) : mix(1.5, 1.25, ss(.5, 1.2, t)));
      if (o.free) S.defender(S.c.riv1, t, dp.x, dp.z, yaw + PI);   // nobody near the open man: his defender comes out too late to jump
      else S.defender(S.c.riv1, t, dp.x, dp.z, yaw + PI, 1.42, relPt.clone().addScaledVector(fw, back ? .95 : turn ? .75 : .72).add(V(0, -.1, 0)), .4);
      S.defender(S.c.riv2, t, D < 5 ? (ang < 0 ? 3.1 : -3.1) : -1.2, D < 5 ? -3.6 : -2.2, PI, null, null, 1);
      return { ball, net, focus: t < REL + .25 ? hero.p('Hips').clone() : lerp3(hero.p('Hips'), RIM, ss(REL + .2, HIT, t)), bend, hype: o.miss ? 0 : ss(HIT - .4, HIT + .2, t) };
    };
    const P = V(px, 0, pz), q = (s, u, f) => P.clone().addScaledVector(rt, s).addScaledVector(fw, f).add(V(0, u, 0));
    const dr = lead === 'catch' ? [{ t: 0, type: 'pass' }, { t: .5, type: 'catch' }] : S.bounceBeats(-.4, .55, 1.7, .1), side = ang < 0 ? -1 : 1;
    return { start: 0, hit: HIT, end: HIT + 1.1, at, split: REL, ...(o.miss ? { again: .4 } : {}), ev: [...dr, { t: .75, type: 'squeak' }, { t: 1.1, type: 'step' }, { t: REL, type: 'release' }, o.miss ? { t: HIT, type: 'rim' } : { t: HIT, type: 'swish' }, o.miss ? { t: HIT + .15, type: 'groan' } : { t: HIT + .1, type: 'cheer', v: .9 }],
      cams: [
        // three ways to film the shot itself (main.js gives every three in a video the next one): from his right, from behind his right shoulder, from in front on the open side
        (t, f, b) => t < REL + .12 && o.view === 1 ? cam(q(2.3 - .2 * t, 1.35, -2.5), q(0, mix(1.5, 2.2, ss(.8, REL, t)), .35 + slip(t) * .45), mix(44, 50, ss(.8, REL, t)))
          : t < REL + .12 && o.view === 2 ? cam(q(-2.5 + .2 * t, 1.2, 2.5), q(0, mix(1.45, 2.2, ss(.8, REL, t)), .15 + slip(t) * .45), mix(44, 50, ss(.8, REL, t)))
          : t < REL + .12 ? cam(q(3.5 - .3 * t, 1.2, .95), q(0, mix(1.45, 2.25, ss(.8, REL, t)), .3 + slip(t) * .45), mix(44, 50, ss(.8, REL, t)))
          // behind the shooter: the ball stays in the picture all the way
          : cam(q(1.1, 2.1, -2.7).lerp(q(.7, 2.6, -1.8), ss(REL, HIT, t)), lerp3(b ? b.clone().lerp(V(0, 2.9, 0), .35) : RIM, V(0, 2.9, 0), ss(REL + FL * .45, HIT, t)), mix(50, 27, ss(REL + FL * .45, HIT, t))),
        (t, f, b) => t < HIT - .7 && D > 5 ? cam(q(-1.1, 1.0, 3.0), q(0, 1.9, 0), 44) : cam(V(D < 5 && ang > 0 ? -1.35 : 1.35, 2.5, -2.4), V(0, 2.95, 0), 40),
        (t, f, b) => cam(V(-.9, 4.5, 1.4), V(0, 2.7, -.35), 50)] };
  },

  assist(S, o = {}) {
    // Deni drives, draws two, drops it off, the team-mate finishes above the rim
    const lay = o.fin === 'layup' || o.fin === 'float', D = lay ? PLAYS.layup(S, { who: 'mate', fin: o.fin === 'float' ? 'float' : 'roll', dist: o.dist }) : PLAYS.dunk(S, { who: 'mate', two: o.fin === 'lob', lob: o.fin === 'lob', soft: o.soft }), hero = S.c.hero, mate = S.c.mate, lob = o.fin === 'lob', PASS = lob ? .92 : .8, YAW = o.fin === 'float' ? -1.95 : lob ? -1.25 : -1.5, CATCH = lob ? 1.68 : 1.12, far = o.fin === 'float';
    let oop;   // where the lob is caught
    const path = t => { const p = S.m.sample('driveR', clamp(t + 1.45, 0, 2.5)); const e = S.m.sample('driveR', 2.07); const c = Math.cos(-.55), n = Math.sin(-.55); return place(p, -.55, 2.0 - (e.r.x * c + e.r.z * n), -3.5 - (-e.r.x * n + e.r.z * c)); };
    const at = t => {
      if (lob && !oop) oop = D.at(CATCH + .02).ball.clone();
      const r = D.at(t); let ball = r.ball;
      let hp = path(S.brake(t, .45, .5)); if (t > .34) hp = blend(hp, (() => { const q = place(S.m.sample('stand', .4), YAW, hp.r.x, hp.r.z); return q; })(), ss(.34, .8, t));
      hero.set(hp); const yw = mix(-.55, YAW, ss(.3, PASS - .06, t)), fw = V(Math.sin(yw), 0, Math.cos(yw)), hand = lob ? oop : lay && !far ? chestFront(mate, .42, -.02) : mate.p('Spine1').clone().add(V(-.12, -.02, .42));
      const chest = hero.p('Spine1').clone().addScaledVector(fw, .32);
      if (t < .3) ball = S.dribble(hero, t, { yaw: -.55, rate: 1.9, ph: .52 });
      if (t >= .2 && t < PASS) { const w = ss(.2, .36, t), out = ss(PASS - .16, PASS, t); let b = lerp3(chest, chest.clone().addScaledVector(fw, .5).add(V(0, .08, 0)), out); if (t < .3) b = lerp3(ball, b, w); S.carry(hero, b, fw, w); ball = b; }
      if (t >= PASS) { const w = 1 - ss(PASS + .1, PASS + .38, t), b = chest.clone().addScaledVector(fw, .62).add(V(0, .12, 0)), sd = V(fw.z, 0, -fw.x); hero.arm('Right', b.clone().addScaledVector(sd, -.13), w); hero.arm('Left', b.clone().addScaledVector(sd, .13), w); }
      if (t >= PASS && t < CATCH) { const a = chest.clone().addScaledVector(fw, .5).add(V(0, .08, 0)), w = ss(lob ? 1.2 : PASS - .15, CATCH - (lob ? .06 : .12), t), sh = mate.p('Neck'), to = lob ? sh.clone().lerp(hand, Math.min(1, .62 / sh.distanceTo(hand))) : hand;
        mate.arm('Right', to.clone().add(V(-.13, 0, -.1)), w); mate.arm('Left', to.clone().add(V(.13, 0, -.1)), w); ball = arc(a, hand, CATCH - PASS, t - PASS); }
      if (!lob && t >= PASS - .15 && t < PASS) { const w = ss(PASS - .15, CATCH - .12, t); mate.arm('Right', hand.clone().add(V(-.13, 0, -.1)), w); mate.arm('Left', hand.clone().add(V(.13, 0, -.1)), w); }   // his hands are up before the ball comes
      if (t < CATCH) mate.look(t < PASS ? hero.p('Head') : ball, .7);
      if (t > D.hit + .1) { const w = ss(D.hit + .1, D.hit + .45, t), h = hero.p('Head'); hero.arm('Right', h.clone().add(V(-.35, .45, .1)), w); hero.arm('Left', h.clone().add(V(.35, .45, .1)), w); }
      hero.look(t < CATCH ? mate.p('Head') : RIM, .8);
      if (!far) { // the passer has left his man behind; nobody stands between the camera and the two of them
        const k = ss(.1, .6, t), st = S.m.sample('stand', .4), q = S.loopRun(t + .2, 'run'), h = hero.p('Hips'); st.r.x = st.r.z = 0; S.c.riv1.set(place(blend(q, st, k), -.55, h.x + 1.25, h.z - 1.25)); S.c.riv1.look(hero.p('Head'), .6); }
      S.c.riv2.pose = null;
      return { ...r, ball, focus: lerp3(hero.p('Hips'), mate.p('Hips'), ss(PASS - .1, CATCH + .1, t)), hype: r.hype };
    };
    const own = i => (t, f, b) => D.cams[i](t, mate.p('Hips').clone(), b);   // a shot from further out is filmed with the shooter's own cameras
    return { start: -.85, hit: D.hit, end: 3.6, ...(far ? {} : { solo: true }), ...(far ? { preEnd: CATCH + .1, preCut: 1.1 } : {}), at, ev: [...S.bounceBeats(-1, .28, 1.9, .52), ...S.steps(-1, 1.3), { t: PASS, type: 'pass' }, { t: CATCH, type: 'catch' }, ...D.ev.filter(e => e.t > 1.3)],
      cams: [
        (t, f, b) => far && t > CATCH + .12 ? own(0)(t, f, b)
          // one shot from the passer's side: he and the finisher only move apart in the picture, so nobody crosses anybody
          : !far ? cam(V(4.3, 1.5, mix(.5, -.7, ss(1.2, 1.9, t))), lerp3(lerp3(hero.p('Hips'), mate.p('Hips'), mix(.3, 1, ss(PASS + .05, CATCH + .15, t))).setY(lob ? 1.7 : 1.4), V(-.05, 2.35, -.4), ss(1.2, 1.75, t)), mix(44, 56, ss(-.1, .7, t)))
          : cam(V(mix(-3.6, -3.9, ss(0, 1.5, t)), mix(1.7, 1.9, ss(1, 2, t)), mix(-4.6, -2.5, ss(-.2, 1, t))), lerp3(f.clone().setY(1.3), V(.1, 2.2, -.6), ss(.95, 1.65, t)), mix(44, 52, ss(.6, 1.5, t))),
        far ? own(0) : t => cam(V(2.2, .85, 2.5), V(-.2, 2.1, -.9), 52), far ? own(2) : t => cam(V(3.9, 2.4, -1.0), V(0, mix(1.6, 2.55, ss(1.25, 1.65, t)), mix(-1.2, -.45, ss(1.35, 1.8, t))), 50)] };
  },

  rebound(S, o = {}) {
    const HIT = 1.75, hero = S.c.hero, X = -.35, Z = -1.05;
    const at = t => {
      const u = t - HIT, p = S.m.sample('jump', clamp(1.08 + u, 0, 2.05));
      hero.set(place(blend(S.m.sample('defend', clamp(1.2 + t, 0, 5.6)), p, ss(.35, .8, t)), .25, X, Z, .14 * ss(-.35, 0, u) * (1 - ss(0, .4, u))));
      const grab = V(X + .05, 3.0, Z + .22), c = hero.p('Spine1'), fw = V(.25, 0, .97); let ball;
      if (u < -.62) ball = arc(V(3, 2.6, -5.5), V(.06, 3.2, -.16), 1.13, t - 0 < 0 ? 0 : t);
      else if (u < 0) ball = arc(V(.06, 3.2, -.16), grab, .62, u + .62);
      else { const k = ss(.05, .45, u), sd = hero.p('LeftArm').clone().sub(hero.p('RightArm')).setY(0).normalize(); fw.lerp(V(-sd.z, 0, sd.x), ss(-.1, .3, u)).normalize();   // in front of his chest as it really is turned
        ball = lerp3(grab, c.clone().addScaledVector(fw, .36).add(V(0, .02, 0)), k).addScaledVector(fw, .2 * Math.sin(k * PI)); S.carry(hero, ball, fw, 1); }   // down in front of the face, not through it
      if (u < 0) { const w = ss(-.5, -.03, u); hero.arm('Right', lerp3(ball, grab, w).add(V(-.13, -.06, -.08)), w); hero.arm('Left', lerp3(ball, grab, w).add(V(.13, -.06, -.08)), w); hero.look(ball, .8); }
      S.defender(S.c.riv1, t, 1.38, -.5, PI + .45, HIT + .07, V(.82, 2.62, -.72), .2); S.c.riv2.pose = null;
      return { ball, net: null, focus: hero.p('Hips').clone(), bend: u > -.62 ? .05 * Math.exp(-(u + .62) * 6) * Math.cos(u * 40) : 0, hype: .35 + .4 * ss(-.1, .2, u) };
    };
    return { start: .2, hit: HIT, end: 3.0, minCue: 1.05, again: 1.1, at, ev: [{ t: HIT - .62, type: 'rim' }, { t: HIT - .35, type: 'squeak' }, { t: HIT, type: 'catch', v: 1.3 }, { t: HIT + .1, type: 'cheer', v: .5 }, { t: HIT + .5, type: 'step', v: 1.6 }],
      cams: [t => cam(V(-2.5 + .25 * t, .95, 2.35), V(-.2, mix(2.0, 2.15, ss(.8, HIT, t)), -.8), 50), t => cam(V(-2.6, 3.7, -3.0), V(-.1, 2.45, -.7), 50)] };
  },

  block(S, o = {}) {
    // the rival goes up for a layup, Deni waits at the rim, meets the ball face to face and swats it back out
    const HIT = 1.86, hero = S.c.hero, r = S.c.riv1, X = .3, off = -1.45 - S.m.sample('layup', 1.88).r.z, hitP = V(.16, 3.06, -.95);
    const run = t => place(S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t), 0, X, off), zH = run(HIT).r.z;
    const at = t => {
      const u = t - HIT, rp = run(t); if (u > 0) rp.r.z = zH + (rp.r.z - zH) * .1 - .25 * ss(0, .5, u); r.set(rp); let ball;
      if (t < 1.12) ball = S.dribble(r, t, { rate: 1.9, ph: .055 });
      if (t >= 1.02 && u < 0) { const sp = r.p('Spine1'), w = ss(1.02, 1.2, t), tg = lerp3(V(sp.x - .1, sp.y, sp.z + .36), hitP, ss(1.2, 1.8, t)), b2 = ball ? lerp3(ball, tg, w) : tg; const up = ss(1.2, 1.65, t); r.hold('Right', b2, lerp3(V(-.7, 0, -.7), V(0, -.75, -.65), up).normalize(), lerp3(V(0, .6, .7), V(0, .9, .5), up), w); r.hold('Left', b2, V(.85, 0, -.5).normalize(), V(0, .7, .6), w * (1 - ss(1.4, 1.62, t))); ball = b2; }
      if (u >= 0) r.arm('Right', V(.1, 2.5, zH + .25), 1 - ss(.1, .5, u));
      S.defender(hero, t, .02, -.52, PI, HIT - .02, null, .2); hero.shift(V(0, .2 * ss(-.42, -.02, u) * (1 - ss(.08, .5, u)), 0));
      // the open hand comes down on the ball and drives it back
      const wind = V(.12, 3.15, -.55), w = ss(-.5, -.26, u) * (1 - ss(.22, .55, u)), sw = lerp3(wind, hitP.clone().add(V(0, -.1, .15)), ss(-.24, -.04, u)).add(V(-.12 * ss(0, .16, u), -.42 * ss(0, .18, u), -.12 * ss(0, .1, u)));
      hero.arm('Right', sw, w); hero.aim('Right', V(0, .9, -.45 - .5 * ss(0, .15, u)), V(0, -.25, -1), w);
      hero.arm('Left', hero.p('LeftArm').clone().add(V(-.3, -.22, -.3)), w * .8);
      if (u >= 0) { const T = .6; ball = u < T ? arc(hitP, V(-1.5, .12, -6.6), T, u) : V(-1.5 - (u - T) * 1.2, .12 + Math.abs(Math.sin((u - T) * 5)) * .8, -6.6 - (u - T) * 4); }
      hero.look(ball, .7); r.look(u < 0 ? RIM : ball, .6);
      S.defender(S.c.riv2, t, 2.6, -3.6, .3, null, null, 1);
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: ss(-.1, .2, u) };
    };
    return { start: -.6, hit: HIT, end: 3.1, at, ev: [...S.bounceBeats(-1.2, 1.1, 1.9, .055), ...S.steps(-1, 1.3, .2), { t: HIT, type: 'block' }, { t: HIT + .08, type: 'cheer', v: 1 }],
      cams: [(t, f) => cam(V(-3.7, 1.75, mix(-2.4, -1.75, ss(.6, 1.8, t))), V(.05, mix(1.45, 2.2, ss(.9, 1.7, t)), mix(-1.75, -1.25, ss(.6, 1.7, t))), mix(62, 50, ss(.8, 1.7, t))), t => cam(V(-2.9, 1.1, -3.0), V(.1, 2.25, -1.15), 50), t => cam(V(-3.2, 3.1, -1.4), V(.1, 2.3, -1.0), 46)] };
  },

  lane(S) {
    // Deni reads the pass, jumps into its way, takes it with both hands and runs
    const HIT = .95, hero = S.c.hero, r = S.c.riv1, z0 = -11, P = V(0, 1.12, z0 + 1.76), REL = HIT - .24, yr = 1.95, rf = V(Math.sin(yr), 0, Math.cos(yr)), fw = V(0, 0, 1);
    const at = t => {
      const u = t - HIT, rp = S.m.sample('defend', clamp(1.0 + t * .5, 0, 5.6)); rp.r.x = rp.r.z = 0;
      r.set(place(rp, yr, -1.15, z0 + 2.2)); const ch = r.p('Spine1').clone().addScaledVector(rf, .34), out = ch.clone().addScaledVector(rf, .3);
      const jump = ss(-.4, 0, u), hp = S.m.sample('defend', clamp(2.0 + t, 0, 5.6)), h1 = S.m.sample('defend', 2.0 + HIT), run = S.m.sample('goright', clamp(u - .1, 0, 1.2)); if (u > 1.3) run.r.z += (u - 1.3) * 4.6;
      hp.r.x = (hp.r.x - h1.r.x) * .2; hp.r.z = (hp.r.z - h1.r.z) * .2;
      const face = -(.35 + .6 * jump) * (1 - ss(.12, .5, u)), cf = V(Math.sin(face), 0, Math.cos(face));   // he meets the ball chest first, then turns up the floor
      hero.set(blend(place(hp, face, 1.2 - .55 * jump, z0 + 1 + .3 * jump), place(run, 0, .65, z0 + 1.3), ss(.1, .5, u))); let ball;
      if (t < REL) { ball = lerp3(ch, out, ss(REL - .16, REL, t)); S.carry(r, ball, rf, 1); }
      else { const w = 1 - ss(.15, .5, t - REL); r.arm('Right', out.clone().add(V(-.05, 0, -.13)), w); r.arm('Left', out.clone().add(V(.05, 0, .13)), w); }
      if (t >= REL && u < 0) { ball = lerp3(out, P, (t - REL) / .24); const w = ss(-.36, -.04, u); hero.arm('Right', P.clone().addScaledVector(cf, -.08).add(V(-.08, 0, -.1)), w); hero.arm('Left', P.clone().addScaledVector(cf, -.08).add(V(.08, 0, .12)), w); }
      else if (u < 0) { const w = ss(-.36, -.04, u); hero.arm('Right', P.clone().addScaledVector(cf, -.08).add(V(-.08, 0, -.1)), w); hero.arm('Left', P.clone().addScaledVector(cf, -.08).add(V(.08, 0, .12)), w); }
      if (u >= 0) {
        const k = ss(.3, .52, u), c = hero.p('Spine1').clone().addScaledVector(cf, .38), hold = lerp3(P, c, ss(0, .2, u));
        ball = u > .3 ? lerp3(hold, S.dribble(hero, t, { yaw: 0, rate: 1.9, ph: .2, w: k, side: .36, ahead: .6, hand: 'Left' }), k) : hold;
        S.carry(hero, ball, cf, 1 - ss(.3, .45, u));
      }
      hero.look(u < .3 ? ball : RIM, .7); r.look(u < 0 ? P : ball, .7); S.c.riv2.visible = false;
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .3 + .5 * ss(0, .3, u) };
    };
    return { start: -.3, hit: HIT, end: 2.6, at, ev: [{ t: REL, type: 'pass' }, { t: HIT, type: 'catch', v: 1.4 }, { t: HIT - .3, type: 'squeak' }, { t: HIT + .15, type: 'cheer', v: .7 }, ...S.steps(HIT + .3, 2.6, .2), ...S.bounceBeats(HIT + .45, 2.5, 1.9, .2)],
      cams: [(t, f) => cam(V(mix(.35, 1.2, ss(HIT, 1.9, t)), 1.4, mix(z0 + 6.7, f.z + 4.0, ss(HIT, 2.0, t))), V(mix(.05, f.x, ss(HIT - .2, 1.6, t)), 1.12, mix(z0 + 1.6, f.z, ss(HIT, 1.7, t))), mix(50, 46, ss(HIT, 1.6, t))), t => cam(V(.4, 2.7, z0 + 5.4), V(.1, .95, z0 + 1.5), 44)] };
  },
  steal(S, o = {}) {
    // Deni reaches in from the side, knocks the ball out into the open floor and runs away with it
    if (o.lane) return PLAYS.lane(S);
    const HIT = .85, hero = S.c.hero, r = S.c.riv1, z0 = -11, HX = .64, dx = S.m.sample('defend', 2).r.x;
    const at = t => {
      const u = t - HIT, away = ss(.1, .8, u);
      const rp = S.m.sample('defend', clamp(1.0 + t * .6, 0, 5.6)); rp.r.x = rp.r.z = 0;
      r.set(place(rp, PI - .7 * away, -.62 - .35 * away, z0 + 2.2 - .2 * away));
      const drib = S.dribble(r, t, { yaw: PI, rate: 1.7, ph: .1, side: .42, ahead: .45, w: 1 - ss(0, .15, u) }), own0 = V(-.22, .78, z0 + 1.62);
      const lunge = ss(-.45, 0, u), run = S.m.sample('goright', clamp(u, 0, 1.2)); if (u > 1.2) run.r.z += (u - 1.2) * 4.6;
      const hp = S.m.sample('defend', clamp(2.0 + t, 0, 5.6)), h1 = S.m.sample('defend', 2.0 + HIT); hp.r.x = mix(h1.r.x, hp.r.x, .2); hp.r.z = mix(h1.r.z, hp.r.z, .2);
      hero.set(blend(place(hp, -.25 * lunge, HX - dx - .25 * lunge, z0 + .75 + .35 * lunge), place(run, 0, HX + .35, z0 + 1.1), ss(.02, .42, u)));
      const w = ss(-.32, -.04, u) * (1 - ss(.1, .34, u)); let ball;
      if (u < 0) { ball = lerp3(drib, own0, ss(-.14, 0, u)); hero.arm('Right', ball.clone().add(V(.1, .05, -.08)), w); hero.aim('Right', V(-1, 0, .25), V(0, -1, 0), w); }
      else {
        const own = S.dribble(hero, t, { yaw: 0, rate: 1.9, ph: .2, w: ss(.3, .55, u), side: .36, ahead: .6, hand: 'Left' });
        const p0 = V(own0.x + 3.4 * u, own0.y + .5 * u - 4.2 * u * u, own0.z + 2.6 * u); if (p0.y < .12) p0.y = .12 + Math.abs(Math.sin((u - .49) * 7)) * .55;
        ball = lerp3(p0, own, ss(.3, .62, u));
        // in front of his legs, never through them
        const legs = Math.max(...['LeftLeg', 'RightLeg', 'LeftFoot', 'RightFoot', 'LeftToeBase', 'RightToeBase'].map(n => hero.p(n).z)) + .4; ball.z = mix(ball.z, Math.max(ball.z, legs), ss(.02, .2, u) * (1 - ss(.6, .85, u)));
        hero.arm('Right', V(own0.x + .35 + .8 * u, .85, own0.z + .9 * u), w);
      }
      hero.look(u < .4 ? ball : RIM, .7); r.look(u < 0 ? hero.p('Head') : ball, .7); S.c.riv2.visible = false;
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .3 + .5 * ss(0, .3, u) };
    };
    return { start: -.4, hit: HIT, end: 2.5, at, ev: [...S.bounceBeats(-.6, HIT - .1, 1.7, .1), { t: HIT, type: 'pass', v: 1.4 }, { t: HIT - .2, type: 'squeak' }, { t: HIT + .15, type: 'cheer', v: .7 }, ...S.steps(HIT + .2, 2.6, .2), ...S.bounceBeats(HIT + .4, 2.5, 1.9, .2)],
      cams: [(t, f) => cam(V(mix(.5, 1.2, ss(HIT, 1.8, t)), 1.35, mix(z0 + 5.6, f.z + 4.0, ss(HIT, 1.9, t))), V(mix(.18, f.x, ss(HIT, 1.6, t)), 1.1, mix(z0 + 1.6, f.z, ss(HIT, 1.7, t))), mix(52, 46, ss(HIT, 1.6, t))), t => cam(V(-.2, 2.6, z0 + 4.6), V(.1, .9, z0 + 1.5), 42)] };
  },

  cross(S, o = {}) {
    // shake the defender at the top of the key
    const HIT = 1.35, hero = S.c.hero, z0 = -9.4;
    const at = t => {
      const p = S.m.sample('driveR', clamp(t + .35, 0, 2.5)); hero.set(place(p, 0, .3, z0));
      const sw = ss(HIT - .28, HIT + .02, t), A = hero.p('Hips'); let ball;
      if (t < HIT - .28) ball = S.dribble(hero, t, { rate: 1.8, ph: .1, low: .5 });
      else if (t < HIT + .02) { const a = V(A.x - .36, .62, A.z + .38), b = V(A.x + .36, .62, A.z + .38); ball = lerp3(a, b, sw); ball.y = .12 + .74 * Math.abs(1 - 2 * sw); hero.hold('Right', lerp3(a, ball, .3).setY(.7), V(-.6, .8, 0).normalize(), V(0, 0, 1), 1 - sw); hero.hold('Left', lerp3(b, ball, .2).setY(.72), V(.5, .85, 0).normalize(), V(0, 0, 1), sw); }
      else ball = S.dribble(hero, t - HIT, { hand: 'Left', rate: 1.8, ph: .05, low: .3 });
      const fall = ss(HIT + .05, HIT + .5, t);
      S.defender(S.c.riv1, t * .7, -.1 - .5 * ss(.6, HIT, t) - fall * .5, z0 + 3.4 + 1.2 * ss(0, HIT, t) - fall * .3, PI, null, null, .5);
      S.c.riv1.bend('Hips', new THREE.Quaternion()); hero.look(V(0, 1.6, 0), .6); S.c.riv2.visible = false;
      return { ball, net: null, focus: A.clone(), hype: .3 + .4 * ss(HIT, HIT + .3, t) };
    };
    return { start: 0, hit: HIT, end: 2.15, at, ev: [...S.bounceBeats(0, HIT - .3, 1.8, .1), { t: HIT - .13, type: 'bounce', v: 1.3 }, { t: HIT, type: 'squeak', v: 1.4 }, { t: HIT + .1, type: 'cheer', v: .4 }, ...S.steps(0, 2.1, .24), { t: HIT + .32, type: 'bounce' }],
      cams: [(t, f) => cam(V(2.2 - .5 * t, 1.05, f.z + 3.2), V(f.x - .05, 1.08, f.z + .1), 44), (t, f) => cam(V(-2.9, .75, f.z + 1.3), V(f.x + .1, 1.2, f.z + .25), 48)] };
  },

  hero(S, o = {}) {
    // hero shot: Deni races up the floor straight at the lens, a defender chasing him
    const hero = S.c.hero, r = S.c.riv1, SPEED = S.pace();
    const at = t => {
      const z = -24 + t * SPEED, p = S.loopRun(t); p.r.z = z; hero.set(place(p, 0, .25 * Math.sin(t * .9), 0));
      const ball = S.dribble(hero, t, { rate: 1.8, ph: 0, ahead: .5, side: .38 }); hero.look(V(.2, 1.7, z + 4), .7);
      const q = S.loopRun(t + .3, 'run'); q.r.z = z - 1.75 + .25 * Math.sin(t * 1.3); r.set(place(q, 0, 1.15 + .15 * Math.sin(t), 0)); r.look(hero.p('Head'), .7);
      S.c.riv2.visible = false;
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .6 };
    };
    // run: seconds until he would be under the basket; main.js cuts a longer scene so that he never gets there
    return { start: 0, hit: 1.2, end: 30, loop: true, run: 18.6 / SPEED, at, ev: [...S.bounceBeats(0, 6, 1.8, 0), ...S.steps(.1, 6, .28)],
      cams: [(t, f) => cam(V(-1.0 + .12 * t, .85, f.z + 2.5 + 4.2 * Math.exp(-t * .75)), V(f.x + .12, 1.35, f.z), 46), (t, f) => cam(V(1.7, 1.5, f.z + 2.7 + 1.6 * Math.exp(-(t - 1.5) * .8)), V(f.x + .1, 1.35, f.z), 42)] };
  },

  celebrate(S, o = {}) {
    const hero = S.c.hero, mate = S.c.mate, z0 = -5.5;
    // feet apart: with the legs together the shorts look like one skirt
    const wide = p => { for (const [s, a] of [['Left', .15], ['Right', -.15]]) for (const b of ['UpLeg', 'Leg']) p.q[S.m.bones.indexOf(s + b)].premultiply(new THREE.Quaternion().setFromAxisAngle(V(0, 0, 1), a)); p.r.y -= .02; return p; };
    const at = t => {
      const u = t % 1.6, jumpT = clamp(.55 + u, 0, 2.05);
      hero.set(place(wide(blend(S.m.sample('stand', .4), S.m.sample('jump', jumpT), ss(0, .25, u) * (1 - ss(1.25, 1.6, u)))), .1, 0, z0));
      const h = hero.p('Head'), pump = .5 + .5 * Math.sin(t * 7.8);
      hero.arm('Right', V(h.x - .33, h.y + .22 + .3 * pump, h.z + .12), 1, V(-1, -.3, .2)); hero.arm('Left', V(h.x + .36, h.y + .34 + .2 * (1 - pump), h.z + .06), 1, V(1, -.3, .2));
      hero.aim('Right', V(0, 1, 0), V(.3, 0, 1), 1); hero.aim('Left', V(0, 1, 0), V(-.3, 0, 1), 1); hero.look(V(.2, 1.8, z0 + 4), .8);
      const mu = (t + .7) % 1.6, m = blend(S.m.sample('stand', .4), S.m.sample('jump', clamp(.55 + mu, 0, 2.05)), ss(0, .25, mu) * (1 - ss(1.25, 1.6, mu))); mate.set(place(wide(m), -.35, -1.0, z0 - 1.0)); const g = mate.p('Head');
      mate.arm('Right', V(g.x - .3, g.y + .5, g.z + .1), 1); mate.arm('Left', V(g.x + .3, g.y + .5, g.z + .1), 1); mate.look(V(0, 1.8, z0 + 4), .6);
      S.c.riv1.visible = S.c.riv2.visible = false;
      return { ball: V(.95, .12, z0 + .3), net: null, focus: hero.p('Hips').clone(), hype: 1 };
    };
    return { start: 0, hit: .8, end: 30, loop: true, at, ev: [{ t: 0, type: 'cheer', v: .9 }, { t: 3, type: 'cheer', v: .7 }],
      cams: [(t, f) => cam(V(.6 - .12 * t, 1.45, z0 + 4.4 - .1 * t), V(-.15, 1.95, z0), 50), t => cam(V(-1.4, 1.6, z0 + 3.9), V(-.1, 1.95, z0), 50)] };
  },

  arena(S, o = {}) {
    // fly in under the jumbotron while Deni brings the ball up
    const hero = S.c.hero;
    const at = t => {
      const run = S.loopRun(t), z = -1.6 - (5.4 - t) * S.pace(); run.r.z = z; hero.set(place(run, 0, .4, 0));   // reaches the paint when the shot ends
      const ball = S.dribble(hero, t, { rate: 1.8, ph: 0, ahead: .5 }); hero.look(RIM, .5); S.defender(S.c.riv1, t, -1.0, Math.min(z + 2.1, -5.5), PI, null, null, .3); S.defender(S.c.riv2, t, -3.4, -7.5, PI, null, null, 1.3);
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .5 };
    };
    return { start: 0, hit: 1.5, end: 5.4, whole: true, at, ev: [{ t: 0, type: 'whistle' }, ...S.bounceBeats(0, 5.4, 1.8, 0), ...S.steps(.1, 5.4, .28)],
      cams: [(t, f) => { if (t > 3.1 && !(o.len < 4.1)) return   /* a last shot under a second is a flash */ cam(V(2.9, .7, f.z + 1.9), V(f.x - .05, 1.2, f.z + .15), 48); const k = t < .95 ? 0 : 1; return cam(lerp3(V(2.2 - 1.2 * t, 6.2 + .5 * t, 3.4 - 1.9 * t), V(2.5, 1.7, f.z + 4.0), k), lerp3(V(0, 8.7, -9.4), V(.3, 1.45, f.z), k), mix(54, 44, k)); }] };
  },

  ft(S, o = {}) {
    // free throw: two dribbles, breath, shot
    const REL = 3.42, FL = .95, HIT = REL + FL, hero = S.c.hero, pz = -4.35, a = S.m.sample('freethrow', 3.4), fw = V(0, 0, 1), relPt = V(.06, 2.5, pz + .32);
    const at = t => {
      hero.set(place(S.m.sample('freethrow', clamp(t, 0, 4.95)), 0, -a.r.x, pz - a.r.z)); let ball, net = null;
      const c = hero.p('Spine1'), h = hero.p('Head'), waist = V(c.x, c.y - .12, c.z + .38), set = V(h.x - .1, h.y + .28, h.z + .2);
      if (t < 1.7) ball = S.dribble(hero, t, { rate: 1.45, ph: -.27, side: .2, ahead: .42 });
      if (t > 1.55 && t < REL) { const w = ss(1.55, 1.8, t), up = ss(2.75, 3.2, t); let g = lerp3(waist, set, up).lerp(relPt, ss(3.2, REL, t)); const b = ball ? lerp3(ball, g, w) : g;
        hero.hold('Right', b, lerp3(V(-.85, 0, -.5), V(0, -.65, -.75), up).normalize(), V(0, 1, .1), w); hero.hold('Left', b, V(.95, 0, -.25).normalize(), V(0, 1, .3), w * (1 - ss(REL - .08, REL, t))); ball = b; }
      if (t >= REL) { const u = t - REL, w = 1 - ss(.7, 1.2, u); hero.arm('Right', hero.p('RightArm').clone().add(V(.05, .5, .32)), w); hero.aim('Right', V(0, -.5, 1), V(0, -1, -.4), w * ss(0, .12, u));
        if (u < FL) ball = arc(relPt, RIM, FL, u); else { const k = u - FL; net = k; ball = V(0, 3.05 - 2.6 * k - 4 * k * k, .1 * k); if (ball.y < .12) ball.y = .12 + Math.abs(Math.sin((k - .6) * 5)) * .6; } }
      hero.look(RIM, .6); S.defender(S.c.riv1, t * .4, 2.75, -1.2, -PI / 2 - .2, null, null, .2); S.defender(S.c.riv2, t * .4, -2.75, -.7, PI / 2 + .2, null, null, 1.3);
      return { ball, net, focus: hero.p('Hips').clone(), hype: .15 + .7 * ss(HIT, HIT + .2, t) };
    };
    return { start: 1.0, hit: HIT, end: HIT + .75, split: REL, at, ev: [...S.bounceBeats(0, 1.65, 1.45, -.27), { t: REL, type: 'release' }, { t: HIT, type: 'swish' }, { t: HIT + .1, type: 'cheer', v: .7 }],
      cams: [(t, f) => t < REL + .1 ? cam(V(-2.3 + .15 * t, 1.55, pz + 2.5), V(.05, mix(1.62, 1.95, ss(2.7, REL, t)), pz + .1), 42) : cam(V(.8, 2.0, pz - 2.4), V(0, mix(3.1, 2.75, ss(REL + .4, HIT, t)), -.2), mix(50, 34, ss(REL + .35, HIT, t))), t => cam(V(1.35, 2.5, -2.4), V(0, 2.95, 0), 40), t => cam(V(-.9, 4.5, 1.4), V(0, 2.7, -.35), 50)] };
  },

  putback(S, o = {}) {
    // offensive board and straight back up and in
    const HIT = 1.72, CATCH = 1.36, hero = S.c.hero, X = -.3, Z = -.78;
    const at = t => {
      const u = t - 1.5, df = S.m.sample('defend', clamp(1.2 + t, 0, 5.6)); df.r.x *= .3; df.r.z *= .3; hero.set(place(blend(df, S.m.sample('jump', clamp(1.05 + u, 0, 2.05)), ss(.3, .75, t)), .15, X, Z, .36 * ss(-.4, 0, u) * (1 - ss(.26, .66, u))));
      const grab = V(-.2, 3.12, -.5), rimIn = V(0, 3.2, -.02); let ball, net = null;
      if (t < .8) ball = arc(V(3, 2.6, -5.5), V(.08, 3.2, -.16), 1.1, t + .3); else if (t < CATCH) ball = arc(V(.08, 3.2, -.16), grab, CATCH - .8, t - .8);
      else if (t < HIT - .1) ball = lerp3(grab, V(-.12, 3.32, -.3), ss(CATCH, HIT - .1, t)); else if (t < HIT) ball = lerp3(V(-.12, 3.32, -.3), rimIn, (t - HIT + .1) / .1);
      else { const k = t - HIT; net = k; ball = V(0, 3.15 - 1.8 * k - 4 * k * k, 0); if (ball.y < .12) ball.y = .12 + Math.abs(Math.sin((k - .66) * 5)) * .6; }
      const w = ss(CATCH - .22, CATCH - .02, t) * (1 - ss(HIT + .06, HIT + .62, t)), b = t < HIT ? ball : V(-.05, 3.2, -.2), g = lerp3(b, grab, t < CATCH ? .7 : 0), push = ss(CATCH, HIT - .12, t), up = V(0, 1, .1);
      if (t < CATCH) { // the arms go up in front of him, ahead of the jump; the hands close on the ball only when it is there
        const c = hero.p('Spine1'), k = ss(.72, 1.32, t), W = ss(.4, .8, t); for (const [h, q] of [['Right', -1], ['Left', 1]]) hero.arm(h, lerp3(V(c.x + q * .24, c.y + .05, c.z + .36), grab.clone().add(V(q * .14, -.08, -.08)), k).add(V(0, 0, .16 * Math.sin(PI * k))), W); }
      // two hands on the board, then the right hand gets under the ball and flips it in
      if (t < HIT) { hero.hold('Right', g, lerp3(V(-.85, -.15, -.35), V(-.1, -.8, -.6), push).normalize(), up, w); hero.hold('Left', g, V(.95, -.1, -.2).normalize(), up, w * (1 - ss(HIT - .16, HIT - .04, t))); }
      else { const u = t - HIT; hero.arm('Right', V(-.12, 3.12 - .3 * u, -.4), w); hero.aim('Right', V(0, mix(1, -.4, ss(0, .16, u)), mix(.3, 1, ss(0, .16, u))), V(0, mix(.5, -1, ss(0, .16, u)), mix(1, -.4, ss(0, .16, u))), w); }
      hero.look(t < HIT ? ball : RIM, .75);
      S.defender(S.c.riv1, t, 1.3, -1.35, PI + .6, HIT - .1, V(.72, 2.6, -1.2), .2); S.c.riv2.pose = null;
      return { ball, net, focus: hero.p('Hips').clone(), bend: t > .8 ? .05 * Math.exp(-(t - .8) * 6) * Math.cos((t - .8) * 40) : 0, hype: ss(HIT - .2, HIT + .2, t) };
    };
    return { start: 0, hit: HIT, end: 2.9, at, ev: [{ t: .8, type: 'rim' }, { t: 1.05, type: 'squeak' }, { t: CATCH, type: 'catch' }, { t: HIT, type: 'swish' }, { t: HIT + .1, type: 'cheer', v: .9 }, { t: HIT + .55, type: 'step', v: 1.5 }],
      cams: [t => cam(V(-3.5, 1.5, -1.9 + .2 * t), V(-.15, mix(1.45, 2.3, ss(.95, CATCH, t)), -.75), mix(58, 50, ss(.95, CATCH, t))), t => cam(V(-2.3, .95, 2.2), V(-.15, 2.25, -.5), 50), t => cam(V(.6, 4.8, 1.5), V(-.1, 2.6, -.5), 52)] };
  },

  assist3(S, o = {}) {
    // Deni drives, kicks it out, the team-mate buries the three
    const a55 = clamp(o.ang ?? .55, .45, 1.35), T3 = PLAYS.three(S, { who: 'mate', ang: a55, dist: 7.3, lead: 'catch', free: true }), hero = S.c.hero, PASS = .02, CATCH = .56, rel = v => v.applyAxisAngle(V(0, 1, 0), .55 - a55);
    const catchP = V(Math.sin(a55) * 7.3 - .1, 1.3, -Math.cos(a55) * 7.3 + .4);
    const at = t => {
      const r = T3.at(Math.max(t, .45)); let ball = r.ball; const mate = S.c.mate;
      const u = S.brake(t + 1.15, 1.0, .4), p = S.m.sample('drive', clamp(u, 0, 1.75)); if (u < .3) { const c = S.loopRun(u), z = S.m.sample('drive', .3).r.z + (u - .3) * S.pace(); c.r.x = p.r.x; p.r.z = c.r.z = mix(z, p.r.z, ss(.02, .3, u)); Object.assign(p, blend(c, p, ss(.02, .3, u))); }
      const e = S.m.sample('drive', 1.12); let hp = place(p, 0, -.55 - e.r.x, -5.1 - e.r.z);
      const y = 1.15;
      hp = blend(hp, place(S.m.sample('stand', .4), y, hp.r.x, hp.r.z), ss(-.4, .3, t)); hero.set(hp);
      // the ball turns with his shoulders, an arm's bend in front of the chest, and only at the end towards the team-mate
      const sh = hero.p('LeftArm').clone().sub(hero.p('RightArm')), yw = mix(Math.atan2(-sh.z, sh.x), 1.75, ss(-.2, 0, t)), fw = V(Math.sin(yw), 0, Math.cos(yw)), sd = V(fw.z, 0, -fw.x);
      const ch = hero.p('Spine1').clone().addScaledVector(fw, .42).add(V(0, -.06, 0));
      if (t < -.32) ball = S.dribble(hero, t, { rate: 1.9, ph: .715 });
      if (t < -.25) hero.arm('Left', lerp3(hero.p('Hips').clone().add(V(.36, .16, .34)), ch.clone().addScaledVector(sd, .2), ss(-.75, -.45, t)), .85 * ss(-1.1, -.75, t));   // the free arm guards the ball, clear of his shorts
      if (t >= -.42 && t < PASS) { const w = ss(-.42, -.25, t); let b = ch.clone().addScaledVector(fw, .24 * ss(PASS - .16, PASS, t)); if (t < -.32) b = lerp3(ball, b, w); S.carry(hero, b, fw, w); ball = b; }
      if (t >= PASS) { const w = 1 - ss(PASS + .15, PASS + .6, t), b = ch.clone().addScaledVector(fw, .36); hero.arm('Right', b.clone().addScaledVector(sd, -.13), w); hero.arm('Left', b.clone().addScaledVector(sd, .13), w); }
      if (t >= PASS && t < CATCH) ball = arc(ch.clone().addScaledVector(fw, .24), mate.p('Spine1').clone().add(V(-Math.sin(a55) * .36, .02, Math.cos(a55) * .36)), CATCH - PASS, t - PASS);   // into his hands at the chest
      if (t > T3.hit + .1) { const w = ss(T3.hit + .1, T3.hit + .4, t), h = hero.p('Head'); hero.arm('Right', h.clone().add(V(-.35, .45, .1)), w); hero.arm('Left', h.clone().add(V(.35, .45, .1)), w); }
      hero.look(t < CATCH + .6 ? mate.p('Head') : RIM, .8); S.defender(S.c.riv2, t + 1, -.5, -3.6, PI, null, null, .6);
      return { ...r, ball, focus: lerp3(hero.p('Hips'), r.focus, ss(PASS, CATCH, t)) };
    };
    return { start: -2.7, hit: T3.hit, end: T3.end, split: T3.split, pass: PASS, preEnd: CATCH + .12, preCut: .85, at, ev: [...S.bounceBeats(-2.7, -.35, 1.9, .715), ...S.steps(-2.7, -.1), { t: PASS, type: 'pass' }, { t: CATCH, type: 'catch' }, ...T3.ev.filter(e => e.t > .7)],
      cams: [(t, f, b) => t < PASS + .16 ? a55 < .75 ? cam(V(.9, 1.45, -2.0 + Math.min(0, f.z + 5.2) * .35), V(-.25, 1.35, Math.min(-5, f.z + .2)), 42)   // inside the shooter and his man
          : cam(V(2.4, 1.45, -2.0 + Math.min(0, f.z + 5.2) * .8), V(-.2, 1.35, Math.min(-5, f.z + .2)), 46) : t < 1.6 ? cam(rel(V(2.58 - .3 * t, 1.3, 2.22)).add(V(catchP.x, 0, catchP.z)), V(catchP.x, mix(1.45, 1.9, ss(.8, 1.4, t)), catchP.z - .2), 46) : T3.cams[0](t, f, b), T3.cams[1], T3.cams[2],
        // over the shooter's shoulder: hands, flight and rim in one shot
        t => { const f = V(-Math.sin(a55), 0, Math.cos(a55)), P = V(Math.sin(a55) * 7.3, 0, -Math.cos(a55) * 7.3), q = (s, y, k) => P.clone().add(V(-f.z * s, y, f.x * s)).addScaledVector(f, k); const k = ss(.75, 1.4, t); return cam(q(mix(1.5, 1.15, k), 1.75, -2.9), lerp3(q(.05, 1.5, .4), q(-.1, 2.85, 3), k), 50); }] };
  },
};
