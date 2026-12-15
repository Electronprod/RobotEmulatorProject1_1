// Pins, time, serial and main() for the emulated Feather M0.
#include "Arduino.h"
#include "emu_platform.h"
#include "emu_internal.h"

// ---------------------------------------------------------------------------
//  Time (sketch time stops while the simulator is paused)
// ---------------------------------------------------------------------------
static uint64_t g_paused_total_us = 0;

void emu_check_pause(void) {
  EmuShm *s = plat_shm();
  if (s->quit) emu_exit(0);
  if (!s->paused) return;
  plat_stdout_flush();
  uint64_t t0 = plat_now_us_raw();
  while (s->paused && !s->quit) plat_sleep_ms(5);
  g_paused_total_us += plat_now_us_raw() - t0;
  if (s->quit) emu_exit(0);
}

uint64_t emu_now_us(void) {
  emu_check_pause();
  return plat_now_us_raw() - g_paused_total_us;
}

void emu_exit(int code) {
  plat_stdout_flush();
  exit(code);
}

extern "C" unsigned long millis(void) { return (unsigned long)(emu_now_us() / 1000ull); }
extern "C" unsigned long micros(void) { return (unsigned long)emu_now_us(); }

static void wait_until_us(uint64_t target) {
  for (;;) {
    uint64_t now = emu_now_us();
    if (now >= target) break;
    uint64_t left = target - now;
    emu_poll_interrupts();
    if (left > 2500) plat_sleep_ms(1);
    else if (left > 300) plat_yield_cpu();
  }
  plat_shm()->sketch_ms = (uint32_t)(emu_now_us() / 1000ull);
}

extern "C" void delay(unsigned long ms) {
  plat_stdout_flush();
  wait_until_us(emu_now_us() + (uint64_t)ms * 1000ull);
}

extern "C" void delayMicroseconds(unsigned int us) {
  uint64_t target = emu_now_us() + us;
  while (emu_now_us() < target) {
  }
}

extern "C" void yield(void) {
  emu_poll_interrupts();
  plat_yield_cpu();
}

// ---------------------------------------------------------------------------
//  Pins
// ---------------------------------------------------------------------------
static int g_read_res = 10;
static int g_write_res = 8;

static bool valid_pin(uint32_t pin) { return pin < EMU_NUM_PINS; }

// Feather M0 pins that have a timer for analogWrite() (see variant.cpp).
static bool pin_has_pwm(uint32_t pin) {
  static const uint8_t pwm[] = {0, 1, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18};
  for (uint8_t p : pwm)
    if (p == pin) return true;
  return false;
}

extern "C" void pinMode(uint32_t pin, uint32_t mode) {
  if (!valid_pin(pin)) return;
  EmuShm *s = plat_shm();
  switch (mode) {
    case OUTPUT: s->pin_mode[pin] = EMU_MODE_OUTPUT; break;
    case INPUT_PULLUP: s->pin_mode[pin] = EMU_MODE_INPUT_PULLUP; break;
    case INPUT_PULLDOWN: s->pin_mode[pin] = EMU_MODE_INPUT_PULLDOWN; break;
    default: s->pin_mode[pin] = EMU_MODE_INPUT; break;
  }
}

extern "C" void digitalWrite(uint32_t pin, uint32_t val) {
  if (!valid_pin(pin)) return;
  EmuShm *s = plat_shm();
  if (s->pin_mode[pin] == EMU_MODE_INPUT || s->pin_mode[pin] == EMU_MODE_INPUT_PULLUP) {
    // Same as the SAMD core: writing to an input switches the pull-up.
    s->pin_mode[pin] = val ? EMU_MODE_INPUT_PULLUP : EMU_MODE_INPUT;
    return;
  }
  s->out_level[pin] = val ? 1.0f : 0.0f;
}

extern "C" int digitalRead(uint32_t pin) {
  if (!valid_pin(pin)) return LOW;
  EmuShm *s = plat_shm();
  emu_check_pause();
  if (s->pin_mode[pin] == EMU_MODE_OUTPUT) return s->out_level[pin] >= 0.5f ? HIGH : LOW;
  if (s->in_driven[pin]) return s->in_digital[pin] ? HIGH : LOW;
  return s->pin_mode[pin] == EMU_MODE_INPUT_PULLUP ? HIGH : LOW;
}

extern "C" void analogReadResolution(int res) { g_read_res = constrain(res, 1, 16); }
extern "C" void analogWriteResolution(int res) { g_write_res = constrain(res, 1, 16); }
extern "C" void analogReference(uint8_t mode) { (void)mode; }

extern "C" int analogRead(uint32_t pin) {
  if (pin < A0) pin += A0;  // analogRead(0) == analogRead(A0), like the SAMD core
  if (!valid_pin(pin)) return 0;
  EmuShm *s = plat_shm();
  emu_check_pause();
  int v = s->in_driven[pin] ? s->in_analog[pin] : 0;
  v = constrain(v, 0, 1023);
  if (g_read_res > 10) return v << (g_read_res - 10);
  if (g_read_res < 10) return v >> (10 - g_read_res);
  return v;
}

