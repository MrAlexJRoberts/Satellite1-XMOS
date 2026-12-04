"""Small room / 4-mic array simulator for Satellite1 experiments (simulation, not hardware).

Image-source method (Allen & Berkley) in a shoebox room with spherical propagation, so the
direct path is near-field-correct; fractional delays by windowed sinc. Diffuse background
noise is a superposition of plane waves from random directions with per-mic delays, which
gives the correct spatial coherence across the 32 mm-radius array. Units: pressure in Pa
re 20 uPa scaled so that 1.0 = microphone digital full scale (120 dB SPL by default).
"""
import numpy as np

FS = 16000
C = 343.0
RADIUS = 0.03208
# Firmware channel order and assumed angles: E 0, W 180, N 90, S 270 (counter-clockwise).
MIC_ANGLES = np.deg2rad([0.0, 180.0, 90.0, 270.0])


def mic_positions(center):
    c = np.asarray(center, float)
    return np.stack([c + RADIUS * np.array([np.cos(a), np.sin(a), 0.0]) for a in MIC_ANGLES])


def _frac_kernel(frac, taps=32):
    n = np.arange(-taps // 2 + 1, taps // 2 + 1)
    t = n[None, :] - frac[:, None]
    w = 0.5 + 0.5 * np.cos(np.pi * t / (taps // 2 + 1))
    return np.sinc(t) * w, n


def ism_rir(src, mics, room=(5.0, 4.0, 2.6), rt60=0.45, max_order=18, length_s=0.35):
    L = np.asarray(room, float)
    V = np.prod(L)
    S = 2 * (L[0] * L[1] + L[0] * L[2] + L[1] * L[2])
    alpha = min(0.95, 0.161 * V / (S * rt60))
    beta = np.sqrt(1 - alpha)
    o = np.arange(-max_order, max_order + 1)
    nx, ny, nz = np.meshgrid(o, o, o, indexing="ij")
    nx, ny, nz = nx.ravel(), ny.ravel(), nz.ravel()
    keep = (np.abs(nx) + np.abs(ny) + np.abs(nz)) <= max_order
    nx, ny, nz = nx[keep], ny[keep], nz[keep]
    imgs = []
    refl = []
    for px in (0, 1):
        for py in (0, 1):
            for pz in (0, 1):
                ix = (1 - 2 * px) * src[0] + 2 * nx * L[0]
                iy = (1 - 2 * py) * src[1] + 2 * ny * L[1]
                iz = (1 - 2 * pz) * src[2] + 2 * nz * L[2]
                imgs.append(np.stack([ix, iy, iz], 1))
                cnt = (np.abs(nx - px) + np.abs(nx) + np.abs(ny - py) + np.abs(ny) + np.abs(nz - pz) + np.abs(nz))
                refl.append(beta ** cnt)
    imgs = np.concatenate(imgs)
    refl = np.concatenate(refl)
    n_len = int(length_s * FS)
    h = np.zeros((len(mics), n_len))
    for m, mp in enumerate(mics):
        d = np.linalg.norm(imgs - mp, axis=1)
        delay = d / C * FS
        ok = delay < n_len - 20
        dly, amp = delay[ok], refl[ok] / d[ok]
        base = np.floor(dly).astype(int)
        ker, n = _frac_kernel(dly - base)
        idx = base[:, None] + n[None, :]
        good = (idx >= 0) & (idx < n_len)
        np.add.at(h[m], idx[good], (ker * amp[:, None])[good])
    return h


def diffuse_noise(n, mics, rng, k=64, spectrum="pink"):
    """Spherically isotropic noise: k plane waves, unit total power at each mic."""
    nfft = int(2 ** np.ceil(np.log2(n + 64)))
    f = np.fft.rfftfreq(nfft, 1 / FS)
    shape = np.ones_like(f)
    if spectrum == "pink":
        shape[1:] = 1 / np.sqrt(f[1:] / 100.0)
        shape[0] = 0
    out = np.zeros((len(mics), n))
    for _ in range(k):
        u = rng.normal(size=3)
        u /= np.linalg.norm(u)
        spec = (rng.normal(size=len(f)) + 1j * rng.normal(size=len(f))) * shape
        for m, mp in enumerate(mics):
            tau = -np.dot(mp - mics.mean(0), u) / C
            out[m] += np.fft.irfft(spec * np.exp(-2j * np.pi * f * tau), nfft)[:n]
    return out / np.sqrt(np.mean(out ** 2))


def place(device, dist, az_deg, mouth_z):
    a = np.deg2rad(az_deg)
    return np.array([device[0] + dist * np.cos(a), device[1] + dist * np.sin(a), mouth_z])


def render(speech, h):
    return np.stack([np.convolve(speech, h[m])[: len(speech) + h.shape[1]] for m in range(h.shape[0])])
