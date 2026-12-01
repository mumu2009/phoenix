/* onnx_warm_client.hpp - localhost HTTP seam to the persistent warm ONNX encoder.
 *
 * v10.1 maintenance 2026-12-01 (doc/v10.1/maintenance_20261201_prep.md).
 *
 * Why
 * ---
 * `phoenix::io::runLocalOnnx` used to spawn `tools/local_onnx_runner.py` once
 * per tensor (video_model.cpp `_popen`; local_onnx.cpp).  Every call paid
 * Python import (~0.785 s) + InferenceSession load (~0.845 s), so a 50-image
 * cold index cost ~45 s and query p95 was 1,599 ms (doc/v10.1/
 * arch_experiments_20261127.md, T4.1).  `tools/warm_onnx_service.py` keeps ONE
 * session warm; this header is the in-process client for it.
 *
 * Contract
 * --------
 * - The seam is OPT-IN: `AI_WARM_ONNX=1` (or true/on/yes).  The URL comes from
 *   `AI_WARM_ONNX_URL` (default `http://127.0.0.1:5118`).
 * - Loopback only unless `AI_WARM_ONNX_ALLOW_REMOTE=1`; a non-loopback URL is
 *   ignored (fail-open to the one-shot runner).
 * - FAIL-OPEN: every transport/protocol/HTTP error returns `ok=false` with an
 *   `error` string and never throws; the caller then runs the shipped one-shot
 *   path unchanged.  A down service can only cost one bounded timeout.
 * - Byte equality: the C++ side sends the SAME float32 tensor the one-shot
 *   runner would have read from its `.in` file, and asks for the raw
 *   little-endian float32 output (`"response":"f32le"`).  No arithmetic is
 *   added on either side, so max|delta| == 0 for the same session (the golden
 *   test asserts <= 1e-5).
 * - GPU is deliberately NOT routed through the warm service: the shipped
 *   one-shot runner selects/validates the GPU provider itself.  A `gpu=true`
 *   call stays on the existing path (fail-open), so GPU semantics are
 *   unchanged.  The warm service is CPU-only.
 *
 * Wire format (tools/warm_onnx_service.py):
 *   POST /encode  {"model","input_name","input_shape","input_b64",
 *                  "output_name","output_shape","response":"f32le"}
 *   200 binary    X-Ok: 1, X-Provider, X-Run-Ms, X-Session-Load-Ms,
 *                 Content-Length = prod(output_shape) * 4
 *   4xx/5xx      JSON {"ok":false,"error":...}
 */
#ifndef PHOENIX_ONNX_WARM_CLIENT_HPP
#define PHOENIX_ONNX_WARM_CLIENT_HPP

#include <nlohmann/json.hpp>

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
typedef int SOCKET;
#ifndef INVALID_SOCKET
#define INVALID_SOCKET (-1)
#endif
#ifndef SOCKET_ERROR
#define SOCKET_ERROR (-1)
#endif
#ifndef closesocket
#define closesocket close
#endif
#endif

