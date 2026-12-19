// Research-only C14 lineage sidecar codec/auditor.
// No production wiring, no API, no test/evaluator coupling.
// Build example:
//   g++ -std=c++17 -O2 -Wall -Wextra -o build/tmp/meme_lineage_sidecar_audit.exe tools/meme_lineage_sidecar.cpp
//
// Supported input:
//   - C13 lineage-sidecar/1 JSON object {schema_version,research_only,manifest,events}
//   - JSONL serialization: line 1 {"record_type":"header","schema_version":...,
//     "research_only":true,"manifest":{...}}; following lines one event object with
//     "record_type":"event". Transport record_type is removed for validation.
//
// Commands:
//   validate --input FILE [--input-format auto|json|jsonl]
//   audit    --input FILE [--input-format auto|json|jsonl] [--metrics-out FILE]
//   roundtrip --input FILE --out FILE --format json|jsonl [--input-format ...]
//   --help

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace meme_lineage_sidecar {

struct Json {
  enum class Type { Null, Bool, Number, String, Array, Object };
  Type type = Type::Null;
  bool boolean = false;
  std::string scalar;  // string value or raw number spelling
  std::vector<Json> array;
  std::vector<std::pair<std::string, Json>> object;

  static Json null() { return Json{}; }
  static Json makeBool(bool b) {
    Json j; j.type = Type::Bool; j.boolean = b; return j;
  }
  static Json makeNumber(std::string raw) {
    Json j; j.type = Type::Number; j.scalar = std::move(raw); return j;
  }
  static Json makeString(std::string value) {
    Json j; j.type = Type::String; j.scalar = std::move(value); return j;
  }
  static Json makeArray() {
    Json j; j.type = Type::Array; return j;
  }
  static Json makeObject() {
    Json j; j.type = Type::Object; return j;
  }

  bool isNull() const { return type == Type::Null; }
  bool isBool() const { return type == Type::Bool; }
  bool isNumber() const { return type == Type::Number; }
  bool isString() const { return type == Type::String; }
  bool isArray() const { return type == Type::Array; }
  bool isObject() const { return type == Type::Object; }

  const Json* find(const std::string& key) const {
    if (!isObject()) return nullptr;
    for (const auto& kv : object) {
      if (kv.first == key) return &kv.second;
    }
    return nullptr;
  }
  Json* find(const std::string& key) {
    if (!isObject()) return nullptr;
    for (auto& kv : object) {
      if (kv.first == key) return &kv.second;
    }
    return nullptr;
  }
  Json& set(const std::string& key, Json value) {
    if (!isObject()) {
      type = Type::Object;
      object.clear();
    }
    if (Json* existing = find(key)) {
      *existing = std::move(value);
      return *existing;
    }
    object.emplace_back(key, std::move(value));
    return object.back().second;
  }
  bool erase(const std::string& key) {
    if (!isObject()) return false;
    for (auto it = object.begin(); it != object.end(); ++it) {
      if (it->first == key) {
        object.erase(it);
        return true;
      }
    }
    return false;
  }
  long long asInt64() const {
    if (!isNumber()) throw std::runtime_error("not a number");
    std::size_t used = 0;
    long long v = std::stoll(scalar, &used, 10);
    if (used != scalar.size()) throw std::runtime_error("not an integer");
    return v;
  }
  bool asBool() const {
    if (!isBool()) throw std::runtime_error("not a boolean");
    return boolean;
  }
};

class Parser {
 public:
  explicit Parser(const std::string& s) : s_(s) {}

  Json parse() {
    ws();
    Json v = parseValue();
    ws();
    if (pos_ != s_.size()) fail("trailing characters after JSON value");
    return v;
  }

 private:
  const std::string& s_;
  std::size_t pos_ = 0;

  [[noreturn]] void fail(const std::string& msg) const {
    throw std::runtime_error("JSON parse error at byte " + std::to_string(pos_) + ": " + msg);
  }
  void ws() {
    while (pos_ < s_.size()) {
      unsigned char c = static_cast<unsigned char>(s_[pos_]);
      if (c == ' ' || c == '\t' || c == '\r' || c == '\n') ++pos_;
      else break;
    }
  }
  char peek() const {
    if (pos_ >= s_.size()) fail("unexpected end of input");
    return s_[pos_];
  }
  bool consume(char expected) {
    if (pos_ < s_.size() && s_[pos_] == expected) { ++pos_; return true; }
    return false;
  }
  void expect(char expected) {
    if (!consume(expected)) fail(std::string("expected '") + expected + "'");
  }
  Json parseValue() {
    ws();
    if (pos_ >= s_.size()) fail("unexpected end of input");
    char c = s_[pos_];
    if (c == '{') return parseObject();
    if (c == '[') return parseArray();
    if (c == '"') return Json::makeString(parseString());
    if (c == 't') { literal("true"); return Json::makeBool(true); }
    if (c == 'f') { literal("false"); return Json::makeBool(false); }
    if (c == 'n') { literal("null"); return Json::null(); }
    if (c == '-' || (c >= '0' && c <= '9')) return parseNumber();
    fail("unexpected token");
  }
  void literal(const char* text) {
    std::size_t n = std::char_traits<char>::length(text);
    if (s_.compare(pos_, n, text) != 0) fail("invalid literal");
    pos_ += n;
  }
  Json parseObject() {
    expect('{');
    Json out = Json::makeObject();
    ws();
    if (consume('}')) return out;
    while (true) {
      ws();
      if (peek() != '"') fail("object key must be a string");
      std::string key = parseString();
      ws();
      expect(':');
      Json value = parseValue();
      out.object.emplace_back(std::move(key), std::move(value));
      ws();
      if (consume('}')) break;
      expect(',');
    }
    return out;
  }
  Json parseArray() {
    expect('[');
    Json out = Json::makeArray();
    ws();
    if (consume(']')) return out;
    while (true) {
      out.array.push_back(parseValue());
      ws();
      if (consume(']')) break;
      expect(',');
    }
    return out;
  }
  static void appendUtf8(std::string& out, unsigned int cp) {
    if (cp <= 0x7F) {
      out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FF) {
      out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0xFFFF) {
      out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else {
      out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    }
  }
  unsigned int parseHex4() {
    if (pos_ + 4 > s_.size()) fail("truncated \\u escape");
    unsigned int value = 0;
    for (int i = 0; i < 4; ++i) {
      char c = s_[pos_++];
      value <<= 4;
      if (c >= '0' && c <= '9') value += static_cast<unsigned int>(c - '0');
      else if (c >= 'a' && c <= 'f') value += static_cast<unsigned int>(c - 'a' + 10);
      else if (c >= 'A' && c <= 'F') value += static_cast<unsigned int>(c - 'A' + 10);
      else fail("invalid \\u escape");
    }
    return value;
  }
  std::string parseString() {
    expect('"');
    std::string out;
    while (pos_ < s_.size()) {
      unsigned char c = static_cast<unsigned char>(s_[pos_++]);
      if (c == '"') return out;
      if (c == '\\') {
        if (pos_ >= s_.size()) fail("truncated escape");
        char esc = s_[pos_++];
        switch (esc) {
          case '"': out.push_back('"'); break;
          case '\\': out.push_back('\\'); break;
          case '/': out.push_back('/'); break;
          case 'b': out.push_back('\b'); break;
          case 'f': out.push_back('\f'); break;
          case 'n': out.push_back('\n'); break;
          case 'r': out.push_back('\r'); break;
          case 't': out.push_back('\t'); break;
          case 'u': {
            unsigned int cp = parseHex4();
            if (cp >= 0xD800 && cp <= 0xDBFF && pos_ + 6 <= s_.size() &&
                s_[pos_] == '\\' && s_[pos_ + 1] == 'u') {
              pos_ += 2;
              unsigned int low = parseHex4();
              if (low >= 0xDC00 && low <= 0xDFFF) {
                cp = 0x10000 + ((cp - 0xD800) << 10) + (low - 0xDC00);
              }
            }
            appendUtf8(out, cp);
            break;
          }
          default: fail("invalid escape");
        }
      } else if (c < 0x20) {
        fail("unescaped control character in string");
      } else {
        out.push_back(static_cast<char>(c));
      }
    }
    fail("unterminated string");
  }
  Json parseNumber() {
    std::size_t start = pos_;
    if (consume('-')) {}
    if (pos_ >= s_.size() || !std::isdigit(static_cast<unsigned char>(s_[pos_]))) fail("invalid number");
    if (s_[pos_] == '0') {
      ++pos_;
    } else {
      while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) ++pos_;
    }
    if (pos_ < s_.size() && s_[pos_] == '.') {
      ++pos_;
      if (pos_ >= s_.size() || !std::isdigit(static_cast<unsigned char>(s_[pos_]))) fail("invalid fraction");
      while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) ++pos_;
    }
    if (pos_ < s_.size() && (s_[pos_] == 'e' || s_[pos_] == 'E')) {
      ++pos_;
      if (pos_ < s_.size() && (s_[pos_] == '+' || s_[pos_] == '-')) ++pos_;
      if (pos_ >= s_.size() || !std::isdigit(static_cast<unsigned char>(s_[pos_]))) fail("invalid exponent");
      while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) ++pos_;
    }
    return Json::makeNumber(s_.substr(start, pos_ - start));
  }
};

