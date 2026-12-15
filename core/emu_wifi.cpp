// WiFi101 replacement built on real PC sockets.
#include "WiFi101.h"
#include "emu_platform.h"
#include "emu_internal.h"
#include <deque>

struct EmuSocketState {
  intptr_t sock = PLAT_INVALID;
  std::deque<uint8_t> rx;
  bool closed = false;  // peer closed or error
  bool stopped = false; // stop() was called locally
  IPAddress remote_ip;
  uint16_t remote_port = 0;

  void pump() {
    if (closed || sock == PLAT_INVALID) return;
    uint8_t buf[1024];
    for (;;) {
      int r = plat_tcp_recv(sock, buf, sizeof(buf));
      if (r > 0) {
        rx.insert(rx.end(), buf, buf + r);
        if (r < (int)sizeof(buf)) break;
      } else {
        if (r < 0) closed = true;
        break;
      }
    }
  }
  void close() {
    if (sock != PLAT_INVALID) plat_tcp_close(sock);
    sock = PLAT_INVALID;
    closed = true;
  }
  ~EmuSocketState() { close(); }
};

static const char *bind_host() { return plat_getenv("EMU_BIND", "127.0.0.1"); }

// ===========================================================================
//  WiFiClass
// ===========================================================================
WiFiClass WiFi;

WiFiClass::WiFiClass() : status_(WL_IDLE_STATUS), channel_(1), ip_set_(false) {}

uint8_t WiFiClass::status() {
  emu_check_pause();
  if (strcmp(plat_getenv("EMU_WIFI_SHIELD", "1"), "0") == 0) return WL_NO_SHIELD;
  return status_;
}

uint8_t WiFiClass::begin() { return begin(""); }
uint8_t WiFiClass::begin(const char *ssid) {
  if (status() == WL_NO_SHIELD) return WL_NO_SHIELD;
  ssid_ = ssid ? ssid : "";
  status_ = WL_CONNECTED;
  plat_log("WiFi: joined network '%s' (emulated, using the PC network)", ssid_.c_str());
  return status_;
}
uint8_t WiFiClass::begin(const char *ssid, uint8_t key_idx, const char *key) { (void)key_idx; (void)key; return begin(ssid); }
uint8_t WiFiClass::begin(const char *ssid, const char *key) { (void)key; return begin(ssid); }

uint8_t WiFiClass::beginAP(const char *ssid) { return beginAP(ssid, (uint8_t)1); }
uint8_t WiFiClass::beginAP(const char *ssid, uint8_t channel) {
  if (status() == WL_NO_SHIELD) return WL_NO_SHIELD;
  ssid_ = ssid ? ssid : "";
  channel_ = channel;
  status_ = WL_AP_LISTENING;
  plat_log("WiFi: access point '%s' on channel %u (emulated). Sockets listen on %s", ssid_.c_str(),
           channel, bind_host());
  return status_;
}
uint8_t WiFiClass::beginAP(const char *ssid, uint8_t key_idx, const char *key) { (void)key_idx; return beginAP(ssid, key); }
uint8_t WiFiClass::beginAP(const char *ssid, uint8_t key_idx, const char *key, uint8_t channel) { (void)key_idx; return beginAP(ssid, key, channel); }
uint8_t WiFiClass::beginAP(const char *ssid, const char *key) { return beginAP(ssid, key, 1); }
uint8_t WiFiClass::beginAP(const char *ssid, const char *key, uint8_t channel) {
  if (key && strlen(key) < 8) {
    // The real ATWINC1500 refuses WPA passwords shorter than 8 characters.
    plat_log("WiFi: AP password must be at least 8 characters -> WL_AP_FAILED");
    status_ = WL_AP_FAILED;
    return status_;
  }
  return beginAP(ssid, channel);
}

void WiFiClass::config(IPAddress local_ip) {
  local_ip_ = local_ip;
  ip_set_ = true;
}

void WiFiClass::disconnect() { status_ = WL_DISCONNECTED; }
void WiFiClass::end() { status_ = WL_IDLE_STATUS; }