namespace phoenix {
namespace io {
namespace warm {

/* ------------------------------------------------------------ environment */

inline std::string trimmed(const std::string &s) {
  size_t a = 0;
  size_t b = s.size();
  while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
  while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' ||
                   s[b - 1] == '\n'))
    --b;
  return s.substr(a, b - a);
}

inline std::string envCopy(const char *name) {
  const char *v = std::getenv(name);
  return v ? std::string(v) : std::string();
}

inline std::string lowerCopy(std::string s) {
  for (char &c : s)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

inline bool truthy(const std::string &v) {
  const std::string s = lowerCopy(trimmed(v));
  return s == "1" || s == "true" || s == "on" || s == "yes" || s == "enabled";
}

struct WarmConfig {
  bool enabled = false;
  bool loopback = true;
  std::string host = "127.0.0.1";
  int port = 5118;
  int timeoutMs = 10000;
  int backoffMs = 60000;
  size_t maxBodyBytes = 32u * 1024u * 1024u;
  std::string error;
};

/* Parse `http://host[:port]` (path ignored).  Invalid/non-loopback (unless
   explicitly allowed) disables the seam with a reason. */
inline WarmConfig parseWarmConfig() {
  WarmConfig c;
  c.enabled = truthy(envCopy("AI_WARM_ONNX"));
  const std::string url =
      trimmed(envCopy("AI_WARM_ONNX_URL")).empty()
          ? std::string("http://127.0.0.1:5118")
          : trimmed(envCopy("AI_WARM_ONNX_URL"));
  try {
    long t = std::stol(trimmed(envCopy("AI_WARM_ONNX_TIMEOUT_MS")));
    if (t > 0) c.timeoutMs = static_cast<int>(std::min<long>(t, 300000));
  } catch (...) {
  }
  try {
    long b = std::stol(trimmed(envCopy("AI_WARM_ONNX_BACKOFF_MS")));
    if (b > 0) c.backoffMs = static_cast<int>(std::min<long>(b, 3600000));
  } catch (...) {
  }
  try {
    long b = std::stol(trimmed(envCopy("AI_WARM_ONNX_MAX_BYTES")));
    if (b > 0) c.maxBodyBytes = static_cast<size_t>(b);
  } catch (...) {
  }
  if (!c.enabled) {
    c.error = "disabled";
    return c;
  }
  std::string rest = url;
  const std::string scheme = "http://";
  if (rest.rfind(scheme, 0) != 0) {
    c.enabled = false;
    c.error = "url-must-be-http";
    return c;
  }
  rest = rest.substr(scheme.size());
  const size_t slash = rest.find('/');
  if (slash != std::string::npos) rest = rest.substr(0, slash);
  const size_t colon = rest.rfind(':');
  if (colon != std::string::npos) {
    c.host = rest.substr(0, colon);
    try {
      c.port = std::stoi(rest.substr(colon + 1));
    } catch (...) {
      c.enabled = false;
      c.error = "bad-port";
      return c;
    }
  } else {
    c.host = rest;
    c.port = 80;
  }
  if (c.host.empty() || c.port <= 0 || c.port > 65535) {
    c.enabled = false;
    c.error = "bad-host-or-port";
    return c;
  }
  const std::string h = lowerCopy(c.host);
  c.loopback = (h == "127.0.0.1" || h == "localhost" || h == "::1" ||
                h == "[::1]");
  if (!c.loopback && !truthy(envCopy("AI_WARM_ONNX_ALLOW_REMOTE"))) {
    c.enabled = false;
    c.error = "non-loopback-url-refused";
  }
  return c;
}

inline WarmConfig &warmConfigRef() {
  static WarmConfig cfg = parseWarmConfig();
  return cfg;
}

/* Circuit breaker: a closed loopback port can take ~2 s to refuse on Windows
   (observed on this box), so one dead service must not cost every image that
   timeout.  A transport failure disables warm attempts for backoffMs; the
   one-shot path runs immediately in the meantime.  Success clears it. */
inline std::atomic<long long> &warmBackoffUntilMs() {
  static std::atomic<long long> until{0};
  return until;
}

inline long long steadyNowMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now().time_since_epoch())
      .count();
}

inline bool warmOnnxEnabled() {
  const WarmConfig &cfg = warmConfigRef();
  if (!cfg.enabled) return false;
  return steadyNowMs() >= warmBackoffUntilMs().load(std::memory_order_relaxed);
}

/* --------------------------------------------------------------- metrics */

struct WarmStats {
  std::atomic<std::uint64_t> attempts{0};
  std::atomic<std::uint64_t> success{0};
  std::atomic<std::uint64_t> fallbacks{0};
  std::atomic<std::uint64_t> transportErrors{0};
  std::atomic<std::uint64_t> protocolErrors{0};
  std::atomic<std::uint64_t> totalTransportUs{0};
};

inline WarmStats &warmStats() {
  static WarmStats s;
  return s;
}

inline void noteFallback(bool transport) {
  warmStats().fallbacks.fetch_add(1, std::memory_order_relaxed);
  if (transport)
    warmStats().transportErrors.fetch_add(1, std::memory_order_relaxed);
  else
    warmStats().protocolErrors.fetch_add(1, std::memory_order_relaxed);
}

