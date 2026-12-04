"""Wake-word lane experiment: stock 2-mic front end vs the Nov 25 beam front end (and
candidate changes), through the firmware DSP (host build) into the real MWW model.

Scene (per trial): 3.0 s background only (IC/NS settle), a previous talker at az0 / 1.5 m
saying the *other* phrase twice (so the selector is steered there, as after earlier use),
2.0 s background, then the wake phrase at az1 / dist, then 1.2 s background.
All acoustics simulated (image-source room, diffuse pink noise); speech is the two real
openWakeWord test utterances with +-6 % resampling variants. VNR is an oracle (see
sim_pipeline.c). Level chain to MWW = stock v1.0.3 lane level x ESPHome gain_factor 6.
"""
import argparse, itertools, json, os, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import scipy.io.wavfile as wavfile
from scipy.signal import resample_poly

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roomsim as rs

HERE = os.path.dirname(os.path.abspath(__file__))
# Paths (override with environment variables; see README.md)
SIM = os.environ.get("WW_SIM", os.path.join(HERE, "build", "sim_pipeline"))
MWW = os.environ.get("WW_MWW_RUN", os.path.join(HERE, "mww", "mww_run"))
MODELS = os.environ.get("WW_MODELS", os.path.join(HERE, "deps", "micro-wake-word-models", "models", "v2"))
DATA = os.environ.get("WW_DATA", os.path.join(HERE, "deps", "wav"))
PHRASES = {"alexa": ("alexa_test.wav", "alexa.tflite", 0.90, 45000),
           "hey_mycroft": ("hey_mycroft_test.wav", "hey_mycroft.tflite", 0.95, 48000)}
OTHER = {"alexa": "hey_mycroft", "hey_mycroft": "alexa"}
VARIANTS = {"v-": (17, 16), "v0": (1, 1), "v+": (16, 17)}
# Room 8 x 7 x 2.7 m with the device near the centre so every source used here
# (talkers <= 3 m, interferer at 2.5 m) is inside the room and >= 0.3 m from walls.
ROOM = (8.0, 7.0, 2.7)
DEVICE = np.array([4.0, 3.5, 0.9])


def rir(src, mics):
    assert all(0.3 <= src[i] <= ROOM[i] - 0.3 for i in range(3)), f"source {src} outside room"
    return rs.ism_rir(src, mics, room=ROOM)
FS_SPL = 120.0


def load(phrase, var):
    sr, x = wavfile.read(os.path.join(DATA, PHRASES[phrase][0]))
    x = x.astype(np.float64) / 32768.0
    up, down = VARIANTS[var]
    if up != down:
        x = resample_poly(x, up, down)
    # active speech level: RMS over 10 ms frames within 20 dB of the loudest frame
    fr = x[: len(x) // 160 * 160].reshape(-1, 160)
    e = np.mean(fr ** 2, 1)
    act = e > e.max() * 0.01
    return x / np.sqrt(np.mean(fr[act] ** 2))


NOISE = {  # (diffuse dB SPL, directional interferer dB SPL at the device or None)
    "quiet": (40.0, None),
    "tv": (45.0, 55.0),
}


def interferer(n, rng):
    """Speech-shaped, syllabically modulated noise (stands in for TV/radio)."""
    w = rng.normal(size=n)
    f = np.fft.rfftfreq(n, 1 / rs.FS)
    spec = np.fft.rfft(w) / np.sqrt(np.maximum(f, 100.0)) * (f < 6000)
    x = np.fft.irfft(spec, n)
    t = np.arange(n) / rs.FS
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 4.0 * t + rng.uniform(0, 6.3)) * np.sin(2 * np.pi * 0.7 * t)
    x *= np.abs(env)
    return x / np.sqrt(np.mean(x ** 2))


