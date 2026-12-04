// Copyright 2022-2024 XMOS LIMITED.
// This Software is subject to the terms of the XMOS Public Licence: Version 1.

#ifndef APP_CONF_H_
#define APP_CONF_H_

/* Auto-generated firmware-version file */
#include "version.h"

/* Intertile port settings */
#define appconfGPIO_T0_RPC_PORT        1
#define appconfGPIO_T1_RPC_PORT        2
#define appconfAUDIOPIPELINE_PORT      7


/* Application tile specifiers */
#include "platform/driver_instances.h"
#define FS_TILE_NO                      FLASH_TILE_NO //currently not used, is it?


/* Audio Pipeline Configuration */
#define appconfAUDIO_CLOCK_FREQUENCY            MIC_ARRAY_CONFIG_MCLK_FREQ
#define appconfPDM_CLOCK_FREQUENCY              MIC_ARRAY_CONFIG_PDM_FREQ
#define appconfAUDIO_PIPELINE_SAMPLE_RATE       16000
#define appconfAUDIO_PIPELINE_CHANNELS          MIC_ARRAY_CONFIG_MIC_COUNT

/*
 * Channel counts. appconfAUDIO_PIPELINE_CHANNELS was used both for the number
 * of PDM microphones and for unrelated 2-channel layouts (I2S frames, the
 * loudspeaker reference). The constants below separate those uses so the
 * microphone count can change. In the 2-mic production build every one of
 * them is 2, so generated code is unchanged there.
 */
#define appconfAUDIO_PIPELINE_MIC_CHANNELS      MIC_ARRAY_CONFIG_MIC_COUNT
#define appconfAUDIO_PIPELINE_REF_CHANNELS      2   /* stereo loudspeaker reference from the speaker path */
#define appconfAUDIO_SPK_CHANNELS               2   /* speaker path channels (stereo) */
#define appconfI2S_FRAME_CHANNELS               2   /* samples per I2S frame on one data line (stereo) */

/* Channels carried from tile 1 to tile 0 in frame_data_t.samples. */
#ifndef appconfAUDIO_PIPELINE_PROC_CHANNELS
#define appconfAUDIO_PIPELINE_PROC_CHANNELS     2
#endif

/*
 * Frame layout handed to audio_pipeline_output() by every reference pipeline:
 * samples[PROC], aec_reference_audio_samples[REF], mic_samples_passthrough[MIC].
 * Index of the processed output in lane 0 and of the NS-only audio (stored in
 * reference slot 1) in lane 1 of the I2S output to the ESP32.
 */
#define appconfAUDIO_PIPELINE_OUT_IDX_AGC       0
#define appconfAUDIO_PIPELINE_OUT_IDX_NS        (appconfAUDIO_PIPELINE_PROC_CHANNELS + 1)

/* Fixed gain applied to every microphone sample before processing (main.c).
 * x10 (+20 dB) is the upstream default. The four-mic pipelines take the input
 * at x1 instead (SAT1_ARRAY_FRONTEND_HEADROOM), keeping the converter's full
 * range, and scale the AGC gain range by 10 (appconfARRAY_AGC_GAIN_SCALE) so
 * lane 0 is unchanged below the old clipping point; lane 1 follows
 * appconfARRAY_WW_LANE_GAIN (audio_pipeline_dsp.h). */
#ifndef appconfMIC_INPUT_GAIN
#define appconfMIC_INPUT_GAIN                   10
#endif

/* Extra device-control servicers registered by the selected audio pipeline
 * (the array diagnostics servicer in the four-mic builds). */
#ifndef appconfARRAY_DIAG_SERVICER_COUNT
#define appconfARRAY_DIAG_SERVICER_COUNT        0
#endif

#ifndef appconfAUDIO_SPK_PL_SR_FACTOR
#define appconfAUDIO_SPK_PL_SR_FACTOR           3
#endif

/* If in channel sample format, appconfAUDIO_PIPELINE_FRAME_ADVANCE == MIC_ARRAY_CONFIG_SAMPLES_PER_FRAME*/
#define appconfAUDIO_PIPELINE_FRAME_ADVANCE     MIC_ARRAY_CONFIG_SAMPLES_PER_FRAME
#define appconfAUDIO_SPK_PIPELINE_FRAME_ADVANCE appconfAUDIO_SPK_PL_SR_FACTOR * appconfAUDIO_PIPELINE_FRAME_ADVANCE

/**
 * A positive delay will delay mics
 * A negative delay will delay ref
 */
#define appconfINPUT_SAMPLES_MIC_DELAY_MS        0

#ifndef appconfPIPELINE_BYPASS
#define appconfPIPELINE_BYPASS 0
#endif

#if appconfPIPELINE_BYPASS
#define appconfAUDIO_PIPELINE_SKIP_STATIC_DELAY  1
#define appconfAUDIO_PIPELINE_SKIP_AEC           1
#define appconfAUDIO_PIPELINE_SKIP_IC_AND_VNR    1
#define appconfAUDIO_PIPELINE_SKIP_NS            1
#define appconfAUDIO_PIPELINE_SKIP_AGC           1
#endif

#ifndef appconfAUDIO_PIPELINE_SKIP_STATIC_DELAY
#define appconfAUDIO_PIPELINE_SKIP_STATIC_DELAY  0
#endif