inline nlohmann::json warmOnnxSeamStatus() {
  const WarmConfig cfg = warmConfigRef();
  WarmStats &s = warmStats();
  const std::uint64_t attempts = s.attempts.load(std::memory_order_relaxed);
  const std::uint64_t ok = s.success.load(std::memory_order_relaxed);
  const std::uint64_t us = s.totalTransportUs.load(std::memory_order_relaxed);
  const long long now = steadyNowMs();
  const long long until = warmBackoffUntilMs().load(std::memory_order_relaxed);
  return {{"enabled", cfg.enabled},
          {"availableNow", cfg.enabled && now >= until},
          {"backoffRemainingMs", now < until ? (until - now) : 0},
          {"host", cfg.host},
          {"port", cfg.port},
          {"timeoutMs", cfg.timeoutMs},
          {"unavailableReason", cfg.error},
          {"attempts", attempts},
          {"success", ok},
          {"fallbacks", s.fallbacks.load(std::memory_order_relaxed)},
          {"transportErrors",
           s.transportErrors.load(std::memory_order_relaxed)},
          {"protocolErrors", s.protocolErrors.load(std::memory_order_relaxed)},
          {"meanTransportMs",
           ok > 0 ? (static_cast<double>(us) / 1000.0 / static_cast<double>(ok))
                  : 0.0}};
}

/* ---------------------------------------------------------------- base64 */

inline std::string base64Encode(const std::uint8_t *data, size_t len) {
  static const char *kTable =
      "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  std::string out;
  out.reserve(((len + 2) / 3) * 4);
  size_t i = 0;
  for (; i + 2 < len; i += 3) {
    const std::uint32_t v = (static_cast<std::uint32_t>(data[i]) << 16) |
                            (static_cast<std::uint32_t>(data[i + 1]) << 8) |
                            static_cast<std::uint32_t>(data[i + 2]);
    out.push_back(kTable[(v >> 18) & 0x3F]);
    out.push_back(kTable[(v >> 12) & 0x3F]);
    out.push_back(kTable[(v >> 6) & 0x3F]);
    out.push_back(kTable[v & 0x3F]);
  }
  if (i < len) {
    const std::uint32_t b1 = data[i];
    const std::uint32_t b2 = (i + 1 < len) ? data[i + 1] : 0;
    const std::uint32_t v = (b1 << 16) | (b2 << 8);
    out.push_back(kTable[(v >> 18) & 0x3F]);
    out.push_back(kTable[(v >> 12) & 0x3F]);
    out.push_back((i + 1 < len) ? kTable[(v >> 6) & 0x3F] : '=');
    out.push_back('=');
  }
  return out;
}

/* --------------------------------------------------------------- sockets */

inline std::string socketErrorText() {
#ifdef _WIN32
  return "wsa-error-" + std::to_string(WSAGetLastError());
#else
  return std::string(std::strerror(errno));
#endif
}

inline bool ensureSockets() {
#ifdef _WIN32
  static const bool ok = [] {
    WSADATA wsa;
    return WSAStartup(MAKEWORD(2, 2), &wsa) == 0;
  }();
  return ok;
#else
  return true;
#endif
}

inline void setSocketTimeout(SOCKET s, int timeoutMs) {
  if (timeoutMs < 1) timeoutMs = 1;
#ifdef _WIN32
  const DWORD tv = static_cast<DWORD>(timeoutMs);
#else
  struct timeval tv;
  tv.tv_sec = timeoutMs / 1000;
  tv.tv_usec = (timeoutMs % 1000) * 1000;
#endif
  setsockopt(s, SOL_SOCKET, SO_RCVTIMEO,
             reinterpret_cast<const char *>(&tv), sizeof(tv));
  setsockopt(s, SOL_SOCKET, SO_SNDTIMEO,
             reinterpret_cast<const char *>(&tv), sizeof(tv));
}

inline long long elapsedMs(std::chrono::steady_clock::time_point t0) {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now() - t0)
      .count();
}

struct HttpResponse {
  bool ok = false;
  int status = 0;
  std::string headers;  // lower-case header block
  std::string body;
  std::string error;
};

inline bool sendAll(SOCKET s, const char *data, size_t len,
                    std::chrono::steady_clock::time_point deadline) {
  size_t sent = 0;
  while (sent < len) {
    if (std::chrono::steady_clock::now() > deadline) return false;
    const int n = static_cast<int>(
        ::send(s, data + sent, static_cast<int>(len - sent), 0));
    if (n <= 0) return false;
    sent += static_cast<size_t>(n);
  }
  return true;
}

