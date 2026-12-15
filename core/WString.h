// Arduino String, implemented on top of std::string.
#pragma once
#include <string>
#include <stdint.h>

class __FlashStringHelper;

class String {
 public:
  String(const char *cstr = "");
  String(const char *cstr, unsigned int length);
  String(const String &str) = default;
  String(String &&str) noexcept = default;
  String(const __FlashStringHelper *str);
  String(const std::string &s) : s_(s) {}
  explicit String(char c);
  explicit String(unsigned char value, unsigned char base = 10);
  explicit String(int value, unsigned char base = 10);
  explicit String(unsigned int value, unsigned char base = 10);
  explicit String(long value, unsigned char base = 10);
  explicit String(unsigned long value, unsigned char base = 10);
  explicit String(long long value, unsigned char base = 10);
  explicit String(unsigned long long value, unsigned char base = 10);
  explicit String(float value, unsigned char decimalPlaces = 2);
  explicit String(double value, unsigned char decimalPlaces = 2);

  String &operator=(const String &rhs) = default;
  String &operator=(String &&rhs) noexcept = default;
  String &operator=(const char *cstr);
  String &operator=(const __FlashStringHelper *str);

  unsigned char reserve(unsigned int size) { s_.reserve(size); return 1; }
  unsigned int length() const { return (unsigned int)s_.size(); }
  bool isEmpty() const { return s_.empty(); }

  bool concat(const String &str) { s_ += str.s_; return true; }
  bool concat(const char *cstr) { if (!cstr) return false; s_ += cstr; return true; }
  bool concat(const char *cstr, unsigned int length) { if (!cstr) return false; s_.append(cstr, length); return true; }
  bool concat(const __FlashStringHelper *str) { return concat(reinterpret_cast<const char *>(str)); }
  bool concat(char c) { s_ += c; return true; }
  bool concat(unsigned char num) { return concat(String(num)); }
  bool concat(int num) { return concat(String(num)); }
  bool concat(unsigned int num) { return concat(String(num)); }
  bool concat(long num) { return concat(String(num)); }
  bool concat(unsigned long num) { return concat(String(num)); }
  bool concat(long long num) { return concat(String(num)); }
  bool concat(unsigned long long num) { return concat(String(num)); }
  bool concat(float num) { return concat(String(num)); }
  bool concat(double num) { return concat(String(num)); }

  template <typename T>
  String &operator+=(const T &rhs) { concat(rhs); return *this; }

  explicit operator bool() const { return true; }

  int compareTo(const String &s) const;
  bool equals(const String &s) const { return s_ == s.s_; }
  bool equals(const char *cstr) const { return cstr && s_ == cstr; }
  bool equalsIgnoreCase(const String &s) const;
  bool operator==(const String &rhs) const { return equals(rhs); }
  bool operator==(const char *cstr) const { return equals(cstr); }
  bool operator!=(const String &rhs) const { return !equals(rhs); }
  bool operator!=(const char *cstr) const { return !equals(cstr); }
  bool operator<(const String &rhs) const { return compareTo(rhs) < 0; }
  bool operator>(const String &rhs) const { return compareTo(rhs) > 0; }
  bool operator<=(const String &rhs) const { return compareTo(rhs) <= 0; }
  bool operator>=(const String &rhs) const { return compareTo(rhs) >= 0; }
  bool startsWith(const String &prefix) const { return startsWith(prefix, 0); }
  bool startsWith(const String &prefix, unsigned int offset) const;
  bool endsWith(const String &suffix) const;

  char charAt(unsigned int index) const { return index < s_.size() ? s_[index] : 0; }
  void setCharAt(unsigned int index, char c) { if (index < s_.size()) s_[index] = c; }
  char operator[](unsigned int index) const { return charAt(index); }
  char &operator[](unsigned int index);
  void getBytes(unsigned char *buf, unsigned int bufsize, unsigned int index = 0) const;
  void toCharArray(char *buf, unsigned int bufsize, unsigned int index = 0) const {
    getBytes((unsigned char *)buf, bufsize, index);
  }
  const char *c_str() const { return s_.c_str(); }
  char *begin() { return &s_[0]; }
  char *end() { return &s_[0] + s_.size(); }
  const char *begin() const { return c_str(); }
  const char *end() const { return c_str() + s_.size(); }

  int indexOf(char ch) const { return indexOf(ch, 0); }
  int indexOf(char ch, unsigned int fromIndex) const;
  int indexOf(const String &str) const { return indexOf(str, 0); }
  int indexOf(const String &str, unsigned int fromIndex) const;
  int lastIndexOf(char ch) const;
  int lastIndexOf(char ch, unsigned int fromIndex) const;
  int lastIndexOf(const String &str) const;
  int lastIndexOf(const String &str, unsigned int fromIndex) const;
  String substring(unsigned int beginIndex) const { return substring(beginIndex, length()); }
  String substring(unsigned int beginIndex, unsigned int endIndex) const;

  void replace(char find, char replace);
  void replace(const String &find, const String &replace);
  void remove(unsigned int index);
  void remove(unsigned int index, unsigned int count);
  void toLowerCase();
  void toUpperCase();
  void trim();

  long toInt() const;
  float toFloat() const;
  double toDouble() const;

  const std::string &std() const { return s_; }

 private:
  std::string s_;
};

// Concatenation (Arduino uses StringSumHelper; plain String works the same).
String operator+(const String &lhs, const String &rhs);
String operator+(const String &lhs, const char *rhs);
String operator+(const char *lhs, const String &rhs);
String operator+(const String &lhs, const __FlashStringHelper *rhs);
String operator+(const String &lhs, char rhs);
String operator+(const String &lhs, unsigned char rhs);
String operator+(const String &lhs, int rhs);
String operator+(const String &lhs, unsigned int rhs);
String operator+(const String &lhs, long rhs);
String operator+(const String &lhs, unsigned long rhs);
String operator+(const String &lhs, long long rhs);
String operator+(const String &lhs, unsigned long long rhs);
String operator+(const String &lhs, float rhs);
String operator+(const String &lhs, double rhs);
inline bool operator==(const char *lhs, const String &rhs) { return rhs.equals(lhs); }
inline bool operator!=(const char *lhs, const String &rhs) { return !rhs.equals(lhs); }
