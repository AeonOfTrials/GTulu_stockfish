cmake_minimum_required(VERSION 3.20)
project(gtulu_stockfish LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
find_package(pybind11 CONFIG QUIET)

if(NOT pybind11_FOUND)
    include(FetchContent)
    FetchContent_Declare(
        pybind11
        GIT_REPOSITORY https://github.com/pybind/pybind11.git
        GIT_TAG v2.13.6
    )
    FetchContent_MakeAvailable(pybind11)
endif()

pybind11_add_module(gtulu_cpp
    cpp/src/rules.cpp
    cpp/src/evaluator.cpp
    cpp/src/search.cpp
    cpp/src/value_net.cpp
    cpp/src/trainer.cpp
    cpp/src/bindings.cpp
)

target_include_directories(gtulu_cpp PRIVATE cpp/include)

if(MSVC)
    target_compile_options(gtulu_cpp PRIVATE /O2 /W4 /EHsc)
else()
    target_compile_options(gtulu_cpp PRIVATE -O3 -Wall -Wextra)
endif()

if(MINGW)
    target_link_options(gtulu_cpp PRIVATE -static-libgcc -static-libstdc++)
endif()

install(TARGETS gtulu_cpp DESTINATION gtulu)