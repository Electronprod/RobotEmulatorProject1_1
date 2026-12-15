// Win32 / Winsock implementation of emu_platform.h (macOS, Linux: emu_platform_posix.cpp)
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>

#include "emu_platform.h"

static EmuShm *g_shm = nullptr;
static EmuShm g_local_shm;  // used when started without the simulator
static LARGE_INTEGER g_qpf, g_qpc0;

// ---- stdin ring buffer (serial input) -------------------------------------
static CRITICAL_SECTION g_in_lock;
static unsigned char g_in_buf[8192];
static size_t g_in_head = 0, g_in_tail = 0;  // head = read pos, tail = write pos

static DWORD WINAPI stdin_thread(LPVOID) {
  HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
  unsigned char tmp[256];
  for (;;) {
    DWORD got = 0;
    if (!ReadFile(h, tmp, sizeof(tmp), &got, nullptr) || got == 0) {
      // The simulator closed our stdin: it is gone (or wants us gone).
      if (g_shm != &g_local_shm) ExitProcess(0);
      return 0;
    }
    EnterCriticalSection(&g_in_lock);
    for (DWORD i = 0; i < got; i++) {
      size_t next = (g_in_tail + 1) % sizeof(g_in_buf);
      if (next == g_in_head) break;  // full: drop, like a real UART
      g_in_buf[g_in_tail] = tmp[i];
      g_in_tail = next;
    }
    LeaveCriticalSection(&g_in_lock);
  }
}

void plat_init(void) {
  QueryPerformanceFrequency(&g_qpf);
  QueryPerformanceCounter(&g_qpc0);
  timeBeginPeriod(1);
  InitializeCriticalSection(&g_in_lock);
  setvbuf(stdout, nullptr, _IOFBF, 1 << 16);

  WSADATA wsa;
  WSAStartup(MAKEWORD(2, 2), &wsa);

  const char *name = getenv("EMU_SHM");
  if (name && *name) {
    HANDLE m = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (m) g_shm = (EmuShm *)MapViewOfFile(m, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(EmuShm));
    if (!g_shm) fprintf(stderr, "[emu] cannot open shared memory '%s' (error %lu)\n", name, GetLastError());
  }
  if (!g_shm) {
    g_shm = &g_local_shm;
    memset(g_shm, 0, sizeof(*g_shm));
    fprintf(stderr, "[emu] running standalone (no simulator attached)\n");
  }
  CreateThread(nullptr, 0, stdin_thread, nullptr, 0, nullptr);
}

EmuShm *plat_shm(void) { return g_shm; }

uint64_t plat_now_us_raw(void) {
  LARGE_INTEGER now;
  QueryPerformanceCounter(&now);
  uint64_t ticks = (uint64_t)(now.QuadPart - g_qpc0.QuadPart);
  return ticks / (uint64_t)g_qpf.QuadPart * 1000000ull +
         (ticks % (uint64_t)g_qpf.QuadPart) * 1000000ull / (uint64_t)g_qpf.QuadPart;
}

void plat_sleep_ms(unsigned ms) { Sleep(ms); }
void plat_yield_cpu(void) { SwitchToThread(); }

const char *plat_getenv(const char *name, const char *fallback) {
  const char *v = getenv(name);
  return (v && *v) ? v : fallback;
}

void plat_stdout_write(int port, const uint8_t *buf, size_t n) {
  (void)port;
  fwrite(buf, 1, n, stdout);
  for (size_t i = 0; i < n; i++)
    if (buf[i] == '\n') { fflush(stdout); break; }
}
void plat_stdout_flush(void) { fflush(stdout); }

int plat_stdin_available(void) {
  EnterCriticalSection(&g_in_lock);
  size_t n = (g_in_tail + sizeof(g_in_buf) - g_in_head) % sizeof(g_in_buf);
  LeaveCriticalSection(&g_in_lock);
  return (int)n;
}
int plat_stdin_peek(void) {
  int c = -1;
  EnterCriticalSection(&g_in_lock);
  if (g_in_head != g_in_tail) c = g_in_buf[g_in_head];
  LeaveCriticalSection(&g_in_lock);
  return c;
}
int plat_stdin_read(void) {
  int c = -1;
  EnterCriticalSection(&g_in_lock);
  if (g_in_head != g_in_tail) {
    c = g_in_buf[g_in_head];
    g_in_head = (g_in_head + 1) % sizeof(g_in_buf);
  }
  LeaveCriticalSection(&g_in_lock);
  return c;
}

void plat_log(const char *fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  fprintf(stderr, "[emu] %s\n", buf);
  fflush(stderr);
}

// ---- sockets ------------------------------------------------------------------
static void set_nonblocking(SOCKET s) {
  u_long on = 1;
  ioctlsocket(s, FIONBIO, &on);
}

uint32_t plat_resolve(const char *host) {
  if (!host) return 0;
  in_addr a;
  if (inet_pton(AF_INET, host, &a) == 1) return a.s_addr;
  addrinfo hints = {}, *res = nullptr;
  hints.ai_family = AF_INET;
  if (getaddrinfo(host, nullptr, &hints, &res) != 0 || !res) return 0;
  uint32_t ip = ((sockaddr_in *)res->ai_addr)->sin_addr.s_addr;
  freeaddrinfo(res);
  return ip;
}

