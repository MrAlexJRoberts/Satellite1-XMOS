# Four-mic firmware: wake-word lane, beam acquisition and test procedure

Status: development branch `dev/four-mic-wakeword-acq`. Host-tested and
simulated only; **no XTC build and no hardware run has been made of these
changes yet.** The XTC toolchain is not available in the environment these
changes were made in (the builder image `ghcr.io/xmos/xcore_builder` and
xmos.com are not reachable from it), so the firmware is built by the
`Four-mic firmware` workflow in your own GitHub fork; see
[Builds, versions and artifacts](#builds-versions-and-artifacts).

## What micro_wake_word receives

The XMOS sends two I2S lanes to the ESP32. ESPHome feeds lane 0 to the voice
assistant (speech-to-text) and lane 1 to micro_wake_word. Lane 1 has never had
AGC; it carries the front end after noise suppression.

| Firmware | Mics | Input gain | Front end | Lane 0 (STT) | Lane 1 (wake word) |
|---|---|---|---|---|---|
| FPH v1.0.3 (stock) | 2 | ×1 | AEC 2Y×2X → IC (y = mic 0, x = mic 1) | → NS → AGC | → NS |
| FPH develop (1a6d871) | 4 | ×10 | AEC 4Y×1X → mean of 4 residuals → IC (y = mean, x = W) | → NS → AGC | → NS |
| four-mic `bf`, 25 Nov dev-latest (57d8831) | 4 | ×10 | AEC 4Y×1X → 8 delay-and-sum beams → selector (slow gate) → IC (y = look, x = opposite beam) | → NS → AGC | → NS (beamformed) |
| this branch, `bf` | 4 | ×1 (headroom) | as 25 Nov, with fast acquisition and fast steering gate | → NS → AGC (gain range ×10) | → NS (beamformed), v1.0.3 level |
| this branch, `bf_wwomni` (candidate) | 4 | ×1 (headroom) | lane 0 as `bf` | → NS → AGC (gain range ×10) | mean of 4 AEC residuals → own NS (no steering, no IC), v1.0.3 level |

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
    M2[4 PDM mics x1] --> A2[AEC 4Yx1X] --> B2[8 DAS beams]
    B2 --> S2["selector + acquisition<br/>gate: fast VNR (EMA 0.6)<br/>new spurt: re-seed, confirm 3"]
    S2 --> I2["IC y=look x=opposite"] --> N2[NS] --> G2["AGC<br/>gain range x10"] --> L0b[lane 0: STT]
    N2 -. bf build .-> W2["lane gain x1<br/>(v1.0.3 level)"]
    A2 -. bf_wwomni build .-> O2[mean of 4 residuals] --> N3[own NS] --> W2
    W2 --> L1b[lane 1: MWW]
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
* **Front-end headroom** (CMake `SAT1_ARRAY_FRONTEND_HEADROOM`, default on in
  the four-mic builds): the microphones enter AEC at ×1
  (`appconfMIC_INPUT_GAIN`) instead of the fixed ×10, so loud near-field
  speech is not clipped before the echo canceller. AEC, beams, IC, NS and VNR
  are level-independent (host test: identical ERLE with the microphones
  20 dB lower). The AGC's initial and maximum gain are scaled by 10
  (`appconfARRAY_AGC_GAIN_SCALE`), so lane 0 is unchanged.
* **Lane-1 level contract** (`appconfARRAY_WW_LANE_GAIN`, CMake
  `SAT1_ARRAY_WW_LANE_GAIN`, **default 1**): lane 1 is at the v1.0.3 level
  that ESPHome's micro_wake_word `gain_factor: 6` was tuned for. At 10 (the
  level of ×10-input builds) loud close speech clips in ESPHome's int16
  conversion; see the evidence below. Set 10 only for a hardware A/B test.
* **Omni wake-word lane** (`appconfARRAY_WW_LANE=ARRAY_WW_LANE_OMNI`): built
  as the separate evaluation firmware
  `satellite1_firmware_fixed_delay_4mic_bf_wwomni`. Costs a second NS instance
  on tile 0 (watch `t0_ns_ticks_max` and deadline misses in the diagnostics).
* Diagnostics wire format (resource 233, v1, 130 bytes) is unchanged, so the
  ESPHome diagnostics packages keep working.

## Evidence so far (simulation, tools/wakeword_sim)

Simulated only. 288 paired scenes per variant: 0.15–3 m, 60/70/78 dB SPL at
1 m, quiet and a TV-like interferer, previous talker at the same or the
opposite direction:

| Variant | Detected (288) | 0.15–0.25 m at 78 dB (32) | ESPHome int16 clipping (max) |
|---|---|---|---|
| stock v1.0.3 topology | 288 | 32 | 0.1% |
| 25 Nov `bf` (×10 input, ×10 lane) | 278 | 32 | 23.7% |
| this branch `bf` (headroom, lane ×1) | 286 | 32 | 0.0% |
| this branch `bf_wwomni` (headroom, lane ×1) | 288 | 32 | 0.3% |
| `bf_wwomni` with lane ×10 | 272 | 16 | 27.3% |

* Fast acquisition vs the 25 Nov build: 9 gained, 0 lost (p = 0.004); the
  selector reached the talker's beam in 135/144 changed-direction scenes,
  median 165 ms and p90 225 ms after phrase onset (25 Nov: 38/144, 615 ms).
* Lane 1 at ×10 made loud near-field speech clip in ESPHome: the omni lane
  missed 16 of 32 such scenes; at ×1 none (16 gained, 0 lost, p = 3·10⁻⁵).
  For the beam lane the level made no measurable difference (1 lost, p = 1).
  This is the near-field mechanism the bench reproduces; the ×10 input gain
  also clips the XMOS input itself at 78 dB within 0.15 m, which the headroom
  change removes.
* The omni lane matched stock on detections with slightly higher confidence
  (+0.005, p = 0.005) and was at least as good as the beam lane (2 gained,
  0 lost, p = 0.5).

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
the grid without deadline misses. With front-end headroom the "XMOS Raw
Clipped Samples" counter counts converter full scale: it should stay at 0
except for shouting into the device. The wwomni build runs a second NS
instance on tile 0: compare "XMOS NS Stage Max" and "XMOS DSP Deadline
Misses" between C and D; any deadline miss disqualifies D. Only if far-field
detection is clearly worse than B, repeat C with `SAT1_ARRAY_WW_LANE_GAIN=10`.

## Builds, versions and artifacts

**Why a device showed "v0.1.1.4".** The four-mic builds are v1.1.0-dev and
answer the DFU GET_VERSION request with the bytes `[1, 1, 0, 4, 0]`
(major, minor, patch, pre-release index 4 = dev, counter). The XMOS control
protocol changed its read-reply framing in cf1274b (protocol 0x11); ESPHome
v0.2.1 still reads the reply one byte early, so it shows
`[0, 1, 1, 0, 4]` = "v0.1.1.4". The image itself was fine; ESPHome mis-read
it. Relabelling `image_version` in ESPHome cannot fix that. Four-mic XMOS
images need the develop-based ESPHome branch (`dev/esphome-2026.11-compat` in
Satellite1-ESPHome); the v0.2.1 backport branch is only for stock v1.0.x
XMOS images.

**Version scheme** (`tools/ci/four_mic_version.py`, `four_mic_version.txt`):
a build of commit C is `v1.1.0-dev.N` with N = commits from the four-mic
anchor (57d8831) to C, 1..99 (upstream dev counters start at 100, so they
never collide). The XMOS reports `[1, 1, 0, 4, N]`; ESPHome's
`satellite1` component formats that as `v1.1.0-dev.N`, and its
memory_flasher turns `image_version: v1.1.0-dev.N` into the same five bytes,
so the version check after flashing compares like with like. The script
refuses a dirty tree and commits outside the anchor's history.

**Artifacts** (`.github/workflows/four-mic-firmware.yml`, `Four-mic firmware`):
per variant `<target>-<version>-<sha7>.xe`, `.factory.bin`, `.upgrade.bin`,
each with a bare-hex `.md5` (what ESPHome's memory_flasher reads) and a
`.sha256`, plus `<target>-<version>.esphome.yaml` (the `memory_flasher`
block for that image), `build-manifest.json` (version, bytes, commit,
`git describe`, builder image, checksums, XTC `-report` resource use per tile)
and `SHA256SUMS`. The staging script fails the build if `version.h`, the
embedded `git describe` string, the MD5 files or the file names disagree.

Run it from your fork: Actions → **Four-mic firmware** → Run workflow → branch
`dev/four-mic-wakeword-acq`. Do not run **Dev Build**: it publishes
releases. Real-time margin is not checked at build time; read "XMOS DSP
Deadline Misses" and "XMOS NS Stage Max" on the device.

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