def scene(phrase, var, dist, az1, az0, seed, effort_db=60.0, noise="quiet", mouth_z=1.2):
    rng = np.random.default_rng(seed)
    noise_db, intf_db = NOISE[noise]
    mics = rs.mic_positions(DEVICE)
    wake = load(phrase, var)
    prev = load(OTHER[phrase], "v0")
    gap = lambda s: np.zeros(int(s * rs.FS))
    prev_sig = np.concatenate([prev, gap(0.3), prev])
    h_prev = rir(rs.place(DEVICE, 1.5, az0, 1.2), mics)
    z = mouth_z if dist >= 0.5 else 1.05
    h_wake = rir(rs.place(DEVICE, dist, az1, z), mics)
    scale = lambda db: 10 ** ((db - FS_SPL) / 20)        # active level at 1 m (direct)
    a = rs.render(prev_sig * scale(60.0), h_prev)
    b = rs.render(wake * scale(effort_db), h_wake)
    t0 = int(3.0 * rs.FS)
    t1 = t0 + a.shape[1] + int(2.0 * rs.FS)
    total = t1 + b.shape[1] + int(1.2 * rs.FS)
    total = int(np.ceil(total / 240) * 240)
    x = np.zeros((4, total))
    x[:, t0:t0 + a.shape[1]] += a
    x[:, t1:t1 + b.shape[1]] += b
    speech0 = x[0].copy()
    nz = rs.diffuse_noise(total, mics, rng) * scale(noise_db)
    if intf_db is not None:
        hi = rir(rs.place(DEVICE, 2.5, 225.0, 1.0), mics)
        it = rs.render(interferer(total, rng), hi)[:, :total]
        it *= scale(intf_db) / np.sqrt(np.mean(it[0] ** 2))
        nz += it
    nz += rng.normal(size=x.shape) * 10 ** (-94 / 20)    # mic self-noise
    x += nz
    # Soft VNR stand-in: per-frame speech probability from the local SNR at one
    # mic (speech image vs everything else), 10 dB spread around +2 dB.
    es = np.mean(speech0.reshape(-1, 240) ** 2, 1)
    en = np.mean(nz[0].reshape(-1, 240) ** 2, 1)
    snr = 10 * np.log10((es + 1e-20) / (en + 1e-20))
    p = 1.0 / (1.0 + np.exp(-(snr - 2.0) / 2.5))
    vad = np.round(255 * p).astype(np.uint8)
    return x.astype(np.float32), vad, t1, t1 + len(wake)


def esphome_lane(lane1, trim=0.1, gain_factor=6):
    q31 = np.clip(np.round(lane1.astype(np.float64) * trim * 2147483648.0), -2147483648, 2147483647).astype(np.int64)
    q25 = np.clip((q31 >> 6) * gain_factor, -(1 << 25), (1 << 25) - 1)
    return (q25 >> 10).astype("<i2")


def run_trial(job):
    (phrase, var, dist, az1, daz, seed, effort, noise, variants) = job
    az0 = (az1 + daz) % 360
    x, vad, w0, w1 = scene(phrase, var, dist, az1, az0, seed, effort_db=effort, noise=noise)
    tmp = tempfile.mkdtemp(dir=os.path.join(HERE, "tmp"))
    fin, fvad = os.path.join(tmp, "in.f32"), os.path.join(tmp, "vad.u8")
    x.T.tofile(fin)
    vad.tofile(fvad)
    ideal = int(np.round(az1 / 45.0)) % 8
    init = int(np.round(az0 / 45.0)) % 8
    out = []
    raws = []
    for vname, spec in variants.items():
        vargs, trim = (spec["args"], spec["trim"]) if isinstance(spec, dict) else (spec, 0.1)
        f1, flog = os.path.join(tmp, f"{vname}.f32"), os.path.join(tmp, f"{vname}.log")
        args = [SIM, f"in={fin}", f"vad={fvad}", f"out={f1}", f"log={flog}", f"init_beam={init}"] + vargs
        subprocess.run(args, check=True)
        lane = np.fromfile(f1, dtype=np.float32)
        raw = os.path.join(tmp, f"{vname}.raw")
        # MWW sees the stream from 1.0 s before the wake phrase (model warm-up handled
        # by its 100-slice hold-off) to the end; earlier audio only drove the DSP state.
        start = max(0, w0 - int(1.2 * rs.FS))
        q = esphome_lane(lane[start:], trim=trim)
        q.tofile(raw)
        clip = float(np.mean(np.abs(q[(w0 - start):(w1 - start)].astype(np.int32)) >= 32767))
        log = np.loadtxt(flog)
        fw0, fw1 = w0 // 240, w1 // 240
        selw = log[fw0:fw1 + 10, 1].astype(int)
        sw = np.nonzero(np.diff(log[fw0 - 1:fw1 + 10, 1]))[0]
        acq_ms = -1
        sel_seq = log[fw0:, 1].astype(int)
        hit = np.nonzero(sel_seq == ideal)[0]
        if len(hit) and log[fw0, 1] != ideal:
            acq_ms = int(hit[0]) * 15
        elif log[fw0, 1] == ideal:
            acq_ms = 0
        out.append(dict(variant=vname, raw=raw, clip=clip, acq_ms=acq_ms, sel_start=int(log[fw0, 1]), sel_end=int(selw[-1]),
                        first_switch_ms=(int(sw[0]) * 15 if len(sw) else -1), n_switch=int(len(sw)),
                        ideal=ideal, init=init))
        raws.append(raw)
    model, cutoff, arena = PHRASES[phrase][1:]
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("\n".join(raws) + "\n")
    res = subprocess.run([MWW, os.path.join(MODELS, model), str(cutoff), "5", str(arena), lst],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    for o, line in zip(out, res):
        p, det, t_ms, avg, mx = line.split()
        o.update(detected=int(det), avg=float(avg), max=float(mx), t_ms=int(t_ms))
        o.update(phrase=phrase, var=var, dist=dist, az1=az1, daz=daz, seed=seed, effort=effort, noise=noise)
        os.remove(o.pop("raw"))
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)
    return out


