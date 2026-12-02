#pragma once

#include <string>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace gtulu {

inline bool set_process_priority(const std::string& level) {
#ifdef _WIN32
    DWORD cls = NORMAL_PRIORITY_CLASS;
    if (level == "idle") {
        cls = IDLE_PRIORITY_CLASS;
    } else if (level == "below_normal") {
        cls = BELOW_NORMAL_PRIORITY_CLASS;
    } else if (level == "normal") {
        cls = NORMAL_PRIORITY_CLASS;
    } else {
        return false;
    }
    return SetPriorityClass(GetCurrentProcess(), cls) != 0;
#else
    (void)level;
    return true;
#endif
}

} // namespace gtulu