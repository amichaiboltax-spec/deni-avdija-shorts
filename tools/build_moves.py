"""Offline tool: retarget real basketball motion capture (CMU Graphics Lab database, free to use) to our player.

    python tools/build_moves.py <folder with the .bvh files> engine/assets

The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with
funding from NSF EIA-0196217. BVH conversion by B. Hahne (cgspeed.com).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

FPS = 60
CHILD = {"LeftArm": "LeftForeArm", "LeftForeArm": "LeftHand", "RightArm": "RightForeArm", "RightForeArm": "RightHand",
         "LeftUpLeg": "LeftLeg", "LeftLeg": "LeftFoot", "LeftFoot": "LeftToeBase", "RightUpLeg": "RightLeg",
         "RightLeg": "RightFoot", "RightFoot": "RightToeBase", "LeftShoulder": "LeftArm", "RightShoulder": "RightArm"}
CHAIN = {"LeftForeArm": "LeftArm", "LeftHand": "LeftForeArm", "RightForeArm": "RightArm", "RightHand": "RightForeArm",
         "LeftToeBase": "LeftFoot", "RightToeBase": "RightFoot"}
PARENT = {"LowerBack": "Hips", "Spine": "LowerBack", "Spine1": "Spine", "Neck": "Spine1", "Head": "Neck",
          "LeftShoulder": "Spine1", "RightShoulder": "Spine1", "LeftUpLeg": "Hips", "RightUpLeg": "Hips"} | {
              v: k for k, v in CHILD.items()}
# name: (file, start, end, how to face +Z, time that becomes x=z=0)
CLIPS = {
    "layup": ("124_06", 1.55, 4.9, ("travel", 2.2, 3.5), 3.1),
    "jumpshot": ("124_05", 2.0, 5.3, ("face", 3.4), 3.4),
    "freethrow": ("124_04", 1.0, 6.0, ("face", 4.4), 4.4),
    "stand": ("124_04", 0.05, 0.9, ("face", 0.4), 0.4),
    "run": ("102_10", 0.02, 0.8, ("travel", 0.05, 0.75), 0.0),
    "runball": ("102_05", 0.02, 0.9, ("travel", 0.05, 0.85), 0.0),
    "drive": ("102_30", 0.02, 1.78, ("travel", 0.4, 1.7), 0.0),
    "driveL": ("102_31", 0.02, 1.85, ("travel", 0.1, 1.8), 0.0),
    "driveR": ("102_32", 0.02, 2.55, ("travel", 0.3, 2.4), 0.0),
    "goright": ("102_13", 0.02, 1.27, ("travel", 0.1, 1.2), 0.0),
    "spin": ("102_15", 0.02, 1.4, ("travel", 0.05, 1.35), 0.0),
    "defend": ("102_28", 0.02, 5.8, ("face", 1.5), 0.02),
    "defside": ("102_27", 0.02, 1.4, ("face", 0.7), 0.02),
    "jump": ("16_03", 0.7, 2.8, ("face", 1.75), 1.75),
    "dribble": ("06_02", 0.05, 5.8, ("travel", 0.5, 5.0), 0.05),
    "freestyle": ("06_13", 0.05, 30.0, ("face", 2.0), 2.0),
    "fake": ("102_20", 1.5, 4.9, ("face", 2.3), 2.3),
}


def load(path: Path):
    head, tail = path.read_text().split("MOTION")
    names, par, off, ch, st, cur, end = [], [], [], [], [], 0, False
    for line in head.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] in ("ROOT", "JOINT"):
            names.append(w[1]); par.append(st[-1] if st else -1); off.append([0, 0, 0]); ch.append([])
            cur, end = len(names) - 1, False
        elif w[0] == "End":
            end = True
        elif w[0] == "{":
            st.append(-9 if end else cur)
        elif w[0] == "}":
            st.pop(); end = False
        elif w[0] == "OFFSET" and not end:
            off[cur] = [float(v) for v in w[1:]]
        elif w[0] == "CHANNELS":
            ch[cur] = w[2:]
    rows = [ln for ln in tail.splitlines() if ln.strip()][2:]  # skip 'Frames:' and 'Frame Time:'
    M = np.array([[float(v) for v in ln.split()] for ln in rows])
    return names, par, np.array(off, float), ch, M


def fk(names, par, off, ch, M):
    P, Q, k = [], [], 0
    for i in range(len(names)):
        t = np.tile(off[i], (len(M), 1))
        q = R.identity(len(M))
        for c in ch[i]:
            if "pos" in c:
                t[:, "XYZ".index(c[0])] = M[:, k]
            else:
                q = q * R.from_euler(c[0], M[:, k:k + 1], degrees=True)
            k += 1
        if par[i] >= 0:
            t = P[par[i]] + Q[par[i]].apply(t)
            q = Q[par[i]] * q
        P.append(t); Q.append(q)
    return dict(zip(names, P)), dict(zip(names, Q))


def minrot(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), a @ b
    s = np.linalg.norm(v)
    return R.identity() if s < 1e-6 else R.from_rotvec(v / s * np.arctan2(s, c))


def main(src: Path, out: Path):
    H = json.loads((out / "hero.json").read_text())
    bones = H["bones"]
    J = {b: np.array(p) for b, p in zip(bones, H["joints"])}
    tip = {k: np.array(v) for k, v in H["tips"].items()}
    blob, meta, cache = bytearray(), {}, {}
    for name, (f, t0, t1, face, org) in CLIPS.items():
        if f not in cache:
            names, par, off, ch, M = load(src / f"{f}.bvh")
            rest, _ = fk(names, par, off, ch, np.zeros((1, M.shape[1])))
            rest = {k: v[0] for k, v in rest.items()}
            cache[f] = (rest, *fk(names, par, off, ch, M))
        rest, P, Q = cache[f]
        A = {}
        for b in bones:
            if b in CHILD:
                td, sd = J[CHILD[b]] - J[b], rest[CHILD[b]] - rest[b]
            elif b.endswith("Hand"):
                td, sd = tip[b] - J[b], rest[b.replace("Hand", "FingerBase")] - rest[b]
                if np.linalg.norm(sd) < 1e-4:
                    sd = rest[b.replace("Hand", "HandIndex1")] - rest[b]
            else:
                A[b] = A[CHAIN[b]] if b in CHAIN else R.identity()
                continue
            pre = A[CHAIN[b]] if b in CHAIN else R.identity()
            A[b] = minrot(pre.apply(td), sd) * pre
        legs = lambda D: np.linalg.norm(D["LeftUpLeg"] - D["LeftLeg"]) + np.linalg.norm(D["LeftLeg"] - D["LeftFoot"])
        s = legs(J) / legs(rest)
        n = len(P["Hips"])
        fr = np.clip(np.arange(t0, t1, 1 / FPS) * 120, 1, n - 1).round().astype(int)
        at = lambda t: int(np.clip(t * 120, 1, n - 1))
        if face[0] == "travel":
            d = P["Hips"][at(face[2])] - P["Hips"][at(face[1])]
        else:
            i = at(face[1])
            across = P["LeftArm"][i] - P["RightArm"][i] + P["LeftUpLeg"][i] - P["RightUpLeg"][i]
            d = np.cross(across, [0, 1, 0])
        Y = R.from_euler("y", -np.arctan2(d[0], d[2]))
        root = Y.apply((P["Hips"][fr] - P["Hips"][at(org)] * [1, 0, 1]) * s)
        W = {b: Y * Q[b][fr] * A[b] for b in bones}
        # target FK to put the lowest foot exactly on the floor
        pos = {"Hips": root}
        order = ["LowerBack", "Spine", "Spine1", "Neck", "Head", "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
                 "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase", "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
                 "RightShoulder", "RightArm", "RightForeArm", "RightHand"]
        for b in order:
            p = PARENT[b]
            pos[b] = pos[p] + W[p].apply(J[b] - J[p])
        low = np.minimum.reduce([pos["LeftToeBase"][:, 1] - J["LeftToeBase"][1], pos["RightToeBase"][:, 1] - J["RightToeBase"][1],
                                 pos["LeftFoot"][:, 1] - J["LeftFoot"][1], pos["RightFoot"][:, 1] - J["RightFoot"][1]])
        root[:, 1] -= np.percentile(low, 8)
        q = np.stack([W[b].as_quat() for b in bones], 1)  # frames x bones x xyzw
        for i in range(1, len(q)):
            flip = (q[i] * q[i - 1]).sum(-1) < 0
            q[i][flip] *= -1
        o = len(blob)
        blob.extend((q * 32767).round().astype("<i2").tobytes())
        o2 = len(blob)
        blob.extend(root.astype("<f4").tobytes())
        meta[name] = {"frames": len(q), "q": o, "p": o2, "t0": t0, "origin": round(org - t0, 3)}
        hr, hl = pos["RightHand"][:, 1], pos["LeftHand"][:, 1]
        print(f"{name:10s} {len(q)/FPS:5.2f}s z {root[0,2]:.2f}->{root[-1,2]:.2f} x {root[:,0].min():.2f}..{root[:,0].max():.2f} "
              f"hipMax {root[:,1].max():.2f}@{root[:,1].argmax()/FPS:.2f} low {low.max()-np.percentile(low,8):.2f} RH {hr.max():.2f}@{hr.argmax()/FPS:.2f} LH {hl.max():.2f}@{hl.argmax()/FPS:.2f}")
    (out / "moves.bin").write_bytes(blob)
    (out / "moves.json").write_text(json.dumps({"fps": FPS, "bones": bones, "clips": meta}))
    print(len(blob) // 1024, "KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