uint8_t *WiFiClass::macAddress(uint8_t *mac) {
  static const uint8_t fake[6] = {0xF8, 0xF0, 0x05, 0xE0, 0x00, 0x07};
  for (int i = 0; i < 6; i++) mac[i] = fake[5 - i];  // WiFi101 returns it reversed
  return mac;
}

IPAddress WiFiClass::localIP() {
  if (ip_set_) return local_ip_;
  if (status_ != WL_CONNECTED && status_ != WL_AP_LISTENING && status_ != WL_AP_CONNECTED)
    return IPAddress(0, 0, 0, 0);
  IPAddress ip;
  ip.fromString(plat_getenv("EMU_LOCAL_IP", "127.0.0.1"));
  return ip;
}

int WiFiClass::hostByName(const char *hostname, IPAddress &result) {
  uint32_t ip = plat_resolve(hostname);
  if (!ip) return 0;
  result = IPAddress(ip);
  return 1;
}

// ===========================================================================
//  WiFiClient
// ===========================================================================
WiFiClient::WiFiClient() {}
WiFiClient::WiFiClient(std::shared_ptr<EmuSocketState> st) : st_(std::move(st)) {}

int WiFiClient::connect(IPAddress ip, uint16_t port) {
  stop();
  intptr_t s = plat_tcp_connect((uint32_t)ip, port, 5000);
  if (s == PLAT_INVALID) return 0;
  st_ = std::make_shared<EmuSocketState>();
  st_->sock = s;
  st_->remote_ip = ip;
  st_->remote_port = port;
  return 1;
}
int WiFiClient::connect(const char *host, uint16_t port) {
  uint32_t ip = plat_resolve(host);
  if (!ip) return 0;
  return connect(IPAddress(ip), port);
}
int WiFiClient::connectSSL(IPAddress ip, uint16_t port) {
  (void)ip; (void)port;
  plat_log("WiFiClient::connectSSL is not supported by the emulator");
  return 0;
}
int WiFiClient::connectSSL(const char *host, uint16_t port) {
  (void)host; (void)port;
  plat_log("WiFiClient::connectSSL is not supported by the emulator");
  return 0;
}

size_t WiFiClient::write(uint8_t b) { return write(&b, 1); }
size_t WiFiClient::write(const uint8_t *buf, size_t size) {
  if (!st_ || st_->closed || st_->stopped) {
    setWriteError();
    return 0;
  }
  int r = plat_tcp_send(st_->sock, buf, (int)size);
  if (r < 0) {
    st_->close();
    setWriteError();
    return 0;
  }
  return (size_t)r;
}

int WiFiClient::available() {
  if (!st_ || st_->stopped) return 0;
  emu_check_pause();
  st_->pump();
  return (int)st_->rx.size();
}
int WiFiClient::read() {
  if (!available()) return -1;
  int c = st_->rx.front();
  st_->rx.pop_front();
  return c;
}
int WiFiClient::read(uint8_t *buf, size_t size) {
  int n = available();
  if (n <= 0) return -1;
  size_t k = std::min((size_t)n, size);
  for (size_t i = 0; i < k; i++) {
    buf[i] = st_->rx.front();
    st_->rx.pop_front();
  }
  return (int)k;
}
int WiFiClient::peek() {
  if (!available()) return -1;
  return st_->rx.front();
}
void WiFiClient::stop() {
  if (!st_) return;
  st_->stopped = true;
  st_->close();
  st_.reset();
}
uint8_t WiFiClient::connected() {
  if (!st_ || st_->stopped) return 0;
  st_->pump();
  return (!st_->closed || !st_->rx.empty()) ? 1 : 0;
}
WiFiClient::operator bool() { return st_ && !st_->stopped; }
IPAddress WiFiClient::remoteIP() { return st_ ? st_->remote_ip : IPAddress(); }
uint16_t WiFiClient::remotePort() { return st_ ? st_->remote_port : 0; }
uint8_t WiFiClient::status() { return connected() ? 4 : 0; }

// ===========================================================================
//  WiFiServer
// ===========================================================================
WiFiServer::WiFiServer(uint16_t port) : port_(port), listener_(PLAT_INVALID) {}

void WiFiServer::begin() {
  if (listener_ != PLAT_INVALID) return;
  listener_ = plat_tcp_listen(bind_host(), port_);
  if (listener_ != PLAT_INVALID) plat_log("WiFiServer: listening on %s:%u", bind_host(), port_);
}

