// String, Print, Stream and IPAddress implementations.
#include "Arduino.h"
#include <stdarg.h>

// ===========================================================================
//  String
// ===========================================================================
static std::string fmt_unsigned(unsigned long long v, unsigned base) {
  if (base < 2 || base > 36) base = 10;
  char buf[70];
  int i = 68;
  buf[69] = 0;
  if (v == 0) buf[i--] = '0';
  while (v) {
    unsigned d = (unsigned)(v % base);
    buf[i--] = (char)(d < 10 ? '0' + d : 'a' + d - 10);
    v /= base;
  }
  return std::string(buf + i + 1);
}

static std::string fmt_signed(long long v, unsigned base, int bits) {
  if (base == 10) {
    if (v < 0) return "-" + fmt_unsigned((unsigned long long)(-(v + 1)) + 1, 10);
    return fmt_unsigned((unsigned long long)v, 10);
  }
  // Other bases print the two's complement, like Arduino does.
  unsigned long long u = (unsigned long long)v;
  if (bits < 64) u &= (1ull << bits) - 1;
  return fmt_unsigned(u, base);
}

static std::string fmt_float(double v, unsigned char decimals) {
  if (std::isnan(v)) return "nan";
  if (std::isinf(v)) return "inf";
  char buf[64];
  snprintf(buf, sizeof(buf), "%.*f", (int)decimals, v);
  return buf;
}

String::String(const char *cstr) : s_(cstr ? cstr : "") {}
String::String(const char *cstr, unsigned int length) : s_(cstr ? std::string(cstr, length) : "") {}
String::String(const __FlashStringHelper *str) : s_(str ? reinterpret_cast<const char *>(str) : "") {}
String::String(char c) : s_(1, c) {}
String::String(unsigned char v, unsigned char base) : s_(fmt_unsigned(v, base)) {}
String::String(int v, unsigned char base) : s_(fmt_signed(v, base, 32)) {}
String::String(unsigned int v, unsigned char base) : s_(fmt_unsigned(v, base)) {}
String::String(long v, unsigned char base) : s_(fmt_signed(v, base, 32)) {}
String::String(unsigned long v, unsigned char base) : s_(fmt_unsigned(v, base)) {}
String::String(long long v, unsigned char base) : s_(fmt_signed(v, base, 64)) {}
String::String(unsigned long long v, unsigned char base) : s_(fmt_unsigned(v, base)) {}
String::String(float v, unsigned char d) : s_(fmt_float(v, d)) {}
String::String(double v, unsigned char d) : s_(fmt_float(v, d)) {}

String &String::operator=(const char *cstr) {
  s_ = cstr ? cstr : "";
  return *this;
}
String &String::operator=(const __FlashStringHelper *str) {
  return *this = reinterpret_cast<const char *>(str);
}

int String::compareTo(const String &s) const { return s_.compare(s.s_); }

bool String::equalsIgnoreCase(const String &s) const {
  if (s_.size() != s.s_.size()) return false;
  for (size_t i = 0; i < s_.size(); i++)
    if (tolower((unsigned char)s_[i]) != tolower((unsigned char)s.s_[i])) return false;
  return true;
}

bool String::startsWith(const String &prefix, unsigned int offset) const {
  if (offset > s_.size() || prefix.s_.size() > s_.size() - offset) return false;
  return s_.compare(offset, prefix.s_.size(), prefix.s_) == 0;
}

bool String::endsWith(const String &suffix) const {
  if (suffix.s_.size() > s_.size()) return false;
  return s_.compare(s_.size() - suffix.s_.size(), suffix.s_.size(), suffix.s_) == 0;
}

char &String::operator[](unsigned int index) {
  static char dummy;
  if (index >= s_.size()) {
    dummy = 0;
    return dummy;
  }
  return s_[index];
}

