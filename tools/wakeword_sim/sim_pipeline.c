// Host replica of the Satellite1 four-mic tile-0 front end (and the stock 2-mic one) for
// offline experiments. Uses the firmware's own array sources (beamformer, selector,
// crossfade) and fwk_voice lib_ic / lib_ns built for the host with lib_xcore_math's
// reference implementation. AEC is not run (no playback in these scenarios: the AEC output
// equals the microphone input). The VNR network is replaced by an oracle: the per-frame
// prediction is vnr_hi in speech frames and vnr_lo otherwise, smoothed with the same EMA
// (alpha 0.97) the firmware applies, so gate and IC-hold timing follow the firmware.
//
// usage: sim_pipeline key=value ...
//   mode=stock2|beam  in=<4ch float32 E,W,N,S interleaved>  vad=<u8 per 240-sample frame>
//   out=<lane-1 float32>  [out0=<IC output float32>] [log=<per-frame selection log>]
//   gain=10 init_beam=0 ic=1 ns=1 vnr_hi=0.9 vnr_lo=0.1
//   alpha=0.95 margin=1.5 confirm=10 dwell=34 gate_raw=0
//   acq=0 acq_idle=40 acq_alpha=0.7 acq_margin=1.0 acq_confirm=3 acq_len=20 (fast initial acquisition)
//   gate=slow|fast gate_alpha=0.6 vnr_lag=2   (steering gate: IC-rate VNR EMA, or a fast EMA)
//   gain=10 out_gain=1   (input gain before the front end; lane-1 gain after NS, saturating)
//   lane1=beam|omni   (wake-word lane source: steered path or 4-mic sum without IC)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdint.h>

#include "ic.h"
#include "ns.h"
#include "beamformer.h"
#include "array_select.h"
#include "crossfade.h"

#define N 240

static const char *arg(int argc, char **argv, const char *key, const char *def) {
  size_t k = strlen(key);
  for (int i = 1; i < argc; i++)
    if (!strncmp(argv[i], key, k) && argv[i][k] == '=') return argv[i] + k + 1;
  return def;
}
static double argf(int argc, char **argv, const char *key, double def) {
  const char *v = arg(argc, argv, key, NULL);
  return v ? atof(v) : def;
}

static int32_t sat32(double v) {
  if (v >= 2147483647.0) return INT32_MAX;
  if (v <= -2147483648.0) return INT32_MIN;
  return (int32_t) lrint(v);
}

static ic_state_t ic;
static ns_state_t ns;
static array_beamformer_t bf;
static array_select_t sel;
static int32_t beams[ARRAY_BEAM_COUNT][N];