uint8_t WiFiServer::status() { return listener_ != PLAT_INVALID ? 1 : 0; }

WiFiClient WiFiServer::available(uint8_t *status) {
  if (status) *status = this->status();
  emu_check_pause();
  // forget clients that are gone
  for (size_t i = 0; i < clients_.size();) {
    auto &c = clients_[i];
    c->pump();
    if (c->stopped || (c->closed && c->rx.empty())) clients_.erase(clients_.begin() + i);
    else i++;
  }
  uint32_t ip = 0;
  uint16_t port = 0;
  intptr_t s = plat_tcp_accept(listener_, &ip, &port);
  if (s != PLAT_INVALID) {
    auto st = std::make_shared<EmuSocketState>();
    st->sock = s;
    st->remote_ip = IPAddress(ip);
    st->remote_port = port;
    clients_.push_back(st);
    WiFi.emuPeerConnected();
    plat_log("WiFiServer: client connected from %s:%u", st->remote_ip.toString().c_str(), port);
    return WiFiClient(st);
  }
  for (auto &c : clients_)
    if (!c->rx.empty()) return WiFiClient(c);
  return WiFiClient();
}

size_t WiFiServer::write(uint8_t b) { return write(&b, 1); }
size_t WiFiServer::write(const uint8_t *buf, size_t size) {
  size_t n = 0;
  for (auto &c : clients_) {
    WiFiClient cl(c);
    n += cl.write(buf, size);
  }
  return n;
}

// ===========================================================================
//  WiFiUDP
// ===========================================================================
WiFiUDP::WiFiUDP() : sock_(PLAT_INVALID), rx_pos_(0), remote_port_(0), tx_port_(0) {}

uint8_t WiFiUDP::begin(uint16_t port) {
  stop();
  sock_ = plat_udp_open(port);
  return sock_ != PLAT_INVALID ? 1 : 0;
}
void WiFiUDP::stop() {
  if (sock_ != PLAT_INVALID) plat_tcp_close(sock_);
  sock_ = PLAT_INVALID;
}
int WiFiUDP::beginPacket(IPAddress ip, uint16_t port) {
  if (sock_ == PLAT_INVALID) sock_ = plat_udp_open(0);
  tx_.clear();
  tx_ip_ = ip;
  tx_port_ = port;
  return sock_ != PLAT_INVALID;
}
int WiFiUDP::beginPacket(const char *host, uint16_t port) {
  uint32_t ip = plat_resolve(host);
  if (!ip) return 0;
  return beginPacket(IPAddress(ip), port);
}
int WiFiUDP::endPacket() {
  int r = plat_udp_send(sock_, tx_.data(), (int)tx_.size(), (uint32_t)tx_ip_, tx_port_);
  tx_.clear();
  return r >= 0;
}
size_t WiFiUDP::write(uint8_t b) { tx_.push_back(b); return 1; }
size_t WiFiUDP::write(const uint8_t *buffer, size_t size) {
  tx_.insert(tx_.end(), buffer, buffer + size);
  return size;
}
int WiFiUDP::parsePacket() {
  emu_check_pause();
  uint8_t buf[1500];
  uint32_t ip = 0;
  uint16_t port = 0;
  int r = plat_udp_recv(sock_, buf, sizeof(buf), &ip, &port);
  if (r < 0) return 0;
  rx_.assign(buf, buf + r);
  rx_pos_ = 0;
  remote_ip_ = IPAddress(ip);
  remote_port_ = port;
  return r;
}
int WiFiUDP::available() { return (int)(rx_.size() - rx_pos_); }
int WiFiUDP::read() { return rx_pos_ < rx_.size() ? rx_[rx_pos_++] : -1; }
int WiFiUDP::read(unsigned char *buffer, size_t len) {
  size_t n = std::min(len, rx_.size() - rx_pos_);
  memcpy(buffer, rx_.data() + rx_pos_, n);
  rx_pos_ += n;
  return (int)n;
}
int WiFiUDP::peek() { return rx_pos_ < rx_.size() ? rx_[rx_pos_] : -1; }
