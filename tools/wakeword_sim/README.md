# Wake-word lane simulation bench

Host replica of the path from the four microphones to an ESPHome
micro_wake_word decision, used to compare XMOS front ends on the wake-word
lane (I2S lane 1). **Everything here is simulated. It is not a hardware test
and does not replace one** (see "What this does not show").

## What it runs

```
 speech wav ──► image-source room (8 × 7 × 2.7 m, RT60 ≈ 0.45 s), 4 mics on the
 (openWakeWord   Satellite1 geometry (E, W, N, S, r = 32.08 mm) + diffuse pink
  test clips)    noise (+ optional speech-shaped interferer at 225°, 2.5 m)
        │
        ▼
 build/sim_pipeline   this repo's C: fractional-delay beams, beam selector,
                      crossfade, lib_ic, lib_ns (host builds, xcore_math
                      reference implementation); stock 2-mic or beam front end
        │  lane 1 (float)
        ▼
 ESPHome mic path     Q31 → ×gain_factor 6 → int16 clamp (as micro_wake_word's
                      microphone source in ESPHome 2026.11.2)
        │
        ▼
 mww/mww_run          TFLite Micro v1.3.3 + esp-micro-speech-features v1.2.3
                      with ESPHome's frontend settings, streaming stride,
                      sliding window 5 and the detection rule of
                      micro_wake_word 2026.11.2; models "alexa" (cutoff 0.90)
                      and "hey_mycroft" (0.95) from micro-wake-word-models v2
```

Each scene: 3 s of background (IC and NS settle), a previous talker at 1.5 m
saying the other phrase twice (steers the beam there), 2 s gap, then the wake
phrase from a new direction and distance, then 1.2 s of background.

VNR is not the neural lib_vnr: each frame gets a speech probability from the
local SNR at one microphone (logistic, centre +2 dB, 2.5 dB scale), delayed 2
frames for the feature patch. The IC adapts on its IC-rate EMA (0.97) exactly
as the pipeline does.

## Variants (`--set cand2`, before front-end headroom)