static void dumpString(const std::string& s, std::string& out) {
  out.push_back('"');
  static const char* hex = "0123456789abcdef";
  for (unsigned char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\b': out += "\\b"; break;
      case '\f': out += "\\f"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          out += "\\u00";
          out.push_back(hex[(c >> 4) & 0xF]);
          out.push_back(hex[c & 0xF]);
        } else {
          out.push_back(static_cast<char>(c));
        }
    }
  }
  out.push_back('"');
}

static void dumpJson(const Json& j, std::string& out) {
  switch (j.type) {
    case Json::Type::Null: out += "null"; break;
    case Json::Type::Bool: out += j.boolean ? "true" : "false"; break;
    case Json::Type::Number: out += j.scalar; break;
    case Json::Type::String: dumpString(j.scalar, out); break;
    case Json::Type::Array:
      out.push_back('[');
      for (std::size_t i = 0; i < j.array.size(); ++i) {
        if (i) out.push_back(',');
        dumpJson(j.array[i], out);
      }
      out.push_back(']');
      break;
    case Json::Type::Object:
      out.push_back('{');
      for (std::size_t i = 0; i < j.object.size(); ++i) {
        if (i) out.push_back(',');
        dumpString(j.object[i].first, out);
        out.push_back(':');
        dumpJson(j.object[i].second, out);
      }
      out.push_back('}');
      break;
  }
}

static bool jsonEqual(const Json& a, const Json& b) {
  if (a.type != b.type) return false;
  switch (a.type) {
    case Json::Type::Null: return true;
    case Json::Type::Bool: return a.boolean == b.boolean;
    case Json::Type::Number: return a.scalar == b.scalar;
    case Json::Type::String: return a.scalar == b.scalar;
    case Json::Type::Array:
      if (a.array.size() != b.array.size()) return false;
      for (std::size_t i = 0; i < a.array.size(); ++i)
        if (!jsonEqual(a.array[i], b.array[i])) return false;
      return true;
    case Json::Type::Object:
      if (a.object.size() != b.object.size()) return false;
      for (const auto& kv : a.object) {
        const Json* bv = b.find(kv.first);
        if (!bv || !jsonEqual(kv.second, *bv)) return false;
      }
      return true;
  }
  return false;
}

static std::string readFile(const std::string& path) {
  std::ifstream f(path, std::ios::binary);
  if (!f) throw std::runtime_error("cannot open input: " + path);
  std::ostringstream ss;
  ss << f.rdbuf();
  return ss.str();
}

static void writeFile(const std::string& path, const std::string& data) {
  std::ofstream f(path, std::ios::binary);
  if (!f) throw std::runtime_error("cannot open output: " + path);
  f.write(data.data(), static_cast<std::streamsize>(data.size()));
  if (!f) throw std::runtime_error("write failed: " + path);
}

struct Sidecar {
  Json root;
  bool was_jsonl = false;
};

static Sidecar loadSidecar(const std::string& path, const std::string& input_format) {
  const std::string text = readFile(path);
  if (input_format == "json" || input_format == "auto") {
    try {
      Json root = Parser(text).parse();
      if (root.isObject() && root.find("manifest") && root.find("events")) {
        Sidecar s; s.root = std::move(root); s.was_jsonl = false; return s;
      }
      if (input_format == "json") throw std::runtime_error("JSON input is not a sidecar object");
    } catch (const std::exception&) {
      if (input_format == "json") throw;
    }
  }
  if (input_format == "auto" || input_format == "jsonl") {
    Sidecar s; s.was_jsonl = true;
    Json header;
    bool have_header = false;
    Json events = Json::makeArray();
    std::istringstream iss(text);
    std::string line;
    std::size_t line_no = 0;
    while (std::getline(iss, line)) {
      ++line_no;
      if (!line.empty() && line.back() == '\r') line.pop_back();
      if (line.find_first_not_of(" \t") == std::string::npos) continue;
      Json rec = Parser(line).parse();
      if (!rec.isObject()) throw std::runtime_error("JSONL line " + std::to_string(line_no) + " is not an object");
      const Json* rt = rec.find("record_type");
      if (!rt || !rt->isString()) throw std::runtime_error("JSONL line " + std::to_string(line_no) + " missing record_type");
      if (rt->scalar == "header") {
        if (have_header) throw std::runtime_error("duplicate JSONL header");
        have_header = true;
        header = Json::makeObject();
        const Json* sv = rec.find("schema_version");
        const Json* ro = rec.find("research_only");
        const Json* man = rec.find("manifest");
        if (!sv || !ro || !man) throw std::runtime_error("JSONL header missing schema_version/research_only/manifest");
        header.set("schema_version", *sv);
        header.set("research_only", *ro);
        header.set("manifest", *man);
      } else if (rt->scalar == "event") {
        Json ev = Json::makeObject();
        for (const auto& kv : rec.object) {
          if (kv.first != "record_type") ev.object.push_back(kv);
        }
        events.array.push_back(std::move(ev));
      } else {
        throw std::runtime_error("unknown JSONL record_type: " + rt->scalar);
      }
    }
    if (!have_header) throw std::runtime_error("JSONL missing header");
    s.root = Json::makeObject();
    s.root.set("schema_version", *header.find("schema_version"));
    s.root.set("research_only", *header.find("research_only"));
    s.root.set("manifest", *header.find("manifest"));
    s.root.set("events", std::move(events));
    return s;
  }
  throw std::runtime_error("unknown input format: " + input_format);
}