extern "C" void analogWrite(uint32_t pin, uint32_t value) {
  if (!valid_pin(pin)) return;
  EmuShm *s = plat_shm();
  uint32_t maxv = (1u << g_write_res) - 1u;
  if (value > maxv) value = maxv;
  s->pin_mode[pin] = EMU_MODE_OUTPUT;
  if (pin_has_pwm(pin) || pin == A0 /* DAC */) {
    s->out_level[pin] = (float)value / (float)maxv;
  } else {
    // No timer on this pin: the SAMD core falls back to digitalWrite.
    s->out_level[pin] = (value < (maxv + 1) / 2) ? 0.0f : 1.0f;
  }
}

static unsigned long pulse_common(uint32_t pin, unsigned long timeout) {
  if (!valid_pin(pin)) return 0;
  EmuShm *s = plat_shm();
  emu_check_pause();
  unsigned long pulse = (unsigned long)(s->in_pulse_us[pin] > 0 ? s->in_pulse_us[pin] : 0);
  uint64_t start = emu_now_us();
  if (pulse == 0 || pulse > timeout) {
    wait_until_us(start + timeout);  // nothing came back: the call blocks for 'timeout'
    return 0;
  }
  wait_until_us(start + pulse);
  return pulse;
}

extern "C" unsigned long pulseIn(uint32_t pin, uint32_t state, unsigned long timeout) {
  (void)state;
  return pulse_common(pin, timeout);
}
extern "C" unsigned long pulseInLong(uint32_t pin, uint32_t state, unsigned long timeout) {
  (void)state;
  return pulse_common(pin, timeout);
}
unsigned long pulseIn(uint32_t pin, uint32_t state) { return pulseIn(pin, state, 1000000UL); }
unsigned long pulseInLong(uint32_t pin, uint32_t state) { return pulseInLong(pin, state, 1000000UL); }

extern "C" void tone(uint32_t pin, uint32_t frequency, unsigned long duration) {
  (void)duration;
  if (valid_pin(pin)) {
    plat_shm()->pin_mode[pin] = EMU_MODE_OUTPUT;
    plat_shm()->out_level[pin] = frequency ? 0.5f : 0.0f;
  }
}
void tone(uint32_t pin, uint32_t frequency) { tone(pin, frequency, 0); }
extern "C" void noTone(uint32_t pin) {
  if (valid_pin(pin)) plat_shm()->out_level[pin] = 0.0f;
}

extern "C" uint8_t shiftIn(uint32_t dataPin, uint32_t clockPin, uint32_t bitOrder) {
  uint8_t value = 0;
  for (uint8_t i = 0; i < 8; ++i) {
    digitalWrite(clockPin, HIGH);
    if (bitOrder == LSBFIRST) value |= digitalRead(dataPin) << i;
    else value |= digitalRead(dataPin) << (7 - i);
    digitalWrite(clockPin, LOW);
  }
  return value;
}

extern "C" void shiftOut(uint32_t dataPin, uint32_t clockPin, uint32_t bitOrder, uint8_t val) {
  for (uint8_t i = 0; i < 8; i++) {
    if (bitOrder == LSBFIRST) digitalWrite(dataPin, !!(val & (1 << i)));
    else digitalWrite(dataPin, !!(val & (1 << (7 - i))));
    digitalWrite(clockPin, HIGH);
    digitalWrite(clockPin, LOW);
  }
}

// ---------------------------------------------------------------------------
//  Interrupts (polled: checked between loop() calls and while waiting)
// ---------------------------------------------------------------------------
struct IsrSlot {
  void (*fn)(void);
  uint32_t mode;
  int last;
};
static IsrSlot g_isr[EMU_NUM_PINS];
static bool g_irq_enabled = true;
static bool g_in_isr = false;

extern "C" void attachInterrupt(uint32_t pin, void (*callback)(void), uint32_t mode) {
  if (!valid_pin(pin)) return;
  g_isr[pin].fn = callback;
  g_isr[pin].mode = mode;
  g_isr[pin].last = digitalRead(pin);
}
extern "C" void detachInterrupt(uint32_t pin) {
  if (valid_pin(pin)) g_isr[pin].fn = nullptr;
}
extern "C" void emu_interrupts(int enable) { g_irq_enabled = enable != 0; }

void emu_poll_interrupts(void) {
  if (!g_irq_enabled || g_in_isr) return;
  g_in_isr = true;
  for (uint32_t p = 0; p < EMU_NUM_PINS; p++) {
    IsrSlot &slot = g_isr[p];
    if (!slot.fn) continue;
    int v = digitalRead(p);
    bool fire = false;
    switch (slot.mode) {
      case CHANGE: fire = v != slot.last; break;
      case RISING: fire = v && !slot.last; break;
      case FALLING: fire = !v && slot.last; break;
      case LOW: fire = !v; break;
      case HIGH: fire = v; break;
    }
    slot.last = v;
    if (fire) slot.fn();
  }
  g_in_isr = false;
}

