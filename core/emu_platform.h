// Thin OS layer (Windows, or macOS/Linux). Kept free of Arduino types so that
// <windows.h> never meets <Arduino.h> in the same translation unit.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include "emu_shm.h"

#define PLAT_INVALID ((intptr_t)-1)

void plat_init(void);
EmuShm *plat_shm(void);
uint64_t plat_now_us_raw(void);  // monotonic microseconds since start
void plat_sleep_ms(unsigned ms);
void plat_yield_cpu(void);
const char *plat_getenv(const char *name, const char *fallback);

// Serial monitor: stdout / stdin pipes to the Python simulator.
void plat_stdout_write(int port, const uint8_t *buf, size_t n);
void plat_stdout_flush(void);
int plat_stdin_available(void);
int plat_stdin_peek(void);
int plat_stdin_read(void);
void plat_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

// TCP (non-blocking sockets). recv: >0 bytes, 0 = nothing yet, -1 = closed.
intptr_t plat_tcp_listen(const char *host, uint16_t port);
intptr_t plat_tcp_accept(intptr_t listener, uint32_t *remote_ip, uint16_t *remote_port);
intptr_t plat_tcp_connect(uint32_t ip, uint16_t port, unsigned timeout_ms);
int plat_tcp_recv(intptr_t s, uint8_t *buf, int n);
int plat_tcp_send(intptr_t s, const uint8_t *buf, int n);
void plat_tcp_close(intptr_t s);
uint32_t plat_resolve(const char *host);  // IPv4 in network byte order, 0 = fail

// UDP
intptr_t plat_udp_open(uint16_t port);
int plat_udp_recv(intptr_t s, uint8_t *buf, int n, uint32_t *ip, uint16_t *port);  // -1 none
int plat_udp_send(intptr_t s, const uint8_t *buf, int n, uint32_t ip, uint16_t port);