static void writeSidecarObject(const Sidecar& s, const std::string& path) {
  std::string out;
  dumpJson(s.root, out);
  out.push_back('\n');
  writeFile(path, out);
}

static void writeSidecarJsonl(const Sidecar& s, const std::string& path) {
  const Json* sv = s.root.find("schema_version");
  const Json* ro = s.root.find("research_only");
  const Json* man = s.root.find("manifest");
  const Json* evs = s.root.find("events");
  if (!sv || !ro || !man || !evs || !evs->isArray())
    throw std::runtime_error("sidecar missing top-level fields for JSONL write");
  std::string out;
  Json header = Json::makeObject();
  header.set("record_type", Json::makeString("header"));
  header.set("schema_version", *sv);
  header.set("research_only", *ro);
  header.set("manifest", *man);
  dumpJson(header, out);
  out.push_back('\n');
  for (const Json& ev : evs->array) {
    Json rec = Json::makeObject();
    rec.set("record_type", Json::makeString("event"));
    for (const auto& kv : ev.object) rec.object.push_back(kv);
    dumpJson(rec, out);
    out.push_back('\n');
  }
  writeFile(path, out);
}

static void writeSidecar(const Sidecar& s, const std::string& path, const std::string& format) {
  if (format == "jsonl") writeSidecarJsonl(s, path);
  else if (format == "json") writeSidecarObject(s, path);
  else throw std::runtime_error("unknown output format: " + format);
}

struct Validation {
  std::vector<std::string> errors;
  std::vector<std::string> warnings;
  bool ok() const { return errors.empty(); }
};

static void error(Validation& v, const std::string& msg) { v.errors.push_back(msg); }
static void warning(Validation& v, const std::string& msg) { v.warnings.push_back(msg); }

static bool requireKey(const Json& obj, const std::string& key, const std::string& path,
                       const Json*& out, Validation& v) {
  out = obj.find(key);
  if (!out) {
    error(v, path + " missing required field " + key);
    return false;
  }
  return true;
}

static bool expectString(const Json* j, const std::string& path, Validation& v, bool nullable = false) {
  if (!j) return false;
  if (j->isNull()) {
    if (nullable) return true;
    error(v, path + " must be a string");
    return false;
  }
  if (!j->isString()) { error(v, path + " must be a string"); return false; }
  return true;
}
static bool expectNonEmptyString(const Json* j, const std::string& path, Validation& v, bool nullable = false) {
  if (!j) return false;
  if (j->isNull()) { if (nullable) return true; error(v, path + " must be a non-empty string"); return false; }
  if (!j->isString() || j->scalar.empty()) { error(v, path + " must be a non-empty string"); return false; }
  return true;
}
static bool expectBool(const Json* j, const std::string& path, Validation& v, bool nullable = false) {
  if (!j) return false;
  if (j->isNull()) { if (nullable) return true; error(v, path + " must be boolean"); return false; }
  if (!j->isBool()) { error(v, path + " must be boolean"); return false; }
  return true;
}
static bool expectInt(const Json* j, const std::string& path, Validation& v, bool nullable = false) {
  if (!j) return false;
  if (j->isNull()) { if (nullable) return true; error(v, path + " must be integer"); return false; }
  if (!j->isNumber()) { error(v, path + " must be integer"); return false; }
  try { (void)j->asInt64(); } catch (...) { error(v, path + " must be integer"); return false; }
  return true;
}
static bool expectNumber(const Json* j, const std::string& path, Validation& v, bool nullable = false) {
  if (!j) return false;
  if (j->isNull()) { if (nullable) return true; error(v, path + " must be number"); return false; }
  if (!j->isNumber()) { error(v, path + " must be number"); return false; }
  return true;
}
static bool expectArray(const Json* j, const std::string& path, Validation& v) {
  if (!j) return false;
  if (!j->isArray()) { error(v, path + " must be array"); return false; }
  return true;
}
static bool expectObject(const Json* j, const std::string& path, Validation& v) {
  if (!j) return false;
  if (!j->isObject()) { error(v, path + " must be object"); return false; }
  return true;
}
static bool isHex64(const std::string& s) {
  if (s.size() != 64) return false;
  for (char c : s) {
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'))) return false;
  }
  return true;
}
static bool inSet(const std::string& s, std::initializer_list<const char*> vals) {
  for (const char* v : vals) if (s == v) return true;
  return false;
}
static void checkAllowed(const Json& obj, std::initializer_list<const char*> allowed,
                         const std::string& path, Validation& v) {
  if (!obj.isObject()) return;
  for (const auto& kv : obj.object) {
    bool ok = false;
    for (const char* a : allowed) if (kv.first == a) { ok = true; break; }
    if (!ok) error(v, path + " has unknown field " + kv.first);
  }
}

