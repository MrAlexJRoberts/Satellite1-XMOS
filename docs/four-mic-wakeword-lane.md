# Four-mic firmware: wake-word lane, beam acquisition and test procedure

Status: development branch `dev/four-mic-wakeword-acq`. Host-tested and
simulated only; **no XTC build and no hardware run has been made of these
changes yet.**

## What micro_wake_word receives

The XMOS sends two I2S lanes to the ESP32. ESPHome feeds lane 0 to the voice
assistant (speech-to-text) and lane 1 to micro_wake_word. Lane 1 has never had
AGC; it carries the front end after noise suppression.

| Firmware | Mics | Input gain | Front end | Lane 0 (STT) | Lane 1 (wake word) |
|---|---|---|---|---|---|
| FPH v1.0.3 (stock) | 2 | ×1 | AEC 2Y×2X → IC (y = mic 0, x = mic 1) | → NS → AGC | → NS |
| FPH develop (1a6d871) | 4 | ×10 | AEC 4Y×1X → mean of 4 residuals → IC (y = mean, x = W) | → NS → AGC | → NS |
| four-mic `bf`, 25 Nov dev-latest (57d8831) | 4 | ×10 | AEC 4Y×1X → 8 delay-and-sum beams → selector (slow gate) → IC (y = look, x = opposite beam) | → NS → AGC | → NS (beamformed) |
| this branch, `bf` | 4 | ×10 | as 25 Nov, with fast acquisition and fast steering gate | → NS → AGC | → NS (beamformed) |
| this branch, `bf_wwomni` (candidate) | 4 | ×10 | lane 0 as `bf` | → NS → AGC | mean of 4 AEC residuals → own NS (no steering, no IC) |

So in the 25 Nov build lane 1 **is** beamformed (a suspicion in the community
report was that it was not). Two things differ from v1.0.3 on lane 1:

1. **Level.** The fixed ×10 input gain (added upstream after v1.0.3) reaches
   lane 1 unchanged. ESPHome's micro_wake_word `gain_factor: 6` was set for the
   v1.0.3 level, so lane 1 now has 20 dB less headroom before ESPHome's int16
   clamp, and the XMOS input itself saturates 20 dB earlier (−20 dBFS raw).
2. **Steering.** Lane 1 follows the beam selector. The selector was tuned for
   stable tracking: steering was gated by the IC-rate output VNR (EMA 0.97,
   about 0.3 s of continuous speech to cross 0.5), then needed 10 confirmed
   frames, starting from scores left by the previous talker. A short wake word
   from a new direction is therefore heard on the old beam, and the IC's
   reference (the opposite beam) then points at the talker.

```mermaid
flowchart LR
  subgraph before["25 Nov bf build"]
    M1[4 PDM mics x10] --> A1[AEC 4Yx1X] --> B1[8 DAS beams]
    B1 --> S1["selector<br/>gate: IC-rate VNR<br/>confirm 10, dwell 34"]
    S1 --> I1["IC y=look x=opposite"] --> N1[NS]
    N1 --> L1[lane 1: MWW]
    N1 --> G1[AGC] --> L0[lane 0: STT]
  end
```

```mermaid
flowchart LR
  subgraph after["this branch"]
    M2[4 PDM mics x10] --> A2[AEC 4Yx1X] --> B2[8 DAS beams]
    B2 --> S2["selector + acquisition<br/>gate: fast VNR (EMA 0.6)<br/>new spurt: re-seed, confirm 3"]
    S2 --> I2["IC y=look x=opposite"] --> N2[NS] --> G2[AGC] --> L0b[lane 0: STT]
    N2 -. bf build .-> L1b[lane 1: MWW]
    A2 -. bf_wwomni build .-> O2[mean of 4 residuals] --> N3[own NS] --> L1b
  end
```

## Changes on this branch

* **Fast steering gate** (`appconfARRAY_STEER_GATE_FAST`, default on in beam
  builds): `voice_compat.h` keeps a second, fast EMA (0.6) of the output VNR;
  the selector is gated on it. The AGC's VNR flag is unchanged.