void String::getBytes(unsigned char *buf, unsigned int bufsize, unsigned int index) const {
  if (!bufsize || !buf) return;
  if (index >= s_.size()) {
    buf[0] = 0;
    return;
  }
  unsigned int n = bufsize - 1;
  if (n > s_.size() - index) n = (unsigned int)(s_.size() - index);
  memcpy(buf, s_.data() + index, n);
  buf[n] = 0;
}

int String::indexOf(char ch, unsigned int fromIndex) const {
  if (fromIndex >= s_.size()) return -1;
  size_t p = s_.find(ch, fromIndex);
  return p == std::string::npos ? -1 : (int)p;
}
int String::indexOf(const String &str, unsigned int fromIndex) const {
  if (fromIndex >= s_.size()) return -1;
  size_t p = s_.find(str.s_, fromIndex);
  return p == std::string::npos ? -1 : (int)p;
}
int String::lastIndexOf(char ch) const { return s_.empty() ? -1 : lastIndexOf(ch, (unsigned)s_.size() - 1); }
int String::lastIndexOf(char ch, unsigned int fromIndex) const {
  if (fromIndex >= s_.size()) return -1;
  size_t p = s_.rfind(ch, fromIndex);
  return p == std::string::npos ? -1 : (int)p;
}
int String::lastIndexOf(const String &str) const {
  if (str.s_.size() > s_.size()) return -1;
  return lastIndexOf(str, (unsigned)(s_.size() - str.s_.size()));
}
int String::lastIndexOf(const String &str, unsigned int fromIndex) const {
  if (str.s_.empty() || s_.empty() || str.s_.size() > s_.size()) return -1;
  if (fromIndex >= s_.size()) fromIndex = (unsigned)s_.size() - 1;
  size_t p = s_.rfind(str.s_, fromIndex);
  return p == std::string::npos ? -1 : (int)p;
}

String String::substring(unsigned int left, unsigned int right) const {
  if (left > right) std::swap(left, right);
  if (left >= s_.size()) return String();
  if (right > s_.size()) right = (unsigned)s_.size();
  return String(s_.substr(left, right - left));
}

void String::replace(char find, char repl) {
  for (char &c : s_)
    if (c == find) c = repl;
}
void String::replace(const String &find, const String &repl) {
  if (find.s_.empty()) return;
  size_t pos = 0;
  while ((pos = s_.find(find.s_, pos)) != std::string::npos) {
    s_.replace(pos, find.s_.size(), repl.s_);
    pos += repl.s_.size();
  }
}
void String::remove(unsigned int index) {
  if (index < s_.size()) s_.erase(index);
}
void String::remove(unsigned int index, unsigned int count) {
  if (index < s_.size()) s_.erase(index, count);
}
void String::toLowerCase() {
  for (char &c : s_) c = (char)tolower((unsigned char)c);
}
void String::toUpperCase() {
  for (char &c : s_) c = (char)toupper((unsigned char)c);
}
void String::trim() {
  size_t b = 0, e = s_.size();
  while (b < e && isspace((unsigned char)s_[b])) b++;
  while (e > b && isspace((unsigned char)s_[e - 1])) e--;
  s_ = s_.substr(b, e - b);
}
long String::toInt() const { return atol(s_.c_str()); }
float String::toFloat() const { return (float)atof(s_.c_str()); }
double String::toDouble() const { return atof(s_.c_str()); }

String operator+(const String &l, const String &r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, const char *r) { String s(l); s.concat(r); return s; }
String operator+(const char *l, const String &r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, const __FlashStringHelper *r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, char r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, unsigned char r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, int r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, unsigned int r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, long r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, unsigned long r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, long long r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, unsigned long long r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, float r) { String s(l); s.concat(r); return s; }
String operator+(const String &l, double r) { String s(l); s.concat(r); return s; }

// ===========================================================================
//  Print
// ===========================================================================
size_t Print::write(const uint8_t *buffer, size_t size) {
  size_t n = 0;
  while (size--) {
    if (write(*buffer++)) n++;
    else break;
  }
  return n;
}

