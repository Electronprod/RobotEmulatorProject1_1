// WiFi101 for the emulator: the ATWINC1500 is replaced by the PC's own
// network stack. WiFiServer/WiFiClient/WiFiUDP are real sockets, bound to
// EMU_BIND (default 127.0.0.1). WiFi.localIP() reports EMU_LOCAL_IP.
#pragma once
#include <Arduino.h>
#include <memory>
#include <vector>
#include "Client.h"
#include "Server.h"

typedef enum {
  WL_NO_SHIELD = 255,
  WL_IDLE_STATUS = 0,
  WL_NO_SSID_AVAIL,
  WL_SCAN_COMPLETED,
  WL_CONNECTED,
  WL_CONNECT_FAILED,
  WL_CONNECTION_LOST,
  WL_DISCONNECTED,
  WL_AP_LISTENING,
  WL_AP_CONNECTED,
  WL_AP_FAILED,
  WL_PROVISIONING,
  WL_PROVISIONING_FAILED
} wl_status_t;

#define WL_FW_VER_LENGTH 6
#define WL_MAC_ADDR_LENGTH 6
#define WL_SSID_MAX_LENGTH 32

enum wl_enc_type { ENC_TYPE_WEP = 5, ENC_TYPE_TKIP = 2, ENC_TYPE_CCMP = 4, ENC_TYPE_NONE = 7, ENC_TYPE_AUTO = 8 };

struct EmuSocketState;

class WiFiClient : public Client {
 public:
  WiFiClient();
  explicit WiFiClient(std::shared_ptr<EmuSocketState> st);

  int connect(IPAddress ip, uint16_t port) override;
  int connect(const char *host, uint16_t port) override;
  int connectSSL(IPAddress ip, uint16_t port);
  int connectSSL(const char *host, uint16_t port);
  size_t write(uint8_t) override;
  size_t write(const uint8_t *buf, size_t size) override;
  int available() override;
  int read() override;
  int read(uint8_t *buf, size_t size) override;
  int peek() override;
  void flush() override {}
  void stop() override;
  uint8_t connected() override;
  operator bool() override;
  bool operator==(const WiFiClient &other) const { return st_ == other.st_; }
  bool operator!=(const WiFiClient &other) const { return st_ != other.st_; }
  IPAddress remoteIP();
  uint16_t remotePort();
  uint8_t status();
  using Print::write;

 private:
  std::shared_ptr<EmuSocketState> st_;
  friend class WiFiServer;
};

class WiFiServer : public Server {
 public:
  explicit WiFiServer(uint16_t port);
  WiFiClient available(uint8_t *status = NULL);
  void begin() override;
  void begin(uint8_t opt) { (void)opt; begin(); }
  uint8_t status();
  size_t write(uint8_t) override;
  size_t write(const uint8_t *buf, size_t size) override;
  explicit operator bool() { return listener_ != (intptr_t)-1; }
  using Print::write;

 private:
  uint16_t port_;
  intptr_t listener_;
  std::vector<std::shared_ptr<EmuSocketState>> clients_;
};

class WiFiUDP : public Stream {
 public:
  WiFiUDP();
  uint8_t begin(uint16_t port);
  uint8_t beginMulticast(IPAddress ip, uint16_t port) { (void)ip; return begin(port); }
  void stop();
  int beginPacket(IPAddress ip, uint16_t port);
  int beginPacket(const char *host, uint16_t port);
  int endPacket();
  size_t write(uint8_t) override;
  size_t write(const uint8_t *buffer, size_t size) override;
  using Print::write;
  int parsePacket();
  int available() override;
  int read() override;
  int read(unsigned char *buffer, size_t len);
  int read(char *buffer, size_t len) { return read((unsigned char *)buffer, len); }
  int peek() override;
  void flush() override {}
  IPAddress remoteIP() { return remote_ip_; }
  uint16_t remotePort() { return remote_port_; }

