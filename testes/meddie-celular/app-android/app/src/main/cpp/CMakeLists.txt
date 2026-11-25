cmake_minimum_required(VERSION 3.22.1)
project("meddie" C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED true)

# Mesmo arranjo do exemplo oficial examples/llama.android (llama.cpp dbaf582)
set(GGML_SYSTEM_ARCH "ARM")
set(GGML_CPU_KLEIDIAI ON)
set(GGML_OPENMP ON)

set(LLAMA_SRC ${CMAKE_CURRENT_LIST_DIR}/../../../../../llama.cpp)
add_subdirectory(${LLAMA_SRC} build-llama)

add_library(meddie SHARED meddie_jni.cpp)

target_include_directories(meddie PRIVATE
        ${LLAMA_SRC}/include
        ${LLAMA_SRC}/common
        ${LLAMA_SRC}/ggml/include)

target_compile_options(meddie PRIVATE -Wno-deprecated-declarations)

target_link_libraries(meddie llama llama-common android log)
