#!/bin/bash
set -e
T=$1; OUT=$2
TL=$T/tensorflow/lite
SRCS="$TL/micro/debug_log.cc $TL/micro/flatbuffer_utils.cc $TL/micro/memory_helpers.cc $TL/micro/micro_allocation_info.cc $TL/micro/micro_allocator.cc $TL/micro/micro_context.cc $TL/micro/micro_interpreter_context.cc $TL/micro/micro_interpreter_graph.cc $TL/micro/micro_interpreter.cc $TL/micro/micro_log.cc $TL/micro/micro_op_resolver.cc $TL/micro/micro_profiler.cc $TL/micro/micro_resource_variable.cc $TL/micro/micro_utils.cc $TL/micro/recording_micro_allocator.cc"
SRCS="$SRCS $(ls $TL/micro/kernels/*.cc | grep -v _test) $(ls $TL/micro/tflite_bridge/*.cc)"
SRCS="$SRCS $TL/kernels/kernel_util.cc $TL/micro/memory_planner/greedy_memory_planner.cc $TL/micro/memory_planner/linear_memory_planner.cc $TL/micro/arena_allocator/non_persistent_arena_buffer_allocator.cc $TL/micro/arena_allocator/persistent_arena_buffer_allocator.cc $TL/micro/arena_allocator/recording_single_arena_buffer_allocator.cc $TL/micro/arena_allocator/single_arena_buffer_allocator.cc $TL/core/c/common.cc $TL/core/api/flatbuffer_conversions.cc $TL/core/api/tensor_utils.cc $TL/kernels/internal/common.cc $TL/kernels/internal/quantization_util.cc $TL/kernels/internal/portable_tensor_utils.cc $TL/kernels/internal/tensor_utils.cc $TL/kernels/internal/tensor_ctypes.cc $TL/kernels/internal/reference/portable_tensor_utils.cc $TL/kernels/internal/reference/comparisons.cc $T/tensorflow/compiler/mlir/lite/core/api/error_reporter.cc $T/tensorflow/compiler/mlir/lite/schema/schema_utils.cc"
FLAGS="-O2 -std=c++17 -fno-exceptions -fno-rtti -fno-threadsafe-statics -DTF_LITE_STATIC_MEMORY -DTF_LITE_DISABLE_X86_NEON -DTF_LITE_USE_GLOBAL_CMATH_FUNCTIONS -DTF_LITE_USE_GLOBAL_MAX -DTF_LITE_USE_GLOBAL_MIN -I$T -I$T/third_party/gemmlowp -I$T/third_party/flatbuffers/include -I$T/third_party/ruy -I$T/third_party/kissfft -w"
mkdir -p $OUT
n=0; for s in $SRCS; do [ -f "$s" ] || { echo "missing $s"; continue; }; o=$OUT/$(echo $s | md5sum | cut -c1-10).o; echo "g++ $FLAGS -c $s -o $o"; done > $OUT/cmds.txt
xargs -P 8 -I{} sh -c "{}" < $OUT/cmds.txt
ar rcs $OUT/libtflm.a $OUT/*.o
echo built $(ls $OUT/*.o | wc -l) objects