VARIANT_SETS = {
    "base": {
        "stock2": ["mode=stock2"],
        "beam": ["mode=beam"],
    },
    # trim: lane-1 level relative to the simulated x10 front end. 0.1 = stock v1.0.3
    # level contract, 1.0 = Nov 25 / develop level (+20 dB mic gain reaches lane 1).
    "cand": {
        "A_stock": {"args": ["mode=stock2"], "trim": 0.1},
        "B_nov25": {"args": ["mode=beam"], "trim": 1.0},
        "B_lvl": {"args": ["mode=beam"], "trim": 0.1},
        "C_acq": {"args": ["mode=beam", "acq=1", "gate=fast"], "trim": 0.1},
        "C_acq_slowgate": {"args": ["mode=beam", "acq=1"], "trim": 0.1},
        "D_omni": {"args": ["mode=beam", "lane1=omni"], "trim": 0.1},
    },
    # A_stock_g1 has no x10 front-end gain at all (true v1.0.3 headroom: the input
    # only saturates at 0 dBFS); the beam variants saturate at -20 dBFS input like
    # the firmware's mic_gain_10x.
    "cand2": {
        "A_stock_g1": {"args": ["mode=stock2", "gain=1"], "trim": 1.0},
        "B_nov25": {"args": ["mode=beam"], "trim": 1.0},
        "B_lvl": {"args": ["mode=beam"], "trim": 0.1},
        "C_acq": {"args": ["mode=beam", "acq=1", "gate=fast"], "trim": 0.1},
        "D_omni": {"args": ["mode=beam", "lane1=omni"], "trim": 0.1},
        "D_omni_noNS": {"args": ["mode=beam", "lane1=omni", "ns=0"], "trim": 0.1},
    },
    # Branch defaults after front-end headroom: the x10 mic gain moves behind
    # the front end (input x1, lane 1 x10 after NS), so lane 1 keeps the
    # 25 Nov level (trim 1.0) without clipping the input.
    "v2": {
        "A_stock_g1": {"args": ["mode=stock2", "gain=1"], "trim": 1.0},
        "B_nov25": {"args": ["mode=beam"], "trim": 1.0},
        "C_bf": {"args": ["mode=beam", "acq=1", "gate=fast", "gain=1", "out_gain=10"], "trim": 1.0},
        "D_wwomni": {"args": ["mode=beam", "lane1=omni", "gain=1", "out_gain=10"], "trim": 1.0},
    },
    # Lane-1 level contract with front-end headroom: lane 1 at the v1.0.3 level
    # (no x10 after NS; AGC lane unchanged), which is what ESPHome's
    # micro_wake_word gain_factor 6 was tuned for. Same grid as v2.
    "v3": {
        "C_bf_l1": {"args": ["mode=beam", "acq=1", "gate=fast", "gain=1", "out_gain=1"], "trim": 1.0},
        "D_wwomni_l1": {"args": ["mode=beam", "lane1=omni", "gain=1", "out_gain=1"], "trim": 1.0},
    },
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="base")
    ap.add_argument("--out", default="results_base.json")
    ap.add_argument("--dists", default="0.25,0.5,1,2,3")
    ap.add_argument("--daz", default="0,90,180")
    ap.add_argument("--az1", default="0,67.5")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--efforts", default="60")
    ap.add_argument("--vars", default="v-,v0,v+")
    ap.add_argument("--noise", default="quiet")
    a = ap.parse_args()
    os.makedirs(os.path.join(HERE, "tmp"), exist_ok=True)
    variants = VARIANT_SETS[a.set] if a.set in VARIANT_SETS else json.load(open(a.set))
    jobs = [(p, v, float(d), float(z1), float(dz), s, float(e), nz, variants)
            for p in PHRASES for v in a.vars.split(",") for d in a.dists.split(",")
            for z1 in a.az1.split(",") for dz in a.daz.split(",") for s in range(a.seeds)
            for e in a.efforts.split(",") for nz in a.noise.split(",")]
    results = []
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        for r in ex.map(run_trial, jobs):
            results.extend(r)
    json.dump(results, open(os.path.join(HERE, a.out), "w"))
    print(len(jobs), "scenes", len(results), "runs")
