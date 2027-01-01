"""Offline tool: turn the CC0 MakeHuman base mesh into our own dressed, skinned basketball player.

    python tools/build_player.py <makehuman checkout>/makehuman/data engine/assets

Writes hero.bin/json and rival.bin/json. Needs scikit-image. The daily pipeline only reads those files; run this
again only to change the look of the players. Units: metres, Y up, facing +Z.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix, diags

BONES = ["Hips", "LowerBack", "Spine", "Spine1", "Neck", "Head",
         "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand", "RightShoulder", "RightArm", "RightForeArm", "RightHand",
         "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase", "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
B = {n: i for i, n in enumerate(BONES)}
HEAD_OF = {"Hips": "root", "LowerBack": "spine04", "Spine": "spine03", "Spine1": "spine02", "Neck": "neck01", "Head": "head"}
for s, S in (("L", "Left"), ("R", "Right")):
    HEAD_OF |= {f"{S}Shoulder": f"clavicle.{s}", f"{S}Arm": f"upperarm01.{s}", f"{S}ForeArm": f"lowerarm01.{s}",
                f"{S}Hand": f"wrist.{s}", f"{S}UpLeg": f"upperleg01.{s}", f"{S}Leg": f"lowerleg01.{s}",
                f"{S}Foot": f"foot.{s}", f"{S}ToeBase": f"toe1-1.{s}"}


HEM, FLARE = 0.12, 0.046   # the shorts end this far above the knee and stand this far off the leg: longer or wider, two legs side by side read as a skirt


def bone_for(name: str) -> int:
    base, _, side = name.partition(".")
    S = {"L": "Left", "R": "Right"}.get(side, "")
    for pre, tgt in (("clavicle", "Shoulder"), ("shoulder", "Shoulder"), ("upperarm", "Arm"), ("lowerarm", "ForeArm"),
                     ("wrist", "Hand"), ("metacarpal", "Hand"), ("finger", "Hand"), ("upperleg", "UpLeg"),
                     ("lowerleg", "Leg"), ("foot", "Foot"), ("toe", "ToeBase")):
        if base.startswith(pre):
            return B[S + tgt]
    if base in ("root", "pelvis", "spine05"):
        return B["Hips"]
    if base == "spine04":
        return B["LowerBack"]
    if base == "spine03":
        return B["Spine"]
    if base in ("spine02", "spine01", "breast"):
        return B["Spine1"]
    if base.startswith("neck"):
        return B["Neck"]
    return B["Head"]


def load_obj(path: Path):
    V, faces, group = [], {}, ""
    for line in path.read_text().splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            V.append([float(x) for x in w[1:4]])
        elif w[0] == "g":
            group = w[1]
        elif w[0] == "f":
            idx = [int(x.split("/")[0]) - 1 for x in w[1:]]
            for k in range(1, len(idx) - 1):
                faces.setdefault(group, []).append((idx[0], idx[k], idx[k + 1]))
    return np.array(V), {k: np.array(v) for k, v in faces.items()}


def apply(V, path: Path, w: float):
    for line in path.read_text().splitlines():
        p = line.split()
        if len(p) == 4 and not line.startswith("#"):
            V[int(p[0])] += w * np.array([float(x) for x in p[1:]])


def normals(V, F):
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, F[:, k], n)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)


def smooth(X, F, it, lam=0.5, fixed=None):
    n = len(X)
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e = np.vstack([e, e[:, ::-1]])
    A = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
    A.data[:] = 1
    L = diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A
    X = X.copy()
    for _ in range(it):
        Y = X + lam * (L @ X - X)
        if fixed is not None:
            Y[fixed] = X[fixed]
        X = Y
    return X


def compact(F, *arrs):
    u, inv = np.unique(F, return_inverse=True)
    return inv.reshape(F.shape), [a[u] for a in arrs]


def subdivide(F, *arrs):
    """Midpoint subdivision (attributes are interpolated)."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    u, inv = np.unique(e, axis=0, return_inverse=True)
    inv = inv.ravel()
    n, m = len(arrs[0]), len(F)
    out = [np.vstack([a, (a[u[:, 0]] + a[u[:, 1]]) / 2]) for a in arrs]
    a, b, c = inv[:m] + n, inv[m:2 * m] + n, inv[2 * m:] + n
    F2 = np.vstack([np.c_[F[:, 0], a, c], np.c_[F[:, 1], b, a], np.c_[F[:, 2], c, b], np.c_[a, b, c]])
    return F2, out


