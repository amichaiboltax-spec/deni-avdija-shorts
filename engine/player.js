// Skinned 3D basketball player driven by motion capture, with IK for hands, ball and gaze.
import * as THREE from './three.module.js';

export const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const Q = () => new THREE.Quaternion();
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const ss = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
export const mix = (a, b, t) => a + (b - a) * t;
const UP = V(0, 1, 0);

export async function loadBin(name) {
  const [j, b] = await Promise.all([fetch(`assets/${name}.json`).then(r => r.json()),
    fetch(`assets/${name}.bin`).then(r => r.arrayBuffer())]);
  return { j, b };
}

// ------------------------------------------------------------------ motion clips
export class Moves {
  constructor({ j, b }) { this.j = j; this.b = b; this.bones = j.bones; this.n = j.bones.length; }
  dur(c) { return (this.j.clips[c].frames - 1) / this.j.fps; }
  // Pose = { r: Vector3 root, q: Quaternion[] } in world space, facing +Z.
  sample(c, t, mirror = false) {
    const k = this.j.clips[c], n = this.n;
    if (!k.Q) {
      k.Q = new Int16Array(this.b, k.q, k.frames * n * 4);
      k.P = new Float32Array(this.b.slice(k.p, k.p + k.frames * 12));
    }
    const f = clamp(t * this.j.fps, 0, k.frames - 1.001), i = Math.floor(f), w = f - i;
    const pose = { r: V(), q: [] };
    for (let a = 0; a < 3; a++) pose.r.setComponent(a, mix(k.P[i * 3 + a], k.P[i * 3 + 3 + a], w));
    const a = Q(), b = Q();
    for (let m = 0; m < n; m++) {
      a.fromArray(k.Q, (i * n + m) * 4); b.fromArray(k.Q, ((i + 1) * n + m) * 4);
      pose.q.push(a.clone().normalize().slerp(b.normalize(), w));
    }
    return mirror ? this.mirror(pose) : pose;
  }
  mirror(p) {
    const swap = this.bones.map(b => this.bones.indexOf(b.startsWith('Left') ? 'Right' + b.slice(4)
      : b.startsWith('Right') ? 'Left' + b.slice(5) : b));
    return { r: V(-p.r.x, p.r.y, p.r.z), q: swap.map(s => { const q = p.q[s]; return new THREE.Quaternion(q.x, -q.y, -q.z, q.w); }) };
  }
  // best moment to switch from clip a (inside ra) to clip b (inside rb): the legs match
  stitch(a, ra, b, rb, mb = false) {
    const legs = this.bones.map((n, i) => /Leg|Foot|Hips/.test(n) ? i : -1).filter(i => i >= 0);
    let best = [1e9];
    for (let t = ra[0]; t <= ra[1]; t += 0.03) for (let u = rb[0]; u <= rb[1]; u += 0.03) {
      const p = this.sample(a, t), q = this.sample(b, u, mb), p2 = this.sample(a, t + 0.06), q2 = this.sample(b, u + 0.06, mb);
      let e = 0;
      for (const i of legs) e += p.q[i].angleTo(q.q[i]) + 0.6 * p2.q[i].angleTo(q2.q[i]);
      e += Math.abs(p.r.y - q.r.y) * 4;
      if (e < best[0]) best = [e, t, u];
    }
    return { a: best[1], b: best[2] };
  }
}
export function place(p, yaw, x, z, y = 0) {
  const q = Q().setFromAxisAngle(UP, yaw);
  p.r.applyQuaternion(q); p.r.x += x; p.r.y += y; p.r.z += z;
  p.q.forEach(o => o.premultiply(q));
  return p;
}
export function blend(a, b, w) {
  if (w <= 0) return a; if (w >= 1) return b;
  return { r: a.r.clone().lerp(b.r, w), q: a.q.map((q, i) => q.clone().slerp(b.q[i], w)) };
}