| Name | Front end for lane 1 | Lane level |
|---|---|---|
| `A_stock_g1` | stock v1.0.3 topology: IC y = E, x = W, NS; no ×10 input gain | v1.0.3 |
| `B_nov25` | 25 Nov build: 8 beams, slow gate, IC y = look, x = opposite, NS | +20 dB (×10 reaches lane 1) |
| `B_lvl` | as B | scaled back to v1.0.3 |
| `C_acq` | as B with fast acquisition + fast steering gate (this branch's default) | v1.0.3 |
| `D_omni` | mean of the 4 mics + its own NS (no steering, no IC) — `fixed_delay_4mic_bf_wwomni` | v1.0.3 |
| `D_omni_noNS` | as D without NS | v1.0.3 |

## Results (`results/results_cand2.json`, 192 scenes × 6 variants)

Detection rate / mean of the per-run average probability. Scenes: 2 phrases ×
6 distances (0.15–3 m) × 2 talker angles × previous talker at 0° or 180°
from the new one × 2 efforts (60 and 70 dB SPL at 1 m) × quiet / TV-like.

| Condition | A_stock_g1 | B_nov25 | B_lvl | C_acq | D_omni | D_omni_noNS |
|---|---|---|---|---|---|---|
| All 192 scenes | 100% / 0.970 | 97% / 0.967 | 96% / 0.963 | 99% / 0.969 | 100% / 0.976 | 99% / 0.970 |
| Quiet | 100% / 0.971 | 100% / 0.970 | 100% / 0.968 | 100% / 0.971 | 100% / 0.976 | 100% / 0.975 |
| TV-like interferer | 100% / 0.970 | 95% / 0.964 | 92% / 0.958 | 98% / 0.968 | 100% / 0.976 | 98% / 0.965 |
| TV, talker opposite the stale beam | 100% / 0.971 | 90% / 0.953 | 83% / 0.941 | 96% / 0.960 | 100% / 0.975 | 98% / 0.965 |
| 0.15–0.25 m, 70 dB | 100% / 0.971 | 100% / 0.976 | 100% / 0.974 | 100% / 0.977 | 100% / 0.981 | 100% / 0.969 |

Paired tests over the same 192 scenes (McNemar on detections, Wilcoxon on
average probability):

* B_nov25 vs stock: 5 detections lost, 0 gained (p = 0.06), all with the
  interferer and the talker opposite the beam left by the previous talker.
* C_acq vs B_lvl: 6 gained, 0 lost (p = 0.03). The selector reached the
  talker's beam within the run in 89/96 changed-direction scenes, median
  180 ms and p90 225 ms after phrase onset (baseline: 21/96, median 630 ms).
* D_omni vs B_lvl: 8 gained, 0 lost (p = 0.008); vs stock: no detection
  difference, average probability +0.006 (p = 0.015). NS on the omni lane
  helps (+0.006, p = 0.008).
* Lane level: scaling lane 1 back to the v1.0.3 level did not help
  (B_lvl vs B_nov25: −0.004, p = 0.09; worse in the stale-beam/TV subset).
  ESPHome's int16 clamp clipped 2.4% of lane samples at 0.15 m / 70 dB with
  the +20 dB lane, and detection there was still 100%.
* A near-field-specific regression was **not** reproduced.

## Front-end headroom and the lane-1 level (`--set v2`, `--set v3`)

`results/results_v2.json` and `results/results_v3.json`: 288 scenes per
variant (as above plus a third effort, 78 dB SPL at 1 m). Summary tables:
`results/summary_v2_v3.txt`.

| Name | Input gain | Lane 1 after NS | Front end |
|---|---|---|---|
| `A_stock_g1` | ×1 | v1.0.3 level | stock 2-mic topology |
| `B_nov25` | ×10 before AEC | ×10 level | 25 Nov beam build, slow gate |
| `C_bf` | ×1 (headroom) | ×10 | beam, fast acquisition + fast gate |
| `D_wwomni` | ×1 (headroom) | ×10 | omni lane with its own NS |
| `C_bf_l1` | ×1 (headroom) | ×1 (v1.0.3 level) | as C — **branch default** |
| `D_wwomni_l1` | ×1 (headroom) | ×1 (v1.0.3 level) | as D — **branch default** |

| Variant | Detected (288) | ≥ 2 m (96) | 0.15–0.25 m at 78 dB (32) | ESPHome int16 clipping, mean / max |
|---|---|---|---|---|
| A_stock_g1 | 288 | 96 | 32 | 0.00% / 0.1% |
| B_nov25 | 278 | 90 | 32 | 1.04% / 23.7% |
| C_bf | 287 | 95 | 32 | 0.94% / 24.5% |
| D_wwomni | 272 | 96 | 16 | 4.27% / 27.3% |
| C_bf_l1 | 286 | 94 | 32 | 0.00% / 0.0% |
| D_wwomni_l1 | 288 | 96 | 32 | 0.01% / 0.3% |

Paired over the same 288 scenes (exact McNemar on detections, Wilcoxon on
average probability):

* Lane 1 at ×10 makes loud near-field speech clip in ESPHome's conversion
  (gain_factor 6, int16): the omni lane missed 16 of 32 scenes at
  0.15–0.25 m / 78 dB. D_wwomni_l1 vs D_wwomni: 16 gained, 0 lost
  (p = 3·10⁻⁵), average probability +0.026 (p = 7·10⁻⁵).
* For the beam lane the level made no measurable difference: C_bf_l1 vs
  C_bf 0 gained, 1 lost (p = 1), probability −0.0003 (p = 0.97); the one
  scene is 3 m, 60 dB, TV-like interferer.
* Fast acquisition (C vs B_nov25): 9 gained, 0 lost (p = 0.004); the selector
  reached the talker's beam in 135/144 changed-direction scenes, median
  165 ms and p90 225 ms after phrase onset (B_nov25: 38/144, median 615 ms).
* D_wwomni_l1 vs stock: no detection difference, probability +0.005
  (p = 0.005); vs C_bf_l1: 2 gained, 0 lost (p = 0.5), +0.0065 (p = 0.001).

Hence the branch default: input ×1 with the AGC gain range scaled by 10
(lane 0 unchanged), and lane 1 at the v1.0.3 level that ESPHome's
gain_factor 6 was tuned for (`SAT1_ARRAY_WW_LANE_GAIN=1`; 10 gives the
×10-input level for hardware A/B tests). Input clipping itself (×10 before
AEC, `SIM_REPORT_CLIP=1`, `results/input_clipping_78dB.txt`): at 78 dB,
1277–1711 clipped input samples per run at 0.05 m and 625–762 at 0.15 m with
×10, none with ×1. In this bench that input clipping did not cost detections
by itself; it is non-linear distortion ahead of the echo canceller, which
the bench does not exercise (no playback).

## What this does not show

Real microphones, their sensitivity and the XMOS input saturation point at
real levels; the neural VNR; reverberation and noise of real rooms; real TV
audio (the interferer here is modulated noise that VNR treats as noise); AEC
during playback; timing on the XU316; more than two wake-word models and one
talker per phrase. Detection rates near 100% leave little room: the useful
signal is in the stressed subset and in the paired probability differences.

## Running it

```
bash tools/wakeword_sim/setup.sh          # fetches pinned deps into deps/, builds both binaries
cd tools/wakeword_sim
python3 -I wakeexp.py --set cand2 --dists 0.15,0.25,0.5,1,2,3 --az1 10,55 --daz 0,180 \
    --vars v0 --efforts 60,70 --noise quiet,tv --out results/mine.json
python3 -I summ.py results/mine.json noise,daz
```

The full grid takes about 30 minutes on two cores. A slice re-run with the
packaged bench reproduced the stored results exactly (12/12 runs).