* **Fast acquisition** (`appconfARRAY_FAST_ACQUISITION`, default on in beam
  builds, CMake `SAT1_ARRAY_FAST_ACQUISITION`): after 0.6 s without gated
  speech the next spurt discards the old scores, re-seeds from its first frame
  and uses α 0.7 / margin 1.0 dB / 3-frame confirmation / no dwell for 20 gated
  frames, then tracking resumes with the old hysteresis.
* **Lane-1 level contract** (`appconfARRAY_WW_LANE_STOCK_LEVEL`, CMake
  `SAT1_ARRAY_WW_STOCK_LEVEL`, **default off**): scales lane 1 by 1/10.
  Kept as an option because simulation showed no benefit (see below).
* **Omni wake-word lane** (`appconfARRAY_WW_LANE=ARRAY_WW_LANE_OMNI`): built
  as the separate evaluation firmware
  `satellite1_firmware_fixed_delay_4mic_bf_wwomni`. Costs a second NS instance
  on tile 0 (watch `t0_ns_ticks_max` and deadline misses in the diagnostics).
* Diagnostics wire format (resource 233, v1, 130 bytes) is unchanged, so the
  ESPHome diagnostics packages keep working.

## Evidence so far (simulation, tools/wakeword_sim)

On 192 simulated scenes (0.15–3 m, quiet and a TV-like interferer, previous
talker at the same or the opposite direction):

* 25 Nov `bf` lost 5 of 192 detections against stock, all with the interferer
  and the talker opposite the beam the previous talker left (90% vs 100% in
  that subset).
* Fast acquisition recovered 6 detections and lost none (p = 0.03); the beam
  reached the talker in a median 180 ms (p90 225 ms) after phrase onset.
* The omni lane matched stock on detections (100%) with slightly higher
  confidence, and beat the steered lane (8 gained, 0 lost, p = 0.008).
* Restoring the v1.0.3 lane level did not help.
* A near-field-only regression was not reproduced.

Details, limits and how to re-run: [tools/wakeword_sim/README.md](../tools/wakeword_sim/README.md).

## Hardware test procedure

Run on one Satellite1, same room, same ESPHome build; only the XMOS image
changes. Firmwares:

| ID | XMOS image |
|---|---|
| A | stock v1.0.3 (needs the v0.2.1-based ESPHome branch) or FPH `fixed_delay` of the same ESPHome generation |
| B | 25 Nov `fixed_delay_4mic_bf` (57d8831) |
| C | this branch `fixed_delay_4mic_bf` |
| D | this branch `fixed_delay_4mic_bf_wwomni` |

Grid (minimum): distances 0.25, 0.5, 1, 2, 3 m (5 m if the room allows) ×
azimuth 0–315° in 45° steps × talker mouth at sitting and standing height ×
at least two speakers (one being the reporter who saw the regression) ×
conditions: quiet, TV/radio at 60 dB(A) from a fixed direction, playback from
the Satellite1 itself at a typical volume. For each cell: 10 wake words, half
of them within 3 s after someone spoke from a different direction (to provoke
the stale beam), then one short and one long command.

Record per cell: wake-word detections (micro_wake_word logs and HA pipeline
events), false wakes per hour in a separate 2-hour run with TV on, STT text vs
the script, and from the diagnostics package: selected beam before/after the
wake word, beam switches, raw peak and raw clipped samples, VNR, front-end and
NS stage time, deadline misses, dropped mic frames. Logging level INFO for
`xmos_array`/`xmos_diag` during the test only.

Decision rule: adopt C if it is not worse than B anywhere and better in the
stale-beam cells; prefer D over C if D is at least as good as A (stock) across
the grid without deadline misses; keep the level option off unless raw clipping
counters show saturation at close range.

## Flashing and rollback (XMOS)

* Build artifacts come with `.md5` (bare hex, what the ESPHome memory_flasher
  expects), `.sha256` and `build-manifest.json`. Check the SHA-256 before use.
* Embed the `.factory.bin` and `.md5` in the ESP32 firmware (see the ESPHome
  example YAML), leave `xmos_auto_flash_on_boot: "false"`, then press
  **XMOS Flash Embedded FW**. The device reboots and reports the new version.
* Rollback: rebuild the ESP32 firmware with the previous XMOS image and MD5
  embedded and press the same button. If the XMOS no longer answers, the
  "XMOS Full Erase and Reinstall" button (debug package) reinstalls whatever
  image is embedded.
