// The arena: court, hoop with a moving net, crowd, screens and lights. Rim centre = (0, 3.05, 0); play goes towards +Z.
import * as THREE from './three.module.js';
import { V, clamp, ss, mix } from './player.js';

let seed = 1;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; };
const tex = c => { const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
export const RIM_R = 0.2286, BASE = 1.6; // baseline z

function courtTexture(col, floorText, centre) {
  // 1 px = 1 cm, x: -8.4..8.4, z: -28..3.2
  const S = 110, X0 = 8.6, Z0 = 28.5, Wm = 17.2, Hm = 32;
  const [c, g] = canvas(Wm * S, Hm * S);
  const X = x => (x + X0) * S, Z = z => (z + Z0) * S;
  g.fillStyle = '#c98d4f'; g.fillRect(0, 0, c.width, c.height);
  seed = 3;
  const pw = 0.085 * S;
  for (let i = 0; i * pw < c.width; i++) {
    let y = -rnd() * 150;
    while (y < c.height) {
      const l = 110 + rnd() * 190, k = rnd();
      g.fillStyle = `hsl(${28 + k * 6},${50 + rnd() * 10}%,${51 + rnd() * 11}%)`; g.fillRect(i * pw, y, pw - 0.8, l - 0.8);
      g.fillStyle = 'rgba(90,45,10,.07)'; for (let q = 0; q < 3; q++) g.fillRect(i * pw + rnd() * pw, y, 1, l);
      y += l;
    }
  }
  const key = (d) => {
    const z = d > 0 ? 1 : -1, base = d > 0 ? BASE : BASE - 28.65;
    g.save(); g.globalAlpha = 0.9; g.fillStyle = col; g.fillRect(X(-2.44), Math.min(Z(base), Z(base - z * 5.79)), 4.88 * S, 5.79 * S); g.restore();
    g.strokeStyle = '#fff'; g.lineWidth = 5.5; g.strokeRect(X(-2.44), Math.min(Z(base), Z(base - z * 5.79)), 4.88 * S, 5.79 * S);
    g.beginPath(); g.arc(X(0), Z(base - z * 5.79), 1.83 * S, 0, 7); g.stroke();
    const rz = base - z * 1.6; g.beginPath(); g.arc(X(0), Z(rz), 1.22 * S, z > 0 ? Math.PI : 0, z > 0 ? 2 * Math.PI : Math.PI); g.stroke();
    // three-point line
    const a = Math.acos(6.71 / 7.24); g.beginPath();
    if (z > 0) { g.moveTo(X(-6.71), Z(base)); g.lineTo(X(-6.71), Z(rz - 2.72)); g.arc(X(0), Z(rz), 7.24 * S, Math.PI + a, 2 * Math.PI - a); g.lineTo(X(6.71), Z(base)); }
    else { g.moveTo(X(6.71), Z(base)); g.lineTo(X(6.71), Z(rz + 2.72)); g.arc(X(0), Z(rz), 7.24 * S, a, Math.PI - a); g.lineTo(X(-6.71), Z(base)); }
    g.stroke();
    for (const s of [-1, 1]) for (const m of [2.1, 2.45, 3.3, 4.15]) { g.fillStyle = '#fff'; g.fillRect(X(s * 2.44) + (s > 0 ? 0 : -14), Z(base - z * m) - 3, 14, 6); }
  };
  // apron
  g.fillStyle = '#17181f'; g.fillRect(0, 0, X(-7.62), c.height); g.fillRect(X(7.62), 0, c.width, c.height);
  g.fillRect(0, Z(BASE), c.width, c.height); g.fillRect(0, 0, c.width, Z(BASE - 28.65));
  key(1); key(-1);
  g.strokeStyle = '#fff'; g.lineWidth = 5.5; g.strokeRect(X(-7.62), Z(BASE - 28.65), 15.24 * S, 28.65 * S);
  const mid = BASE - 14.325; g.beginPath(); g.moveTo(X(-7.62), Z(mid)); g.lineTo(X(7.62), Z(mid)); g.stroke();
  g.save(); g.globalAlpha = .9; g.fillStyle = col; g.beginPath(); g.arc(X(0), Z(mid), 1.83 * S, 0, 7); g.fill(); g.restore();
  g.beginPath(); g.arc(X(0), Z(mid), 1.83 * S, 0, 7); g.stroke();
  g.save(); g.translate(X(0), Z(mid)); g.fillStyle = '#fff'; g.font = '900 230px Heebo'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(centre, 0, 14); g.restore();
  g.save(); g.fillStyle = 'rgba(255,255,255,.85)'; g.font = '900 78px Heebo'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.translate(X(0), Z(BASE + 0.75)); g.rotate(Math.PI); g.fillText(floorText, 0, 0); g.restore();
  return { t: tex(c), Wm, Hm, cz: -Z0 + Hm / 2 };
}

export class Arena {
  constructor(scene, renderer, theme, k) {
    this.k = k;
    this.scene = scene; this.renderer = renderer; this.time = { value: 0 }; this.hype = { value: 0.3 };
    scene.background = new THREE.Color('#05060c'); scene.fog = new THREE.Fog('#070914', 16, 58);
    this.floor(theme); this.hoop(theme); this.ball(); this.crowd(theme); this.screens(theme); this.lights(theme);
    // everything that is only backdrop lives on layer 1
    const keep = new Set([this.floorMesh, this.ballM]); this.hoopG.traverse(o => keep.add(o));
    scene.traverse(o => { if ((o.isMesh || o.isPoints) && !keep.has(o)) o.layers.set(1); if (o.isLight) o.layers.enableAll(); });
    this.dark = scene.background; this.bg = new THREE.WebGLRenderTarget(252, 448, { samples: 4 });
    this.bg.texture.minFilter = this.bg.texture.magFilter = THREE.LinearFilter;
  }
  jumboLayer(sharp) { this.jumboM.color.setScalar(sharp ? 1 : .13); this.jumboG.traverse(o => o.layers.set(sharp ? 0 : 1)); }
  floor(theme) {
    const { t, Wm, Hm, cz } = courtTexture(theme.paint, theme.floorText || theme.who, theme.centre || theme.number);
    this.rt = new THREE.WebGLRenderTarget(270, 480, { samples: 0 });
    this.rt.texture.minFilter = this.rt.texture.magFilter = THREE.LinearFilter;
    const m = new THREE.MeshLambertMaterial({ map: t });
    const u = { value: this.rt.texture };
    m.onBeforeCompile = s => {
      s.uniforms.uRef = u;
      s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uRef;')
        .replace('#include <opaque_fragment>', `
          vec2 suv = gl_FragCoord.xy / vec2(${(1080 * this.k).toFixed(1)}, ${(1920 * this.k).toFixed(1)});
          vec3 rf = vec3(0.); for (int i = 0; i < 5; i++) { float k = float(i) - 2.; rf += texture2D(uRef, suv + vec2(k * .0035, abs(k) * .0045)).rgb; }
          rf /= 5.;
          vec3 ld = normalize(vViewPosition); float fr = pow(1. - clamp(dot(ld, normal), 0., 1.), 3.);
          outgoingLight += rf * (0.13 + 0.62 * fr);
          #include <opaque_fragment>`);
    };
    const f = new THREE.Mesh(new THREE.PlaneGeometry(Wm, Hm), m);
    f.rotation.x = -Math.PI / 2; f.position.z = cz; f.receiveShadow = true; this.scene.add(f); this.floorMesh = f;
    const g = new THREE.Mesh(new THREE.PlaneGeometry(120, 120), new THREE.MeshBasicMaterial({ color: '#07080e' }));
    g.rotation.x = -Math.PI / 2; g.position.y = -0.02; this.scene.add(g); this.ground = g;
  }
  // glossy floor: draw the scene upside down through y=0, same camera, small and soft
  reflect(cam) {
    const r = this.renderer, sc = this.scene;
    this.floorMesh.visible = this.ground.visible = false; this.key.castShadow = false;
    sc.scale.y = -1; sc.updateMatrixWorld(true);
    cam.layers.enable(1); r.setRenderTarget(this.rt); r.clear(); r.render(sc, cam); r.setRenderTarget(null);
    sc.scale.y = 1; sc.updateMatrixWorld(true); this.key.castShadow = true;
    this.floorMesh.visible = this.ground.visible = true;
  }
  hoop(theme) {
    const g = new THREE.Group(); this.scene.add(g); this.hoopG = g;
    const [c, x] = canvas(1024, 600);
    x.fillStyle = 'rgba(190,215,235,.13)'; x.fillRect(0, 0, 1024, 600);
    x.strokeStyle = '#fff'; x.lineWidth = 26; x.strokeRect(13, 13, 998, 574); x.lineWidth = 17; x.strokeRect(512 - 170, 210, 340, 255);
    const glass = new THREE.Mesh(new THREE.BoxGeometry(1.83, 1.07, 0.03), new THREE.MeshStandardMaterial({ map: tex(c), transparent: true, roughness: .05, metalness: .1, side: THREE.DoubleSide, depthWrite: false }));
    glass.position.set(0, 2.9 + 1.07 / 2, 0.39); g.add(glass); this.glass = glass;
    const pad = new THREE.MeshStandardMaterial({ color: theme.home || theme.jersey, roughness: .6 }), dark = new THREE.MeshStandardMaterial({ color: '#14151b', roughness: .5 });
    const box = (w, h, d, X, Y, Z, m, rx = 0) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(X, Y, Z); b.rotation.x = rx; b.castShadow = true; g.add(b); return b; };
    box(1.9, .07, .07, 0, 2.88, .4, pad); box(.07, .3, .07, -.93, 3.0, .4, pad); box(.07, .3, .07, .93, 3.0, .4, pad);
    // red LED strip that lights on a score
    this.led = new THREE.MeshBasicMaterial({ color: '#200' });
    for (const [w, h, X, Y] of [[1.8, .025, 0, 3.965], [.025, 1.05, -.905, 3.43], [.025, 1.05, .905, 3.43]]) { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, .02), this.led); b.position.set(X, Y, .37); g.add(b); }
    box(.16, .2, 2.4, 0, 3.15, 1.65, dark, .25); box(.34, 2.5, .34, 0, 1.45, 2.95, pad); box(1.1, .5, 1.6, 0, .25, 3.3, dark);
    const orange = new THREE.MeshStandardMaterial({ color: '#ff4a12', roughness: .35, metalness: .3 });
    this.rim = new THREE.Group(); g.add(this.rim);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(RIM_R + .009, .0105, 10, 44), orange); ring.rotation.x = Math.PI / 2; ring.castShadow = true; this.rim.add(ring);
    const br = new THREE.Mesh(new THREE.BoxGeometry(.16, .05, .16), orange); br.position.set(0, -.03, .3); this.rim.add(br);
    this.rim.position.set(0, 3.05, 0);
    // net
    const [n, y] = canvas(512, 256); y.strokeStyle = '#fff'; y.lineWidth = 7; const N = 12, R = 5;
    for (let i = -R; i < N + R; i++) { y.beginPath(); y.moveTo(i * 512 / N, 0); y.lineTo((i + R / 2 + .5) * 512 / N, 256); y.moveTo(i * 512 / N, 0); y.lineTo((i - R / 2 - .5) * 512 / N, 256); y.stroke(); }
    y.lineWidth = 10; y.beginPath(); y.moveTo(0, 252); y.lineTo(512, 252); y.stroke();
    const nt = tex(n); nt.wrapS = THREE.RepeatWrapping;
    this.netGeo = new THREE.CylinderGeometry(RIM_R, .15, .43, 36, 12, true); this.net0 = this.netGeo.attributes.position.array.slice();
    this.netM = new THREE.Mesh(this.netGeo, new THREE.MeshStandardMaterial({ map: nt, alphaTest: .35, transparent: false, side: THREE.DoubleSide, roughness: .9, emissive: '#666', emissiveMap: nt }));
    this.netM.position.set(0, 3.05 - .215, 0); g.add(this.netM); this.netM.frustumCulled = false;
  }
  // since: seconds since the ball entered the net (or null), ballY: height of the ball
  net(since, by, rimBend = 0) {
    const a = this.netGeo.attributes.position, o = this.net0;
    const s = since == null || since < 0 ? 0 : Math.exp(-since * 2.6), w = since == null ? 0 : since;
    for (let i = 0; i < a.count; i++) {
      const X = o[i * 3], Y = o[i * 3 + 1], Zz = o[i * 3 + 2], d = .5 - Y / .43; // 0 top, 1 bottom
      let r = 1, dy = 0, dx = 0;
      if (since != null && since >= 0) {
        const yb = (by - (3.05 - .215)); const near = Math.exp(-(((Y - yb) / .1) ** 2));
        r += near * .28 * (by < 3.12 && by > 2.5 ? 1 : 0);
        dy = d * d * s * .2 * Math.sin(w * 15) * (w > .12 ? 1 : w / .12); r += -d * s * .35 * Math.sin(w * 15 + .6);
        dx = d * d * s * .07 * Math.sin(w * 9);
      }
      a.setXYZ(i, X * r + dx, Y + dy, Zz * r + Math.sin(this.time.value * 1.3 + X * 4) * .004 * d);
    }
    a.needsUpdate = true; this.netGeo.computeVertexNormals();
    this.rim.rotation.x = rimBend; this.netM.rotation.x = rimBend * .7;
  }
  ball() {
    const [c, g] = canvas(1024, 512); g.fillStyle = '#c9601f'; g.fillRect(0, 0, 1024, 512); seed = 9;
    for (let i = 0; i < 26000; i++) { g.fillStyle = i % 2 ? 'rgba(60,20,0,.22)' : 'rgba(255,190,120,.16)'; g.fillRect(rnd() * 1024, rnd() * 512, 2, 2); }
    g.strokeStyle = '#1a0f0a'; g.lineWidth = 9; g.beginPath(); g.moveTo(0, 256); g.lineTo(1024, 256); for (const x of [0, 512, 1024]) { g.moveTo(x, 0); g.lineTo(x, 512); } g.stroke();
    for (const cx of [256, 768]) { g.beginPath(); for (let k = 0; k <= 60; k++) { const a = k / 60 * 6.283; g.lineTo(cx + Math.cos(a) * 150, 256 + Math.sin(a) * 150); } g.stroke(); }
    this.ballM = new THREE.Mesh(new THREE.SphereGeometry(.12, 40, 28), new THREE.MeshStandardMaterial({ map: tex(c), roughness: .62 }));
    this.ballM.castShadow = true; this.scene.add(this.ballM);
  }
  crowd(theme) {
    // low-poly fans: body + head + raised arms, all animated in the vertex shader
    const parts = [];
    const add = (g, kind) => { const n = g.attributes.position.count; g.setAttribute('kind', new THREE.BufferAttribute(new Float32Array(n).fill(kind), 1)); parts.push(g); };
    const b = new THREE.CapsuleGeometry(.2, .3, 3, 7); b.scale(1.05, 1, .7); b.translate(0, .42, 0); add(b, 0);
    const h = new THREE.SphereGeometry(.115, 8, 6); h.scale(.92, 1.15, 1); h.translate(0, .92, 0); add(h, 1);
    const hr = new THREE.SphereGeometry(.125, 8, 4, 0, 6.3, 0, 1.5); hr.translate(0, .955, .015); add(hr, 3);
    for (const s of [-1, 1]) { const a = new THREE.CylinderGeometry(.045, .055, .5, 5); a.translate(0, .25, 0); a.rotateZ(-s * .32); a.translate(s * .2, .62, -.03); add(a, 2); const f = new THREE.SphereGeometry(.055, 5, 4); f.translate(s * .37, 1.14, -.03); add(f, 2.5); }
    const tot = parts.reduce((s, g) => s + g.attributes.position.count, 0), geo = new THREE.BufferGeometry();
    for (const [k, n] of [['position', 3], ['normal', 3], ['kind', 1]]) { const a = new Float32Array(tot * n); let o = 0; for (const g of parts) { a.set(g.attributes[k].array, o); o += g.attributes[k].array.length; } geo.setAttribute(k, new THREE.BufferAttribute(a, n)); }
    const index = []; let base = 0; for (const g of parts) { for (const i of g.index.array) index.push(i + base); base += g.attributes.position.count; } geo.setIndex(index);
    const seats = []; seed = 77;
    const stand = (fn, rows, cols) => { for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) if (rnd() > .05) seats.push(fn(r, c)); };
    stand((r, c) => [(c - 23) * .56 + (r % 2) * .28, r * .42 + .1 + (r > 9 ? 1.5 : 0), 5.4 + r * .8 + (r > 9 ? 1 : 0), Math.PI], 19, 47);       // behind the basket
    for (const s of [-1, 1]) stand((r, c) => [s * (10.2 + r * .8), r * .42 + .1 + (r > 9 ? 1.5 : 0), 5 - c * .56 - (r % 2) * .28, s > 0 ? -Math.PI / 2 : Math.PI / 2], 17, 66);
    stand((r, c) => [(c - 23) * .56, r * .42 + .1, -31 - r * .8, 0], 13, 47);
    const m = new THREE.MeshBasicMaterial();
    m.onBeforeCompile = s => {
      s.uniforms.uT = this.time; s.uniforms.uH = this.hype;
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float kind; attribute vec4 fan; uniform float uT, uH; varying vec3 vC; vec3 pal(float h){ return h<.45? vec3(' + theme.crowd1 + '): h<.62? vec3(.75) : h<.78? vec3(.04): h<.9? vec3(.05,.1,.28): vec3(.5,.33,.12); }')
        .replace('#include <begin_vertex>', `vec3 transformed = position;
          float ph = fan.x * 6.283, ex = clamp(uH * 1.5 - fan.y * .7, 0., 1.);
          float up = step(1.5, kind) * step(kind, 2.8);
          if (up > .5) { float r = smoothstep(.15, .5, ex); transformed.y = mix(.62 - (transformed.y - .62) * .75, transformed.y + sin(uT * 9. + ph) * .05, r); transformed.x *= mix(1., 1. + .1 * sin(uT * 8. + ph), r); }
          transformed.y += ex * (.16 + .15 * abs(sin(uT * (7. + fan.y * 2.) + ph))) ;
          transformed.x += sin(uT * 1.1 + ph) * .03 * transformed.y;
          vC = kind < .5 ? pal(fan.z) : kind > 2.8 ? vec3(.02 + .1 * fan.w * fan.w) : kind > 1.9 && kind < 2.2 ? pal(fan.z) * .9 : mix(vec3(.62,.38,.26), vec3(.2,.1,.06), fan.w);
          vec3 wp = (instanceMatrix * vec4(position, 1.)).xyz, wn = normalize(mat3(instanceMatrix) * normal);
          float court = exp(-max(0., length(wp.xz - vec2(0., -6.)) - 9.) * .085);
          vC *= (.10 + .55 * max(0., dot(wn, normalize(vec3(-wp.x, 5., -6. - wp.z)))) + .22 * max(0., wn.y)) * court * (.75 + .4 * fan.w); vC += vec3(.012,.016,.035) * (1. + wn.y);`);
      s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vC;').replace('#include <color_fragment>', 'diffuseColor.rgb = vC;');
    };
    // seats are grouped in blocks, so the ones outside the picture are not drawn at all
    const blocks = new Map(), o = new THREE.Object3D();
    seats.forEach(([x, y, z, ry]) => {
      o.position.set(x, y, z); o.rotation.y = ry; o.scale.setScalar(.92 + rnd() * .16); o.updateMatrix();
      const key = [ry, Math.floor(x / 4), Math.floor(z / 4)].join(); if (!blocks.has(key)) blocks.set(key, { mats: [], fan: [] });
      const b = blocks.get(key); b.mats.push(o.matrix.clone()); b.fan.push(rnd(), rnd(), rnd(), rnd());
    });
    for (const { mats, fan } of blocks.values()) {
      const g = new THREE.BufferGeometry(); for (const k of ['position', 'normal', 'kind']) g.setAttribute(k, geo.attributes[k]); g.setIndex(geo.index);
      g.setAttribute('fan', new THREE.InstancedBufferAttribute(new Float32Array(fan), 4));
      const im = new THREE.InstancedMesh(g, m, mats.length); mats.forEach((q, i) => im.setMatrixAt(i, q));
      im.computeBoundingSphere(); im.boundingSphere.radius += .6; this.scene.add(im);   // room for jumping and raised arms
    }
    const step = new THREE.MeshBasicMaterial({ color: '#07080f' });
    const st = (w, d, x, z, r) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, .42, d), step); b.position.set(x, r * .42 - .1 + (r > 9 ? 1.5 : 0), z); this.scene.add(b); };
    for (let r = 0; r < 19; r++) st(30, .8, 0, 5.45 + r * .8 + (r > 9 ? 1 : 0), r);
    for (let r = 0; r < 17; r++) for (const s of [-1, 1]) st(.8, 40, s * (10.25 + r * .8), -13, r);
    const sky = new THREE.Mesh(new THREE.SphereGeometry(70, 24, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false,
      vertexShader: 'varying vec3 p; void main(){p=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: `varying vec3 p; float h(vec2 a){return fract(sin(dot(a,vec2(12.9,78.2)))*43758.5);} void main(){ vec3 d=normalize(p); float y=d.y;
        vec3 c=mix(vec3(.011,.014,.034),vec3(.002,.0025,.007),smoothstep(.1,.75,y));
        vec2 g=vec2(atan(d.x,d.z)*90.,y*120.); vec2 f=fract(g)-.5; float r=h(floor(g)); float band=smoothstep(.12,.2,y)*smoothstep(.52,.42,y);
        c+=band*smoothstep(.45,.1,length(f))*vec3(.02,.018,.026)*r*r; c+=band*step(.993,r)*smoothstep(.2,0.,length(f))*vec3(.5,.6,.8);
        gl_FragColor=vec4(c,1.);}` }));
    sky.position.z = -10; this.scene.add(sky);
    const truss = new THREE.MeshBasicMaterial({ color: '#161a28' });
    for (const z of [9, 2, -8, -18]) { for (const y of [12.6, 13.3]) { const b = new THREE.Mesh(new THREE.BoxGeometry(34, .1, .1), truss); b.position.set(0, y, z); this.scene.add(b); }
      for (let i = -16; i < 16; i++) { const b = new THREE.Mesh(new THREE.BoxGeometry(.06, 1.2, .06), truss); b.position.set(i + .5, 12.95, z); b.rotation.z = i % 2 ? .9 : -.9; this.scene.add(b); } }
    // phone lights / camera flashes
    const n = 260, p = new Float32Array(n * 3), q = new Float32Array(n);
    for (let i = 0; i < n; i++) { const s = seats[Math.floor(rnd() * seats.length)]; p.set([s[0], s[1] + 1.15, s[2]], i * 3); q[i] = rnd(); }
    const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.BufferAttribute(p, 3)); pg.setAttribute('ph', new THREE.BufferAttribute(q, 1));
    const pm = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uT: this.time, uH: this.hype },
      vertexShader: 'attribute float ph; uniform float uT,uH; varying float a; void main(){ vec4 m=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*m; float k=fract(uT*(.5+ph)+ph*17.); a=smoothstep(.07,0.,k)*step(1.-uH*1.1,fract(ph*91.))+.12*step(.7,fract(ph*37.)); gl_PointSize=(k<.07?300.:90.)/-m.z; }',
      fragmentShader: 'varying float a; void main(){ float d=length(gl_PointCoord-.5); gl_FragColor=vec4(vec3(.85,.92,1.),1.)*a*smoothstep(.5,0.,d)*smoothstep(.5,0.,d); }' });
    const pts = new THREE.Points(pg, pm); pts.frustumCulled = false; this.scene.add(pts);
  }
  screens(theme) {
    // LED ribbon around the court
    const [c, g] = canvas(4096, 128); this.rib = { c, g, t: tex(c) }; this.rib.t.wrapS = THREE.RepeatWrapping;
    g.fillStyle = theme.home || theme.jersey; g.fillRect(0, 0, 4096, 128); g.fillStyle = '#fff'; g.font = '900 92px Heebo'; g.textBaseline = 'middle';
    const words = theme.ribbon || [theme.who, theme.number]; const wide = words.map(w => g.measureText(w).width), sum = wide.reduce((a, b) => a + b, 0), rounds = Math.max(1, Math.round(4096 / (sum + 130 * words.length))), gap = (4096 / rounds - sum) / words.length;   // whole rounds only, so the strip closes without a cut word
    for (let r = 0, x = gap / 2; r < rounds; r++) words.forEach((w, i) => { g.fillText(w, x, 68); x += wide[i] + gap; });
    const mk = (w, h, px, py, pz, ry, rep) => { const t = this.rib.t.clone(); t.repeat.set(rep, 1); t.needsUpdate = true; const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: t, color: '#bbb' })); m.position.set(px, py, pz); m.rotation.y = ry; this.scene.add(m); (this.ribbons ||= []).push(t); };
    mk(26, .75, 0, .42, 4.85, Math.PI, 1.1); for (const s of [-1, 1]) mk(36, .75, s * 9.65, .42, -12.5, -s * Math.PI / 2, 1.5);
    mk(30, .7, 0, 5.0, 13.4, Math.PI, 1.2); for (const s of [-1, 1]) mk(40, .7, s * 18.2, 5.0, -13, -s * Math.PI / 2, 1.6);
    // jumbotron
    const [jc, jg] = canvas(1024, 640); this.jumbo = { c: jc, g: jg, t: tex(jc) };
    const jm = this.jumboM = new THREE.MeshBasicMaterial({ map: this.jumbo.t }), G = new THREE.Group(); G.position.set(0, 9.2, -12.7); this.scene.add(G); this.jumboG = G;
    const frame = new THREE.Mesh(new THREE.BoxGeometry(6.6, 4.2, 6.6), new THREE.MeshStandardMaterial({ color: '#0c0d13', roughness: .5 })); G.add(frame);
    for (let i = 0; i < 4; i++) { const p = new THREE.Mesh(new THREE.PlaneGeometry(6.2, 3.87), jm); const a = i * Math.PI / 2; p.position.set(Math.sin(a) * 3.32, 0, Math.cos(a) * 3.32); p.rotation.y = a; G.add(p); }
  }
  drawJumbo(fn) { fn(this.jumbo.g, 1024, 640); this.jumbo.t.needsUpdate = true; }
  lights(theme) {
    const s = this.scene;
    s.add(new THREE.HemisphereLight('#cfdcff', '#8a5a34', 1.15));
    const k = this.key = new THREE.SpotLight('#fff1dc', 330, 40, .5, .7, 1.7); k.position.set(-4.5, 11.5, -7); k.castShadow = true;
    k.shadow.mapSize.set(2048, 2048); k.shadow.camera.near = 4; k.shadow.camera.far = 24; k.shadow.bias = -.0004; k.shadow.normalBias = .02; k.shadow.radius = 3; s.add(k, k.target);
    const a = this.rimA = new THREE.DirectionalLight(theme.rimA, 2.6); a.position.set(6, 5, 7); s.add(a, a.target);
    const b = this.rimB = new THREE.DirectionalLight('#7fb0ff', 1.8); b.position.set(-7, 4, 6); s.add(b, b.target);
    // light shafts
    const mat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uT: this.time },
      vertexShader: 'varying vec2 u; varying vec3 n,v; void main(){u=uv; vec4 m=modelViewMatrix*vec4(position,1.); v=normalize(-m.xyz); n=normalize(normalMatrix*normal); gl_Position=projectionMatrix*m;}',
      fragmentShader: 'varying vec2 u; varying vec3 n,v; void main(){ float e=pow(abs(dot(n,v)),2.5); gl_FragColor=vec4(vec3(.75,.85,1.)*e*pow(u.y,2.2)*.085,1.);}' });
    this.shafts = [];
    for (const [x, z, tx, tz] of [[-9, 6, -2, -2], [9, 6, 2, -2], [-11, -8, -1, -6], [11, -8, 1, -6]]) {
      const g = new THREE.CylinderGeometry(.18, 1.7, 13, 20, 1, true); g.translate(0, -6.5, 0);
      const m = new THREE.Mesh(g, mat); m.position.set(x, 12.5, z); m.lookAt(tx, 0, tz); m.rotateX(-Math.PI / 2); s.add(m); this.shafts.push(m);
      const l = new THREE.Mesh(new THREE.SphereGeometry(.2, 10, 8), new THREE.MeshBasicMaterial({ color: '#fff', fog: false })); l.position.copy(m.position); s.add(l);
    }
  }
  // key light and shadow follow the action
  focus(p, cam) {
const d = cam.position.clone().sub(p).setY(0).normalize(), k = this.key; // key light 50 degrees off the lens
    k.position.set(p.x + (d.x * .64 - d.z * .77) * 7.5, 8.2, p.z + (d.z * .64 + d.x * .77) * 6.5); k.target.position.set(p.x, 1.3, p.z); k.angle = .4; k.intensity = 285;
    this.rimA.position.copy(p).add(V(-d.x * 6 + d.z * 5, 5, -d.z * 6 - d.x * 5)); this.rimA.target.position.copy(p).setY(1.2);
    this.rimB.position.copy(p).add(V(-d.x * 6 - d.z * 6, 4, -d.z * 6 + d.x * 6)); this.rimB.target.position.copy(p).setY(1.2);
  }
}