inline HttpResponse httpPost(const WarmConfig &cfg, const std::string &path,
                             const std::string &body) {
  HttpResponse out;
  if (!ensureSockets()) {
    out.error = "winsock-init-failed";
    return out;
  }
  const auto t0 = std::chrono::steady_clock::now();
  const auto deadline = t0 + std::chrono::milliseconds(cfg.timeoutMs);

  SOCKET s = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) {
    out.error = "socket-failed: " + socketErrorText();
    return out;
  }
  setSocketTimeout(s, cfg.timeoutMs);

  sockaddr_in addr;
  std::memset(&addr, 0, sizeof(addr));
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<unsigned short>(cfg.port));
  if (cfg.loopback) {
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  } else if (inet_pton(AF_INET, cfg.host.c_str(), &addr.sin_addr) != 1) {
    closesocket(s);
    out.error = "resolve-failed";
    return out;
  }
  if (::connect(s, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) ==
      SOCKET_ERROR) {
    const std::string err = socketErrorText();
    closesocket(s);
    out.error = "connect-failed: " + err;
    return out;
  }

  std::string request;
  request.reserve(body.size() + 256);
  request += "POST ";
  request += path;
  request += " HTTP/1.1\r\nHost: ";
  request += cfg.host;
  request += ":";
  request += std::to_string(cfg.port);
  request += "\r\nContent-Type: application/json\r\nAccept: application/octet-stream\r\n";
  request += "Content-Length: ";
  request += std::to_string(body.size());
  request += "\r\nConnection: close\r\n\r\n";
  request += body;

  if (!sendAll(s, request.data(), request.size(), deadline)) {
    closesocket(s);
    out.error = "send-failed";
    return out;
  }

  std::string raw;
  raw.reserve(4096);
  char buf[8192];
  size_t headerEnd = std::string::npos;
  while (headerEnd == std::string::npos) {
    if (std::chrono::steady_clock::now() > deadline) {
      closesocket(s);
      out.error = "header-timeout";
      return out;
    }
    const int n = ::recv(s, buf, sizeof(buf), 0);
    if (n <= 0) {
      closesocket(s);
      out.error = "header-recv-failed";
      return out;
    }
    raw.append(buf, static_cast<size_t>(n));
    headerEnd = raw.find("\r\n\r\n");
    if (raw.size() > 256u * 1024u) {
      closesocket(s);
      out.error = "header-too-large";
      return out;
    }
  }

  const std::string head = raw.substr(0, headerEnd);
  out.headers = lowerCopy(head);
  std::string bodyData = raw.substr(headerEnd + 4);

  /* status line: HTTP/1.1 200 OK */
  const size_t sp1 = head.find(' ');
  if (sp1 == std::string::npos) {
    closesocket(s);
    out.error = "bad-status-line";
    return out;
  }
  try {
    out.status = std::stoi(head.substr(sp1 + 1, 3));
  } catch (...) {
    closesocket(s);
    out.error = "bad-status-code";
    return out;
  }

  /* content-length (case-insensitive search on the lowered head) */
  size_t want = 0;
  {
    const size_t k = out.headers.find("\r\ncontent-length:");
    if (k != std::string::npos) {
      const size_t v = k + std::strlen("\r\ncontent-length:");
      const size_t e = out.headers.find("\r\n", v);
      try {
        want = static_cast<size_t>(
            std::stoull(out.headers.substr(v, e == std::string::npos ? e : e - v)));
      } catch (...) {
        want = 0;
      }
    }
  }
  if (want > cfg.maxBodyBytes) {
    closesocket(s);
    out.error = "body-too-large";
    return out;
  }
  while (bodyData.size() < want) {
    if (std::chrono::steady_clock::now() > deadline) {
      closesocket(s);
      out.error = "body-timeout";
      return out;
    }
    const int n = ::recv(s, buf, sizeof(buf), 0);
    if (n <= 0) break;
    bodyData.append(buf, static_cast<size_t>(n));
    if (bodyData.size() > cfg.maxBodyBytes) {
      closesocket(s);
      out.error = "body-too-large";
      return out;
    }
  }
  closesocket(s);
  if (want > 0 && bodyData.size() < want) {
    out.error = "short-body";
    return out;
  }
  out.body = std::move(bodyData);
  out.ok = true;
  return out;
}

/* ---------------------------------------------------------------- encode */

inline size_t productOf(const std::vector<int> &shape) {
  size_t n = 1;
  for (int v : shape) {
    if (v <= 0) return 0;
    n *= static_cast<size_t>(v);
    if (n > (64u * 1024u * 1024u)) return 0;
  }
  return n;
}