static Validation validateSidecar(const Sidecar& s) {
  Validation v;
  const Json& root = s.root;
  if (!root.isObject()) { error(v, "$ must be object"); return v; }
  checkAllowed(root, {"schema_version", "research_only", "manifest", "events"}, "$", v);
  const Json* sv = nullptr, *ro = nullptr, *man = nullptr, *evs = nullptr;
  requireKey(root, "schema_version", "$", sv, v);
  requireKey(root, "research_only", "$", ro, v);
  requireKey(root, "manifest", "$", man, v);
  requireKey(root, "events", "$", evs, v);
  if (sv && (!sv->isString() || sv->scalar != "lineage-sidecar/1"))
    error(v, "$.schema_version must be lineage-sidecar/1");
  if (ro && (!ro->isBool() || !ro->boolean)) error(v, "$.research_only must be true");
  if (man) expectObject(man, "$.manifest", v);
  if (evs) expectArray(evs, "$.events", v);

  std::set<std::string> event_ids;
  std::vector<const Json*> event_objs;
  if (evs && evs->isArray()) {
    for (std::size_t i = 0; i < evs->array.size(); ++i) {
      const Json& ev = evs->array[i];
      std::string p = "$.events[" + std::to_string(i) + "]";
      if (!ev.isObject()) { error(v, p + " must be object"); continue; }
      event_objs.push_back(&ev);
      checkAllowed(ev, {"event_id", "parent_event_id", "lineage_id", "replicator_id",
                        "variant_id", "carrier_id", "generation", "time_ms",
                        "lineage_identity", "selection", "variant_evidence",
                        "fidelity_evidence", "frame_labels", "provenance", "human_verified"},
                   p, v);
      const Json* eid = nullptr;
      if (requireKey(ev, "event_id", p, eid, v) && expectNonEmptyString(eid, p + ".event_id", v)) {
        if (!event_ids.insert(eid->scalar).second) error(v, p + ".event_id duplicate: " + eid->scalar);
      }
      const Json* parent = nullptr;
      requireKey(ev, "parent_event_id", p, parent, v);
      expectString(parent, p + ".parent_event_id", v, true);
      const Json* lid = nullptr, *rid = nullptr, *vid = nullptr, *cid = nullptr;
      requireKey(ev, "lineage_id", p, lid, v); expectNonEmptyString(lid, p + ".lineage_id", v);
      requireKey(ev, "replicator_id", p, rid, v); expectNonEmptyString(rid, p + ".replicator_id", v);
      requireKey(ev, "variant_id", p, vid, v); expectNonEmptyString(vid, p + ".variant_id", v);
      requireKey(ev, "carrier_id", p, cid, v); expectNonEmptyString(cid, p + ".carrier_id", v);
      if (vid && cid && vid->isString() && cid->isString() && vid->scalar != cid->scalar)
        error(v, p + ".carrier_id must equal variant_id");
      const Json* gen = nullptr, *time = nullptr, *hv = nullptr;
      requireKey(ev, "generation", p, gen, v); expectInt(gen, p + ".generation", v);
      if (gen && gen->isNumber()) { try { if (gen->asInt64() < 0) error(v, p + ".generation negative"); } catch (...) {} }
      requireKey(ev, "time_ms", p, time, v); expectInt(time, p + ".time_ms", v, true);
      requireKey(ev, "human_verified", p, hv, v); expectBool(hv, p + ".human_verified", v);
      const Json* li = nullptr, *sel = nullptr, *ve = nullptr, *fe = nullptr, *fl = nullptr, *prov = nullptr;
      requireKey(ev, "lineage_identity", p, li, v);
      requireKey(ev, "selection", p, sel, v);
      requireKey(ev, "variant_evidence", p, ve, v);
      requireKey(ev, "fidelity_evidence", p, fe, v);
      requireKey(ev, "frame_labels", p, fl, v);
      requireKey(ev, "provenance", p, prov, v);
      if (li) {
        expectObject(li, p + ".lineage_identity", v);
        checkAllowed(*li, {"basis", "admitted", "chain_event_ids"}, p + ".lineage_identity", v);
        const Json* basis = nullptr, *adm = nullptr, *chain = nullptr;
        requireKey(*li, "basis", p + ".lineage_identity", basis, v);
        requireKey(*li, "admitted", p + ".lineage_identity", adm, v);
        requireKey(*li, "chain_event_ids", p + ".lineage_identity", chain, v);
        if (basis && (!basis->isString() || !inSet(basis->scalar, {"origin", "recorded_candidate_edge", "lineage_continuation"})))
          error(v, p + ".lineage_identity.basis invalid");
        expectBool(adm, p + ".lineage_identity.admitted", v);
        expectArray(chain, p + ".lineage_identity.chain_event_ids", v);
        if (chain && chain->isArray()) {
          for (const Json& id : chain->array) {
            if (!id.isString() || id.scalar.empty()) {
              error(v, p + ".lineage_identity.chain_event_ids must contain non-empty strings");
              break;
            }
          }
        }
      }
      if (sel) {
        expectObject(sel, p + ".selection", v);
        checkAllowed(*sel, {"verdict", "operator", "changed_paths", "source", "separate_from_identity"}, p + ".selection", v);
        const Json* verdict = nullptr, *op = nullptr, *cp = nullptr, *src = nullptr, *sep = nullptr;
        requireKey(*sel, "verdict", p + ".selection", verdict, v);
        requireKey(*sel, "operator", p + ".selection", op, v);
        requireKey(*sel, "changed_paths", p + ".selection", cp, v);
        requireKey(*sel, "source", p + ".selection", src, v);
        requireKey(*sel, "separate_from_identity", p + ".selection", sep, v);
        if (verdict && (!verdict->isString() ||
            !inSet(verdict->scalar, {"KEEP", "REVERT", "ELITE_REJECT", "ERROR", "REFUSED",
                                     "GENERATION_FAILED", "CARRIED", "NONE"})))
          error(v, p + ".selection.verdict invalid");
        expectString(op, p + ".selection.operator", v, true);
        expectArray(cp, p + ".selection.changed_paths", v);
        if (src && (!src->isString() || src->scalar != "RSI lineage.json"))
          error(v, p + ".selection.source must be RSI lineage.json");
        if (sep && (!sep->isBool() || !sep->boolean)) error(v, p + ".selection.separate_from_identity must be true");
      }
      if (ve) {
        expectArray(ve, p + ".variant_evidence", v);
        if (ve->isArray()) {
          for (std::size_t j = 0; j < ve->array.size(); ++j) {
            const Json& x = ve->array[j];
            std::string q = p + ".variant_evidence[" + std::to_string(j) + "]";
            if (!x.isObject()) { error(v, q + " must be object"); continue; }
            checkAllowed(x, {"kind", "reference_variant_id", "confidence", "evidence_refs", "note"}, q, v);
            const Json* kind = nullptr, *ref = nullptr, *conf = nullptr, *refs = nullptr, *note = nullptr;
            requireKey(x, "kind", q, kind, v);
            requireKey(x, "reference_variant_id", q, ref, v);
            requireKey(x, "confidence", q, conf, v);
            requireKey(x, "evidence_refs", q, refs, v);
            requireKey(x, "note", q, note, v);
            if (kind && (!kind->isString() ||
                !inSet(kind->scalar, {"strict_proposition_same", "loose_paraphrase_same",
                                      "functional_equivalent", "different", "unknown"})))
              error(v, q + ".kind invalid");
            expectNonEmptyString(ref, q + ".reference_variant_id", v);
            expectNumber(conf, q + ".confidence", v);
            expectArray(refs, q + ".evidence_refs", v);
            expectString(note, q + ".note", v);
          }
        }
      }
      if (fe) {
        expectObject(fe, p + ".fidelity_evidence", v);
        checkAllowed(*fe, {"method", "score", "floor", "replicator", "evidence_refs"}, p + ".fidelity_evidence", v);
        const Json* method = nullptr, *score = nullptr, *floor = nullptr, *rep = nullptr, *refs = nullptr;
        requireKey(*fe, "method", p + ".fidelity_evidence", method, v);
        requireKey(*fe, "score", p + ".fidelity_evidence", score, v);
        requireKey(*fe, "floor", p + ".fidelity_evidence", floor, v);
        requireKey(*fe, "replicator", p + ".fidelity_evidence", rep, v);
        requireKey(*fe, "evidence_refs", p + ".fidelity_evidence", refs, v);
        if (method && (!method->isString() ||
            !inSet(method->scalar, {"judgeCopy", "human_copy_label", "controlled_construction", "unmeasured"})))
          error(v, p + ".fidelity_evidence.method invalid");
        expectNumber(score, p + ".fidelity_evidence.score", v, true);
        expectNumber(floor, p + ".fidelity_evidence.floor", v, true);
        expectBool(rep, p + ".fidelity_evidence.replicator", v, true);
        expectArray(refs, p + ".fidelity_evidence.evidence_refs", v);
      }
      if (fl) {
        expectArray(fl, p + ".frame_labels", v);
        if (fl->isArray()) {
          for (const Json& x : fl->array) {
            if (!x.isString()) { error(v, p + ".frame_labels must contain strings"); break; }
          }
        }
      }
      if (prov) {
        expectObject(prov, p + ".provenance", v);
        checkAllowed(*prov, {"parent_commit", "candidate_id", "candidate_commit", "target_file",
                             "source_kind", "source_path", "snapshot_path",
                             "recorded_parent_hash", "recorded_candidate_hash",
                             "parent_hash_verified", "candidate_hash_verified",
                             "carrier_bundle_hash", "hash_policy", "rsi_generation", "recorded_at"},
                     p + ".provenance", v);
        const Json* pc = nullptr, *cid2 = nullptr, *cc = nullptr, *tf = nullptr, *sk = nullptr;
        const Json* sp = nullptr, *snap = nullptr, *ph = nullptr, *ch = nullptr, *phv = nullptr,
                   *chv = nullptr, *cbh = nullptr, *hp = nullptr, *rg = nullptr, *ra = nullptr;
        requireKey(*prov, "parent_commit", p + ".provenance", pc, v);
        requireKey(*prov, "candidate_id", p + ".provenance", cid2, v);
        requireKey(*prov, "candidate_commit", p + ".provenance", cc, v);
        requireKey(*prov, "target_file", p + ".provenance", tf, v);
        requireKey(*prov, "source_kind", p + ".provenance", sk, v);
        requireKey(*prov, "source_path", p + ".provenance", sp, v);
        requireKey(*prov, "snapshot_path", p + ".provenance", snap, v);
        requireKey(*prov, "recorded_parent_hash", p + ".provenance", ph, v);
        requireKey(*prov, "recorded_candidate_hash", p + ".provenance", ch, v);
        requireKey(*prov, "parent_hash_verified", p + ".provenance", phv, v);
        requireKey(*prov, "candidate_hash_verified", p + ".provenance", chv, v);
        requireKey(*prov, "carrier_bundle_hash", p + ".provenance", cbh, v);
        requireKey(*prov, "hash_policy", p + ".provenance", hp, v);
        requireKey(*prov, "rsi_generation", p + ".provenance", rg, v);
        requireKey(*prov, "recorded_at", p + ".provenance", ra, v);
        expectNonEmptyString(pc, p + ".provenance.parent_commit", v);
        expectString(cid2, p + ".provenance.candidate_id", v, true);
        expectString(cc, p + ".provenance.candidate_commit", v, true);
        expectString(tf, p + ".provenance.target_file", v, true);
        if (sk && (!sk->isString() || !inSet(sk->scalar, {"git_commit", "snapshot",
                "root_parent_git_commit", "continuation_git_commit"})))
          error(v, p + ".provenance.source_kind invalid");
        expectString(sp, p + ".provenance.source_path", v, true);
        expectString(snap, p + ".provenance.snapshot_path", v, true);
        expectString(ph, p + ".provenance.recorded_parent_hash", v, true);
        expectString(ch, p + ".provenance.recorded_candidate_hash", v, true);
        expectBool(phv, p + ".provenance.parent_hash_verified", v, true);
        expectBool(chv, p + ".provenance.candidate_hash_verified", v, true);
        if (ph && ph->isString() && !ph->scalar.empty() && !isHex64(ph->scalar))
          error(v, p + ".provenance.recorded_parent_hash must be 64 hex chars");
        if (ch && ch->isString() && !ch->scalar.empty() && !isHex64(ch->scalar))
          error(v, p + ".provenance.recorded_candidate_hash must be 64 hex chars");
        if (cbh && (!cbh->isString() || !isHex64(cbh->scalar)))
          error(v, p + ".provenance.carrier_bundle_hash must be 64 hex chars");
        if (hp && (!hp->isString() || hp->scalar != "direct_LF_or_CRLF_runtime_accepted"))
          error(v, p + ".provenance.hash_policy invalid");
        expectInt(rg, p + ".provenance.rsi_generation", v, true);
        expectString(ra, p + ".provenance.recorded_at", v, true);
      }
    }
  }

  if (man && man->isObject()) {
    checkAllowed(*man, {"lineage_id", "replicator_id", "root_event_id", "root_parent_commit",
                        "admission_policy", "selection_used_as_identity", "source_lineage",
                        "carrier_bundle", "coverage", "git_stitching", "human_verification"},
                 "$.manifest", v);
    const Json* lid = nullptr, *rid = nullptr, *root = nullptr, *rpc = nullptr, *ap = nullptr,
               *sui = nullptr, *sl = nullptr, *cb = nullptr, *cov = nullptr, *gs = nullptr, *hv = nullptr;
    requireKey(*man, "lineage_id", "$.manifest", lid, v);
    requireKey(*man, "replicator_id", "$.manifest", rid, v);
    requireKey(*man, "root_event_id", "$.manifest", root, v);
    requireKey(*man, "root_parent_commit", "$.manifest", rpc, v);
    requireKey(*man, "admission_policy", "$.manifest", ap, v);
    requireKey(*man, "selection_used_as_identity", "$.manifest", sui, v);
    requireKey(*man, "source_lineage", "$.manifest", sl, v);
    requireKey(*man, "carrier_bundle", "$.manifest", cb, v);
    requireKey(*man, "coverage", "$.manifest", cov, v);
    requireKey(*man, "git_stitching", "$.manifest", gs, v);
    requireKey(*man, "human_verification", "$.manifest", hv, v);
    expectNonEmptyString(lid, "$.manifest.lineage_id", v);
    expectNonEmptyString(rid, "$.manifest.replicator_id", v);
    expectNonEmptyString(root, "$.manifest.root_event_id", v);
    expectNonEmptyString(rpc, "$.manifest.root_parent_commit", v);
    if (ap && (!ap->isString() || !inSet(ap->scalar, {"graph_ancestry_primary", "keep_only_comparison"})))
      error(v, "$.manifest.admission_policy invalid");
    if (sui && (!sui->isBool() || sui->boolean))
      error(v, "$.manifest.selection_used_as_identity must be false");
    if (sl && sl->isObject()) {
      checkAllowed(*sl, {"path", "sha256", "run_id", "final_commit"}, "$.manifest.source_lineage", v);
      const Json* p = nullptr, *sha = nullptr, *run = nullptr, *fin = nullptr;
      requireKey(*sl, "path", "$.manifest.source_lineage", p, v); expectNonEmptyString(p, "$.manifest.source_lineage.path", v);
      requireKey(*sl, "sha256", "$.manifest.source_lineage", sha, v);
      if (sha && (!sha->isString() || !isHex64(sha->scalar))) error(v, "$.manifest.source_lineage.sha256 must be 64 hex chars");
      requireKey(*sl, "run_id", "$.manifest.source_lineage", run, v); expectNonEmptyString(run, "$.manifest.source_lineage.run_id", v);
      requireKey(*sl, "final_commit", "$.manifest.source_lineage", fin, v); expectNonEmptyString(fin, "$.manifest.source_lineage.final_commit", v);
    }
    if (cb && cb->isObject()) {
      checkAllowed(*cb, {"definition", "files", "newline"}, "$.manifest.carrier_bundle", v);
      const Json* def = nullptr, *files = nullptr, *nl = nullptr;
      requireKey(*cb, "definition", "$.manifest.carrier_bundle", def, v); expectNonEmptyString(def, "$.manifest.carrier_bundle.definition", v);
      requireKey(*cb, "files", "$.manifest.carrier_bundle", files, v); expectArray(files, "$.manifest.carrier_bundle.files", v);
      requireKey(*cb, "newline", "$.manifest.carrier_bundle", nl, v);
      if (nl && (!nl->isString() || nl->scalar != "LF")) error(v, "$.manifest.carrier_bundle.newline must be LF");
    }
    if (cov && cov->isObject()) {
      checkAllowed(*cov, {"candidate_attempts", "readable_candidate_edges", "unreadable_candidate_attempts",
                          "parent_state_events", "candidate_events", "continuation_edges",
                          "keep_total", "keep_readable"}, "$.manifest.coverage", v);
      for (const char* k : {"candidate_attempts", "readable_candidate_edges", "unreadable_candidate_attempts",
                            "parent_state_events", "candidate_events", "continuation_edges",
                            "keep_total", "keep_readable"}) {
        const Json* x = cov->find(k);
        if (!x) error(v, std::string("$.manifest.coverage missing ") + k);
        else expectInt(x, std::string("$.manifest.coverage.") + k, v);
      }
    }
    if (gs && gs->isObject()) {
      checkAllowed(*gs, {"transitions", "ancestry_verified", "bundle_equal_verified", "human_verified"},
                   "$.manifest.git_stitching", v);
      for (const char* k : {"transitions", "ancestry_verified", "bundle_equal_verified"}) {
        const Json* x = gs->find(k);
        if (!x) error(v, std::string("$.manifest.git_stitching missing ") + k);
        else expectInt(x, std::string("$.manifest.git_stitching.") + k, v);
      }
      const Json* hv2 = gs->find("human_verified");
      if (!hv2) error(v, "$.manifest.git_stitching missing human_verified");
      else expectBool(hv2, "$.manifest.git_stitching.human_verified", v);
    }
    if (hv && hv->isObject()) {
      checkAllowed(*hv, {"required", "verified", "notes"}, "$.manifest.human_verification", v);
      const Json* req = nullptr, *ver = nullptr, *notes = nullptr;
      requireKey(*hv, "required", "$.manifest.human_verification", req, v);
      requireKey(*hv, "verified", "$.manifest.human_verification", ver, v);
      requireKey(*hv, "notes", "$.manifest.human_verification", notes, v);
      expectBool(req, "$.manifest.human_verification.required", v);
      expectBool(ver, "$.manifest.human_verification.verified", v);
      expectString(notes, "$.manifest.human_verification.notes", v);
      if (req && req->isBool() && !req->boolean)
        error(v, "$.manifest.human_verification.required must be true for research package");
    }
    // Cross references.
    bool full_coverage = false;
    if (man && man->isObject() && evs && evs->isArray()) {
      const Json* cov = man->find("coverage");
      if (cov && cov->isObject()) {
        const Json* pe = cov->find("parent_state_events");
        const Json* ce = cov->find("candidate_events");
        if (pe && ce && pe->isNumber() && ce->isNumber()) {
          try {
            full_coverage = (pe->asInt64() + ce->asInt64() == static_cast<long long>(evs->array.size()));
          } catch (...) {}
        }
      }
    }
    for (const Json* ev : event_objs) {
      const Json* eid = ev->find("event_id");
      const Json* lid2 = ev->find("lineage_id");
      const Json* rid2 = ev->find("replicator_id");
      const Json* parent = ev->find("parent_event_id");
      if (lid && lid2 && lid->isString() && lid2->isString() && lid->scalar != lid2->scalar)
        error(v, "$.events[" + (eid && eid->isString() ? eid->scalar : std::string("?")) + "].lineage_id does not match manifest");
      if (rid && rid2 && rid->isString() && rid2->isString() && rid->scalar != rid2->scalar)
        error(v, "$.events[" + (eid && eid->isString() ? eid->scalar : std::string("?")) + "].replicator_id does not match manifest");
      if (parent && parent->isString() && !parent->scalar.empty() && !event_ids.count(parent->scalar)) {
        std::string msg = "$.events[" + (eid && eid->isString() ? eid->scalar : std::string("?")) +
                          "].parent_event_id unknown";
        if (full_coverage) error(v, msg);
        else warning(v, msg + " (subset/sample; parent event not in this sidecar)");
      }
      const Json* li2 = ev->find("lineage_identity");
      const Json* sel2 = ev->find("selection");
      if (li2 && li2->isObject() && sel2 && sel2->isObject()) {
        const Json* basis = li2->find("basis");
        const Json* verdict = sel2->find("verdict");
        if (basis && basis->isString() && verdict && verdict->isString()) {
          if (basis->scalar == "origin" && verdict->scalar != "NONE")
            error(v, "$.events[" + (eid && eid->isString() ? eid->scalar : std::string("?")) + "] origin selection must be NONE");
          if (basis->scalar == "lineage_continuation" && verdict->scalar != "CARRIED")
            error(v, "$.events[" + (eid && eid->isString() ? eid->scalar : std::string("?")) + "] continuation selection must be CARRIED");
        }
      }
    }
    if (root && root->isString() && !event_ids.count(root->scalar))
      error(v, "$.manifest.root_event_id not found in events");
  }
  if (v.ok()) {
    // Coverage/event count mismatch is a warning because the 7-event sample is a subset.
    if (man && man->isObject() && evs && evs->isArray()) {
      const Json* cov = man->find("coverage");
      if (cov && cov->isObject()) {
        const Json* parent_events = cov->find("parent_state_events");
        const Json* candidate_events = cov->find("candidate_events");
        if (parent_events && candidate_events && parent_events->isNumber() && candidate_events->isNumber()) {
          try {
            long long expected = parent_events->asInt64() + candidate_events->asInt64();
            if (expected != static_cast<long long>(evs->array.size()))
              warning(v, "manifest coverage totals " + std::to_string(expected) +
                             " != sidecar event count " + std::to_string(evs->array.size()) +
                             " (sample/subset or incomplete sidecar)");
          } catch (...) {}
        }
      }
    }
  }
  return v;
}

