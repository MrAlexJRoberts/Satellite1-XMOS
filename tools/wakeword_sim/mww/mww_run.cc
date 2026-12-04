// Host replica of ESPHome 2026.11.2 micro_wake_word inference for one model.
// Frontend: esp-micro-speech-features v1.2.3 with ESPHome's preprocessor_settings.h.
// Model: TFLite Micro (esp-tflite-micro v1.3.3, reference kernels), same op set,
// same feature quantisation, stride handling, sliding window and detection rule
// (streaming_model.cpp / micro_wake_word.cpp).
//
// Usage: mww_run <model.tflite> <cutoff 0..1> <window> <arena> <list.txt>
//   list.txt: one raw little-endian int16 mono 16 kHz file per line.
// Output per file: <path> detected first_detect_ms max_avg max_prob
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <algorithm>
#include <fstream>

#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_resource_variable.h"
#include "tensorflow/lite/micro/micro_allocator.h"
#include "tensorflow/lite/schema/schema_generated.h"

extern "C" {
#include "frontend.h"
#include "frontend_util.h"
}

static const int FEATURE_SIZE = 40;

static std::vector<uint8_t> read_file(const std::string &p) {
  std::ifstream f(p, std::ios::binary);
  return std::vector<uint8_t>((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
}

static bool add_ops(tflite::MicroMutableOpResolver<20> &r) {
  return r.AddCallOnce() == kTfLiteOk && r.AddVarHandle() == kTfLiteOk && r.AddReshape() == kTfLiteOk &&
         r.AddReadVariable() == kTfLiteOk && r.AddStridedSlice() == kTfLiteOk && r.AddConcatenation() == kTfLiteOk &&
         r.AddAssignVariable() == kTfLiteOk && r.AddConv2D() == kTfLiteOk && r.AddMul() == kTfLiteOk &&
         r.AddAdd() == kTfLiteOk && r.AddMean() == kTfLiteOk && r.AddFullyConnected() == kTfLiteOk &&
         r.AddLogistic() == kTfLiteOk && r.AddQuantize() == kTfLiteOk && r.AddDepthwiseConv2D() == kTfLiteOk &&
         r.AddAveragePool2D() == kTfLiteOk && r.AddMaxPool2D() == kTfLiteOk && r.AddPad() == kTfLiteOk &&
         r.AddPack() == kTfLiteOk && r.AddSplitV() == kTfLiteOk;
}

int main(int argc, char **argv) {
  if (argc != 6) {
    fprintf(stderr, "usage: %s model.tflite cutoff window arena list.txt\n", argv[0]);
    return 2;
  }
  std::vector<uint8_t> model_data = read_file(argv[1]);
  const uint8_t cutoff = (uint8_t) (atof(argv[2]) * 255.0f);  // ESPHome: round(cutoff * 255) in codegen
  const int window = atoi(argv[3]);
  const size_t arena_size = (size_t) atoi(argv[4]);
  std::ifstream list(argv[5]);
  std::string path;

  tflite::MicroMutableOpResolver<20> resolver;
  if (!add_ops(resolver)) {
    fprintf(stderr, "op registration failed\n");
    return 1;
  }

  while (std::getline(list, path)) {
    if (path.empty()) continue;
    std::vector<uint8_t> raw = read_file(path);
    const int16_t *audio = reinterpret_cast<const int16_t *>(raw.data());
    const size_t n = raw.size() / 2;

    // Fresh model + frontend per clip (clips carry their own lead-in).
    static uint8_t var_arena[8192];  // ESPHome uses 1024 on ESP32; host pointers are 8 bytes
    std::vector<uint8_t> arena(arena_size + 16);
    tflite::MicroAllocator *ma = tflite::MicroAllocator::Create(var_arena, sizeof(var_arena));
    tflite::MicroResourceVariables *mrv = tflite::MicroResourceVariables::Create(ma, 20);
    tflite::MicroInterpreter interp(tflite::GetModel(model_data.data()), resolver, arena.data(), arena_size, mrv);
    if (interp.AllocateTensors() != kTfLiteOk) {
      fprintf(stderr, "AllocateTensors failed (arena %zu)\n", arena_size);
      return 1;
    }
    TfLiteTensor *input = interp.input(0);
    const int stride = input->dims->data[1];

    FrontendConfig cfg;
    cfg.window.size_ms = 30;
    cfg.window.step_size_ms = 10;
    cfg.filterbank.num_channels = FEATURE_SIZE;
    cfg.filterbank.lower_band_limit = 125.0;
    cfg.filterbank.upper_band_limit = 7500.0;
    cfg.noise_reduction.smoothing_bits = 10;
    cfg.noise_reduction.even_smoothing = 0.025;
    cfg.noise_reduction.odd_smoothing = 0.06;
    cfg.noise_reduction.min_signal_remaining = 0.05;
    cfg.pcan_gain_control.enable_pcan = 1;
    cfg.pcan_gain_control.strength = 0.95;
    cfg.pcan_gain_control.offset = 80.0;
    cfg.pcan_gain_control.gain_bits = 21;
    cfg.log_scale.enable_log = 1;
    cfg.log_scale.scale_shift = 6;
    FrontendState fs;
    if (!FrontendPopulateState(&cfg, &fs, 16000)) {
      fprintf(stderr, "frontend init failed\n");
      return 1;
    }

    std::vector<uint8_t> probs(window, 0);
    int last_n = 0, step = 0, ignore = -100;
    int first_detect_ms = -1;
    uint8_t max_prob = 0;
    uint32_t max_sum = 0;
    size_t pos = 0;
    int feature_index = 0;
    while (pos < n) {
      size_t chunk = std::min<size_t>(160, n - pos);
      size_t processed = 0;
      FrontendOutput out = FrontendProcessSamples(&fs, audio + pos, chunk, &processed);
      pos += processed;
      if (processed == 0) break;
      if (out.size == 0) continue;
      int8_t feat[FEATURE_SIZE];
      for (size_t i = 0; i < out.size; i++) {
        int32_t v = ((int32_t) out.values[i] * 256 + 333) / 666 + INT8_MIN;
        feat[i] = (int8_t) std::min<int32_t>(std::max<int32_t>(v, INT8_MIN), INT8_MAX);
      }
      feature_index++;
      step = step % stride;
      memmove(tflite::GetTensorData<int8_t>(input) + FEATURE_SIZE * step, feat, FEATURE_SIZE);
      ++step;
      if (step >= stride) {
        if (interp.Invoke() != kTfLiteOk) {
          fprintf(stderr, "invoke failed\n");
          return 1;
        }
        uint8_t p = interp.output(0)->data.uint8[0];
        if (++last_n == window) last_n = 0;
        probs[last_n] = p;
        max_prob = std::max(max_prob, p);
      }
      if (probs[last_n] < cutoff) ignore = std::min(ignore + 1, 0);
      if (ignore >= 0) {
        uint32_t sum = 0;
        for (auto q : probs) sum += q;
        max_sum = std::max(max_sum, sum);
        if (sum > (uint32_t) cutoff * window && first_detect_ms < 0) {
          first_detect_ms = feature_index * 10;
          // ESPHome resets probabilities after a detection.
          std::fill(probs.begin(), probs.end(), 0);
          ignore = -100;
        }
      }
    }
    FrontendFreeStateContents(&fs);
    printf("%s %d %d %.3f %.3f\n", path.c_str(), first_detect_ms >= 0 ? 1 : 0, first_detect_ms,
           max_sum / (255.0 * window), max_prob / 255.0);
  }
  return 0;
}
