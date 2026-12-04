// Copyright 2026 Future Proof Homes
//
// Hysteretic N-way selector used for both microphone-pair selection and beam
// selection. Scores are smoothed only on frames the caller marks as valid (e.g.
// speech present), and a switch needs a margin, sustained for a confirmation
// period, after a minimum dwell time. This keeps the output from hopping
// between candidates on noise or between words.

#ifndef ARRAY_SELECT_H_
#define ARRAY_SELECT_H_

#include <stdint.h>
#include "array_config.h"

#define ARRAY_SELECT_MAX_CANDIDATES  (ARRAY_BEAM_COUNT)

typedef struct {
    unsigned num_candidates;
    unsigned selected;
    unsigned challenger;
    unsigned confirm_count;
    unsigned frames_since_switch;
    uint32_t switch_count;
    int      scores_valid;
    float    score[ARRAY_SELECT_MAX_CANDIDATES];   /* smoothed scores */

    /* Tuning */
    float    alpha;            /* smoothing coefficient per valid frame */
    float    margin;           /* score units */
    unsigned confirm_frames;
    unsigned min_dwell_frames;

    /* Fast initial acquisition (disabled when acq_idle_frames == 0). */
    unsigned acq_idle_frames;  /* invalid frames that end a talk spurt */
    float    acq_alpha;
    float    acq_margin;
    unsigned acq_confirm_frames;
    unsigned acq_valid_frames; /* valid frames the fast parameters last */
    unsigned idle_count;       /* consecutive invalid frames */
    unsigned acq_remaining;    /* valid frames left in the current acquisition */
    uint32_t acq_count;        /* acquisitions started (diagnostics) */
} array_select_t;

#define ARRAY_SELECT_HAS_ACQUISITION 1

void array_select_init(array_select_t *s,
                       unsigned num_candidates,
                       unsigned initial,
                       float alpha,
                       float margin,
                       unsigned confirm_frames,
                       unsigned min_dwell_frames);

/* Feed one frame. raw_scores has num_candidates entries (higher is better).
 * An invalid frame clears pending confirmation, holds scores and selection,
 * and still advances the dwell counter. Returns 1 on a selection change. */
int array_select_update(array_select_t *s, const float *raw_scores, int valid);

/* Enable fast initial acquisition. After idle_frames consecutive invalid
 * frames (no speech), the next valid frame starts a new acquisition: the
 * smoothed scores, which still describe the previous talker, are discarded
 * and re-seeded from that frame, and for the next valid_frames valid frames
 * the selector uses alpha/margin/confirm_frames and no dwell requirement.
 * It then reverts to the normal tracking parameters. idle_frames == 0
 * disables acquisition (the default after array_select_init()). */
void array_select_set_acquisition(array_select_t *s,
                                  unsigned idle_frames,
                                  float alpha,
                                  float margin,
                                  unsigned confirm_frames,
                                  unsigned valid_frames);

/* Force a selection (e.g. a compile-time or host-requested override). */
void array_select_force(array_select_t *s, unsigned selected);

#endif /* ARRAY_SELECT_H_ */