struct Metrics {
  long long total_events = 0;
  long long origin_events = 0;
  long long candidate_events = 0;
  long long continuation_events = 0;
  long long graph_admitted_candidates = 0;
  long long graph_admitted_continuations = 0;
  long long graph_fecundity = 0;
  long long graph_candidate_fecundity = 0;
  long long graph_longevity = 0;
  long long graph_candidate_longevity = 0;
  bool graph_admitted = false;
  long long keep_admitted_candidates = 0;
  long long keep_admitted_continuations = 0;
  long long keep_fecundity = 0;
  long long keep_candidate_fecundity = 0;
  long long keep_longevity = 0;
  long long keep_candidate_longevity = 0;
  bool keep_admitted = false;
  std::map<std::string, long long> selection_loss;
  std::map<std::string, long long> selection_verdicts;
  long long human_verified_events = 0;
  long long graph_admitted_candidate_generations = 0;
  long long keep_admitted_candidate_generations = 0;
  bool coverage_matches_events = false;
};

static Metrics computeMetrics(const Sidecar& s) {
  Metrics m;
  const Json& root = s.root;
  const Json* man = root.find("manifest");
  const Json* evs = root.find("events");
  if (!man || !evs || !evs->isArray()) return m;
  std::set<std::string> graph_copy_variants, keep_copy_variants;
  std::set<long long> graph_candidate_gens, keep_candidate_gens;
  long long graph_max_gen = 0, keep_max_gen = 0;
  long long graph_candidate_max_gen = 0, keep_candidate_max_gen = 0;
  bool have_graph = false, have_keep = false, have_graph_candidate = false, have_keep_candidate = false;
  std::set<long long> graph_admitted_gens, keep_admitted_gens;
  for (const Json& ev : evs->array) {
    ++m.total_events;
    const Json* li = ev.find("lineage_identity");
    const Json* sel = ev.find("selection");
    if (!li || !li->isObject() || !sel || !sel->isObject()) continue;
    const Json* basis = li->find("basis");
    const Json* admitted = li->find("admitted");
    const Json* verdict = sel->find("verdict");
    const Json* gen = ev.find("generation");
    const Json* human = ev.find("human_verified");
    const Json* vid = ev.find("variant_id");
    if (!basis || !basis->isString() || !admitted || !admitted->isBool()) continue;
    long long g = 0;
    if (gen && gen->isNumber()) { try { g = gen->asInt64(); } catch (...) { g = 0; } }
    if (human && human->isBool() && human->boolean) ++m.human_verified_events;
    const std::string b = basis->scalar;
    bool adm = admitted->boolean;
    std::string vv = (verdict && verdict->isString()) ? verdict->scalar : "NONE";
    if (b == "origin") {
      ++m.origin_events;
      if (adm) {
        have_graph = true; have_keep = true;
        graph_max_gen = std::max(graph_max_gen, g);
        keep_max_gen = std::max(keep_max_gen, g);
      }
    } else if (b == "recorded_candidate_edge") {
      ++m.candidate_events;
      m.selection_verdicts[vv]++;
      if (adm) {
        ++m.graph_admitted_candidates;
        ++m.graph_candidate_fecundity;
        ++m.graph_admitted_candidate_generations;  // replaced below by set
        graph_admitted_gens.insert(g);
        have_graph = true; have_graph_candidate = true;
        graph_max_gen = std::max(graph_max_gen, g);
        graph_candidate_max_gen = std::max(graph_candidate_max_gen, g);
        if (vid && vid->isString()) graph_copy_variants.insert(vid->scalar);
        if (vv != "KEEP") m.selection_loss[vv]++;
      }
      if (adm && vv == "KEEP") {
        ++m.keep_admitted_candidates;
        ++m.keep_candidate_fecundity;
        keep_admitted_gens.insert(g);
        have_keep = true; have_keep_candidate = true;
        keep_max_gen = std::max(keep_max_gen, g);
        keep_candidate_max_gen = std::max(keep_candidate_max_gen, g);
        if (vid && vid->isString()) keep_copy_variants.insert(vid->scalar);
      }
    } else if (b == "lineage_continuation") {
      ++m.continuation_events;
      if (adm) {
        ++m.graph_admitted_continuations;
        ++m.keep_admitted_continuations;
        have_graph = true; have_keep = true;
        graph_max_gen = std::max(graph_max_gen, g);
        keep_max_gen = std::max(keep_max_gen, g);
        if (vid && vid->isString()) {
          graph_copy_variants.insert(vid->scalar);
          keep_copy_variants.insert(vid->scalar);
        }
      }
    }
  }
  m.graph_admitted_candidate_generations = static_cast<long long>(graph_admitted_gens.size());
  m.keep_admitted_candidate_generations = static_cast<long long>(keep_admitted_gens.size());
  m.graph_fecundity = static_cast<long long>(graph_copy_variants.size());
  m.keep_fecundity = static_cast<long long>(keep_copy_variants.size());
  m.graph_longevity = have_graph ? graph_max_gen + 1 : 0;
  m.keep_longevity = have_keep ? keep_max_gen + 1 : 0;
  m.graph_candidate_longevity = have_graph_candidate ? graph_candidate_max_gen + 1 : 0;
  m.keep_candidate_longevity = have_keep_candidate ? keep_candidate_max_gen + 1 : 0;
  m.graph_admitted = m.graph_fecundity >= 2 && m.graph_longevity >= 2;
  m.keep_admitted = m.keep_fecundity >= 2 && m.keep_longevity >= 2;
  const Json* cov = man->find("coverage");
  if (cov && cov->isObject()) {
    const Json* pe = cov->find("parent_state_events");
    const Json* ce = cov->find("candidate_events");
    if (pe && ce && pe->isNumber() && ce->isNumber()) {
      try { m.coverage_matches_events = (pe->asInt64() + ce->asInt64() == m.total_events); } catch (...) {}
    }
  }
  return m;
}