int main(int argc, char **argv) {
  const char *mode = arg(argc, argv, "mode", "beam");
  FILE *fin = fopen(arg(argc, argv, "in", ""), "rb");
  FILE *fvad = fopen(arg(argc, argv, "vad", ""), "rb");
  FILE *fout = fopen(arg(argc, argv, "out", ""), "wb");
  const char *out0p = arg(argc, argv, "out0", NULL);
  FILE *fout0 = out0p ? fopen(out0p, "wb") : NULL;
  const char *logp = arg(argc, argv, "log", NULL);
  FILE *flog = logp ? fopen(logp, "w") : NULL;
  if (!fin || !fvad || !fout) { fprintf(stderr, "bad files\n"); return 2; }

  const double gain = argf(argc, argv, "gain", 10.0);
  // Output gain on lane 1 after NS (firmware appconfARRAY_OUTPUT_GAIN), saturating.
  const double out_gain = argf(argc, argv, "out_gain", 1.0);
  long in_clipped = 0, in_total = 0;
  const int use_ic = (int) argf(argc, argv, "ic", 1);
  const int use_ns = (int) argf(argc, argv, "ns", 1);
  const double vnr_hi = argf(argc, argv, "vnr_hi", 0.9), vnr_lo = argf(argc, argv, "vnr_lo", 0.1);
  const int gate_raw = (int) argf(argc, argv, "gate_raw", 0);
  const int gate_fast = !strcmp(arg(argc, argv, "gate", "slow"), "fast");
  const double gate_alpha = argf(argc, argv, "gate_alpha", 0.6);
  const int vnr_lag = (int) argf(argc, argv, "vnr_lag", 2);   // VNR feature patch latency, frames
  const int lane1_omni = !strcmp(arg(argc, argv, "lane1", "beam"), "omni");
  const int beam_mode = !strcmp(mode, "beam");

  ic_init(&ic);
  if (!use_ic) ic.config_params.bypass = 1;
  ns_init(&ns);
  if (beam_mode) {
    if (array_beamformer_init(&bf) != 0) { fprintf(stderr, "bf init\n"); return 1; }
    array_select_init(&sel, ARRAY_BEAM_COUNT, (unsigned) argf(argc, argv, "init_beam", 0),
                      (float) argf(argc, argv, "alpha", 0.95), (float) argf(argc, argv, "margin", 1.5),
                      (unsigned) argf(argc, argv, "confirm", 10), (unsigned) argf(argc, argv, "dwell", 34));
#ifdef ARRAY_SELECT_HAS_ACQUISITION
    if (argf(argc, argv, "acq", 0) > 0) {
      array_select_set_acquisition(&sel, (unsigned) argf(argc, argv, "acq_idle", 40),
                                   (float) argf(argc, argv, "acq_alpha", 0.7),
                                   (float) argf(argc, argv, "acq_margin", 1.0),
                                   (unsigned) argf(argc, argv, "acq_confirm", 3),
                                   (unsigned) argf(argc, argv, "acq_len", 20));
    }
#endif
  }

  float inbuf[N * 4];
  int32_t mics[4][N];
  double vnr_ema = 0.5;  // IC_INIT_INPUT_VNR_PRED / output VNR init 0.5
  double vnr_fast = 0.5;
  int prev_speech = 0;
  uint8_t vhist[64] = {0};
  long frame = 0;
  while (fread(inbuf, sizeof(float), N * 4, fin) == N * 4) {
    uint8_t vin = 0;
    if (fread(&vin, 1, 1, fvad) != 1) vin = 0;
    // vad file: per-frame speech probability 0..255 (soft, SNR-dependent);
    // the predictor sees it vnr_lag frames late.
    vhist[frame % 64] = vin;
    const uint8_t v = frame >= vnr_lag ? vhist[(frame - vnr_lag) % 64] : 0;
    for (int i = 0; i < N; i++)
      for (int m = 0; m < 4; m++) {
        const double v = (double) inbuf[i * 4 + m] * gain * 2147483648.0;
        in_clipped += (v >= 2147483647.0 || v <= -2147483648.0);
        in_total++;
        mics[m][i] = sat32(v);
      }

    int32_t y[N], x[N], ic_out[N], ns_out[N], omni[N];
    unsigned selected = 0, raw_best = 0;
    float energy_db[ARRAY_BEAM_COUNT] = {0};
    if (beam_mode) {
      array_beamformer_process(&bf, (const int32_t (*)[N]) mics, beams, energy_db);
      for (unsigned b = 1; b < ARRAY_BEAM_COUNT; b++) if (energy_db[b] > energy_db[raw_best]) raw_best = b;
      const unsigned previous = sel.selected;
      (void) array_select_update(&sel, energy_db, gate_raw ? (v >= 128) : prev_speech);
      selected = sel.selected;
      if (selected != previous) {
        array_crossfade(beams[previous], beams[selected], y, N);
        array_crossfade(beams[array_beam_opposite(previous)], beams[array_beam_opposite(selected)], x, N);
      } else {
        memcpy(y, beams[selected], sizeof(y));
        memcpy(x, beams[array_beam_opposite(selected)], sizeof(x));
      }
    } else {
      memcpy(y, mics[0], sizeof(y));   // stock: IC target = E
      memcpy(x, mics[1], sizeof(x));   //        IC reference = W
    }

    // IC, with the oracle VNR in place of lib_vnr (input VNR drives adaption control).
    ic_filter(&ic, y, x, ic_out);
    const double pred = vnr_lo + (vnr_hi - vnr_lo) * (v / 255.0);
    vnr_ema = 0.97 * vnr_ema + 0.03 * pred;
    vnr_fast = gate_alpha * vnr_fast + (1.0 - gate_alpha) * pred;
    ic.vnr_pred_state.input_vnr_pred = f64_to_float_s32(vnr_ema);
    ic_adapt(&ic);
    prev_speech = gate_fast ? (vnr_fast > 0.5) : (vnr_ema > 0.5);

    int32_t *ns_in = ic_out;
    if (lane1_omni) {
      for (int i = 0; i < N; i++)
        omni[i] = (int32_t) (((int64_t) mics[0][i] + mics[1][i] + mics[2][i] + mics[3][i]) / 4);
      ns_in = omni;
    }
    if (use_ns) ns_process_frame(&ns, ns_out, ns_in);
    else memcpy(ns_out, ns_in, sizeof(ns_out));

    float o[N];
    for (int i = 0; i < N; i++) {
      double v = (double) ns_out[i] * out_gain;
      if (v > 2147483647.0) v = 2147483647.0;
      if (v < -2147483648.0) v = -2147483648.0;
      o[i] = (float) (v / 2147483648.0);
    }
    fwrite(o, sizeof(float), N, fout);
    if (fout0) {
      for (int i = 0; i < N; i++) o[i] = (float) (ic_out[i] / 2147483648.0);
      fwrite(o, sizeof(float), N, fout0);
    }
    if (flog) fprintf(flog, "%ld %u %d %.3f %.3f %u %.2f %u\n", frame, selected, v, vnr_ema, vnr_fast, raw_best,
                      beam_mode ? energy_db[raw_best] - energy_db[array_beam_opposite(raw_best)] : 0.0f,
                      beam_mode ? sel.confirm_count : 0u);
    frame++;
  }
  if (getenv("SIM_REPORT_CLIP")) fprintf(stderr, "input_clipped %ld of %ld\n", in_clipped, in_total);
  fclose(fin); fclose(fvad); fclose(fout);
  if (fout0) fclose(fout0);
  if (flog) fclose(flog);
  return 0;
}