static size_t write_std(Print &p, const std::string &s) { return p.write((const uint8_t *)s.data(), s.size()); }

size_t Print::print(const __FlashStringHelper *s) { return write(reinterpret_cast<const char *>(s)); }
size_t Print::print(const String &s) { return write((const uint8_t *)s.c_str(), s.length()); }
size_t Print::print(const char str[]) { return write(str); }
size_t Print::print(char c) { return write((uint8_t)c); }
size_t Print::print(unsigned char b, int base) { return print((unsigned long long)b, base); }
size_t Print::print(int n, int base) { return printSigned(n, base, 32); }
size_t Print::print(unsigned int n, int base) { return print((unsigned long long)n, base); }
size_t Print::print(long n, int base) { return printSigned(n, base, 32); }
size_t Print::print(unsigned long n, int base) { return print((unsigned long long)n, base); }
size_t Print::print(long long n, int base) { return printSigned(n, base, 64); }
size_t Print::print(unsigned long long n, int base) {
  if (base == 0) return write((uint8_t)n);
  return printNumber(n, (uint8_t)base);
}
size_t Print::print(double n, int digits) { return printFloat(n, (uint8_t)digits); }
size_t Print::print(const Printable &x) { return x.printTo(*this); }

size_t Print::println(void) { return write("\r\n"); }
size_t Print::println(const __FlashStringHelper *s) { size_t n = print(s); return n + println(); }
size_t Print::println(const String &s) { size_t n = print(s); return n + println(); }
size_t Print::println(const char c[]) { size_t n = print(c); return n + println(); }
size_t Print::println(char c) { size_t n = print(c); return n + println(); }
size_t Print::println(unsigned char b, int base) { size_t n = print(b, base); return n + println(); }
size_t Print::println(int num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(unsigned int num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(long num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(unsigned long num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(long long num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(unsigned long long num, int base) { size_t n = print(num, base); return n + println(); }
size_t Print::println(double num, int digits) { size_t n = print(num, digits); return n + println(); }
size_t Print::println(const Printable &x) { size_t n = print(x); return n + println(); }

size_t Print::printf(const char *format, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, format);
  int len = vsnprintf(buf, sizeof(buf), format, ap);
  va_end(ap);
  if (len < 0) return 0;
  if ((size_t)len >= sizeof(buf)) len = sizeof(buf) - 1;
  return write((const uint8_t *)buf, (size_t)len);
}

size_t Print::printNumber(unsigned long long n, uint8_t base) {
  if (base < 2) base = 10;
  return write_std(*this, fmt_unsigned(n, base));
}

size_t Print::printSigned(long long n, int base, int bits) {
  if (base == 0) return write((uint8_t)n);
  return write_std(*this, fmt_signed(n, (unsigned)base, bits));
}

size_t Print::printFloat(double number, uint8_t digits) {
  if (std::isnan(number)) return print("nan");
  if (std::isinf(number)) return print("inf");
  if (number > 4294967040.0 || number < -4294967040.0) return print("ovf");
  return write_std(*this, fmt_float(number, digits));
}

// ===========================================================================
//  Stream
// ===========================================================================
int Stream::timedRead() {
  unsigned long start = millis();
  do {
    int c = read();
    if (c >= 0) return c;
    yield();
  } while (millis() - start < timeout_);
  return -1;
}

int Stream::timedPeek() {
  unsigned long start = millis();
  do {
    int c = peek();
    if (c >= 0) return c;
    yield();
  } while (millis() - start < timeout_);
  return -1;
}

int Stream::peekNextDigit(LookaheadMode lookahead, bool detectDecimal) {
  for (;;) {
    int c = timedPeek();
    if (c < 0 || c == '-' || (c >= '0' && c <= '9') || (detectDecimal && c == '.')) return c;
    switch (lookahead) {
      case SKIP_NONE: return -1;
      case SKIP_WHITESPACE:
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') break;
        return -1;
      case SKIP_ALL: break;
    }
    read();
  }
}

bool Stream::find(const char *target) { return find(target, strlen(target)); }

bool Stream::find(const char *target, size_t length) {
  if (length == 0) return true;
  size_t index = 0;
  int c;
  while ((c = timedRead()) > 0) {
    if (c == target[index]) {
      if (++index >= length) return true;
    } else {
      index = (c == target[0]) ? 1 : 0;
    }
  }
  return false;
}

bool Stream::findUntil(const char *target, const char *terminator) {
  size_t tlen = strlen(target), termlen = strlen(terminator);
  size_t index = 0, termIndex = 0;
  int c;
  while ((c = timedRead()) > 0) {
    if (c == target[index]) {
      if (++index >= tlen) return true;
    } else index = 0;
    if (termlen > 0 && c == terminator[termIndex]) {
      if (++termIndex >= termlen) return false;
    } else termIndex = 0;
  }
  return false;
}

long Stream::parseInt(LookaheadMode lookahead, char ignore) {
  bool isNegative = false;
  long value = 0;
  int c = peekNextDigit(lookahead, false);
  if (c < 0) return 0;
  do {
    if ((char)c == ignore) {
    } else if (c == '-') isNegative = true;
    else if (c >= '0' && c <= '9') value = value * 10 + c - '0';
    read();
    c = timedPeek();
  } while ((c >= '0' && c <= '9') || (char)c == ignore);
  return isNegative ? -value : value;
}

float Stream::parseFloat(LookaheadMode lookahead, char ignore) {
  bool isNegative = false, isFraction = false;
  double value = 0.0, fraction = 1.0;
  int c = peekNextDigit(lookahead, true);
  if (c < 0) return 0;
  do {
    if ((char)c == ignore) {
    } else if (c == '-') isNegative = true;
    else if (c == '.') isFraction = true;
    else if (c >= '0' && c <= '9') {
      value = value * 10 + c - '0';
      if (isFraction) fraction *= 0.1;
    }
    read();
    c = timedPeek();
  } while ((c >= '0' && c <= '9') || (c == '.' && !isFraction) || (char)c == ignore);
  if (isNegative) value = -value;
  return (float)(isFraction ? value * fraction : value);
}

size_t Stream::readBytes(char *buffer, size_t length) {
  size_t count = 0;
  while (count < length) {
    int c = timedRead();
    if (c < 0) break;
    *buffer++ = (char)c;
    count++;
  }
  return count;
}

size_t Stream::readBytesUntil(char terminator, char *buffer, size_t length) {
  size_t index = 0;
  while (index < length) {
    int c = timedRead();
    if (c < 0 || c == terminator) break;
    *buffer++ = (char)c;
    index++;
  }
  return index;
}

String Stream::readString() {
  String ret;
  int c;
  while ((c = timedRead()) >= 0) ret += (char)c;
  return ret;
}

String Stream::readStringUntil(char terminator) {
  String ret;
  int c;
  while ((c = timedRead()) >= 0 && c != terminator) ret += (char)c;
  return ret;
}

// ===========================================================================
//  IPAddress
// ===========================================================================
const IPAddress INADDR_NONE(0, 0, 0, 0);

bool IPAddress::fromString(const char *address) {
  unsigned a, b, c, d;
  char extra;
  if (!address || sscanf(address, "%u.%u.%u.%u%c", &a, &b, &c, &d, &extra) != 4) return false;
  if (a > 255 || b > 255 || c > 255 || d > 255) return false;
  b_[0] = (uint8_t)a; b_[1] = (uint8_t)b; b_[2] = (uint8_t)c; b_[3] = (uint8_t)d;
  return true;
}

String IPAddress::toString() const {
  char buf[16];
  snprintf(buf, sizeof(buf), "%u.%u.%u.%u", b_[0], b_[1], b_[2], b_[3]);
  return String(buf);
}

size_t IPAddress::printTo(Print &p) const { return p.print(toString()); }