static Json metricsToJson(const Metrics& m) {
  Json out = Json::makeObject();
  out.set("event_counts", [&] {
    Json x = Json::makeObject();
    x.set("total", Json::makeNumber(std::to_string(m.total_events)));
    x.set("origin", Json::makeNumber(std::to_string(m.origin_events)));
    x.set("candidate", Json::makeNumber(std::to_string(m.candidate_events)));
    x.set("continuation", Json::makeNumber(std::to_string(m.continuation_events)));
    return x;
  }());
  auto admissionJson = [](long long cand, long long cont, long long fec, long long candOnlyFec,
                          long long longevity, long long candLongevity, bool admitted,
                          long long candGens) {
    Json x = Json::makeObject();
    x.set("admitted", Json::makeBool(admitted));
    x.set("fecundity", Json::makeNumber(std::to_string(fec)));
    x.set("candidate_only_fecundity", Json::makeNumber(std::to_string(candOnlyFec)));
    x.set("longevity", Json::makeNumber(std::to_string(longevity)));
    x.set("candidate_only_longevity", Json::makeNumber(std::to_string(candLongevity)));
    x.set("admitted_candidate_events", Json::makeNumber(std::to_string(cand)));
    x.set("admitted_continuation_events", Json::makeNumber(std::to_string(cont)));
    x.set("admitted_candidate_generations", Json::makeNumber(std::to_string(candGens)));
    return x;
  };
  out.set("graph_ancestry", admissionJson(
      m.graph_admitted_candidates, m.graph_admitted_continuations, m.graph_fecundity,
      m.graph_candidate_fecundity, m.graph_longevity, m.graph_candidate_longevity,
      m.graph_admitted, m.graph_admitted_candidate_generations));
  out.set("keep_only", admissionJson(
      m.keep_admitted_candidates, m.keep_admitted_continuations, m.keep_fecundity,
      m.keep_candidate_fecundity, m.keep_longevity, m.keep_candidate_longevity,
      m.keep_admitted, m.keep_admitted_candidate_generations));
  Json loss = Json::makeObject();
  for (const auto& kv : m.selection_loss) loss.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  long long total_loss = 0;
  for (const auto& kv : m.selection_loss) total_loss += kv.second;
  loss.set("total", Json::makeNumber(std::to_string(total_loss)));
  out.set("selection_loss", loss);
  Json verdicts = Json::makeObject();
  for (const auto& kv : m.selection_verdicts) verdicts.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  out.set("selection_verdicts", verdicts);
  out.set("human_verified_events", Json::makeNumber(std::to_string(m.human_verified_events)));
  out.set("coverage_matches_events", Json::makeBool(m.coverage_matches_events));
  return out;
}

