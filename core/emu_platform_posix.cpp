// macOS / Linux implementation of emu_platform.h (Windows: emu_platform.cpp)
#ifndef _WIN32
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include "emu_platform.h"

static EmuShm *g_shm = nullptr;
static EmuShm g_local_shm;  // used when started without the simulator
static uint64_t g_t0_us = 0;

static uint64_t mono_us(void) {
  timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return (uint64_t)ts.tv_sec * 1000000ull + (uint64_t)ts.tv_nsec / 1000ull;
}

// ---- stdin ring buffer (serial input) -------------------------------------
static pthread_mutex_t g_in_lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned char g_in_buf[8192];
static size_t g_in_head = 0, g_in_tail = 0;  // head = read pos, tail = write pos

static void *stdin_thread(void *) {
  unsigned char tmp[256];
  for (;;) {
    ssize_t got = read(STDIN_FILENO, tmp, sizeof(tmp));
    if (got < 0 && errno == EINTR) continue;
    if (got <= 0) {
      // The simulator closed our stdin: it is gone (or wants us gone).
      if (g_shm != &g_local_shm) _exit(0);
      return nullptr;
    }
    pthread_mutex_lock(&g_in_lock);
    for (ssize_t i = 0; i < got; i++) {
      size_t next = (g_in_tail + 1) % sizeof(g_in_buf);
      if (next == g_in_head) break;  // full: drop, like a real UART
      g_in_buf[g_in_tail] = tmp[i];
      g_in_tail = next;
    }
    pthread_mutex_unlock(&g_in_lock);
  }
}

void plat_init(void) {
  g_t0_us = mono_us();
  signal(SIGPIPE, SIG_IGN);  // a closed socket or pipe is reported by send()/write()
  setvbuf(stdout, nullptr, _IOFBF, 1 << 16);

  // EMU_SHM is the path of a file created by the simulator (sim_link.py)
  const char *name = getenv("EMU_SHM");
  if (name && *name) {
    int fd = open(name, O_RDWR);
    if (fd >= 0) {
      void *p = mmap(nullptr, sizeof(EmuShm), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
      if (p != MAP_FAILED) g_shm = (EmuShm *)p;
      close(fd);
    }
    if (!g_shm) fprintf(stderr, "[emu] cannot open shared memory '%s' (%s)\n", name, strerror(errno));
  }
  if (!g_shm) {
    g_shm = &g_local_shm;
    memset((void *)g_shm, 0, sizeof(*g_shm));
    fprintf(stderr, "[emu] running standalone (no simulator attached)\n");
  }
  pthread_t th;
  if (pthread_create(&th, nullptr, stdin_thread, nullptr) == 0) pthread_detach(th);
}

EmuShm *plat_shm(void) { return g_shm; }
uint64_t plat_now_us_raw(void) { return mono_us() - g_t0_us; }

void plat_sleep_ms(unsigned ms) {
  timespec ts = {(time_t)(ms / 1000), (long)(ms % 1000) * 1000000L};
  nanosleep(&ts, nullptr);
}
void plat_yield_cpu(void) { sched_yield(); }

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
  pthread_mutex_lock(&g_in_lock);
  size_t n = (g_in_tail + sizeof(g_in_buf) - g_in_head) % sizeof(g_in_buf);
  pthread_mutex_unlock(&g_in_lock);
  return (int)n;
}
int plat_stdin_peek(void) {
  int c = -1;
  pthread_mutex_lock(&g_in_lock);
  if (g_in_head != g_in_tail) c = g_in_buf[g_in_head];
  pthread_mutex_unlock(&g_in_lock);
  return c;
}
int plat_stdin_read(void) {
  int c = -1;
  pthread_mutex_lock(&g_in_lock);
  if (g_in_head != g_in_tail) {
    c = g_in_buf[g_in_head];
    g_in_head = (g_in_head + 1) % sizeof(g_in_buf);
  }
  pthread_mutex_unlock(&g_in_lock);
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
static void set_nonblocking(int s) { fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK); }

static void set_nodelay(int s) {
  int on = 1;
  setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &on, sizeof(on));
}

static bool would_block(void) { return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR; }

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
  int s = socket(AF_INET, SOCK_STREAM, 0);
  if (s < 0) return PLAT_INVALID;
  // Restarting the sketch must not wait for old connections to time out. On
  // macOS it also allows 127.0.0.1:5000 while AirPlay Receiver has *:5000.
  int on = 1;
  setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = plat_resolve(host);
  if (bind(s, (sockaddr *)&addr, sizeof(addr)) != 0 || listen(s, 4) != 0) {
    plat_log("cannot listen on %s:%u (%s). Is the port already in use? "
             "(macOS: AirPlay Receiver uses port 5000)", host, port, strerror(errno));
    close(s);
    return PLAT_INVALID;
  }
  set_nonblocking(s);
  return (intptr_t)s;
}

