// Copyright 2026 Future Proof Homes

#include <stdio.h>
#include <stdint.h>
#include "audio_pipeline_dsp.h"

#if !appconfAUDIO_PIPELINE_SKIP_NS
/* Stub only the DSP; the test exercises the firmware's actual routing code. */
void ns_process_frame(ns_state_t *state, int32_t output[NS_FRAME_ADVANCE],
                      const int32_t input[NS_FRAME_ADVANCE])
{
    (void)state;
    for (unsigned i = 0; i < NS_FRAME_ADVANCE; i++) {
        output[i] = input[i] / 2;
    }
}
#endif

/* Lane 1 after array_finish_ww_lane() for a lane value v entering it. */
static int32_t ww_lane_expected(int32_t v)
{
#if appconfARRAY_WW_LANE == ARRAY_WW_LANE_OMNI && !appconfAUDIO_PIPELINE_SKIP_NS
    v /= 2;   /* the stub NS above */
#endif
#if appconfARRAY_WW_LANE_STOCK_LEVEL
    v = (int32_t)(((int64_t)v * 0x1999999A + 0x80000000LL) >> 32);
#endif
    return v;
}

int main(void)
{
    frame_data_t frame = {0};
    for (unsigned i = 0; i < ARRAY_FRAME_ADVANCE; i++) {
        frame.samples[0][i] = 2000 + 2 * (int32_t)i;
        for (unsigned m = 1; m < ARRAY_MIC_COUNT; m++) {
            frame.samples[m][i] = 4000 * (int32_t)m - 20 * (int32_t)i;   /* other AEC residuals */
        }
        frame.aec_reference_audio_samples[0][i] = 100;
        frame.aec_reference_audio_samples[1][i] = -100;
    }
    /* The omni lane is captured from the residuals before the front end runs. */
    int32_t omni[ARRAY_FRAME_ADVANCE];
#if appconfARRAY_WW_LANE == ARRAY_WW_LANE_OMNI
    array_ww_lane_omni_capture(&frame);
    for (unsigned i = 0; i < ARRAY_FRAME_ADVANCE; i++) {
        int64_t sum = 0;
        for (unsigned m = 0; m < ARRAY_MIC_COUNT; m++) sum += frame.samples[m][i];
        omni[i] = (int32_t)(sum >> 2);
        if (frame.aec_reference_audio_samples[1][i] != omni[i]) {
            fprintf(stderr, "Unexpected omni capture at sample %u\n", i);
            return 1;
        }
    }
#else
    (void)omni;
#endif

    array_process_ns_frame(NULL, &frame);
    array_finish_ww_lane(NULL, &frame);

    for (unsigned i = 0; i < ARRAY_FRAME_ADVANCE; i++) {
        int32_t expected = 2000 + 2 * (int32_t)i;
#if !appconfAUDIO_PIPELINE_SKIP_NS
        expected /= 2;
#endif
#if appconfARRAY_WW_LANE == ARRAY_WW_LANE_OMNI
        const int32_t lane1 = ww_lane_expected(omni[i]);
#else
        const int32_t lane1 = ww_lane_expected(expected);
#endif
        if (frame.samples[0][i] != expected ||
            frame.aec_reference_audio_samples[1][i] != lane1 ||
            frame.aec_reference_audio_samples[0][i] != 100) {
            fprintf(stderr, "Unexpected NS routing at sample %u\n", i);
            return 1;
        }
    }
#if appconfARRAY_WW_LANE_STOCK_LEVEL
    /* Level contract: exact 1/10 on representative values, full range safe. */
    {
        static const int32_t in[] = { 0, 10, -10, 1000000000, -1000000000, INT32_MAX, INT32_MIN, 5, -5 };
        static const int32_t out[] = { 0, 1, -1, 100000000, -100000000, 214748365, -214748365, 1, -1 };
        int32_t v[ARRAY_FRAME_ADVANCE] = {0};
        for (unsigned k = 0; k < sizeof(in) / sizeof(in[0]); k++) v[k] = in[k];
        array_ww_lane_stock_level(v);
        for (unsigned k = 0; k < sizeof(in) / sizeof(in[0]); k++) {
            if (v[k] != out[k]) {
                fprintf(stderr, "stock level: %d -> %d, expected %d\n", (int)in[k], (int)v[k], (int)out[k]);
                return 1;
            }
        }
    }
#endif
    return 0;
}
