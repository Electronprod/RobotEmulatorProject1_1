// Helpers shared by the emulator core files (not for sketches).
#pragma once
#include <stdint.h>

uint64_t emu_now_us(void);       // sketch time in microseconds (pause-aware)
void emu_check_pause(void);      // blocks while the simulator is paused
void emu_poll_interrupts(void);  // runs attachInterrupt() callbacks
[[noreturn]] void emu_exit(int code);
