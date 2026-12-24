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
    if (rt < 0) run.r.z += rt * 3.6;
    return blend(run, this.m.sample(fin, Math.max(0, t)), ss(s.b - .12, s.b + .12, t));
  }
  // dribble: ball path and hand, relative to the player (facing yaw)
  dribble(pl, t, { hand = 'Right', yaw = 0, side = .34, ahead = .32, rate = 1.85, low = 0, w = 1, ph = 0 } = {}) {
    const s = hand === 'Right' ? -1 : 1, f = ((t * rate + ph) % 1 + 1) % 1, top = mix(1.0, .72, low), r = .12;
    const hip = pl.p('Hips'), c = Math.cos(yaw), n = Math.sin(yaw), lx = s * side, lz = ahead;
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
      if (u > .3) { p.r.x *= .3; p.r.z *= .3; }
    } else p = this.m.sample('defend', clamp(.8 + t + phase, 0, 5.6));
    p.r.x -= jumpAt == null ? this.m.sample('defend', clamp(.8 + phase, 0, 5.6)).r.x : 0;
    pl.set(place(p, yaw, x, z));
    if (reach) { const u = t - jumpAt, w = ss(-.45, -.05, u) * (1 - ss(.35, .8, u)); pl.arm('Right', reach, w); pl.arm('Left', reach.clone().add(V(.35, -.35, 0)), w * .8); }
    return pl;
  }
}

const cam = (pos, look, fov = 42) => ({ pos, look, fov });