 private:
  intptr_t sock_;
  std::vector<uint8_t> rx_, tx_;
  size_t rx_pos_;
  IPAddress remote_ip_, tx_ip_;
  uint16_t remote_port_, tx_port_;
};

class WiFiClass {
 public:
  WiFiClass();
  void setPins(int8_t cs, int8_t irq, int8_t rst, int8_t en = -1) { (void)cs; (void)irq; (void)rst; (void)en; }
  int init() { return 0; }
  const char *firmwareVersion() { return "19.6.1"; }
  uint8_t status();

  uint8_t begin();
  uint8_t begin(const char *ssid);
  uint8_t begin(const char *ssid, uint8_t key_idx, const char *key);
  uint8_t begin(const char *ssid, const char *key);
  uint8_t begin(const String &ssid) { return begin(ssid.c_str()); }
  uint8_t begin(const String &ssid, const String &key) { return begin(ssid.c_str(), key.c_str()); }

  uint8_t beginAP(const char *ssid);
  uint8_t beginAP(const char *ssid, uint8_t channel);
  uint8_t beginAP(const char *ssid, uint8_t key_idx, const char *key);
  uint8_t beginAP(const char *ssid, uint8_t key_idx, const char *key, uint8_t channel);
  uint8_t beginAP(const char *ssid, const char *key);
  uint8_t beginAP(const char *ssid, const char *key, uint8_t channel);

  uint8_t beginProvision() { return beginAP("wifi101-provision"); }
  uint8_t beginProvision(uint8_t channel) { (void)channel; return beginProvision(); }

  void config(IPAddress local_ip);
  void config(IPAddress local_ip, IPAddress dns_server) { (void)dns_server; config(local_ip); }
  void config(IPAddress local_ip, IPAddress dns_server, IPAddress gateway) { (void)gateway; config(local_ip, dns_server); }
  void config(IPAddress local_ip, IPAddress dns_server, IPAddress gateway, IPAddress subnet) { (void)subnet; config(local_ip, dns_server, gateway); }
  void setDNS(IPAddress dns1) { (void)dns1; }
  void setDNS(IPAddress dns1, IPAddress dns2) { (void)dns1; (void)dns2; }
  void hostname(const char *name) { (void)name; }

  void disconnect();
  void end();

  uint8_t *macAddress(uint8_t *mac);
  uint8_t *APClientMacAddress(uint8_t *mac) { return macAddress(mac); }
  IPAddress localIP();
  IPAddress subnetMask() { return IPAddress(255, 255, 255, 0); }
  IPAddress gatewayIP() { return localIP(); }
  const char *SSID() { return ssid_.c_str(); }
  int32_t RSSI() { return -42; }
  uint8_t encryptionType() { return ENC_TYPE_CCMP; }
  uint8_t *BSSID(uint8_t *bssid) { return macAddress(bssid); }
  int8_t scanNetworks() { return 0; }
  const char *SSID(uint8_t pos) { (void)pos; return ""; }
  int32_t RSSI(uint8_t pos) { (void)pos; return 0; }
  uint8_t encryptionType(uint8_t pos) { (void)pos; return ENC_TYPE_NONE; }
  uint8_t channel() { return channel_; }
  unsigned long getTime() { return 0; }
  void lowPowerMode() {}
  void maxLowPowerMode() {}
  void noLowPowerMode() {}
  int hostByName(const char *hostname, IPAddress &result);
  int ping(const char *hostname, uint8_t ttl = 128) { (void)hostname; (void)ttl; return 1; }
  int ping(const String &hostname, uint8_t ttl = 128) { return ping(hostname.c_str(), ttl); }
  int ping(IPAddress host, uint8_t ttl = 128) { (void)host; (void)ttl; return 1; }

  // emulator only: did any TCP peer connect while in AP mode?
  void emuPeerConnected() { if (status_ == WL_AP_LISTENING) status_ = WL_AP_CONNECTED; }

 private:
  uint8_t status_;
  std::string ssid_;
  uint8_t channel_;
  IPAddress local_ip_;
  bool ip_set_;
};

extern WiFiClass WiFi;