inline std::string headerValue(const std::string &headers,
                               const std::string &nameLower) {
  const std::string needle = "\r\n" + nameLower + ":";
  const size_t k = headers.find(needle);
  if (k == std::string::npos) return {};
  const size_t v = k + needle.size();
  size_t e = headers.find("\r\n", v);
  if (e == std::string::npos) e = headers.size();
  return trimmed(headers.substr(v, e - v));
}

/* One warm encode.  Returns the same dict shape as the one-shot runner on
   success (ok/provider/floats/runMs/sessionLoadMs) plus warm=true.  On any
   failure returns ok=false + error and the caller uses the one-shot path. */
inline nlohmann::json warmOnnxEncode(
    const std::string &modelPath, const std::string &inputName,
    const std::vector<int> &inputShape, const std::vector<float> &inputFloats,
    const std::string &outputName, const std::vector<int> &outputShape) {
  WarmConfig &cfg = warmConfigRef();
  if (!cfg.enabled) return {{"ok", false}, {"error", "warm-disabled"}};

  const size_t expectedIn = productOf(inputShape);
  const size_t expectedOut = productOf(outputShape);
  if (expectedIn == 0 || expectedOut == 0 ||
      expectedIn != inputFloats.size()) {
    noteFallback(false);
    return {{"ok", false},
            {"error", "warm-input-shape-mismatch"},
            {"warm", true}};
  }

  nlohmann::json req;
  req["model"] = modelPath;
  req["input_name"] = inputName;
  req["input_shape"] = inputShape;
  req["input_b64"] =
      base64Encode(reinterpret_cast<const std::uint8_t *>(inputFloats.data()),
                   inputFloats.size() * sizeof(float));
  req["output_name"] = outputName;
  req["output_shape"] = outputShape;
  req["response"] = "f32le";

  const std::string body = req.dump();
  const auto t0 = std::chrono::steady_clock::now();
  warmStats().attempts.fetch_add(1, std::memory_order_relaxed);
  HttpResponse r = httpPost(cfg, "/encode", body);
  const long long transportMs = elapsedMs(t0);
  if (!r.ok) {
    noteFallback(true);
    warmBackoffUntilMs().store(steadyNowMs() + cfg.backoffMs,
                               std::memory_order_relaxed);
    return {{"ok", false},
            {"error", "warm-transport: " + r.error},
            {"warm", true},
            {"warmTransportMs", transportMs}};
  }
  if (r.status != 200) {
    noteFallback(false);
    nlohmann::json detail = nlohmann::json::parse(r.body, nullptr, false);
    std::string msg = "warm-http-" + std::to_string(r.status);
    if (detail.is_object() && detail.contains("error") &&
        detail["error"].is_string()) {
      msg += ": " + detail["error"].get<std::string>();
    }
    return {{"ok", false}, {"error", msg}, {"warm", true},
            {"warmTransportMs", transportMs}};
  }
  if (headerValue(r.headers, "x-ok") != "1") {
    noteFallback(false);
    return {{"ok", false},
            {"error", "warm-missing-x-ok"},
            {"warm", true},
            {"warmTransportMs", transportMs}};
  }
  if (r.body.size() != expectedOut * sizeof(float)) {
    noteFallback(false);
    return {{"ok", false},
            {"error", "warm-output-size-mismatch"},
            {"warm", true},
            {"warmTransportMs", transportMs}};
  }

  std::vector<float> floats(expectedOut);
  std::memcpy(floats.data(), r.body.data(), expectedOut * sizeof(float));

  warmStats().success.fetch_add(1, std::memory_order_relaxed);
  warmStats().totalTransportUs.fetch_add(
      static_cast<std::uint64_t>(transportMs) * 1000u,
      std::memory_order_relaxed);
  warmBackoffUntilMs().store(0, std::memory_order_relaxed);

  nlohmann::json out;
  out["ok"] = true;
  out["provider"] = headerValue(r.headers, "x-provider");
  out["runMs"] = headerValue(r.headers, "x-run-ms");
  out["sessionLoadMs"] = headerValue(r.headers, "x-session-load-ms");
  out["warmTransportMs"] = transportMs;
  out["warm"] = true;
  out["floats"] = std::move(floats);
  return out;
}

}  // namespace warm
}  // namespace io
}  // namespace phoenix

#endif  // PHOENIX_ONNX_WARM_CLIENT_HPP