// ------------------------------------------------------------------ looks
function jerseyTexture(st) {
  const c = document.createElement('canvas'); c.width = 2048; c.height = 1024;
  const g = c.getContext('2d');
  g.fillStyle = st.jersey; g.fillRect(0, 0, 2048, 1024);
  for (const [half, big, small] of [[0, 500, st.word || ''], [1, 520, st.name || '']]) {
    const cx = 512 + half * 1024;
    g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round';
    g.font = `900 ${big}px Heebo`; g.font = `900 ${Math.round(big * Math.min(1, 400 / g.measureText(st.num).width))}px Heebo`; g.lineWidth = 34;   // two digits must not run into the side stripes
    g.strokeStyle = st.trim; g.fillStyle = st.ink;
    const y = half ? 600 : 610;
    g.strokeText(st.num, cx, y); g.fillText(st.num, cx, y);
    g.font = '900 104px Heebo'; g.lineWidth = 14;
    const ty = half ? 236 : 372;
    if (small) { g.letterSpacing = '10px'; if (st.trim !== st.ink) g.strokeText(small, cx, ty); g.fillText(small, cx, ty); g.letterSpacing = '0px'; }   // an outline in the colour of the letters would only glue them together
  }
  // soft fabric folds
  let seed = 5; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  g.filter = 'blur(9px)';
  for (let i = 0; i < 90; i++) {
    const x = rnd() * 2048, y = 300 + rnd() * 760, l = 90 + rnd() * 260, a = -0.5 + rnd();
    g.strokeStyle = i % 2 ? 'rgba(0,0,0,.16)' : 'rgba(255,255,255,.09)'; g.lineWidth = 8 + rnd() * 14;
    g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + a * 60, y + l / 2, x + a * 150, y + l); g.stroke();
  }
  g.filter = 'none';
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}
let meshNormal;
function fabricBump() {
  if (meshNormal) return meshNormal;
  const c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d');
  g.fillStyle = '#808080'; g.fillRect(0, 0, 512, 512);
  let s = 11; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
  g.filter = 'blur(12px)';
  for (let i = 0; i < 70; i++) {
    g.strokeStyle = i % 2 ? 'rgba(0,0,0,.5)' : 'rgba(255,255,255,.5)'; g.lineWidth = 10 + r() * 16;
    const x = r() * 512, y = r() * 512, a = r() - 0.5; g.beginPath(); g.moveTo(x, y); g.lineTo(x + a * 160, y + 120 + r() * 160); g.stroke();
  }
  meshNormal = new THREE.CanvasTexture(c); meshNormal.wrapS = meshNormal.wrapT = THREE.RepeatWrapping;
  return meshNormal;
}

