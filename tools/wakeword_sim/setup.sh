#!/usr/bin/env bash
# Fetch the bench's third-party inputs into tools/wakeword_sim/deps and build
# both binaries. Needs git, cmake, a C/C++ compiler, python3 with numpy+scipy.
# Usage: bash tools/wakeword_sim/setup.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPS="$HERE/deps"; mkdir -p "$DEPS"
clone() {  # url ref dir
  [ -d "$DEPS/$3" ] || git clone -q "$1" "$DEPS/$3"
  git -C "$DEPS/$3" checkout -q "$2"
}
clone https://github.com/espressif/esp-tflite-micro v1.3.3 esp-tflite-micro
clone https://github.com/kahrendt/ESPMicroSpeechFeatures v1.2.3 esp-micro-speech-features
clone https://github.com/esphome/micro-wake-word-models 40ff33f57f8fc6ad71a75ef085abbf742495b225 micro-wake-word-models
clone https://github.com/dscripka/openWakeWord 368c03716d1e92591906a84949bc477f3a834455 openWakeWord
mkdir -p "$DEPS/wav"
cp "$DEPS/openWakeWord/tests/data/alexa_test.wav" "$DEPS/openWakeWord/tests/data/hey_mycroft_test.wav" "$DEPS/wav/"
( cd "$DEPS/wav" && md5sum -c - <<'MD5'
28da4a7f858362de7125da6d75e163b4  alexa_test.wav
bfff65c411e56213082d8697eb286967  hey_mycroft_test.wav
MD5
)

# DSP pipeline replica (repo's lib_ic/lib_ns/lib_aec + array code, host build)
cmake -S "$HERE" -B "$HERE/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$HERE/build" -j

# micro_wake_word replica (TFLM reference kernels + ESPHome's feature frontend)
bash "$HERE/mww/build_tflm.sh" "$DEPS/esp-tflite-micro" "$HERE/mww/obj"
F="$DEPS/esp-micro-speech-features"
mkdir -p "$HERE/mww/fobj"
for c in "$F"/src/*.c; do
  gcc -O2 -w -I"$F/include" -I"$F/src" -c "$c" -o "$HERE/mww/fobj/$(basename "${c%.c}").o"
done
T="$DEPS/esp-tflite-micro"
g++ -O2 -std=c++17 -fno-exceptions -fno-rtti -DTF_LITE_STATIC_MEMORY \
  -I"$T" -I"$T/third_party/flatbuffers/include" -I"$T/third_party/gemmlowp" -I"$F/include" -I"$F/src" \
  "$HERE/mww/mww_run.cc" "$HERE/mww/obj/libtflm.a" "$HERE"/mww/fobj/*.o -lm -o "$HERE/mww/mww_run"
echo "ready: $HERE/build/sim_pipeline and $HERE/mww/mww_run"
