cmake_minimum_required(VERSION 3.21)
project(sat1_sim C)
set(CMAKE_C_STANDARD 11)
set(REPO_ROOT ${CMAKE_CURRENT_LIST_DIR}/../..)
set(MOD ${REPO_ROOT}/modules)
set(V ${MOD}/voice/modules)
set(XMATH_ROOT ${MOD}/core/modules/xcore_math/lib_xcore_math/lib_xcore_math)
if(NOT ARRAY_SRC_DIR)
    set(ARRAY_SRC_DIR ${REPO_ROOT}/satellite-xmos-firmware/audio_pipelines/array)
endif()
set(ARRAY_SRC ${ARRAY_SRC_DIR})
add_subdirectory(${XMATH_ROOT} ${CMAKE_BINARY_DIR}/lib_xcore_math)
target_link_libraries(lib_xcore_math PUBLIC m)
add_library(voice_host STATIC
    ${V}/lib_ic/src/ic.c ${V}/lib_ic/src/ic_low_level.c
    ${V}/lib_ns/src/ns_impl.c ${V}/lib_ns/src/ns_low_level.c
    ${V}/lib_aec/src/aec_impl.c ${V}/lib_aec/src/aec_priv_impl.c ${V}/lib_aec/src/aec_l2_impl.c
    stubs/vnr_stub.c)
target_include_directories(voice_host PUBLIC ${V}/lib_ic/api ${V}/lib_ic/src ${V}/lib_ns/api ${V}/lib_ns/src ${V}/lib_vnr/api ${V}/lib_aec/api ${V}/lib_aec/src)
target_compile_options(voice_host PRIVATE -O2 -w)
target_link_libraries(voice_host PUBLIC lib_xcore_math m)
add_library(array_host STATIC
    ${ARRAY_SRC}/fractional_delay.c ${ARRAY_SRC}/beamformer.c ${ARRAY_SRC}/array_select.c
    ${ARRAY_SRC}/crossfade.c ${ARRAY_SRC}/array_stats.c)
target_include_directories(array_host PUBLIC ${ARRAY_SRC})
target_compile_options(array_host PRIVATE -O2 -Wall)
target_link_libraries(array_host PUBLIC m)
add_executable(sim_pipeline sim_pipeline.c)
target_link_libraries(sim_pipeline PRIVATE voice_host array_host)
target_compile_options(sim_pipeline PRIVATE -O2 -Wall -Wextra -Wno-unused-parameter)