def clip(F, field, *arrs):
    """Keep field > 0, cutting triangles exactly on the zero line so garment edges are clean."""
    arrs = [list(a) for a in arrs]
    cache, out = {}, []

    def cut(i, j):
        k = (min(i, j), max(i, j))
        if k not in cache:
            t = field[i] / (field[i] - field[j])
            for a in arrs:
                a.append(a[i] * (1 - t) + a[j] * t)
            cache[k] = len(arrs[0]) - 1
        return cache[k]
    for tri in F:
        ins = field[tri] > 0
        if ins.all():
            out.append(tri)
        elif ins.any():
            poly = []
            for k in range(3):
                i, j = tri[k], tri[(k + 1) % 3]
                if field[i] > 0:
                    poly.append(i)
                if (field[i] > 0) != (field[j] > 0):
                    poly.append(cut(i, j))
            out += [(poly[0], poly[k], poly[k + 1]) for k in range(1, len(poly) - 1)]
    return compact(np.array(out), *[np.array(a) for a in arrs])


def boundary(F):
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    return np.unique(u[c == 1])


def smooth_edge(X, F, it=14):
    """Even out the open border of a garment (necklines, armholes, hems)."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    u = u[c == 1]
    X = X.copy()
    for k in range(it):
        S, n = np.zeros_like(X), np.zeros(len(X))
        for a, b in ((0, 1), (1, 0)):
            np.add.at(S, u[:, a], X[u[:, b]])
            np.add.at(n, u[:, a], 1)
        m = n == 2
        X[m] += (0.55 if k % 2 == 0 else -0.5) * (S[m] / 2 - X[m])
    return X


def even(X, F, keep, sigma=0.026, it=3):
    """Area-weighted blur in space: flattens anatomy under the cloth, however dense the mesh is there."""
    a = np.linalg.norm(np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]]), axis=1) / 6
    area = np.zeros(len(X))
    for k in range(3):
        np.add.at(area, F[:, k], a)
    nb = cKDTree(X).sparse_distance_matrix(cKDTree(X), 2.6 * sigma, output_type="coo_matrix")
    K = coo_matrix((np.exp(-(nb.data / sigma) ** 2 / 2) * area[nb.col], (nb.row, nb.col)), shape=nb.shape).tocsr()
    K = diags(1 / np.asarray(K.sum(1)).ravel()) @ K
    for _ in range(it):
        X = X + keep[:, None] * (K @ X - X)
    return X


def sneaker(heel, toe, ankle, half_w, c1, c2):
    """A basketball shoe sculpted as an implicit surface. Points are on the floor plane, metres."""
    from skimage.measure import marching_cubes
    d = (toe - heel) * [1, 0, 1]
    L = np.linalg.norm(d)
    d /= L
    side = np.array([d[2], 0, -d[0]])
    h = 0.0062
    U, H, S = np.meshgrid(np.arange(-0.03, L + 0.03, h), np.arange(-0.02, 0.20, h), np.arange(-0.085, 0.085, h), indexing="ij")
    t = np.clip(U / L, 0, 1)
    ends = np.sqrt(np.clip(1 - np.abs(2 * U / L - 1) ** 5, 1e-6, 1))
    w = half_w * (0.76 + 0.24 * sstep(0.25, 0.68, t) - 0.07 * sstep(0.8, 1.0, t)) * ends
    top = 0.118 - 0.060 * sstep(0.28, 0.74, t) - 0.012 * sstep(0.85, 1, t)
    low = 0.004 + 0.016 * sstep(0.80, 1.0, t) + 0.006 * sstep(0.08, 0.0, t)          # toe spring
    ledge = 1 + 0.075 * sstep(0.034, 0.029, H - low)                                   # the midsole sticks out a little
    body = 1 - (np.abs(S / (w * ledge)) ** 2.7 + (np.clip(H - 0.02, 0, None) / (top - 0.02)) ** 2.5) ** (1 / 2.6)
    body = np.where((U < -0.002) | (U > L + 0.002), -0.3, body)
    ua, sa = (ankle - heel) @ d, (ankle - heel) @ side
    col = 1 - np.hypot((U - ua + 0.004) / 0.064, (S - sa) / 0.053)
    k = 0.10
    f = k * np.logaddexp(body / k, col / k)                                            # soft union with the collar
    collar = ankle[1] + 0.052 + 0.012 * np.cos((U - ua) / 0.064 * 1.6)
    f = np.minimum(f, np.minimum((H - low) / 0.03, (collar - H) / 0.03))
    X, F, _, _ = marching_cubes(f, 0.0, spacing=(h, h, h))
    X = smooth(X, F, 3, 0.4)
    u, y, sd = X[:, 0] - 0.03, X[:, 1] - 0.02, X[:, 2] - 0.085
    tt = np.clip(u / L, 0, 1)
    lo = 0.004 + 0.016 * sstep(0.80, 1.0, tt)
    C = np.tile(c1, (len(X), 1))
    C[(tt < 0.17) & (y > 0.03)] = c2                                                   # heel counter
    C[(np.abs(y - 0.040 - 0.16 * np.clip(0.62 - tt, 0, 1)) < 0.007) & (tt > 0.17) & (tt < 0.62) & (np.abs(sd) > 0.02)] = c2
    C[y > ankle[1] + 0.036] = c2
    tongue = (np.abs(sd) < 0.026) & (tt > 0.34) & (tt < 0.68) & (y > 0.055)
    C[tongue] = c1 * 0.72
    C[tongue & ((tt * L / 0.021) % 1 < 0.5)] = [0.96, 0.96, 0.96]                      # laces
    C[y - lo < 0.031] = [0.95, 0.95, 0.95]
    C[y - lo < 0.008] = c2                                                             # outsole
    P = heel * [1, 0, 1] + u[:, None] * d + sd[:, None] * side
    P[:, 1] = y
    if np.sum(normals(P, F) * (P - P.mean(0))) < 0:
        F = F[:, ::-1]
    return F, P, C


def rotmat(axis, a):
    axis = axis / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise3(P, seed=1):
    r = np.random.default_rng(seed)
    out = np.zeros(len(P))
    for _ in range(14):
        k = r.normal(size=3) * r.uniform(60, 170)
        out += np.sin(P @ k + r.uniform(0, 6.28))
    return out / 5


def build(data: Path, out: Path, name: str, cfg: dict):
    V, G = load_obj(data / "3dobjs/base.obj")
    T = data / "targets"
    for t, w in cfg["targets"].items():
        apply(V, T / f"{t}.target", w)
    for unit, w in (("eye-left-closure", 0.42), ("eye-right-closure", 0.42), ("eyebrows-left-down", 0.3), ("eyebrows-right-down", 0.3), ("mouth-corner-puller", cfg.get("smile", 0))):
        apply(V, T / f"expression/units/{cfg['face']}/{unit}.target", w)  # focused look
    sk = json.loads((data / "rigs/default.mhskel").read_text())
    wj = json.loads((data / "rigs/default_weights.mhw").read_text())["weights"]
    W = np.zeros((len(V), len(BONES)))
    for bn, lst in wj.items():
        ii = np.array([i for i, _ in lst], int)
        ww = np.array([x for _, x in lst], float)
        if len(ii):
            np.add.at(W, (ii, bone_for(bn)), ww)

    def jp(b, end="head"):
        return V[sk["joints"][sk["bones"][b][end]]].mean(0)

    # relaxed, slightly open hand (baked)
    fw = {b: dict(lst) for b, lst in wj.items() if b.startswith("finger")}
    P, palms = V.copy(), {}
    for s, sg in (("L", 1), ("R", -1)):
        wrist, mid, idx, pin = jp(f"wrist.{s}"), jp(f"finger3-1.{s}"), jp(f"finger2-1.{s}"), jp(f"finger5-1.{s}")
        palm = np.cross(pin - idx, mid - wrist) * sg  # out of the palm, not the back of the hand
        palm /= np.linalg.norm(palm)
        palms["Left" if s == "L" else "Right"] = palm.tolist()
        for f in range(1, 6):
            chain = [f"finger{f}-{k}.{s}" for k in (1, 2, 3)]
            d = jp(chain[2], "tail") - jp(chain[0])
            axis = np.cross(d, palm)
            amt = np.radians([8, 10, 8] if f == 1 else [14 + 2 * f, 20 + f, 14])
            for k in (2, 1, 0):
                R = rotmat(axis, amt[k])
                c = jp(chain[k])
                w = np.zeros(len(V))
                for q in range(k, 3):
                    for i, x in fw[chain[q]].items():
                        w[i] += x
                w = np.clip(w, 0, 1)[:, None]
                P = P * (1 - w) + ((P - c) @ R.T + c) * w
    J = np.array([jp(HEAD_OF[b]) for b in BONES])
    tip = {"LeftHand": jp("finger3-1.L", "tail"), "RightHand": jp("finger3-1.R", "tail")}
    body = G["body"]
    used = np.unique(body)
    scale = cfg["height"] / np.ptp(P[used][:, 1])
    y0 = P[used][:, 1].min()
    fix = lambda X: (X - [0, y0, 0]) * scale
    P, J = fix(P), fix(J)
    J[:, 0][[B["Hips"], B["LowerBack"], B["Spine"], B["Spine1"], B["Neck"], B["Head"]]] = 0
    W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
    N = normals(P, body)
    j = lambda n: J[B[n]]
    armW = W[:, [B[f"{s}{p}"] for s in ("Left", "Right") for p in ("Arm", "ForeArm", "Hand")]].sum(1)
    legW = W[:, [B[f"{s}{p}"] for s in ("Left", "Right") for p in ("UpLeg", "Leg", "Foot", "ToeBase")]].sum(1)
    headW = W[:, B["Head"]]
    parts = []

    def add(part, F, X, Wt, col, uv=None, loose=None, two_sided=False):
        parts.append(dict(name=part, F=F, X=X, W=Wt, C=col, UV=uv if uv is not None else np.zeros((len(X), 2)),
                          L=loose if loose is not None else np.zeros(len(X)), two=two_sided, N=normals(X, F)))

    x, y, z = P.T
    ax = np.abs(x)
    sh = j("LeftArm")
    neck = j("Neck")
    hipy = j("LeftUpLeg")[1]
    knee = j("LeftLeg")[1]
    ank = j("LeftFoot")
    head = P[used][:, 1].max()
    chin_y = P[G["body"]][:, :, 1][headW[body].min(1) > 0.95].min()
    # ---- garment fields on the body surface
    r = np.hypot(y - (sh[1] - 0.035), (z - sh[2]) * 1.0)
    arm_f = np.minimum(np.maximum(r - 0.098, sh[0] * 0.80 - ax), 0.42 - armW)
    zc = neck[2]
    nk = np.where(z > zc, np.sqrt((x / 0.105) ** 2 + ((y - neck[1] - 0.045) / 0.155) ** 2),
                  np.sqrt((x / 0.105) ** 2 + ((y - neck[1] - 0.045) / 0.075) ** 2)) - 1
    nk = np.where(headW + W[:, B["Neck"]] > 0.6, -0.3, nk) * 0.1
    jersey_f = np.minimum.reduce([arm_f, nk, y - (hipy + 0.005)])
    shorts_f = np.minimum.reduce([(hipy + 0.062) - y, y - (knee + HEM), 0.4 - armW])
    shoe_f = np.minimum((ank[1] + 0.045) - y, 1.0)
    sock_f = np.minimum((ank[1] + 0.15) - y, y - (ank[1] - 0.01))

    def garment(field, off, sm_pos, sm_w=6, sub=1):
        F, (X, Wt, Nn, fld) = compact(body, P, W, N, field[:, None])
        for _ in range(sub):
            F, (X, Wt, Nn, fld) = subdivide(F, X, Wt, Nn, fld)
        F, (X, Wt, Nn, fld) = clip(F, fld[:, 0], X, Wt, Nn, fld)
        Nn /= np.linalg.norm(Nn, axis=1, keepdims=True)
        X = X + Nn * off(X)[:, None]
        X = smooth_edge(X, F, 90)
        bd = boundary(F)
        X = smooth(X, F, sm_pos, 0.5, bd)
        Wt = smooth(Wt, F, sm_w, 0.5)
        # distance to the open border: gives trims of an even width
        rim, _ = cKDTree(X[boundary(F)]).query(X)
        return F, X, Wt, rim

    # jersey
    F, X, Wt, fl = garment(jersey_f, lambda X: 0.017 + 0.020 * sstep(sh[1] - 0.10, hipy + 0.2, X[:, 1]) - 0.031 * sstep(hipy + 0.13, hipy + 0.055, X[:, 1]), 160, 24)
    X = even(X, F, sstep(0.004, 0.05, fl) * sstep(hipy + 0.05, hipy + 0.12, X[:, 1]))
    front = normals(X, F)[:, 2] > 0
    # keep triangles on one atlas half: decide per triangle, duplicate seam vertices
    tf = front[F].sum(1) >= 2
    F2, X2, W2, UV2, L2, E2, S2 = [], [], [], [], [], [], []
    base = 0
    for half, sel in ((0, tf), (1, ~tf)):
        Fh, (Xh, Wh, eh) = compact(F[sel], X, Wt, fl)
        u = 0.5 + Xh[:, 0] / 0.62 * (1 if half == 0 else -1)
        v = (Xh[:, 1] - (hipy - 0.06)) / (sh[1] + 0.09 - (hipy - 0.06))
        UV2.append(np.c_[np.clip(u, 0, 1) * 0.5 + half * 0.5, v])
        F2.append(Fh + base); X2.append(Xh); W2.append(Wh); base += len(Xh)
        E2.append(eh)
        S2.append(1 - np.abs(np.arctan2(Xh[:, 2] - neck[2] - 0.02, np.abs(Xh[:, 0]) - 0.02)) / np.pi)
        L2.append(0.35 * sstep(sh[1] - 0.15, hipy + 0.1, Xh[:, 1]) * sstep(hipy + 0.05, hipy + 0.14, Xh[:, 1]))
    nrm = normals(X, F)
    F2 = np.vstack(F2)
    edge = lambda f: np.repeat(np.clip(f / 0.075, 0, 1)[:, None], 3, 1)  # 0 at the hem -> trim colour in the shader
    col = edge(np.concatenate(E2))
    col[:, 1] = np.concatenate(S2)
    add("jersey", F2, np.vstack(X2), np.vstack(W2), col, np.vstack(UV2), np.concatenate(L2), True)
    parts[-1]["N"] = np.vstack([compact(F[s], nrm)[1][0] for s in (tf, ~tf)])
    # shorts: flare away from each leg's axis
    lx = j("LeftUpLeg")[0]
    F, X, Wt, fl = garment(shorts_f, lambda X: 0.017 + 0.004 * sstep(hipy, hipy + 0.05, X[:, 1]), 10, 10)
    leg_t = sstep(hipy + 0.02, knee + HEM, X[:, 1])
    for sg in (1, -1):
        m = (X[:, 0] * sg > 0)
        t = np.clip((hipy - X[m][:, 1]) / (hipy - knee), 0, 1)
        S = "Left" if sg > 0 else "Right"
        c = j(f"{S}UpLeg") * (1 - t[:, None]) + j(f"{S}Leg") * t[:, None]
        d = X[m] - c
        d[:, 1] = 0
        inner = sstep(0.0, 0.05, X[m][:, 0] * sg)
        X[m] += d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6) * (FLARE * leg_t[m] * (0.35 + 0.65 * inner))[:, None]
    X = smooth(X, F, 6, 0.5, boundary(F))
    t = np.clip((hipy - X[:, 1]) / (hipy - knee), 0, 1)
    cz = j("LeftUpLeg")[2] * (1 - t) + j("LeftLeg")[2] * t
    cx = lx * (1 - t) + j("LeftLeg")[0] * t
    side = 1 - np.abs(np.arctan2(X[:, 2] - cz, np.abs(X[:, 0]) - cx * 0.8)) / np.pi  # 1 = straight out to the side
    uv = np.c_[side, np.clip((X[:, 1] - knee) / (hipy + 0.03 - knee), 0, 1)]
    add("shorts", F, X, Wt, edge(fl), uv, 0.9 * leg_t, True)
    # socks
    F, X, Wt, _ = garment(sock_f, lambda X: 0.004 + 0 * X[:, 0], 2, 1, 0)
    add("socks", F, X, Wt, np.ones((len(X), 3)))
    # shoes
    foot = shoe_f > 0
    c1, c2 = np.array(cfg["shoe"]), np.array(cfg["shoe2"])
    tree = cKDTree(P[used])
    Fs, Xs, Cs, base = [], [], [], 0
    for sg, S in ((1, "Left"), (-1, "Right")):
        Q = P[used][foot[used] & (P[used][:, 0] * sg > 0)]
        flat, an = Q * [1, 0, 1], j(f"{S}Foot")
        c = flat.mean(0)
        d = np.linalg.svd(flat - c, full_matrices=False)[2][0]
        d *= np.sign(d[2])
        u, side = (flat - c) @ d, np.array([d[2], 0, -d[0]])
        F, X, C = sneaker(c + d * (u.min() - 0.012), c + d * (u.max() + 0.014), an, np.ptp((Q - c) @ side) / 2 + 0.006, c1, c2)
        Fs.append(F + base); Xs.append(X); Cs.append(C); base += len(X)
    F, X, C = np.vstack(Fs), np.vstack(Xs), np.vstack(Cs)
    dist, nn = tree.query(X, 12)
    k = 1 / (dist + 0.004) ** 2
    Wt = smooth((W[used][nn] * (k / k.sum(1, keepdims=True))[:, :, None]).sum(1), F, 8, 0.5)
    add("shoes", F, X, Wt, C)
    # hair cap + beard shells
    hc = np.array([0, head - 0.115, j("Head")[2] + 0.02])
    fz = P[used][:, 2][(P[used][:, 1] > head - 0.13) & (np.abs(P[used][:, 0]) < 0.03)].max()   # forehead z
    hh = head - chin_y
    front_line = head - 0.235 * hh - 0.10 * hh * sstep(0.030, 0.062, ax)          # rounded hairline, temples drop
    back = sstep(fz - 0.055, fz - 0.10, z)
    line = front_line * (1 - back) + (head - (0.40 + 0.30 * sstep(fz - 0.10, fz - 0.17, z)) * hh) * back
    ears = (ax > 0.073) & (y < head - 0.44 * hh) & (z > hc[2] - 0.03) & (z < hc[2] + 0.05)
    hair_f = np.where(ears | (headW < 0.5), -0.05, y - line)
    # roots of the hair on the scalp; the engine grows strands on it (loose = strand length)
    F, X, Wt, fl = garment(np.where(headW > 0.5, hair_f, -0.1), lambda X: 0.0008 + 0 * X[:, 0], 2, 0, 1)
    up = sstep(head - 0.47 * hh, head - 0.22 * hh, X[:, 1])
    length = cfg["hair_t"] * (0.10 + 0.90 * up ** cfg.get("crop", 1)) * (0.45 + 0.55 * sstep(0, 0.03, fl)) * (1 + 0.35 * up * sstep(fz - 0.09, fz - 0.03, X[:, 2]))
    C = np.c_[sstep(0, 0.022, fl), up, np.ones(len(X))]                                # cover, top-ness
    add("hair", F, X, Wt, C, None, length)
    parts[-1]["root"] = cfg["hair"]
    # ---- skin: hide what the clothes cover, paint brows, lips, stubble
    hide = (jersey_f > 0.012) | (shorts_f > 0.07) | (shoe_f > 0.02) | (sock_f > 0.02)
    Fb = body[~hide[body].all(1)]
    skin = np.array(cfg["skin"])
    C = np.tile(skin, (len(P), 1))
    face = headW > 0.8
    ey = P[G["helper-l-eye"]].reshape(-1, 3).mean(0)
    mouth_y = chin_y + 0.30 * (ey[1] - chin_y)
    fr = sstep(fz - 0.10, fz - 0.03, z)
    # beard mask
    jaw = sstep(ey[1] - 0.035, ey[1] - 0.062, y + (fz - z) * -0.12) * sstep(chin_y - 0.03, chin_y - 0.005, y) * sstep(hc[2] - 0.005, hc[2] + 0.02, z)
    cheek = 1 - sstep(0.036, 0.022, ax) * sstep(mouth_y + 0.034, mouth_y + 0.044, y)
    lips = sstep(1.0, 0.75, np.sqrt((x / 0.027) ** 2 + ((y - mouth_y) / 0.0105) ** 2)) * sstep(fz - 0.05, fz - 0.02, z)
    clear = sstep(0.75, 1.25, np.sqrt((x / 0.030) ** 2 + ((y - mouth_y) / 0.0125) ** 2))
    nose = 1 - sstep(0.026, 0.016, ax) * sstep(mouth_y + 0.018, mouth_y + 0.026, y)
    bm = jaw * cheek * clear * nose * face * cfg["beard"]
    burn = sstep(hc[2] - 0.004, hc[2] + 0.010, z) * sstep(hc[2] + 0.046, hc[2] + 0.030, z) * sstep(ey[1] - 0.075, ey[1] - 0.05, y) * (ax > 0.05) * face
    bm = np.maximum(bm, cfg.get("burn", 0.75) * burn)
    C = C * (1 - bm[:, None]) + np.array(cfg.get("beard_col", cfg["hair"])) * 1.3 * bm[:, None]
    C = C * (1 - 0.55 * lips[:, None] * face[:, None]) + skin * np.array([0.95, 0.62, 0.60]) * 0.55 * lips[:, None] * face[:, None]
    bx = (ax - ey[0]) / 0.027
    brow_y = ey[1] + 0.0225 + 0.0035 * bx + 0.0015 * (1 - bx ** 2)
    brow = sstep(1.15, 0.8, np.abs(bx)) * sstep(0.0085, 0.004, np.abs(y - brow_y)) * sstep(fz - 0.07, fz - 0.05, z) * face
    C = C * (1 - 0.9 * brow[:, None]) + np.array(cfg["hair"]) * 0.9 * brow[:, None]
    fade = sstep(-0.004, 0.016, hair_f + noise3(P, 5) * 0.0015) * (0.50 + 0.47 * sstep(head - 0.70 * hh, head - 0.42 * hh, y))
    C = C * (1 - fade[:, None]) + np.array(cfg["hair"]) * 1.15 * fade[:, None]
    ao = 1 - 0.25 * (sstep(chin_y + 0.0, chin_y - 0.05, y) * (y > neck[1]))
    C = C * ao[:, None]
    blush = (sstep(0.03, 0.0, np.hypot(ax - 0.04, y - (ey[1] - 0.045))) * face * 0.10)[:, None]
    C = np.clip(C * (1 + blush * np.array([1, -0.6, -0.6])), 0, 1)
    # tuck the skin just inside the garment openings so it never pokes through when the arms go up
    tuck = np.maximum(0.022 * sstep(0.0, 0.014, jersey_f), 0.012 * sstep(0.0, 0.03, shorts_f))
    F, (X, Wt, Cc, Nn) = compact(Fb, P - N * tuck[:, None], W, C, N)
    add("skin", F, X, Wt, Cc)
    parts[-1]["N"] = Nn
    # eyes
    for sd in ("l", "r"):
        F, (X, Wt) = compact(G[f"helper-{sd}-eye"], P, W)
        F, (X, Wt) = subdivide(F, X, Wt)
        F, (X, Wt) = subdivide(F, X, Wt)
        c = (X.max(0) + X.min(0)) / 2
        rad = np.ptp(X, axis=0).max() / 2
        d = X - c
        X = c + d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9) * rad
        a = np.hypot(X[:, 0] - c[0], X[:, 1] - c[1]) / rad
        C = np.where((X[:, 2] > c[2])[:, None] & (a < 0.46)[:, None], np.array(cfg["iris"]), np.array([0.92, 0.91, 0.90]))
        C = np.where((X[:, 2] > c[2])[:, None] & (a < 0.21)[:, None], 0.02, C)
        Wt[:] = 0
        Wt[:, B["Head"]] = 1
        add("eyes", F, X, Wt, C)

    # ---- pack
    head_js = {"bones": BONES, "joints": np.round(J, 5).tolist(), "height": cfg["height"], "palms": palms,
               "tips": {k: np.round(fix(v), 5).tolist() for k, v in tip.items()}, "parts": []}
    blob = bytearray()

    def put(a):
        while len(blob) % 4:
            blob.append(0)
        o = len(blob)
        blob.extend(a.tobytes())
        return [o, int(a.size)]
    for p in parts:
        top = np.argsort(-p["W"], axis=1)[:, :4]
        w = np.take_along_axis(p["W"], top, 1)
        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        head_js["parts"].append({
            "name": p["name"], "two": p["two"], **({"root": p["root"]} if "root" in p else {}), "pos": put(p["X"].astype("<f4")), "nor": put(p["N"].astype("<f4")),
            "uv": put(p["UV"].astype("<f4")), "col": put((np.clip(p["C"], 0, 1) * 255).astype("u1")),
            "si": put(top.astype("u1")), "sw": put(w.astype("<f4")), "loose": put(p["L"].astype("<f4")),
            "idx": put(p["F"].astype("<u4"))})
        print(name, p["name"], len(p["X"]), len(p["F"]))
    (out / f"{name}.bin").write_bytes(blob)
    (out / f"{name}.json").write_text(json.dumps(head_js))


M = "macrodetails/"
ATH = {M + "universal-male-young-maxmuscle-averageweight": 0.55, M + "universal-male-young-averagemuscle-averageweight": 0.45,
       M + "height/male-young-averagemuscle-averageweight-maxheight": 0.45}
if __name__ == "__main__":
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    build(data, out, "hero", dict(targets={**ATH, M + "caucasian-male-young": 1.0}, height=2.03, smile=0.4, face="caucasian",
          skin=[0.76, 0.535, 0.41], hair=[0.05, 0.034, 0.026], hair_t=0.021, beard=0.62, iris=[0.23, 0.14, 0.07],
          shoe=[0.93, 0.93, 0.95], shoe2=[0.80, 0.07, 0.12]))
    build(data, out, "wolf", dict(targets={**ATH, M + "caucasian-male-young": 1.0, M + "universal-male-young-maxmuscle-maxweight": 0.28, "head/head-scale-vert-incr": 0.35,
          "head/head-rectangular": 0.5, "chin/chin-prominent-incr": 0.35, "chin/chin-width-incr": 0.3, "nose/nose-greek-incr": 0.4, "nose/nose-scale-vert-incr": 0.3,
          "ears/l-ear-wing-incr": 0.7, "ears/r-ear-wing-incr": 0.7}, height=2.09, smile=0.35, face="caucasian",
          skin=[0.84, 0.60, 0.50], hair=[0.31, 0.225, 0.135], hair_t=0.027, crop=3, burn=0.22, beard=0.30, beard_col=[0.42, 0.25, 0.15], iris=[0.24, 0.30, 0.25],
          shoe=[0.93, 0.93, 0.95], shoe2=[0.10, 0.10, 0.12]))
    build(data, out, "rival", dict(targets={**ATH, M + "african-male-young": 1.0}, height=2.0, face="african",
          skin=[0.36, 0.215, 0.145], hair=[0.03, 0.025, 0.025], hair_t=0.012, beard=0.45, iris=[0.12, 0.07, 0.04],
          shoe=[0.10, 0.10, 0.12], shoe2=[0.9, 0.9, 0.9]))
