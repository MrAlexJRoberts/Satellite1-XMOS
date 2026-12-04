// Host stubs for lib_vnr: the VNR network is replaced by an oracle in sim_pipeline.c.
#include <string.h>
#include "vnr_features_api.h"
#include "vnr_inference_api.h"
void vnr_feature_state_init(vnr_feature_state_t *s) { memset(s, 0, sizeof(*s)); }
void vnr_extract_features(vnr_feature_state_t *s, bfp_s32_t *patch,
                          int32_t patch_data[VNR_PATCH_WIDTH * VNR_MEL_FILTERS], const bfp_complex_s32_t *X) {
  (void)s; (void)patch; (void)patch_data; (void)X;
}
int32_t vnr_inference_init() { return 0; }
void vnr_inference(float_s32_t *out, bfp_s32_t *features) { (void)features; out->mant = 0; out->exp = 0; }