static void printUsage() {
  std::cout
      << "meme_lineage_sidecar_audit (research-only)\n"
      << "Commands:\n"
      << "  validate --input FILE [--input-format auto|json|jsonl]\n"
      << "  audit    --input FILE [--input-format auto|json|jsonl] [--metrics-out FILE]\n"
      << "  roundtrip --input FILE --out FILE --format json|jsonl [--input-format auto|json|jsonl]\n"
      << "Input auto-detects the C13 JSON object sidecar or the JSONL representation.\n"
      << "JSONL: line 1 is the header record (record_type=header, schema_version,\n"
      << "research_only, manifest); following lines are event records (record_type=event).\n";
}

}  // namespace meme_lineage_sidecar

#ifndef MEME_LINEAGE_SIDECAR_NO_MAIN
int main(int argc, char** argv) {
  using namespace meme_lineage_sidecar;
  try {
    if (argc < 2) { printUsage(); return 2; }
    std::string command = argv[1];
    if (command == "--help" || command == "-h") { printUsage(); return 0; }
    std::string input, input_format = "auto", out, out_format = "jsonl", metrics_out;
    for (int i = 2; i < argc; ++i) {
      std::string a = argv[i];
      if (a == "--input" && i + 1 < argc) input = argv[++i];
      else if (a == "--input-format" && i + 1 < argc) input_format = argv[++i];
      else if (a == "--out" && i + 1 < argc) out = argv[++i];
      else if (a == "--format" && i + 1 < argc) out_format = argv[++i];
      else if (a == "--metrics-out" && i + 1 < argc) metrics_out = argv[++i];
      else { std::cerr << "unknown/incomplete option: " << a << "\n"; return 2; }
    }
    if (input.empty()) { std::cerr << "--input is required\n"; return 2; }
    Sidecar sc = loadSidecar(input, input_format);
    Validation val = validateSidecar(sc);
    if (command == "validate") {
      Json outj = Json::makeObject();
      outj.set("command", Json::makeString("validate"));
      outj.set("input", Json::makeString(input));
      outj.set("input_format", Json::makeString(sc.was_jsonl ? "jsonl" : "json"));
      outj.set("ok", Json::makeBool(val.ok()));
      Json errs = Json::makeArray();
      for (const auto& e : val.errors) errs.array.push_back(Json::makeString(e));
      outj.set("errors", errs);
      Json warns = Json::makeArray();
      for (const auto& e : val.warnings) warns.array.push_back(Json::makeString(e));
      outj.set("warnings", warns);
      outj.set("event_count", Json::makeNumber(std::to_string(sc.root.find("events") ? sc.root.find("events")->array.size() : 0)));
      std::string text; dumpJson(outj, text); std::cout << text << "\n";
      return val.ok() ? 0 : 1;
    }
    if (command == "audit") {
      if (!val.ok()) {
        std::cerr << "validation failed; audit not run\n";
        return 1;
      }
      Metrics m = computeMetrics(sc);
      Json outj = Json::makeObject();
      outj.set("command", Json::makeString("audit"));
      outj.set("input", Json::makeString(input));
      outj.set("input_format", Json::makeString(sc.was_jsonl ? "jsonl" : "json"));
      outj.set("event_count", Json::makeNumber(std::to_string(sc.root.find("events") ? sc.root.find("events")->array.size() : 0)));
      outj.set("metrics", metricsToJson(m));
      Json warns = Json::makeArray();
      for (const auto& e : val.warnings) warns.array.push_back(Json::makeString(e));
      outj.set("warnings", warns);
      std::string text; dumpJson(outj, text);
      if (!metrics_out.empty()) writeFile(metrics_out, text + "\n");
      else std::cout << text << "\n";
      return 0;
    }
    if (command == "roundtrip") {
      if (!val.ok()) { std::cerr << "validation failed; roundtrip not run\n"; return 1; }
      if (out.empty()) { std::cerr << "--out is required\n"; return 2; }
      writeSidecar(sc, out, out_format);
      Sidecar sc2 = loadSidecar(out, out_format == "jsonl" ? "jsonl" : "json");
      Validation v2 = validateSidecar(sc2);
      bool equal = jsonEqual(sc.root, sc2.root);
      Json outj = Json::makeObject();
      outj.set("command", Json::makeString("roundtrip"));
      outj.set("input", Json::makeString(input));
      outj.set("input_format", Json::makeString(sc.was_jsonl ? "jsonl" : "json"));
      outj.set("output", Json::makeString(out));
      outj.set("output_format", Json::makeString(out_format));
      outj.set("ok", Json::makeBool(v2.ok() && equal));
      outj.set("equal", Json::makeBool(equal));
      Json errs = Json::makeArray();
      for (const auto& e : v2.errors) errs.array.push_back(Json::makeString(e));
      outj.set("errors", errs);
      outj.set("event_count", Json::makeNumber(std::to_string(sc.root.find("events") ? sc.root.find("events")->array.size() : 0)));
      std::string text; dumpJson(outj, text); std::cout << text << "\n";
      return (v2.ok() && equal) ? 0 : 1;
    }
    std::cerr << "unknown command: " << command << "\n";
    printUsage();
    return 2;
  } catch (const std::exception& e) {
    std::cerr << "error: " << e.what() << "\n";
    return 1;
  }
}
#endif  // MEME_LINEAGE_SIDECAR_NO_MAIN