intptr_t plat_tcp_listen(const char *host, uint16_t port) {
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) return PLAT_INVALID;
  BOOL excl = TRUE;  // nobody else may grab the same port while we run
  setsockopt(s, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, (const char *)&excl, sizeof(excl));
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = plat_resolve(host);
  if (bind(s, (sockaddr *)&addr, sizeof(addr)) != 0 || listen(s, 4) != 0) {
    plat_log("cannot listen on %s:%u (WSA error %d). Is the port already in use?", host, port,
             WSAGetLastError());
    closesocket(s);
    return PLAT_INVALID;
  }
  set_nonblocking(s);
  return (intptr_t)s;
}

intptr_t plat_tcp_accept(intptr_t listener, uint32_t *remote_ip, uint16_t *remote_port) {
  if (listener == PLAT_INVALID) return PLAT_INVALID;
  sockaddr_in addr = {};
  int len = sizeof(addr);
  SOCKET c = accept((SOCKET)listener, (sockaddr *)&addr, &len);
  if (c == INVALID_SOCKET) return PLAT_INVALID;
  set_nonblocking(c);
  BOOL nodelay = TRUE;
  setsockopt(c, IPPROTO_TCP, TCP_NODELAY, (const char *)&nodelay, sizeof(nodelay));
  if (remote_ip) *remote_ip = addr.sin_addr.s_addr;
  if (remote_port) *remote_port = ntohs(addr.sin_port);
  return (intptr_t)c;
}

intptr_t plat_tcp_connect(uint32_t ip, uint16_t port, unsigned timeout_ms) {
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) return PLAT_INVALID;
  set_nonblocking(s);
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = ip;
  connect(s, (sockaddr *)&addr, sizeof(addr));
  fd_set wr, ex;
  FD_ZERO(&wr); FD_ZERO(&ex);
  FD_SET(s, &wr); FD_SET(s, &ex);
  timeval tv;
  tv.tv_sec = timeout_ms / 1000;
  tv.tv_usec = (timeout_ms % 1000) * 1000;
  if (select(0, nullptr, &wr, &ex, &tv) <= 0 || FD_ISSET(s, &ex)) {
    closesocket(s);
    return PLAT_INVALID;
  }
  BOOL nodelay = TRUE;
  setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char *)&nodelay, sizeof(nodelay));
  return (intptr_t)s;
}

int plat_tcp_recv(intptr_t s, uint8_t *buf, int n) {
  if (s == PLAT_INVALID) return -1;
  int r = recv((SOCKET)s, (char *)buf, n, 0);
  if (r > 0) return r;
  if (r == 0) return -1;  // orderly close
  int err = WSAGetLastError();
  return (err == WSAEWOULDBLOCK) ? 0 : -1;
}

int plat_tcp_send(intptr_t s, const uint8_t *buf, int n) {
  if (s == PLAT_INVALID) return -1;
  int sent = 0;
  uint64_t start = plat_now_us_raw();
  while (sent < n) {
    int r = send((SOCKET)s, (const char *)buf + sent, n - sent, 0);
    if (r > 0) { sent += r; continue; }
    if (WSAGetLastError() != WSAEWOULDBLOCK) return -1;
    if (plat_now_us_raw() - start > 2000000) return sent;  // give up after 2 s
    Sleep(1);
  }
  return sent;
}

void plat_tcp_close(intptr_t s) {
  if (s != PLAT_INVALID) closesocket((SOCKET)s);
}

intptr_t plat_udp_open(uint16_t port) {
  SOCKET s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
  if (s == INVALID_SOCKET) return PLAT_INVALID;
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = plat_resolve(plat_getenv("EMU_BIND", "127.0.0.1"));
  if (bind(s, (sockaddr *)&addr, sizeof(addr)) != 0) {
    plat_log("cannot open UDP port %u (WSA error %d)", port, WSAGetLastError());
    closesocket(s);
    return PLAT_INVALID;
  }
  set_nonblocking(s);
  return (intptr_t)s;
}

int plat_udp_recv(intptr_t s, uint8_t *buf, int n, uint32_t *ip, uint16_t *port) {
  if (s == PLAT_INVALID) return -1;
  sockaddr_in from = {};
  int len = sizeof(from);
  int r = recvfrom((SOCKET)s, (char *)buf, n, 0, (sockaddr *)&from, &len);
  if (r < 0) return -1;
  if (ip) *ip = from.sin_addr.s_addr;
  if (port) *port = ntohs(from.sin_port);
  return r;
}

int plat_udp_send(intptr_t s, const uint8_t *buf, int n, uint32_t ip, uint16_t port) {
  if (s == PLAT_INVALID) return -1;
  sockaddr_in to = {};
  to.sin_family = AF_INET;
  to.sin_port = htons(port);
  to.sin_addr.s_addr = ip;
  return sendto((SOCKET)s, (const char *)buf, n, 0, (sockaddr *)&to, sizeof(to));
}
#endif  // _WIN32
