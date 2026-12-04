// Copyright 2026 Future Proof Homes
#ifndef VOICE_COMPAT_H_
#define VOICE_COMPAT_H_

#include "ic.h"
#include "vnr.h"

/* IC now owns only input VNR. Keep the output-spectrum VNR and smoothing used
 * by the pipelines' existing AGC gate, independently of IC adaptation. */
typedef struct {
    vnr_feature_state_t feature_state;
    float_s32_t input_vnr_pred;
    float_s32_t output_vnr_pred;
    /* Same output prediction with a short EMA (VOICE_FAST_VNR_ALPHA_Q30), for
     * decisions that must follow speech onsets: the IC-rate smoothing above
     * (alpha 0.97, ~0.5 s) takes ~0.3 s of continuous speech to cross 0.5. */
    float_s32_t output_vnr_fast;
} voice_output_vnr_state_t;

#ifndef VOICE_FAST_VNR_ALPHA_Q30
#define VOICE_FAST_VNR_ALPHA_Q30 (644245094)   /* 0.6 in Q2.30: ~2.5 frame time constant */
#endif

static inline int32_t voice_ic_init(ic_state_t *ic, voice_output_vnr_state_t *vnr)
{
    int32_t status = ic_init(ic);
    vnr_feature_state_init(&vnr->feature_state);
    vnr->input_vnr_pred = f32_to_float_s32(IC_INIT_INPUT_VNR_PRED);
    vnr->output_vnr_pred = f32_to_float_s32(0.5);
    vnr->output_vnr_fast = f32_to_float_s32(0.0);
    return status;
}

static inline void voice_ic_calc_vnr_pred(ic_state_t *ic, voice_output_vnr_state_t *vnr)
{
    float_s32_t prediction;
    ic_calc_vnr_pred(ic, &prediction);
    vnr->input_vnr_pred = ic->vnr_pred_state.input_vnr_pred;

    bfp_s32_t patch;
    int32_t DWORD_ALIGNED patch_data[VNR_PATCH_WIDTH * VNR_MEL_FILTERS];
    vnr_extract_features(&vnr->feature_state, &patch, patch_data, &ic->Error_bfp[0]);
    vnr_inference(&prediction, &patch);
    vnr->output_vnr_pred = float_s32_ema(vnr->output_vnr_pred, prediction,
                                      ic->vnr_pred_state.pred_alpha_q30);
    vnr->output_vnr_fast = float_s32_ema(vnr->output_vnr_fast, prediction, VOICE_FAST_VNR_ALPHA_Q30);
}

#endif