export class Player {
  constructor(data, moves, st, scene) {
    const { j, b } = data;
    this.moves = moves; this.J = j.joints.map(p => V(...p)); this.names = j.bones; this.st = st;
    this.i = Object.fromEntries(j.bones.map((n, i) => [n, i]));
    const P = { LowerBack: 'Hips', Spine: 'LowerBack', Spine1: 'Spine', Neck: 'Spine1', Head: 'Neck' };
    for (const s of ['Left', 'Right']) Object.assign(P, { [s + 'Shoulder']: 'Spine1', [s + 'Arm']: s + 'Shoulder', [s + 'ForeArm']: s + 'Arm',
      [s + 'Hand']: s + 'ForeArm', [s + 'UpLeg']: 'Hips', [s + 'Leg']: s + 'UpLeg', [s + 'Foot']: s + 'Leg', [s + 'ToeBase']: s + 'Foot' });
    this.parent = j.bones.map(n => P[n] ? this.i[P[n]] : -1);
    this.pos = j.bones.map(() => V());
    this.hand = {};
    for (const s of ['Left', 'Right']) {
      const d = V(...j.tips[s + 'Hand']).sub(this.J[this.i[s + 'Hand']]).normalize();
      const inward = V(...j.palms[s]); inward.addScaledVector(d, -inward.dot(d)).normalize();
      this.hand[s] = { d, n: inward, basis: new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(d, inward, d.clone().cross(inward))) };
    }
    this.group = new THREE.Group(); scene.add(this.group);
    this.bones = j.bones.map(() => { const o = new THREE.Bone(); this.group.add(o); return o; });
    this.skel = new THREE.Skeleton(this.bones, this.J.map(p => new THREE.Matrix4().makeTranslation(-p.x, -p.y, -p.z)));
    this.sway = { value: V() };
    for (const p of j.parts) {
      const g = new THREE.BufferGeometry(), n = p.pos[1] / 3;
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(b, p.pos[0], n * 3), 3));
      g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(b, p.nor[0], n * 3), 3));
      g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(b, p.uv[0], n * 2), 2));
      const col = new Uint8Array(b, p.col[0], n * 3), lin = new Float32Array(n * 3), c = new THREE.Color();
      const cloth = p.name === 'jersey' || p.name === 'shorts';
      for (let i = 0; i < n; i++) {
        c.setRGB(col[i * 3] / 255, col[i * 3 + 1] / 255, col[i * 3 + 2] / 255, cloth ? THREE.LinearSRGBColorSpace : THREE.SRGBColorSpace);
        lin.set([c.r, c.g, c.b], i * 3);
      }
      g.setAttribute('color', new THREE.BufferAttribute(lin, 3));
      g.setAttribute('skinIndex', new THREE.BufferAttribute(new Uint8Array(b, p.si[0], n * 4), 4));
      g.setAttribute('skinWeight', new THREE.BufferAttribute(new Float32Array(b, p.sw[0], n * 4), 4));
      g.setAttribute('loose', new THREE.BufferAttribute(new Float32Array(b, p.loose[0], n), 1));
      g.setIndex(new THREE.BufferAttribute(new Uint32Array(b, p.idx[0], p.idx[1]), 1));
      const m = new THREE.MeshStandardMaterial({ side: p.two ? THREE.DoubleSide : THREE.FrontSide });
      if (p.name === 'skin' || p.name === 'eyes') { m.onBeforeCompile = s => this.softFace(s); m.customProgramCacheKey = () => 'face'; }
      if (p.name === 'skin') { m.vertexColors = true; m.roughness = 0.62; if (st.skin) m.color.set(st.skin); }
      if (p.name === 'eyes') { m.vertexColors = true; m.roughness = 0.08; }
      if (p.name === 'shoes') { m.vertexColors = true; m.roughness = 0.35; }
      if (p.name === 'socks') { m.color.set(st.sock || '#f2f2f2'); m.roughness = 0.9; }
      if (cloth) {
        m.roughness = 0.72; m.bumpMap = fabricBump(); m.bumpScale = 3;
        if (p.name === 'jersey') m.map = jerseyTexture(st); else m.color.set(st.jersey);
        const trim = { value: new THREE.Color(st.trim) }, shorts = p.name === 'shorts', hipY = this.J[this.i.LeftUpLeg];
        // the legs of the shorts hang a little closer to the thighs and shade each other, so they read as two legs and never as a skirt
        const split = shorts ? `{ float leg = 0.; for (int i = 0; i < 4; i++) leg += skinWeight[i] * (step(${this.i.LeftUpLeg - .5}, skinIndex[i]) - 2. * step(${this.i.RightUpLeg - .5}, skinIndex[i])); float d = smoothstep(${(hipY.y - .02).toFixed(3)}, ${(hipY.y - .2).toFixed(3)}, position.y), ax = clamp(4. * leg, -1., 1.) * (${hipY.x.toFixed(3)} + .1 * (${hipY.y.toFixed(3)} - position.y)); transformed.x = mix(position.x, ax + (position.x - ax) * .84, d); vIn = d * (1. - smoothstep(.015, .11, abs(position.x))); }` : 'vIn = 0.;';
        m.onBeforeCompile = s => {
          s.uniforms.uSway = this.sway; s.uniforms.uTrim = trim;
          s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float loose; attribute vec3 color; uniform vec3 uSway; varying vec3 vEdge; varying vec2 vU; varying float vIn;')
            .replace('#include <begin_vertex>', '#include <begin_vertex>\n' + split)
            .replace('#include <skinning_vertex>', `#include <skinning_vertex>
              vEdge = color; vU = uv;
              transformed += uSway * loose * (0.75 + 0.35 * sin(position.x * 23. + position.z * 31. + position.y * 9.));`)
            // the cloth wins against skin that lies a few cm over it: a raised shoulder does not cut through the strap
            .replace('#include <project_vertex>', `#include <project_vertex>
              { vec4 near = projectionMatrix * (mvPosition + vec4(0., 0., mix(.03, .06, smoothstep(.55, .65, uv.y)) * smoothstep(-.1, .25, normalize(transformedNormal).z), 0.)); gl_Position.z = near.z / near.w * gl_Position.w; }`);
          s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vEdge; varying vec2 vU; varying float vIn; uniform vec3 uTrim;')
            .replace('#include <map_fragment>', `#include <map_fragment>
              diffuseColor.rgb = mix(uTrim, diffuseColor.rgb, smoothstep(.17, .22, vEdge.r)); diffuseColor.rgb *= 1. - .68 * vIn;
              diffuseColor.rgb = mix(diffuseColor.rgb, uTrim, smoothstep(.90, .905, ${shorts ? 'vU.x' : 'vEdge.g'}) ${shorts ? '' : '* step(vU.y, .72)'});
              if (!gl_FrontFacing) { ${shorts ? '' : 'if (vU.y > .55) discard;'} diffuseColor.rgb *= .35; }   // no dark lining sticking out behind a raised shoulder`);
        };
        m.customProgramCacheKey = () => 'cloth' + shorts + split;
      }
      if (p.name === 'hair') { this.hair(g, p.root, st.hair); continue; }
      const mesh = new THREE.SkinnedMesh(g, m);
      mesh.bind(this.skel, new THREE.Matrix4());
      mesh.frustumCulled = false; mesh.castShadow = p.name !== 'eyes'; mesh.receiveShadow = true;
      this.group.add(mesh);
    }
  }
  // a raised arm must not paint a hard dark stripe across the face: shadows fade out from the neck up
  softFace(s) {
    s.uniforms.uNeck = { value: new THREE.Vector2(this.J[this.i.Neck].y, this.J[this.i.Head].y) };
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nuniform vec2 uNeck; varying float vShade;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvShade = mix(1., .22, smoothstep(uNeck.x, uNeck.y, position.y));');
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vShade;')
      .replace('#include <shadowmap_pars_fragment>', '#include <shadowmap_pars_fragment>\n#define getShadow(a, b, k, c, d, e) getShadow(a, b, (k) * vShade, c, d, e)');
  }
  // short hair: a stack of thin shells, each one keeps only the strands that are long enough to reach it
  hair(g, root, tint) {
    const N = 9, col = tint ? new THREE.Color(tint) : new THREE.Color().setRGB(...root, THREE.SRGBColorSpace);
    for (let k = 0; k < N; k++) {
      const m = new THREE.MeshStandardMaterial({ color: col, roughness: .8, envMapIntensity: .5 }), h = { value: k / (N - 1) };
      m.onBeforeCompile = s => {
        this.softFace(s); s.uniforms.uK = h;
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float loose; attribute vec3 color; uniform float uK; varying vec3 vRoot; varying vec2 vCov;')
          .replace('#include <begin_vertex>', `#include <begin_vertex>
            vRoot = position; vCov = color.rg;
            transformed += loose * (objectNormal * uK + vec3(0., -.12, -.75) * uK * uK * color.g);`);
        s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
            uniform float uK; varying vec3 vRoot; varying vec2 vCov;
            float hh(vec3 p) { p = fract(p * .3183099 + .1); p *= 17.; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
            float vn(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3. - 2. * f);
              return mix(mix(mix(hh(i), hh(i + vec3(1, 0, 0)), f.x), mix(hh(i + vec3(0, 1, 0)), hh(i + vec3(1, 1, 0)), f.x), f.y),
                mix(mix(hh(i + vec3(0, 0, 1)), hh(i + vec3(1, 0, 1)), f.x), mix(hh(i + vec3(0, 1, 1)), hh(i + vec3(1, 1, 1)), f.x), f.y), f.z); }`)
          .replace('#include <map_fragment>', `#include <map_fragment>
            float st = vn(vRoot * vec3(330., 330., 150.) + 40.) * .62 + vn(vRoot * vec3(95., 120., 60.) + 9.) * .38;
            if (st < .16 + .52 * uK || vCov.x < .25 + .75 * vn(vRoot * 420. + 70.)) discard;
            diffuseColor.rgb *= (.35 + 1.0 * uK) * (.7 + .8 * vn(vRoot * vec3(260., 260., 40.) + 3.));`)
          .replace('#include <lights_fragment_end>', '#include <lights_fragment_end>\n            reflectedLight.directSpecular *= .2;');   // the back lights must not turn dark hair blond
      };
      m.customProgramCacheKey = () => 'hair';
      const mesh = new THREE.SkinnedMesh(g, m); mesh.bind(this.skel, new THREE.Matrix4()); mesh.frustumCulled = false; mesh.receiveShadow = true; mesh.castShadow = k === 4; if (k) mesh.layers.set(2); this.group.add(mesh);
    }
  }
  set visible(v) { this.group.visible = v; }
  get visible() { return this.group.visible; }
  fk() {
    for (let i = 0; i < this.names.length; i++) {
      // bone order in the file lists parents before children except the arms/legs groups, which is still valid
      const p = this.parent[i];
      if (p < 0) this.pos[i].copy(this.pose.r);
      else this.pos[i].copy(this.J[i]).sub(this.J[p]).applyQuaternion(this.pose.q[p]).add(this.pos[p]);
    }
  }
  set(pose) { this.pose = pose; this.fk(); return this; }
  p(n) { return this.pos[this.i[n]]; }
  q(n) { return this.pose.q[this.i[n]]; }
  shift(v) { this.pose.r.add(v); this.fk(); }
  bend(n, delta) { this.q(n).premultiply(delta); this.fk(); }
  // while a play is being recorded, remember what the hands were asked to do (see motion.js)
  note(c) {
    if (!this.log) return;
    this.free[c.s] ||= ['Shoulder', 'Arm', 'ForeArm', 'Hand'].map(b => this.q(c.s + b).clone());
    this.log.push(c);
  }
  arm(s, target, w = 1, pole = null) { if (w > 0) { this.note({ k: 'arm', s, target: target.clone(), w, pole: pole?.clone() }); this.reach(s, target, w, pole); } }
  aim(s, d, n, w = 1) { if (w > 0) { this.note({ k: 'aim', s, d: d.clone(), n: n.clone(), w }); this.face(s, d, n, w); } }
  // two-bone IK, wrist -> target
  reach(s, target, w = 1, pole = null) {
    const A = this.p(s + 'Arm').clone(), E = this.p(s + 'ForeArm').clone(), H = this.p(s + 'Hand').clone();
    const T = H.clone().lerp(target, w), l1 = A.distanceTo(E), l2 = E.distanceTo(H);
    // let the shoulder girdle follow far reaches
    const reach = T.clone().sub(A), over = reach.length() - (l1 + l2) * 0.93;
    if (over > 0) {
      const sh = this.p(s + 'Shoulder'), cur = A.clone().sub(sh).normalize(), want = T.clone().sub(sh).normalize();
      const d = Q().setFromUnitVectors(cur, want), a = Q().slerp(d, clamp(over * 2.5, 0, 0.38));
      this.q(s + 'Shoulder').premultiply(a); this.fk(); A.copy(this.p(s + 'Arm'));
      E.copy(this.p(s + 'ForeArm')); H.copy(this.p(s + 'Hand'));
    }
    const D = T.clone().sub(A), d = clamp(D.length(), 0.12, (l1 + l2) * 0.999); D.normalize();
    const ph = pole ? pole.clone() : E.clone().sub(A); ph.addScaledVector(D, -ph.dot(D));
    if (ph.lengthSq() < 1e-5) ph.set(s === 'Left' ? 1 : -1, -0.6, -0.3).addScaledVector(D, -ph.dot(D)); ph.normalize();
    const c = clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1), sn = Math.sqrt(1 - c * c);
    const nE = A.clone().addScaledVector(D, l1 * c).addScaledVector(ph, l1 * sn), nH = A.clone().addScaledVector(D, d);
    const r1 = Q().setFromUnitVectors(E.clone().sub(A).normalize(), nE.clone().sub(A).normalize());
    this.q(s + 'Arm').premultiply(r1); this.q(s + 'ForeArm').premultiply(r1); this.q(s + 'Hand').premultiply(r1); this.fk();
    const r2 = Q().setFromUnitVectors(this.p(s + 'Hand').clone().sub(this.p(s + 'ForeArm')).normalize(), nH.sub(nE).normalize());
    this.q(s + 'ForeArm').premultiply(r2); this.q(s + 'Hand').premultiply(r2); this.fk();
  }
  // fingers point along d, palm faces n
  face(s, d, n, w = 1) {
    const D = d.clone().normalize(), N = n.clone().addScaledVector(D, -n.dot(D)).normalize();
    const b = Q().setFromRotationMatrix(new THREE.Matrix4().makeBasis(D, N, D.clone().cross(N))).multiply(this.hand[s].basis.clone().invert());
    this.q(s + 'Hand').slerp(b, w);
  }
  // where a ball held in this hand would be
  palm(s, r = 0.125) {
    const h = this.hand[s], q = this.q(s + 'Hand');
    return this.p(s + 'Hand').clone().add(h.d.clone().multiplyScalar(0.115).addScaledVector(h.n, r + 0.012).applyQuaternion(q));
  }
  // put the hand on a ball: from = unit vector ball centre -> palm, d = finger direction
  hold(s, ball, from, d, w = 1) {
    if (w <= 0) return;
    this.note({ k: 'hold', s, ball: ball.clone(), from: from.clone(), d: d.clone(), w });
    this.grip(s, ball, from, d, w);
  }
  grip(s, ball, from, d, w) {
    const D = d.clone().addScaledVector(from, -d.dot(from)).normalize();
    this.reach(s, ball.clone().addScaledVector(from, 0.137).addScaledVector(D, -0.115), w);
    this.face(s, D, from.clone().negate(), w);
  }
  // ---- the arm as a real joint chain
  // where the wrist and the hand should be after all requests, and how far the elbow has to swing for a natural wrist
  reachFor(s, log) {
    for (const c of log) if (c.s === s) c.k === 'arm' ? this.reach(s, c.target, c.w, c.pole) : c.k === 'aim' ? this.face(s, c.d, c.n, c.w) : this.grip(s, c.ball, c.from, c.d, c.w);
    const g = { sh: this.q(s + 'Shoulder').clone(), H: this.p(s + 'Hand').clone(), hand: this.q(s + 'Hand').clone(),
      firm: Math.max(0, ...log.filter(c => c.s === s && c.k !== 'arm').map(c => c.w)) };  // firm: the hand has a job, otherwise it just follows the arm
    // the elbow and forearm stay outside his own trunk (an ellipse around the line from hips to neck)
    const hip = this.p('Hips').clone(), U = this.p('Neck').clone().sub(hip), L = U.length(); U.divideScalar(L);
    const X = this.p('LeftArm').clone().sub(this.p('RightArm')); X.addScaledVector(U, -X.dot(U)).normalize(); const Z = X.clone().cross(U);
    const inside = (A, E, H) => { let m = 0; for (const k of [-.45, -.25, 0, .2, .4, .6]) { const q = E.clone().lerp(k < 0 ? A : H, Math.abs(k)).sub(hip), u = q.dot(U) / L; if (u > -.05 && u < .95) m = Math.max(m, 1.12 - Math.hypot(q.dot(X) / .2, q.dot(Z) / .16)); } return m; };
    const cross = E => Math.max(0, .14 - E.clone().sub(hip).dot(X) * (s === 'Left' ? 1 : -1));   // an elbow stays on its own side, so it never has to swing back through the chest
    let best = [1e9, 0]; const cost = a => { const x = this.elbow(s, g, a), hid = inside(x.A, x.E, x.H), out = Math.max(0, -x.phi, x.phi - 3.05), sw = Math.max(0, x.swing - 1.15); return (out * out * 6 + sw * sw * 6) * g.firm + a * a * .5 + Math.max(0, x.E.y - x.A.y - .1) * .6 + (hid * hid * 12 + cross(x.E) ** 2 * 25) * Math.max(...log.filter(c => c.s === s).map(c => c.w)); };
    for (let a = -1.9; a <= 1.901; a += .1) { const c = cost(a); if (c < best[0]) best = [c, a]; }
    const a = best[1], c0 = cost(a - .1), c1 = best[0], c2 = cost(a + .1), k = c0 - 2 * c1 + c2;
    g.swivel = a + (k > 1e-6 ? clamp(.05 * (c0 - c2) / k, -.05, .05) : 0);
    return g;
  }
  // arm geometry for one elbow swing: phi = palm roll, 0 palm up (at a bent elbow), pi/2 thumb up, pi palm down
  elbow(s, g, a) {
    const A = this.p(s + 'Arm'), l1 = this.J[this.i[s + 'Arm']].distanceTo(this.J[this.i[s + 'ForeArm']]), l2 = this.J[this.i[s + 'ForeArm']].distanceTo(this.J[this.i[s + 'Hand']]);
    const D = g.H.clone().sub(A), d = clamp(D.length(), .16, (l1 + l2) * .995); D.normalize();
    // a relaxed elbow hangs down, a little out and back
    if (!g.pole) { const b = V(0, 0, 1).applyQuaternion(this.q('Spine1')); b.y = 0; b.normalize(); const out = V(b.z, 0, -b.x).multiplyScalar(s === 'Left' ? 1 : -1); g.pole = V(0, -1, 0).addScaledVector(out, .45).addScaledVector(b, D.y > .5 ? .45 : -.35); }
    const ph = g.pole.clone().addScaledVector(D, -g.pole.dot(D)).normalize().applyAxisAngle(D, a);
    const c = clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1), E = A.clone().addScaledVector(D, l1 * c).addScaledVector(ph, l1 * Math.sqrt(1 - c * c)), H = A.clone().addScaledVector(D, d);
    const u = E.clone().sub(A).normalize(), v = H.clone().sub(E).normalize(), perp = x => ph.clone().negate().addScaledVector(x, ph.dot(x)).normalize(), f = perp(v);
    const m = s === 'Left' ? v.clone().cross(f) : f.clone().cross(v), hd = this.hand[s], n = hd.n.clone().applyQuaternion(g.hand), D2 = hd.d.clone().applyQuaternion(g.hand);
    // roll of the hand once the wrist bend is taken away
    n.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(D2, v));
    let phi = Math.atan2(n.dot(m), n.dot(f)); if (phi < -Math.PI / 2) phi += 2 * Math.PI;
    return { A, E, H, u, v, f, fu: perp(u), m, phi, swing: D2.angleTo(v), D2 };
  }
  settle(s, g, a, w) {
    this.q(s + 'Shoulder').slerp(g.sh, w); this.fk();
    const x = this.elbow(s, g, a), J = b => this.J[this.i[s + b]], u0 = J('ForeArm').clone().sub(J('Arm')).normalize(), w0 = J('Hand').clone().sub(J('ForeArm')).normalize(), k0 = u0.dot(w0);
    // the model rests with bent elbows, which gives the plane they bend in
    const R0 = b => b === 'Arm' ? [u0, w0.clone().addScaledVector(u0, -k0).normalize()] : [w0, u0.clone().negate().addScaledVector(w0, k0).normalize()];
    const turn = (v0, f0, v, f) => { const B = (p, q) => new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(p, q, p.clone().cross(q))); return B(v, f).multiply(B(v0, f0).invert()); };
    // a hand with nothing to do hangs in the middle of its range, thumb forward
    const phi = mix(1.6, clamp(x.phi, -.05, 3.2), ss(0, .6, g.firm)), hand = g.hand.clone();
    const side = x.f.clone().cross(x.m).dot(x.v) > 0 ? 1 : -1;
    hand.premultiply(new THREE.Quaternion().setFromAxisAngle(x.v, (phi - x.phi) * side));
    const fd = this.hand[s].d.clone().applyQuaternion(hand), sw = fd.angleTo(x.v), lim = mix(.12, 1.35, ss(0, .6, g.firm));
    if (sw > lim) hand.premultiply(new THREE.Quaternion().slerp(new THREE.Quaternion().setFromUnitVectors(fd, x.v), 1 - lim / sw));
    // the skin of the forearm shares the roll with the wrist
    const [v0, f0] = R0('ForeArm'), m0 = s === 'Left' ? v0.clone().cross(f0) : f0.clone().cross(v0), n0 = this.hand[s].n;
    const phi0 = Math.atan2(n0.dot(m0), n0.dot(f0)), fore = turn(v0, f0, x.v, x.f).premultiply(new THREE.Quaternion().setFromAxisAngle(x.v, .55 * (phi - phi0) * side));
    this.q(s + 'Arm').slerp(turn(...R0('Arm'), x.u, x.fu), w); this.q(s + 'ForeArm').slerp(fore, w); this.q(s + 'Hand').slerp(hand, w); this.fk();
  }
  // move a foot by off, the knee follows
  leg(s, off) {
    const A = this.p(s + 'UpLeg').clone(), K = this.p(s + 'Leg').clone(), F = this.p(s + 'Foot').clone(), l1 = A.distanceTo(K), l2 = K.distanceTo(F);
    const D = F.clone().add(off).sub(A), d = clamp(D.length(), .2, (l1 + l2) * .998); D.normalize();
    const ph = K.clone().sub(A).addScaledVector(V(0, 0, 1).applyQuaternion(this.q('Hips')), .04); ph.addScaledVector(D, -ph.dot(D)).normalize();
    const c = clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1), k = A.clone().addScaledVector(D, l1 * c).addScaledVector(ph, l1 * Math.sqrt(1 - c * c));
    this.q(s + 'UpLeg').premultiply(new THREE.Quaternion().setFromUnitVectors(K.sub(A).normalize(), k.clone().sub(A).normalize())); this.fk();
    this.q(s + 'Leg').premultiply(new THREE.Quaternion().setFromUnitVectors(this.p(s + 'Foot').clone().sub(this.p(s + 'Leg')).normalize(), A.addScaledVector(D, d).sub(k).normalize())); this.fk();
  }
  look(target, w = 0.7) {
    const h = this.p('Head'), want = target.clone().sub(h).normalize(), cur = V(0, 0, 1).applyQuaternion(this.q('Head'));
    const d = Q().setFromUnitVectors(cur, want), a = 2 * Math.acos(clamp(Math.abs(d.w))), lim = 1.0;
    const r = Q().slerp(d, w * (a > lim ? lim / a : 1));
    this.q('Head').premultiply(r); this.q('Neck').premultiply(Q().slerp(r, 0.4)); this.fk();
  }
  commit(vel) {
    this.names.forEach((_, i) => { this.bones[i].position.copy(this.pos[i]); this.bones[i].quaternion.copy(this.pose.q[i]); });
    if (vel) this.sway.value.set(clamp(-vel.x * 0.02, -.07, .07), clamp(-vel.y * 0.028, -.05, .08), clamp(-vel.z * 0.016, -.07, .07));
  }
}