#ifndef appconfAUDIO_PIPELINE_SKIP_AEC
#define appconfAUDIO_PIPELINE_SKIP_AEC           0
#endif

#ifndef appconfAUDIO_PIPELINE_SKIP_IC_AND_VNR
#define appconfAUDIO_PIPELINE_SKIP_IC_AND_VNR    0
#endif

#ifndef appconfAUDIO_PIPELINE_SKIP_NS
#define appconfAUDIO_PIPELINE_SKIP_NS            0
#endif

#ifndef appconfAUDIO_PIPELINE_SKIP_AGC
#define appconfAUDIO_PIPELINE_SKIP_AGC           0
#endif

#ifndef appconfAUDIO_PIPELINE_STORE_IC_AUDIO 
#define appconfAUDIO_PIPELINE_STORE_IC_AUDIO     1
#endif

#ifndef appconfAUDIO_PIPELINE_STORE_NS_AUDIO
#define appconfAUDIO_PIPELINE_STORE_NS_AUDIO     1
#endif

#ifndef appconfI2S_ENABLED
#define appconfI2S_ENABLED         1
#endif

#ifndef appconfI2S_AUDIO_SAMPLE_RATE
#define appconfI2S_AUDIO_SAMPLE_RATE appconfAUDIO_PIPELINE_SAMPLE_RATE
#endif

#ifndef appconfI2S_ESP_ENABLED
#define appconfI2S_ESP_ENABLED     0
#endif

#define appconfI2S_AUDIO_INPUTS    1
#define appconfI2S_AUDIO_OUTPUTS   2

#ifndef appconfEXTERNAL_MCLK
#define appconfEXTERNAL_MCLK       0
#endif

/*
 * This option sends all 6 16 KHz channels (two channels of processed audio,
 * stereo reference audio, and stereo microphone audio) out over a single
 * 48 KHz I2S line.
 */
#ifndef appconfI2S_TDM_ENABLED
#define appconfI2S_TDM_ENABLED     0
#endif

#define appconfI2S_MODE_MASTER     0
#define appconfI2S_MODE_SLAVE      1
#ifndef appconfI2S_MODE
#define appconfI2S_MODE            appconfI2S_MODE_MASTER
#endif

#define appconfSPI_AUDIO_RELEASE   0
#define appconfSPI_AUDIO_TESTING   1
#ifndef appconfSPI_AUDIO_MODE
#define appconfSPI_AUDIO_MODE      appconfSPI_AUDIO_TESTING
#endif


#include "app_conf_check.h"

/* I/O and interrupt cores for Tile 0 */
#define appconfSPI_IO_CORE                      1 /* Must be kept off core 0 with the RTOS tick ISR */
#define appconfSPI_INTERRUPT_CORE               2 /* Must be kept off I/O cores. */

/* I/O and interrupt cores for Tile 1 */
#define appconfPDM_MIC_IO_CORE                  1 /* Must be kept off core 0 with the RTOS tick ISR */
#define appconfI2S_IO_CORE                      2 /* Must be kept off core 0 with the RTOS tick ISR */
#define appconfI2C_IO_CORE                      5 /* Must be kept off core 0 with the RTOS tick ISR */
#define appconfPDM_MIC_INTERRUPT_CORE           4 /* Must be kept off I/O cores. Best kept off core 0 with the tick ISR. */
#define appconfI2S_INTERRUPT_CORE               5 /* Must be kept off I/O cores. Best kept off core 0 with the tick ISR. */
#define appconfI2C_INTERRUPT_CORE               4 /* Must be kept off I/O cores. */

/* Task Priorities */
#define appconfSTARTUP_TASK_PRIORITY              (configMAX_PRIORITIES/2 + 5)
#define appconfAUDIO_PIPELINE_TASK_PRIORITY       (configMAX_PRIORITIES / 2)
#define appconfGPIO_RPC_HOST_PRIORITY             (configMAX_PRIORITIES/2 + 2)
#define appconfGPIO_TASK_PRIORITY                 (configMAX_PRIORITIES/2 + 2)
#define appconfI2C_TASK_PRIORITY                  (configMAX_PRIORITIES/2 + 2)
#define appconfSPI_TASK_PRIORITY                  (configMAX_PRIORITIES/2 + 1)
#define appconfQSPI_FLASH_TASK_PRIORITY           (configMAX_PRIORITIES/2 + 0)
#define appconfLED_TASK_PRIORITY                  (configMAX_PRIORITIES / 2 - 1)

/* Software PLL settings for mclk recovery configurations */
/* see fractions.h and register_setup.h for other pll settings */
#define appconfLRCLK_NOMINAL_HZ     appconfI2S_AUDIO_SAMPLE_RATE
#define appconfBCLK_NOMINAL_HZ      (appconfLRCLK_NOMINAL_HZ * 64)
#define PLL_RATIO                   (MIC_ARRAY_CONFIG_MCLK_FREQ / appconfLRCLK_NOMINAL_HZ)
#define PLL_CONTROL_LOOP_COUNT_INT  512  // How many refclk ticks (LRCLK) per control loop iteration. Aim for ~100Hz
#define PLL_PPM_RANGE               1000 // Max allowable diff in clk count. For the PID constants we
                                         // have chosen, this number should be larger than the number
                                         // of elements in the look up table as the clk count diff is
                                         // added to the LUT index with a multiplier of 1. Only used for INT mclkless


#endif /* APP_CONF_H_ */