intptr_t plat_tcp_accept(intptr_t listener, uint32_t *remote_ip, uint16_t *remote_port) {
  if (listener == PLAT_INVALID) return PLAT_INVALID;
  sockaddr_in addr = {};
  socklen_t len = sizeof(addr);
  int c = accept((int)listener, (sockaddr *)&addr, &len);
  if (c < 0) return PLAT_INVALID;
  set_nonblocking(c);
  set_nodelay(c);
  if (remote_ip) *remote_ip = addr.sin_addr.s_addr;
  if (remote_port) *remote_port = ntohs(addr.sin_port);
  return (intptr_t)c;
}

intptr_t plat_tcp_connect(uint32_t ip, uint16_t port, unsigned timeout_ms) {
  int s = socket(AF_INET, SOCK_STREAM, 0);
  if (s < 0) return PLAT_INVALID;
  set_nonblocking(s);
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = ip;
  if (connect(s, (sockaddr *)&addr, sizeof(addr)) != 0) {
    if (errno != EINPROGRESS) {
      close(s);
      return PLAT_INVALID;
    }
    fd_set wr;
    FD_ZERO(&wr);
    FD_SET(s, &wr);
    timeval tv;
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    int err = 0;
    socklen_t len = sizeof(err);
    if (select(s + 1, nullptr, &wr, nullptr, &tv) <= 0 ||
        getsockopt(s, SOL_SOCKET, SO_ERROR, &err, &len) != 0 || err != 0) {
      close(s);
      return PLAT_INVALID;
    }
  }
  set_nodelay(s);
  return (intptr_t)s;
}

int plat_tcp_recv(intptr_t s, uint8_t *buf, int n) {
  if (s == PLAT_INVALID) return -1;
  ssize_t r = recv((int)s, buf, (size_t)n, 0);
  if (r > 0) return (int)r;
  if (r == 0) return -1;  // orderly close
  return would_block() ? 0 : -1;
}

int plat_tcp_send(intptr_t s, const uint8_t *buf, int n) {
  if (s == PLAT_INVALID) return -1;
  int sent = 0;
  uint64_t start = plat_now_us_raw();
  while (sent < n) {
    ssize_t r = send((int)s, buf + sent, (size_t)(n - sent), 0);
    if (r > 0) { sent += (int)r; continue; }
    if (!would_block()) return -1;
    if (plat_now_us_raw() - start > 2000000) return sent;  // give up after 2 s
    plat_sleep_ms(1);
  }
  return sent;
}

void plat_tcp_close(intptr_t s) {
  if (s != PLAT_INVALID) close((int)s);
}

intptr_t plat_udp_open(uint16_t port) {
  int s = socket(AF_INET, SOCK_DGRAM, 0);
  if (s < 0) return PLAT_INVALID;
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = plat_resolve(plat_getenv("EMU_BIND", "127.0.0.1"));
  if (bind(s, (sockaddr *)&addr, sizeof(addr)) != 0) {
    plat_log("cannot open UDP port %u (%s)", port, strerror(errno));
    close(s);
    return PLAT_INVALID;
  }
  set_nonblocking(s);
  return (intptr_t)s;
}

int plat_udp_recv(intptr_t s, uint8_t *buf, int n, uint32_t *ip, uint16_t *port) {
  if (s == PLAT_INVALID) return -1;
  sockaddr_in from = {};
  socklen_t len = sizeof(from);
  ssize_t r = recvfrom((int)s, buf, (size_t)n, 0, (sockaddr *)&from, &len);
  if (r < 0) return -1;
  if (ip) *ip = from.sin_addr.s_addr;
  if (port) *port = ntohs(from.sin_port);
  return (int)r;
}

int plat_udp_send(intptr_t s, const uint8_t *buf, int n, uint32_t ip, uint16_t port) {
  if (s == PLAT_INVALID) return -1;
  sockaddr_in to = {};
  to.sin_family = AF_INET;
  to.sin_port = htons(port);
  to.sin_addr.s_addr = ip;
  return (int)sendto((int)s, buf, (size_t)n, 0, (sockaddr *)&to, sizeof(to));
}
#endif  // !_WIN32