// ---------------------------------------------------------------------------
//  Misc
// ---------------------------------------------------------------------------
static uint32_t g_rand_state = 0x12345678u;
static uint32_t next_rand() {
  g_rand_state ^= g_rand_state << 13;
  g_rand_state ^= g_rand_state >> 17;
  g_rand_state ^= g_rand_state << 5;
  return g_rand_state;
}
void randomSeed(unsigned long seed) {
  if (seed != 0) g_rand_state = (uint32_t)seed;
}
long random(long howbig) {
  if (howbig <= 0) return 0;
  return (long)(next_rand() % (uint32_t)howbig);
}
long random(long howsmall, long howbig) {
  if (howsmall >= howbig) return howsmall;
  return random(howbig - howsmall) + howsmall;
}
long map(long x, long in_min, long in_max, long out_min, long out_max) {
  if (in_max == in_min) return out_min;
  return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min;
}
uint16_t makeWord(uint16_t w) { return w; }
uint16_t makeWord(uint8_t h, uint8_t l) { return (uint16_t)((h << 8) | l); }

#ifdef _WIN32
extern "C" char *utoa(unsigned value, char *str, int base) { return _ultoa(value, str, base); }
#else
extern "C" char *ultoa(unsigned long value, char *str, int base) {
  char tmp[8 * sizeof(value)];
  int n = 0;
  if (base < 2 || base > 36) base = 10;
  do {
    tmp[n++] = "0123456789abcdefghijklmnopqrstuvwxyz"[value % (unsigned long)base];
    value /= (unsigned long)base;
  } while (value);
  char *p = str;
  while (n) *p++ = tmp[--n];
  *p = 0;
  return str;
}
extern "C" char *utoa(unsigned value, char *str, int base) { return ultoa(value, str, base); }
extern "C" char *ltoa(long value, char *str, int base) {
  // only base 10 is signed, like in the AVR and SAMD cores
  if (value < 0 && base == 10) {
    *str = '-';
    ultoa(0ul - (unsigned long)value, str + 1, base);
    return str;
  }
  return ultoa((unsigned long)value, str, base);
}
extern "C" char *itoa(int value, char *str, int base) {
  return base == 10 ? ltoa(value, str, base) : ultoa((unsigned)value, str, base);
}
#endif
extern "C" char *dtostrf(double val, signed char width, unsigned char prec, char *sout) {
  sprintf(sout, "%*.*f", width, prec, val);
  return sout;
}

// ---------------------------------------------------------------------------
//  Serial
// ---------------------------------------------------------------------------
EmuSerial Serial(0);
EmuSerial Serial1(1);

int EmuSerial::available() { return port_ == 0 ? plat_stdin_available() : 0; }
int EmuSerial::peek() { return port_ == 0 ? plat_stdin_peek() : -1; }
int EmuSerial::read() { return port_ == 0 ? plat_stdin_read() : -1; }
void EmuSerial::flush() { plat_stdout_flush(); }
size_t EmuSerial::write(uint8_t c) {
  plat_stdout_write(port_, &c, 1);
  return 1;
}
size_t EmuSerial::write(const uint8_t *buffer, size_t size) {
  plat_stdout_write(port_, buffer, size);
  return size;
}

// ---------------------------------------------------------------------------
//  main()
// ---------------------------------------------------------------------------
int main(void) {
  plat_init();
  EmuShm *s = plat_shm();
  for (int i = 0; i < EMU_NUM_PINS; i++) {
    s->pin_mode[i] = EMU_MODE_UNSET;
    s->out_level[i] = 0.0f;
    s->servo_us[i] = 0;
  }
  s->loop_count = 0;
  s->state = 1;
  randomSeed((unsigned long)plat_now_us_raw());

  setup();
  s->state = 2;

  // Real boards run loop() as fast as they can. We cap the rate so the
  // emulator does not burn a whole CPU core (EMU_MAX_LOOP_HZ, default 20000).
  const long max_hz = atol(plat_getenv("EMU_MAX_LOOP_HZ", "20000"));
  const uint32_t per_ms = max_hz > 1000 ? (uint32_t)(max_hz / 1000) : 1;
  uint32_t loops_this_ms = 0;
  uint64_t ms_start = emu_now_us();

  for (;;) {
    loop();
    s->loop_count++;
    emu_poll_interrupts();
    uint64_t now = emu_now_us();
    s->sketch_ms = (uint32_t)(now / 1000ull);
    if (now - ms_start >= 1000) {
      ms_start = now;
      loops_this_ms = 0;
    } else if (++loops_this_ms >= per_ms) {
      plat_stdout_flush();
      plat_sleep_ms(1);
      ms_start = emu_now_us();
      loops_this_ms = 0;
    }
  }
}