// Each play: {start, hit, end, ev, cams, at(t)}. at(t) poses everybody and returns {ball, net, focus, bend, hype}
export const PLAYS = {
  dunk(S, o = {}) {
    const HIT = 1.93, hero = S.c[o.who || 'hero'], d1 = S.c.riv1, d2 = S.c.riv2, X = .1;
    const base = t => S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t);
    const a0 = S.m.sample('layup', 1.88), offZ = -.36 - a0.r.z;
    const HANG = .55;
    const at = t => {
      const ct = t < HIT ? t : t < HIT + HANG ? HIT : HIT + (t - HIT - HANG) * 1.0 + .02;
      const p = base(ct); const fly = ss(1.36, 1.85, t) * (1 - ss(HIT + HANG, HIT + HANG + .42, t));
      place(p, 0, X, offZ, fly * .27);
      const hang = ss(HIT, HIT + .1, t) * (1 - ss(HIT + HANG, HIT + HANG + .12, t));
      if (t > HIT + HANG) { p.r.z -= .18 * ss(HIT + HANG, HIT + HANG + .5, t); }
      hero.set(p);
      if (hang > 0) { // swing from the rim
        const u = t - HIT, ang = -.5 * Math.sin(u * 5.6) * Math.exp(-u * .5) * hang, q = new THREE.Quaternion().setFromAxisAngle(V(1, 0, 0), ang);
        const piv = V(0, 3.05, -.2); hero.pose.r.sub(piv).applyQuaternion(q).add(piv); hero.pose.q.forEach(k => k.premultiply(q)); hero.fk();
        for (const s of ['Left', 'Right']) { hero.bend(s + 'Leg', new THREE.Quaternion().setFromAxisAngle(V(1, 0, 0), .5 * hang)); }
      }
      let ball, net = null, bend = 0;
      const dribbleEnd = 1.12;
      if (t < dribbleEnd) ball = S.dribble(hero, t, { rate: 1.9, ph: .15, w: 1 });
      const gather = V(hero.p('Spine1').x - .12, hero.p('Spine1').y - .02, hero.p('Spine1').z + .36);
      if (t >= dribbleEnd - .1 && t < HIT + .02) {
        // scoop -> cock back -> throw down
        const up = ss(1.12, 1.62, t), sh = hero.p('RightArm');
        const cock = V(sh.x - .12, sh.y + .62, sh.z - .06), top = V(0, 3.05 + .27, -.12);
        let tgt = lerp3(gather, cock, up).lerp(top, ss(1.62, HIT - .03, t));
        if (o.two) { const hd = hero.p('Head'); tgt = lerp3(gather.setX(hero.p('Spine1').x), V(hd.x, hd.y + .3, hd.z - .04), up).lerp(top, ss(1.62, HIT - .03, t)); }
        else if (up > 0 && up < 1) tgt.x -= Math.sin(up * PI) * .22;
        const from = lerp3(V(-.75, .1, -.65), V(0, .75, -.66), up).lerp(V(0, .93, -.36), ss(1.75, HIT, t)).normalize();
        const w = ss(dribbleEnd - .1, dribbleEnd + .1, t);
        const b2 = ball ? lerp3(ball, tgt, w) : tgt;
        if (o.two) for (const [h, k] of [['Right', -1], ['Left', 1]]) hero.hold(h, b2, V(k * .82, mix(-.1, .42, ss(1.5, HIT, t)), -.42).normalize(), V(0, .7, .7), w);
        else { hero.hold('Right', b2, from, V(0, .75, .6), w); hero.hold('Left', b2, V(.85, -.1, -.5).normalize(), V(0, .5, .8), w * (1 - ss(1.38, 1.62, t))); }
        ball = b2;
      }
      if (t >= HIT) {
        const u = t - HIT; ball = V(0, 3.05 + .2 - 3.4 * u - .5 * 7 * u * u, -.02);
        const land = .62; if (ball.y < .12 || u > land) { const k = u - land; ball = V(.18 * k, .12 + Math.abs(Math.sin(k * 5.2)) * .95 * Math.exp(-k * .9), -.02 - .55 * k); }
        net = u - .03; bend = .16 * Math.exp(-u * 3.4) * Math.cos(u * 21) * ss(0, .02, u) + .07 * hang;
        const gw = ss(HIT - .04, HIT + .05, t) * (1 - ss(HIT + HANG - .02, HIT + HANG + .12, t));
        const grip = V(-.13, 3.085, -.2);
        hero.arm('Right', grip.clone().add(V(0, .03, -.09)), gw); hero.aim('Right', V(0, -.25, 1), V(0, -1, -.25), gw);
        hero.arm('Left', V(.15, 3.115, -.28), gw * (o.two ? 1 : ss(HIT + .02, HIT + .16, t))); hero.aim('Left', V(0, -.25, 1), V(0, -1, -.25), gw * ss(HIT + .05, HIT + .16, t));
        const roar = ss(HIT + 1.15, HIT + 1.5, t);
        if (roar > 0) { const c = hero.p('Spine1'); hero.arm('Right', V(c.x - .42, c.y + .1, c.z - .3), roar, V(-1, -.2, .2)); hero.arm('Left', V(c.x + .42, c.y + .1, c.z - .3), roar, V(1, -.2, .2)); }
      }
      hero.look(t < HIT ? RIM : V(X, 1.7, -6), .6);
      S.defender(d1, t - .1, .75, -.95, PI, 1.72, V(.32, 2.72, -.42), .3);
      S.defender(d2, t, 2.3, -2.9 + .5 * ss(.6, 1.6, t), PI + .5, null, null, 1);
      return { ball, net, focus: hero.p('Hips').clone(), bend, hype: ss(HIT - .4, HIT + .15, t) };
    };
    const rb = S.bounceBeats(-1.2, 1.1, 1.9, .15);
    return { start: -.75, hit: HIT, end: 4.6, at, ev: [...rb, ...S.steps(-1, 1.3), { t: 1.38, type: 'squeak' }, { t: HIT, type: 'slam' }, { t: HIT + .1, type: 'cheer', v: 1 }, { t: HIT + .62, type: 'bounce' }, { t: HIT + 1.22, type: 'bounce', v: .6 }],
      cams: [
        (t, f) => cam(V(mix(-3.3, -2.5, ss(.2, HIT, t)), mix(1.3, 1.75, ss(1.2, HIT, t)), mix(f.z - 2.6, -3.7, ss(.6, 1.8, t))), V(f.x + .15, mix(1.35, 2.35, ss(1.1, 1.8, t)), f.z + mix(.9, .05, ss(1.0, 1.8, t))), 48),
        t => cam(V(1.75 + .15 * t, .75, 2.75), V(-.05, 2.3, -.5), 52),
        t => cam(V(-3.9, 2.3 + .1 * t, -.9), V(-.05, 2.15, -.45), 44),
        t => cam(V(.55, 4.7, 1.9), V(0, 2.5, -.5), 50)] };
  },

  layup(S, o = {}) {
    const HIT = 2.33, REL = 1.86, hero = S.c[o.who || 'hero'], X = -.42, d1 = S.c.riv1;
    const a0 = S.m.sample('layup', 1.88), offZ = -.62 - a0.r.z;
    const at = t => {
      hero.set(place(S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t), .1 * ss(.5, 1.5, t), X, offZ, .08 * ss(1.4, 1.8, t) * (1 - ss(1.95, 2.4, t))));
      let ball, net = null;
      if (t < 1.12) ball = S.dribble(hero, t, { rate: 1.9, ph: .15 });
      if (t >= 1.02 && t < REL) {
        const sp = hero.p('Spine1'), up = ss(1.15, 1.75, t), sh = hero.p('RightArm');
        const tgt = lerp3(V(sp.x - .12, sp.y - .02, sp.z + .36), V(sh.x + .1, sh.y + .66, sh.z + .3), up), w = ss(1.02, 1.2, t);
        const b2 = ball ? lerp3(ball, tgt, w) : tgt;
        hero.hold('Right', b2, lerp3(V(-.7, 0, -.7), V(0, -.75, -.6), up).normalize(), V(0, .9, .5), w);
        hero.hold('Left', b2, V(.85, 0, -.5).normalize(), V(0, .7, .6), w * (1 - ss(1.4, 1.65, t))); ball = b2; S._ly = b2.clone();
      }
      const r0 = V(-.27, 3.03, -.4), bd = V(-.1, 3.42, .27);
      if (t >= REL) {
        const u = t - REL;
        if (u < .22) ball = lerp3(r0, bd, u / .22).add(V(0, .1 * Math.sin(u / .22 * PI), 0));
        else if (u < HIT - REL) { const k = (u - .22) / (HIT - REL - .22); ball = lerp3(bd, V(0, 3.05, 0), k); ball.y = mix(3.42, 3.08, k * k); }
        else { const k = u - (HIT - REL); ball = V(0, 3.05 - 1.6 * k - 4 * k * k, 0); net = k; if (ball.y < .12) { const q = k - .68; ball = V(.1 * q, .12 + Math.abs(Math.sin(q * 5)) * .6 * Math.exp(-q), -.4 * q); } }
      }
      hero.look(RIM, .6);
      S.defender(d1, t, .95, -1.7, PI + .5, 1.8, V(.3, 2.6, -1.1), .2);
      S.defender(S.c.riv2, t, 1.9, -3.6, PI - .3, null, null, 1.5);
      return { ball, net, focus: hero.p('Hips').clone(), hype: ss(HIT - .3, HIT + .2, t) };
    };
    return { start: -.75, hit: HIT, end: 3.35, at, ev: [...S.bounceBeats(-1.2, 1.1, 1.9, .15), ...S.steps(-1, 1.3), { t: 1.35, type: 'squeak' }, { t: REL + .22, type: 'board' }, { t: HIT, type: 'swish' }, { t: HIT + .15, type: 'cheer', v: .75 }],
      cams: [
        (t, f) => cam(V(-3.4, 1.55, mix(f.z - 1.4, -3.1, ss(.4, 1.7, t))), V(f.x + .1, mix(1.3, 2.25, ss(1.1, 1.9, t)), f.z + mix(.7, .25, ss(1, 1.8, t))), 47),
        t => cam(V(-2.7, 3.0, -2.3), V(-.05, 2.6, -.25), 48), t => cam(V(-2.3, 3.5, 1.7), V(-.15, 2.55, -.4), 50)] };
  },

  three(S, o = {}) {
    const D = o.dist || 7.4, ang = o.ang ?? .35, REL = 1.47, FL = 1.25, HIT = REL + FL, hero = S.c[o.who || 'hero'];
    const yaw = -ang, px = Math.sin(ang) * D, pz = -Math.cos(ang) * D, fw = V(Math.sin(yaw), 0, Math.cos(yaw)), rt = V(-fw.z, 0, fw.x);
    const from = (() => null)();
    const a = S.m.sample('jumpshot', 1.43);
    const setPose = t => hero.set(place(S.m.sample('jumpshot', clamp(t, 0, 3.25)), yaw, px - (a.r.x * Math.cos(yaw) + a.r.z * fw.x), pz - (-a.r.x * fw.x + a.r.z * Math.cos(yaw)), .1 * ss(1.0, 1.4, t) * (1 - ss(1.5, 1.85, t))));
    const relPt = V(px, 2.72, pz).addScaledVector(fw, .28).addScaledVector(rt, .1);
    const at = t => {
      setPose(t);
      let ball, net = null, bend = 0;
      const chest = hero.p('Spine1').clone().addScaledVector(fw, .36).add(V(0, .02, 0)), head = hero.p('Head');
      const set = head.clone().addScaledVector(fw, .2).addScaledVector(rt, .12).add(V(0, .3, 0));
      if (t < .62) ball = S.dribble(hero, t, { yaw, rate: 1.7, ph: .1 });
      if (t > .5 && t < REL) {
        const w = ss(.5, .68, t); let tgt = lerp3(chest, set, ss(.8, 1.18, t)).lerp(relPt, ss(1.22, REL, t));
        const b2 = ball ? lerp3(ball, tgt, w) : tgt, up = ss(.8, 1.2, t);
        hero.hold('Right', b2, lerp3(rt.clone().multiplyScalar(.9).addScaledVector(fw, -.4), V(0, -.62, 0).addScaledVector(fw, -.78), up).normalize(), V(0, 1, 0).addScaledVector(fw, -.2), w);
        hero.hold('Left', b2, rt.clone().multiplyScalar(-.95).addScaledVector(fw, -.2).normalize(), V(0, 1, 0).addScaledVector(fw, .3), w * (1 - ss(REL - .08, REL, t))); ball = b2;
      }
      if (t >= REL) {
        const u = t - REL, fol = 1 - ss(.55, .95, u);
        const wr = hero.p('RightArm').clone().addScaledVector(fw, .3).add(V(0, .5, 0)); hero.arm('Right', wr, fol);
        hero.aim('Right', fw.clone().add(V(0, -.5, 0)), V(0, -1, 0).addScaledVector(fw, -.4), fol * ss(0, .12, u));
        const tgt = o.miss ? V(.05, 3.17, -.2) : RIM;
        if (u < FL) ball = arc(relPt, tgt, FL, u);
        else if (o.miss) { const k = u - FL; ball = arc(V(.05, 3.17, -.2), V(1.0, .12, -2.1), .95, Math.min(k, .95)); if (k > .95) ball = V(1 + (k - .95), .12 + Math.abs(Math.sin((k - .95) * 5)) * .6, -2.1 - (k - .95)); bend = .05 * Math.exp(-k * 6) * Math.cos(k * 40); }
        else { const k = u - FL; ball = V(0, 3.05 - 2.6 * k - 4 * k * k, .1 * k); net = k; if (ball.y < .12) { const q = k - .6; ball = V(.1 * q, .12 + Math.abs(Math.sin(q * 5)) * .6 * Math.exp(-q), .06); } }
        // hold the follow-through, then the fist
        const cel = o.miss ? 0 : ss(HIT + .12, HIT + .4, t); if (cel > 0) { const h = hero.p('Head'); hero.arm('Right', h.clone().addScaledVector(rt, .3).add(V(0, .33, 0)), cel); hero.aim('Right', V(0, 1, 0), fw, cel); }
      }
      hero.look(t > REL && !o.miss && t > HIT + .5 ? V(px + 3, 1.8, pz + 2) : t > REL ? ball : RIM, .65);
      const dp = V(px, 0, pz).addScaledVector(fw, 1.25);
      S.defender(S.c.riv1, t, dp.x, dp.z, yaw + PI, 1.42, relPt.clone().addScaledVector(fw, .55).add(V(0, -.1, 0)), .4);
      S.defender(S.c.riv2, t, -1.2, -2.2, PI, null, null, 1);
      return { ball, net, focus: t < REL + .25 ? hero.p('Hips').clone() : lerp3(hero.p('Hips'), RIM, ss(REL + .2, HIT, t)), bend, hype: o.miss ? 0 : ss(HIT - .4, HIT + .2, t) };
    };
    const P = V(px, 0, pz), q = (s, u, f) => P.clone().addScaledVector(rt, s).addScaledVector(fw, f).add(V(0, u, 0));
    return { start: 0, hit: HIT, end: HIT + 1.1, at, split: REL, ev: [...S.bounceBeats(-.4, .6, 1.7, .1), { t: .75, type: 'squeak' }, { t: 1.1, type: 'step' }, { t: REL, type: 'release' }, o.miss ? { t: HIT, type: 'rim' } : { t: HIT, type: 'swish' }, o.miss ? { t: HIT + .15, type: 'groan' } : { t: HIT + .1, type: 'cheer', v: .9 }, { t: REL + .35, type: 'step', v: 1.5 }],
      cams: [
        (t, f, b) => t < REL + .12 ? cam(q(3.5 - .3 * t, 1.2, .95), q(0, mix(1.4, 1.9, ss(.8, REL, t)), .3), 44)
          : cam(q(1.1, 2.1, -2.7).lerp(q(.7, 2.6, -1.8), ss(REL, HIT, t)), lerp3(q(0, 2.7, 1.5), V(0, 2.9, 0), ss(REL, REL + .55, t)), mix(46, 27, ss(REL + .1, HIT, t))),
        (t, f, b) => t < HIT - .55 ? cam(q(-1.1, 1.0, 3.0), q(0, 1.9, 0), 44) : cam(V(1.35, 2.5, -2.4), V(0, 2.95, 0), 40),
        (t, f, b) => cam(V(-.9, 4.5, 1.4), V(0, 2.7, -.35), 50)] };
  },

  assist(S, o = {}) {
    // Deni drives, draws two, drops it off, the team-mate finishes above the rim
    const D = PLAYS.dunk(S, { who: 'mate' }), hero = S.c.hero, mate = S.c.mate, PASS = .62, CATCH = 1.1;
    const path = t => { const p = S.m.sample('driveR', clamp(t + 1.45, 0, 2.5)); const e = S.m.sample('driveR', 2.07); const c = Math.cos(-.55), n = Math.sin(-.55); return place(p, -.55, 2.0 - (e.r.x * c + e.r.z * n), -3.5 - (-e.r.x * n + e.r.z * c)); };
    const at = t => {
      const r = D.at(t); let ball = r.ball;
      let hp = path(Math.min(t, 1.05)); if (t > .62) hp = blend(hp, (() => { const q = place(S.m.sample('stand', .4), -.9, hp.r.x, hp.r.z); return q; })(), ss(.62, 1.05, t));
      hero.set(hp); const fw = V(Math.sin(-.9), 0, Math.cos(-.9)), hand = mate.p('Spine1').clone().add(V(-.12, -.02, .42));
      const chest = hero.p('Spine1').clone().addScaledVector(fw, .32);
      if (t < .3) ball = S.dribble(hero, t, { yaw: -.55, rate: 1.9, ph: .4 });
      if (t >= .2 && t < PASS) { const w = ss(.2, .36, t), out = ss(PASS - .16, PASS, t); let b = lerp3(chest, chest.clone().addScaledVector(fw, .34), out); if (t < .3) b = lerp3(ball, b, w); S.carry(hero, b, fw, w); ball = b; }
      if (t >= PASS) { const w = 1 - ss(PASS + .15, PASS + .6, t), b = chest.clone().addScaledVector(fw, .45); hero.arm('Right', b.clone().add(V(.0, 0, -.1)), w); hero.arm('Left', b.clone().add(V(0, 0, .12)), w); }
      if (t >= PASS && t < CATCH) { const a = chest.clone().addScaledVector(fw, .34); S.c.mate.arm('Right', hand.clone().add(V(-.13, 0, -.1)), ss(PASS, CATCH, t)); S.c.mate.arm('Left', hand.clone().add(V(.13, 0, -.1)), ss(PASS, CATCH, t)); ball = arc(a, hand, CATCH - PASS, t - PASS); }
      if (t > D.hit + .1) { const w = ss(D.hit + .1, D.hit + .45, t), h = hero.p('Head'); hero.arm('Right', h.clone().add(V(-.35, .45, .1)), w); hero.arm('Left', h.clone().add(V(.35, .45, .1)), w); }
      hero.look(t < CATCH ? mate.p('Head') : RIM, .8);
      S.defender(S.c.riv2, t, 1.55, -2.45, PI - .5, null, null, 1);
      return { ...r, ball, focus: lerp3(hero.p('Hips'), mate.p('Hips'), ss(PASS - .1, CATCH + .1, t)), hype: r.hype };
    };
    return { start: -.85, hit: D.hit, end: 3.6, at, ev: [...S.bounceBeats(-1, .28, 1.9, .4), ...S.steps(-1, 1.3), { t: PASS, type: 'pass' }, { t: CATCH, type: 'catch' }, ...D.ev.filter(e => e.t > 1.3)],
      cams: [
        (t, f) => cam(V(mix(-3.6, -3.9, ss(0, 1.5, t)), mix(1.7, 1.9, ss(1, 2, t)), mix(-6.4, -3.9, ss(.2, 1.7, t))), lerp3(V(1.1, 1.35, -3.3), V(.1, 2.2, -.6), ss(.55, 1.6, t)), mix(44, 48, ss(.6, 1.6, t))),
        t => cam(V(-2.2, .85, 2.5), V(.3, 2.1, -.9), 52), D.cams[2]] };
  },

  rebound(S, o = {}) {
    const HIT = 1.75, hero = S.c.hero, X = -.35, Z = -1.05;
    const at = t => {
      const u = t - HIT, p = S.m.sample('jump', clamp(1.08 + u, 0, 2.05));
      hero.set(place(blend(S.m.sample('defend', clamp(1.2 + t, 0, 5.6)), p, ss(.35, .8, t)), .25, X, Z, .14 * ss(-.35, 0, u) * (1 - ss(0, .4, u))));
      const grab = V(X + .05, 3.0, Z + .22), c = hero.p('Spine1'), fw = V(.25, 0, .97); let ball;
      if (u < -.62) ball = arc(V(3, 2.6, -5.5), V(.06, 3.2, -.16), 1.13, t - 0 < 0 ? 0 : t);
      else if (u < 0) ball = arc(V(.06, 3.2, -.16), grab, .62, u + .62);
      else { ball = lerp3(grab, c.clone().addScaledVector(fw, .34).add(V(0, .02, 0)), ss(.05, .45, u)); S.carry(hero, ball, fw, 1); }
      if (u < 0) { const w = ss(-.5, -.03, u); hero.arm('Right', lerp3(ball, grab, w).add(V(-.13, -.06, -.08)), w); hero.arm('Left', lerp3(ball, grab, w).add(V(.13, -.06, -.08)), w); hero.look(ball, .8); }
      S.defender(S.c.riv1, t, .62, -.75, PI + .3, HIT + .07, V(.3, 2.62, -.85), .2); S.defender(S.c.riv2, t, .25, -2.15, .2, HIT + .1, V(.1, 2.55, -1.6), 1.1);
      return { ball, net: null, focus: hero.p('Hips').clone(), bend: u > -.62 ? .05 * Math.exp(-(u + .62) * 6) * Math.cos(u * 40) : 0, hype: .35 + .4 * ss(-.1, .2, u) };
    };
    return { start: .2, hit: HIT, end: 3.0, at, ev: [{ t: HIT - .62, type: 'rim' }, { t: HIT - .35, type: 'squeak' }, { t: HIT, type: 'catch', v: 1.3 }, { t: HIT + .1, type: 'cheer', v: .5 }, { t: HIT + .5, type: 'step', v: 1.6 }],
      cams: [t => cam(V(-2.5 + .25 * t, .95, 2.35), V(-.2, mix(2.0, 2.15, ss(.8, HIT, t)), -.8), 50), t => cam(V(-3.6, 1.9, -1.9), V(-.2, 2.2, -.8), 48), t => cam(V(-.2, 4.9, 1.2), V(-.2, 2.6, -.8), 52)] };
  },

  block(S, o = {}) {
    // the rival goes up for a layup, Deni waits at the rim, meets the ball face to face and swats it back out
    const HIT = 1.86, hero = S.c.hero, r = S.c.riv1, X = .3, off = -1.45 - S.m.sample('layup', 1.88).r.z, hitP = V(.16, 2.84, -1.12);
    const run = t => place(S.into('drive', [1.0, 1.6], 'layup', [.35, .95], t), 0, X, off), zH = run(HIT).r.z;
    const at = t => {
      const u = t - HIT, rp = run(t); if (u > 0) rp.r.z = zH + (rp.r.z - zH) * .1 - .25 * ss(0, .5, u); r.set(rp); let ball;
      if (t < 1.12) ball = S.dribble(r, t, { rate: 1.9, ph: .15 });
      if (t >= 1.02 && u < 0) { const sp = r.p('Spine1'), w = ss(1.02, 1.2, t), tg = lerp3(V(sp.x - .1, sp.y, sp.z + .36), hitP, ss(1.2, 1.8, t)), b2 = ball ? lerp3(ball, tg, w) : tg; r.hold('Right', b2, V(0, -.75, -.65), V(0, .9, .5), w); ball = b2; }
      if (u >= 0) r.arm('Right', V(.1, 2.5, zH + .25), 1 - ss(.1, .5, u));
      S.defender(hero, t, .02, -.52, PI, HIT - .02, null, .2); hero.shift(V(0, .2 * ss(-.42, -.02, u) * (1 - ss(.08, .5, u)), 0));
      // the open hand comes down on the ball and drives it back
      const wind = V(.12, 3.05, -.55), w = ss(-.4, -.12, u) * (1 - ss(.22, .55, u)), sw = lerp3(wind, hitP.clone().add(V(0, .06, .15)), ss(-.12, 0, u)).add(V(-.12 * ss(0, .16, u), -.42 * ss(0, .18, u), -.12 * ss(0, .1, u)));
      hero.arm('Right', sw, w); hero.aim('Right', V(0, .9, -.45 - .5 * ss(0, .15, u)), V(0, -.25, -1), w);
      hero.arm('Left', hero.p('LeftArm').clone().add(V(-.28, .25, -.3)), w * .8);
      if (u >= 0) { const T = .85; ball = u < T ? arc(hitP, V(-1.5, .12, -6.6), T, u) : V(-1.5 - (u - T) * 1.2, .12 + Math.abs(Math.sin((u - T) * 5)) * .8, -6.6 - (u - T) * 4); }
      hero.look(ball, .7); r.look(u < 0 ? RIM : ball, .6);
      S.defender(S.c.riv2, t, 2.6, -3.6, .3, null, null, 1);
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: ss(-.1, .2, u) };
    };
    return { start: -.6, hit: HIT, end: 3.1, at, ev: [...S.bounceBeats(-1.2, 1.1, 1.9, .15), ...S.steps(-1, 1.3, .2), { t: HIT, type: 'block' }, { t: HIT + .08, type: 'cheer', v: 1 }],
      cams: [(t, f) => cam(V(-3.7, 1.75, mix(-2.4, -1.75, ss(.6, 1.8, t))), V(.05, mix(1.45, 2.2, ss(.9, 1.7, t)), mix(-2.2, -1.25, ss(.6, 1.7, t))), 50), t => cam(V(-2.9, 1.1, -3.0), V(.1, 2.25, -1.15), 50), t => cam(V(-3.2, 3.1, -1.4), V(.1, 2.3, -1.0), 46)] };
  },

  steal(S, o = {}) {
    // Deni reaches in from the side, knocks the ball out into the open floor and runs away with it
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
        ball = lerp3(p0, own, ss(.3, .62, u)); hero.arm('Right', V(own0.x + .35 + .8 * u, .85, own0.z + .9 * u), w);
      }
      hero.look(u < .4 ? ball : RIM, .7); r.look(u < 0 ? hero.p('Head') : ball, .7); S.c.riv2.visible = false;
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .3 + .5 * ss(0, .3, u) };
    };
    return { start: -.4, hit: HIT, end: 2.5, at, ev: [...S.bounceBeats(-.6, HIT - .1, 1.7, .1), { t: HIT, type: 'pass', v: 1.4 }, { t: HIT - .2, type: 'squeak' }, { t: HIT + .15, type: 'cheer', v: .7 }, ...S.steps(HIT + .2, 2.6, .2), ...S.bounceBeats(HIT + .4, 2.5, 1.9, .2)],
      cams: [(t, f) => cam(V(mix(.5, 1.2, ss(HIT, 1.8, t)), 1.35, mix(z0 + 5.6, f.z + 4.0, ss(HIT, 1.9, t))), V(mix(-.02, f.x, ss(HIT, 1.6, t)), 1.1, mix(z0 + 1.6, f.z, ss(HIT, 1.7, t))), mix(52, 46, ss(HIT, 1.6, t))), t => cam(V(-.2, 2.6, z0 + 4.6), V(.1, .9, z0 + 1.5), 42)] };
  },

  cross(S, o = {}) {
    // shake the defender at the top of the key
    const HIT = 1.35, hero = S.c.hero, z0 = -9.4;
    const at = t => {
      const p = S.m.sample('driveR', clamp(t + .35, 0, 2.5)); hero.set(place(p, 0, .3, z0));
      const sw = ss(HIT - .28, HIT + .02, t), A = hero.p('Hips'); let ball;
      if (t < HIT - .28) ball = S.dribble(hero, t, { rate: 1.8, ph: .1, low: .5 });
      else if (t < HIT + .02) { const a = V(A.x - .34, .62, A.z + .36), b = V(A.x + .34, .62, A.z + .36); ball = lerp3(a, b, sw); ball.y = .12 + .5 * Math.abs(1 - 2 * sw); hero.hold('Right', lerp3(a, ball, .3).setY(.7), V(-.6, .8, 0).normalize(), V(0, 0, 1), 1 - sw); hero.hold('Left', lerp3(b, ball, .2).setY(.72), V(.5, .85, 0).normalize(), V(0, 0, 1), sw); }
      else ball = S.dribble(hero, t - HIT, { hand: 'Left', rate: 1.8, ph: .05, low: .3 });
      const fall = ss(HIT + .05, HIT + .5, t);
      S.defender(S.c.riv1, t * .7, -.1 - .5 * ss(.6, HIT, t) - fall * .5, z0 + 3.4 + 1.2 * ss(0, HIT, t) - fall * .3, PI, null, null, .5);
      S.c.riv1.bend('Hips', new THREE.Quaternion()); hero.look(V(0, 1.6, 0), .6); S.c.riv2.visible = false;
      return { ball, net: null, focus: A.clone(), hype: .3 + .4 * ss(HIT, HIT + .3, t) };
    };
    return { start: 0, hit: HIT, end: 2.15, at, ev: [...S.bounceBeats(0, HIT - .3, 1.8, .1), { t: HIT - .13, type: 'bounce', v: 1.3 }, { t: HIT, type: 'squeak', v: 1.4 }, { t: HIT + .1, type: 'cheer', v: .4 }, ...S.steps(0, 2.1, .24), { t: HIT + .32, type: 'bounce' }],
      cams: [(t, f) => cam(V(2.4 - .5 * t, .95, f.z + 3.5), V(f.x - .05, 1.5, f.z + .1), 46), (t, f) => cam(V(-2.9, .75, f.z + 1.3), V(f.x + .1, 1.2, f.z + .25), 48)] };
  },

  hero(S, o = {}) {
    // hero shot: Deni races up the floor straight at the lens, a defender chasing him
    const hero = S.c.hero, r = S.c.riv1, L = .56, SPEED = 3.1;
    const cyc = (t, ph) => .06 + (((t + ph) % L) + L) % L;
    const at = t => {
      const z = -20 + t * SPEED, p = S.m.sample('runball', cyc(t, 0)); p.r.z = z; hero.set(place(p, 0, .25 * Math.sin(t * .9), 0));
      const ball = S.dribble(hero, t, { rate: 1.8, ph: 0, ahead: .5, side: .38 }); hero.look(V(.2, 1.7, z + 4), .7);
      const q = S.m.sample('runball', cyc(t, .3)); q.r.z = z - 1.75 + .25 * Math.sin(t * 1.3); r.set(place(q, 0, 1.15 + .15 * Math.sin(t), 0)); r.look(hero.p('Head'), .7);
      S.c.riv2.visible = false;
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .6 };
    };
    return { start: 0, hit: 1.2, end: 30, loop: true, at, ev: [...S.bounceBeats(0, 6, 1.8, 0), ...S.steps(.1, 6, .28)],
      cams: [(t, f) => cam(V(-1.0 + .12 * t, .85, f.z + 2.5 + 4.2 * Math.exp(-t * .75)), V(f.x + .12, 1.35, f.z), 46), (t, f) => cam(V(1.7, 1.5, f.z + 2.7 + 1.6 * Math.exp(-(t - 1.5) * .8)), V(f.x + .1, 1.35, f.z), 42)] };
  },

  celebrate(S, o = {}) {
    const hero = S.c.hero, mate = S.c.mate, z0 = -5.5;
    const at = t => {
      const u = t % 1.6, jumpT = clamp(.55 + u, 0, 2.05);
      hero.set(place(blend(S.m.sample('stand', .4), S.m.sample('jump', jumpT), ss(0, .25, u) * (1 - ss(1.25, 1.6, u))), .1, 0, z0));
      const h = hero.p('Head'), pump = .5 + .5 * Math.sin(t * 7.8);
      hero.arm('Right', V(h.x - .33, h.y + .22 + .3 * pump, h.z + .12), 1, V(-1, -.3, .2)); hero.arm('Left', V(h.x + .36, h.y + .34 + .2 * (1 - pump), h.z + .06), 1, V(1, -.3, .2));
      hero.aim('Right', V(0, 1, 0), V(.3, 0, 1), 1); hero.aim('Left', V(0, 1, 0), V(-.3, 0, 1), 1); hero.look(V(.2, 1.8, z0 + 4), .8);
      const m = S.m.sample('jump', clamp(.55 + ((t + .7) % 1.6), 0, 2.05)); mate.set(place(m, -.35, -1.0, z0 - 1.0)); const g = mate.p('Head');
      mate.arm('Right', V(g.x - .3, g.y + .5, g.z + .1), 1); mate.arm('Left', V(g.x + .3, g.y + .5, g.z + .1), 1); mate.look(V(0, 1.8, z0 + 4), .6);
      S.c.riv1.visible = S.c.riv2.visible = false;
      return { ball: V(.95, .12, z0 + .3), net: null, focus: hero.p('Hips').clone(), hype: 1 };
    };
    return { start: 0, hit: .8, end: 30, loop: true, at, ev: [{ t: 0, type: 'cheer', v: .9 }, { t: 3, type: 'cheer', v: .7 }],
      cams: [(t, f) => cam(V(.6 - .12 * t, 1.0, z0 + 3.9 - .1 * t), V(-.15, 2.2, z0), 50), t => cam(V(-1.4, 1.5, z0 + 3.2), V(-.1, 2.2, z0), 50)] };
  },

  arena(S, o = {}) {
    // fly in under the jumbotron while Deni brings the ball up
    const hero = S.c.hero;
    const at = t => {
      const L = .56, k = Math.floor(t / L), run = S.m.sample('runball', .06 + (t % L)), z = -21 + t * 3.2; run.r.z = z; hero.set(place(run, 0, .4, 0));
      const ball = S.dribble(hero, t, { rate: 1.8, ph: 0, ahead: .5 }); hero.look(RIM, .5); S.defender(S.c.riv1, t, -1.0, Math.min(z + 2.1, -5.5), PI, null, null, .3); S.defender(S.c.riv2, t, -3.4, -7.5, PI, null, null, 1.3);
      return { ball, net: null, focus: hero.p('Hips').clone(), hype: .5 };
    };
    return { start: 0, hit: 1.5, end: 5.4, whole: true, at, ev: [{ t: 0, type: 'whistle' }, ...S.bounceBeats(0, 5.4, 1.8, 0), ...S.steps(.1, 5.4, .28)],
      cams: [(t, f) => { if (t > 3.1) return cam(V(2.9, .7, f.z + 1.9), V(f.x - .05, 1.2, f.z + .15), 48); const k = t < .95 ? 0 : 1; return cam(lerp3(V(2.2 - 1.2 * t, 6.2 + .5 * t, 3.4 - 1.9 * t), V(2.5, 1.7, f.z + 4.0), k), lerp3(V(0, 8.7, -9.4), V(.3, 1.45, f.z), k), mix(54, 44, k)); }] };
  },

  ft(S, o = {}) {
    // free throw: two dribbles, breath, shot
    const REL = 3.42, FL = .95, HIT = REL + FL, hero = S.c.hero, pz = -4.35, a = S.m.sample('freethrow', 3.4), fw = V(0, 0, 1), relPt = V(.06, 2.5, pz + .32);
    const at = t => {
      hero.set(place(S.m.sample('freethrow', clamp(t, 0, 4.95)), 0, -a.r.x, pz - a.r.z)); let ball, net = null;
      const c = hero.p('Spine1'), h = hero.p('Head'), waist = V(c.x, c.y - .12, c.z + .38), set = V(h.x - .1, h.y + .28, h.z + .2);
      if (t < 1.7) ball = S.dribble(hero, t, { rate: 1.45, ph: .1, side: .16, ahead: .42 });
      if (t > 1.55 && t < REL) { const w = ss(1.55, 1.8, t), up = ss(2.75, 3.2, t); let g = lerp3(waist, set, up).lerp(relPt, ss(3.2, REL, t)); const b = ball ? lerp3(ball, g, w) : g;
        hero.hold('Right', b, lerp3(V(-.85, 0, -.5), V(0, -.65, -.75), up).normalize(), V(0, 1, .1), w); hero.hold('Left', b, V(.95, 0, -.25).normalize(), V(0, 1, .3), w * (1 - ss(REL - .08, REL, t))); ball = b; }
      if (t >= REL) { const u = t - REL, w = 1 - ss(.7, 1.2, u); hero.arm('Right', hero.p('RightArm').clone().add(V(.05, .5, .32)), w); hero.aim('Right', V(0, -.5, 1), V(0, -1, -.4), w * ss(0, .12, u));
        if (u < FL) ball = arc(relPt, RIM, FL, u); else { const k = u - FL; net = k; ball = V(0, 3.05 - 2.6 * k - 4 * k * k, .1 * k); if (ball.y < .12) ball.y = .12 + Math.abs(Math.sin((k - .6) * 5)) * .6; } }
      hero.look(RIM, .6); S.defender(S.c.riv1, t * .4, 2.75, -1.2, -PI / 2 - .2, null, null, .2); S.defender(S.c.riv2, t * .4, -2.75, -.7, PI / 2 + .2, null, null, 1.3);
      return { ball, net, focus: hero.p('Hips').clone(), hype: .15 + .7 * ss(HIT, HIT + .2, t) };
    };
    return { start: 1.0, hit: HIT, end: HIT + .75, split: REL, at, ev: [...S.bounceBeats(0, 1.65, 1.45, .1), { t: REL, type: 'release' }, { t: HIT, type: 'swish' }, { t: HIT + .1, type: 'cheer', v: .7 }],
      cams: [(t, f) => t < REL + .1 ? cam(V(-2.3 + .15 * t, 1.55, pz + 2.5), V(.05, mix(1.62, 1.95, ss(2.7, REL, t)), pz + .1), 42) : cam(V(.8, 2.0, pz - 2.4), V(0, 2.75, -.2), mix(46, 34, ss(REL + .1, HIT, t))), t => cam(V(1.35, 2.5, -2.4), V(0, 2.95, 0), 40), t => cam(V(-.9, 4.5, 1.4), V(0, 2.7, -.35), 50)] };
  },

  putback(S, o = {}) {
    // offensive board and straight back up and in
    const HIT = 1.72, CATCH = 1.36, hero = S.c.hero, X = -.3, Z = -.78;
    const at = t => {
      const u = t - 1.5, df = S.m.sample('defend', clamp(1.2 + t, 0, 5.6)); df.r.x *= .3; df.r.z *= .3; hero.set(place(blend(df, S.m.sample('jump', clamp(1.05 + u, 0, 2.05)), ss(.3, .75, t)), .15, X, Z, .22 * ss(-.4, 0, u) * (1 - ss(.2, .6, u))));
      const grab = V(-.2, 3.12, -.5), rimIn = V(0, 3.2, -.02); let ball, net = null;
      if (t < .8) ball = arc(V(3, 2.6, -5.5), V(.08, 3.2, -.16), 1.1, t + .3); else if (t < CATCH) ball = arc(V(.08, 3.2, -.16), grab, CATCH - .8, t - .8);
      else if (t < HIT - .1) ball = lerp3(grab, V(-.12, 3.32, -.3), ss(CATCH, HIT - .1, t)); else if (t < HIT) ball = lerp3(V(-.12, 3.32, -.3), rimIn, (t - HIT + .1) / .1);
      else { const k = t - HIT; net = k; ball = V(0, 3.15 - 1.8 * k - 4 * k * k, 0); if (ball.y < .12) ball.y = .12 + Math.abs(Math.sin((k - .66) * 5)) * .6; }
      const w = ss(.85, CATCH, t) * (1 - ss(HIT + .15, HIT + .6, t)), b = t < HIT ? ball : V(-.05, 3.2, -.2); hero.arm('Right', lerp3(b, grab, t < CATCH ? .7 : 0).add(V(-.1, -.12, -.1)), w); hero.arm('Left', lerp3(b, grab, t < CATCH ? .7 : 0).add(V(.13, -.1, -.1)), w * (1 - ss(HIT - .12, HIT, t))); hero.look(t < HIT ? ball : RIM, .75);
      S.defender(S.c.riv1, t, .75, -.75, PI + .3, HIT - .1, V(.35, 2.62, -.75), .2); S.defender(S.c.riv2, t, .3, -2.05, .2, HIT, V(.1, 2.55, -1.5), 1.1);
      return { ball, net, focus: hero.p('Hips').clone(), bend: t > .8 ? .05 * Math.exp(-(t - .8) * 6) * Math.cos((t - .8) * 40) : 0, hype: ss(HIT - .2, HIT + .2, t) };
    };
    return { start: 0, hit: HIT, end: 2.9, at, ev: [{ t: .8, type: 'rim' }, { t: 1.05, type: 'squeak' }, { t: CATCH, type: 'catch' }, { t: HIT, type: 'swish' }, { t: HIT + .1, type: 'cheer', v: .9 }, { t: HIT + .55, type: 'step', v: 1.5 }],
      cams: [t => cam(V(-3.5, 1.5, -1.9 + .2 * t), V(-.15, mix(1.75, 2.3, ss(.2, CATCH, t)), -.75), 50), t => cam(V(-2.3, .95, 2.2), V(-.15, 2.25, -.5), 50), t => cam(V(.6, 4.8, 1.5), V(-.1, 2.6, -.5), 52)] };
  },

  assist3(S, o = {}) {
    // Deni drives, kicks it out, the team-mate buries the three
    const T3 = PLAYS.three(S, { who: 'mate', ang: .55, dist: 7.3 }), hero = S.c.hero, PASS = .02, CATCH = .56, SH = 1.0, a55 = .55;
    const catchP = V(Math.sin(a55) * 7.3 - .1, 1.3, -Math.cos(a55) * 7.3 + .4);
    const at = t => {
      const r = T3.at(Math.max(t, .45)); let ball = r.ball; const mate = S.c.mate;
      const u = t + 1.15, p = S.m.sample('drive', clamp(u, 0, 1.75)); if (u < .2) { const c = S.m.sample('runball', .06 + ((u % .56) + .56) % .56), z = p.r.z + Math.min(0, u) * 3.3; c.r.x = p.r.x; c.r.z = z; p.r.z = z; Object.assign(p, blend(c, p, ss(0, .2, u))); }
      const e = S.m.sample('drive', 1.17); let hp = place(p, 0, -.55 - e.r.x, -5.1 - e.r.z);
      const y = 1.9, fw = V(Math.sin(y), 0, Math.cos(y)); hp = blend(hp, place(S.m.sample('stand', .4), y, hp.r.x, hp.r.z), ss(-.35, .1, t)); hero.set(hp);
      const ch = hero.p('Spine1').clone().addScaledVector(fw, .32);
      if (t < -.32) ball = S.dribble(hero, t, { rate: 1.9, ph: .4 });
      if (t >= -.42 && t < PASS) { const w = ss(-.42, -.25, t); let b = ch.clone().addScaledVector(fw, .34 * ss(PASS - .16, PASS, t)); if (t < -.32) b = lerp3(ball, b, w); S.carry(hero, b, fw, w); ball = b; }
      if (t >= PASS) { const w = 1 - ss(PASS + .15, PASS + .6, t), b = ch.clone().addScaledVector(fw, .45); hero.arm('Right', b, w); hero.arm('Left', b.clone().add(V(0, 0, .16)), w); }
      if (t >= PASS && t < CATCH) { const w = ss(PASS, CATCH, t); mate.arm('Right', catchP.clone().add(V(-.13, 0, 0)), w); mate.arm('Left', catchP.clone().add(V(.13, 0, 0)), w); ball = arc(ch.clone().addScaledVector(fw, .34), catchP, CATCH - PASS, t - PASS); }
      else if (t >= CATCH && t < CATCH + .16) ball = lerp3(catchP, r.ball, (t - CATCH) / .16);
      if (t > T3.hit + .1) { const w = ss(T3.hit + .1, T3.hit + .4, t), h = hero.p('Head'); hero.arm('Right', h.clone().add(V(-.35, .45, .1)), w); hero.arm('Left', h.clone().add(V(.35, .45, .1)), w); }
      hero.look(t < CATCH + .6 ? mate.p('Head') : RIM, .8); S.defender(S.c.riv2, t + 1, -.5, -3.6, PI, null, null, .6);
      return { ...r, ball, focus: lerp3(hero.p('Hips'), r.focus, ss(PASS, CATCH, t)) };
    };
    return { start: -2.7, hit: T3.hit, end: T3.end, split: T3.split, pass: PASS, preEnd: CATCH + .12, preCut: .85, at, ev: [...S.bounceBeats(-2.7, -.35, 1.9, .4), ...S.steps(-2.7, -.1), { t: PASS, type: 'pass' }, { t: CATCH, type: 'catch' }, ...T3.ev.filter(e => e.t > .7)],
      cams: [(t, f, b) => t < PASS + .16 ? cam(V(2.4, 1.45, -2.0 + Math.min(0, f.z + 5.2) * .8), V(-.2, 1.35, Math.min(-5, f.z + .2)), 46) : t < 1.6 ? cam(V(6.3 - .3 * t, 1.3, -3.6), V(catchP.x, mix(1.45, 1.9, ss(.8, 1.4, t)), catchP.z - .2), 46) : T3.cams[0](t, f, b), T3.cams[1], T3.cams[2],
        // over the shooter's shoulder: hands, flight and rim in one shot
        () => { const f = V(-Math.sin(a55), 0, Math.cos(a55)), P = V(Math.sin(a55) * 7.3, 0, -Math.cos(a55) * 7.3), q = (s, y, k) => P.clone().add(V(-f.z * s, y, f.x * s)).addScaledVector(f, k); return cam(q(1.15, 1.75, -2.7), q(-.1, 2.5, 3), 42); }] };
  },
};
