/* llama_split_backend_client.cpp - Phoenix client for the patched
   llama-server's split backend.  See llama_split_backend_client.hpp for
   the public API.

   Single-instance path (every stage except infer is optional):
     I/O enc (paragraph in, unit-query sequence out) -> preprocess -> gnn
     -> infer -> I/O dec (sequence in, paragraph text out)
   Two infer streams: causal prefix+resume (raw text); memory/GNN as RAG mix.
   Internal pair: infer -> dec -> enc -> infer.
 */

#include "llama_split_backend_client.hpp"

#include "inference_abort.hpp"
#include "inference_unit_pipeline.hpp"
#include "context_window_pack.hpp"
#include "phoenix_config.hpp"
#include "phoenix_ui_status.hpp"
#include "row_producer_gates.hpp"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <cmath>
#include <cstdlib>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
typedef int sockopt_len_t;
using ioctl_arg_t = unsigned long;
#else
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <unistd.h>
typedef int SOCKET;
#define INVALID_SOCKET (-1)
#define SOCKET_ERROR (-1)
#define WSADATA int
#define MAKEWORD(a, b) (0)
#define WSAStartup(a, b) (void)0
#define WSAGetLastError() (errno)
#define WSAEWOULDBLOCK EWOULDBLOCK
#define closesocket close
#define ioctlsocket ioctl
using ioctl_arg_t = int;
typedef socklen_t sockopt_len_t;
#endif

namespace phoenix {
namespace v7 {

using nlohmann::json;
namespace fs = std::filesystem;

namespace {

struct HttpResult {
  bool connectFailed = false;
  int status = 0;
  std::string body;
  std::string error;
};

void splitHostPort(const std::string &baseUrl, std::string &host, int &port) {
  host = "127.0.0.1";
  port = 8082;
  std::string ep = baseUrl;
  if (ep.substr(0, 7) == "http://") ep = ep.substr(7);
  else if (ep.substr(0, 8) == "https://") ep = ep.substr(8);
  auto slash = ep.find('/');
  if (slash != std::string::npos) ep = ep.substr(0, slash);
  auto col = ep.find(':');
  if (col != std::string::npos) {
    host = ep.substr(0, col);
    try {
      port = std::stoi(ep.substr(col + 1));
    } catch (...) {
      port = 80;
    }
  } else {
    host = ep;
    port = 80;
  }
}

// Raw Winsock HTTP/1.1 request (GET or POST) with a connect() timeout,
// mirroring the approach used by chatWithExternalAdapter() in
// main_hub_parts/112_section_before_contexthint.inc.
HttpResult httpRequest(const std::string &host, int port,
                        const std::string &method, const std::string &path,
                        const std::string &body, int timeoutMs,
                        bool ignoreAbort = false) {
  HttpResult result;
  std::unique_ptr<phoenix::inference::InFlightGenerateGuard> inFlight;
  if (!ignoreAbort)
    inFlight = std::make_unique<phoenix::inference::InFlightGenerateGuard>();

  std::ostringstream req;
  req << method << " " << path << " HTTP/1.1\r\n"
      << "Host: " << host << ":" << port << "\r\n";
  if (!body.empty() || method == "POST") {
    req << "Content-Type: application/json\r\n"
        << "Content-Length: " << body.size() << "\r\n";
  }
  req << "Connection: close\r\n\r\n" << body;
  std::string reqStr = req.str();

  std::string rawResponse;
  {
    const uint64_t epoch = phoenix::inference::currentAbortEpoch();
    auto wouldBlock = []() {
#ifdef _WIN32
      return WSAGetLastError() == WSAEWOULDBLOCK;
#else
      return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
#endif
    };
    auto sliceSelect = [&](SOCKET s, bool wantRead, bool wantWrite,
                           int sliceMs) -> int {
      fd_set rfds, wfds;
      FD_ZERO(&rfds);
      FD_ZERO(&wfds);
      if (wantRead)
        FD_SET(s, &rfds);
      if (wantWrite)
        FD_SET(s, &wfds);
      struct timeval tv;
      tv.tv_sec = sliceMs / 1000;
      tv.tv_usec = (sliceMs % 1000) * 1000;
      return select((int)s + 1, wantRead ? &rfds : nullptr,
                    wantWrite ? &wfds : nullptr, nullptr, &tv);
    };
    /* Abort must not RST llama-server (--parallel 1). Drain then FIN.
       Timeout/background leftover uses a detached worker. Report cancel
       must drain synchronously so inFlight/slots stay held until llama
       finishes the leftover last-tick (live llama may ignore /phx/cancel). */
    auto drainUntilIdle = [&](SOCKET s, int maxMs) {
      char buf[4096];
      const auto t0 = std::chrono::steady_clock::now();
      while (true) {
        const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                                 std::chrono::steady_clock::now() - t0)
                                 .count();
        if (elapsed >= maxMs)
          break;
        const int n = recv(s, buf, sizeof(buf), 0);
        if (n > 0)
          continue;
        if (n == 0)
          break;
        if (n < 0 && wouldBlock()) {
          std::this_thread::sleep_for(std::chrono::milliseconds(200));
          continue;
        }
        break;
      }
#ifdef _WIN32
      shutdown(s, SD_SEND);
#else
      shutdown(s, SHUT_WR);
#endif
      closesocket(s);
    };
    auto drainThenClose = [&](SOCKET s) {
      std::thread([s]() {
        char buf[4096];
        int waited = 0;
        while (waited < 120000) {
          const int n = recv(s, buf, sizeof(buf), 0);
          if (n > 0)
            continue;
          if (n == 0)
            break;
#ifdef _WIN32
          const bool again = WSAGetLastError() == WSAEWOULDBLOCK;
#else
          const bool again =
              errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
#endif
          if (n < 0 && again) {
            std::this_thread::sleep_for(std::chrono::milliseconds(200));
            waited += 200;
            continue;
          }
          break;
        }
        closesocket(s);
      }).detach();
    };

    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    SOCKET sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (sock == INVALID_SOCKET) {
      result.connectFailed = true;
      result.error = "socket create failed";
      return result;
    }
    int timeoutVal = std::max(1000, timeoutMs);

    struct sockaddr_in addr {};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(static_cast<unsigned short>(port));
    inet_pton(AF_INET, host.c_str(), &addr.sin_addr);

    ioctl_arg_t nonblk = 1;
    ioctlsocket(sock, FIONBIO, &nonblk);
    int cr = connect(sock, (struct sockaddr *)&addr, sizeof(addr));
    bool connected = false;
    // On Windows non-blocking connect returns WSAEWOULDBLOCK; on Linux it
    // returns EINPROGRESS.  Both mean "connection in progress, use select()".
    if (cr == 0) {
      connected = true;
    } else if (cr == SOCKET_ERROR &&
               (WSAGetLastError() == WSAEWOULDBLOCK ||
                WSAGetLastError() == EINPROGRESS)) {
      int waited = 0;
      while (waited < timeoutVal) {
        if (!ignoreAbort && phoenix::inference::shouldAbort(epoch)) {
          closesocket(sock);
          result.error = "aborted";
          return result;
        }
        int sel = sliceSelect(sock, false, true, 500);
        if (sel == 1) {
          int err = 0;
          sockopt_len_t errlen = sizeof(err);
          getsockopt(sock, SOL_SOCKET, SO_ERROR, (char *)&err, &errlen);
          connected = (err == 0);
          break;
        }
        if (sel < 0)
          break;
        waited += 500;
      }
    }
    if (!connected) {
      closesocket(sock);
      result.connectFailed = true;
      result.error = "connect failed to " + host + ":" + std::to_string(port) +
                      " (err=" + std::to_string(WSAGetLastError()) + ")";
      return result;
    }

    int sent = 0;
    int sendWaited = 0;
    while (sent < (int)reqStr.size() && sendWaited < timeoutVal) {
      if (!ignoreAbort && phoenix::inference::shouldAbort(epoch)) {
        result.error = "aborted";
        if (sent > 0)
          drainUntilIdle(sock, phoenix::inference::lastTickCancelDrainWaitMs());
        else
          closesocket(sock);
        return result;
      }
      int n = send(sock, reqStr.c_str() + sent, (int)reqStr.size() - sent, 0);
      if (n > 0) {
        sent += n;
        continue;
      }
      if (n < 0 && wouldBlock()) {
        if (sliceSelect(sock, false, true, 500) < 0)
          break;
        sendWaited += 500;
        continue;
      }
      break;
    }
    char buf[8192];
    int recvWaited = 0;
    bool drained = false;
    while (recvWaited < timeoutVal) {
      if (!ignoreAbort && phoenix::inference::shouldAbort(epoch)) {
        result.error = "aborted";
        std::cout << "[phx] abort-drain start" << std::endl;
        const auto d0 = std::chrono::steady_clock::now();
        drainUntilIdle(sock, phoenix::inference::lastTickCancelDrainWaitMs());
        const auto dms = std::chrono::duration_cast<std::chrono::milliseconds>(
                             std::chrono::steady_clock::now() - d0)
                             .count();
        std::cout << "[phx] abort-drain sec="
                  << (static_cast<double>(dms) / 1000.0) << std::endl;
        drained = true;
        break;
      }
      int n = recv(sock, buf, sizeof(buf), 0);
      if (n > 0) {
        rawResponse.append(buf, n);
        continue;
      }
      if (n == 0)
        break;
      if (n < 0 && wouldBlock()) {
        int sel = sliceSelect(sock, true, false, 500);
        if (sel < 0)
          break;
        recvWaited += 500;
        continue;
      }
      break;
    }
    if (!drained) {
      if (recvWaited >= timeoutVal) {
        result.error = "generate-timeout";
        drainThenClose(sock);
        drained = true;
      } else {
        closesocket(sock);
      }
    }
    if (result.error == "aborted" || result.error == "generate-timeout")
      return result;
  }

  auto hdrEnd = rawResponse.find("\r\n\r\n");
  std::string httpBody;
  int httpStatus = 0;
  if (hdrEnd != std::string::npos) {
    httpBody = rawResponse.substr(hdrEnd + 4);
    auto sp1 = rawResponse.find(' ');
    if (sp1 != std::string::npos) {
      auto sp2 = rawResponse.find(' ', sp1 + 1);
      try {
        httpStatus = std::stoi(rawResponse.substr(sp1 + 1, sp2 - sp1 - 1));
      } catch (...) {
      }
    }
    bool chunked =
        rawResponse.find("Transfer-Encoding: chunked") != std::string::npos ||
        rawResponse.find("transfer-encoding: chunked") != std::string::npos;
    if (chunked) {
      std::string decoded;
      size_t pos = 0;
      while (pos < httpBody.size()) {
        auto crlf = httpBody.find("\r\n", pos);
        if (crlf == std::string::npos) break;
        size_t chunkSize = 0;
        try {
          chunkSize = std::stoul(httpBody.substr(pos, crlf - pos), nullptr, 16);
        } catch (...) {
          break;
        }
        if (chunkSize == 0) break;
        pos = crlf + 2;
        if (pos + chunkSize > httpBody.size()) break;
        decoded.append(httpBody, pos, chunkSize);
        pos += chunkSize + 2;
      }
      httpBody = decoded;
    }
  } else if (!rawResponse.empty()) {
    httpBody = rawResponse;
    httpStatus = 200;
  }

  result.status = httpStatus;
  result.body = httpBody;
  return result;
}

bool postJson(const std::string &host, int port, const std::string &path,
              const json &payload, int timeoutMs, json &outJson,
              std::string &error, bool ignoreAbort = false) {
  HttpResult r =
      httpRequest(host, port, "POST", path, payload.dump(), timeoutMs,
                  ignoreAbort);
  if (r.connectFailed || r.error == "aborted" ||
      r.error == "generate-timeout") {
    error = r.error.empty() ? "connect failed" : r.error;
    return false;
  }
  if (r.status < 200 || r.status >= 300) {
    error = path + " bad status " + std::to_string(r.status) + ": " +
            r.body.substr(0, 300);
    return false;
  }
  outJson = json::parse(r.body, nullptr, false);
  if (outJson.is_discarded()) {
    error = path + " invalid json response";
    return false;
  }
  return true;
}

bool getJson(const std::string &host, int port, const std::string &path,
             int timeoutMs, json &outJson, std::string &error) {
  HttpResult r = httpRequest(host, port, "GET", path, "", timeoutMs);
  if (r.connectFailed) {
    error = r.error;
    return false;
  }
  if (r.status < 200 || r.status >= 300) {
    error = path + " bad status " + std::to_string(r.status) + ": " +
            r.body.substr(0, 300);
    return false;
  }
  outJson = json::parse(r.body, nullptr, false);
  if (outJson.is_discarded()) {
    error = path + " invalid json response";
    return false;
  }
  return true;
}

// Sanitizes a string so that it is valid UTF-8 and safe to embed in a JSON
// payload without triggering nlohmann::json::dump() type_error.316.
std::string sanitizeUtf8(const std::string &s) {
  std::string out;
  out.reserve(s.size());
  size_t i = 0;
  while (i < s.size()) {
    unsigned char c = static_cast<unsigned char>(s[i]);
    size_t len = 1;
    if (c >= 0xC0 && c <= 0xDF) len = 2;
    else if (c >= 0xE0 && c <= 0xEF) len = 3;
    else if (c >= 0xF0 && c <= 0xF7) len = 4;
    else if (c >= 0x80) {
      out.push_back('?');
      ++i;
      continue;
    }
    if (i + len > s.size()) {
      out.push_back('?');
      ++i;
      continue;
    }
    bool valid = true;
    for (size_t j = 1; j < len; ++j) {
      unsigned char cb = static_cast<unsigned char>(s[i + j]);
      if ((cb & 0xC0) != 0x80) {
        valid = false;
        break;
      }
    }
    if (valid) {
      out.append(s, i, len);
      i += len;
    } else {
      out.push_back('?');
      ++i;
    }
  }
  return out;
}

// Builds the final user-facing prompt the same way chatWithExternalAdapter()
// does: strip an already-injected "[Context hint ...]" wrapper (if present)
// and re-inject the (possibly truncated) graph context as a "Context:\n"
// block ahead of the user text.
// (legacy buildPrompt removed — split path uses system+user messages only)

// The gateway's Ahead-memory context block ends with the CURRENT user text.
// Feeding the question twice (context + actual message) drives instruct
// models into degenerate loops; strip the trailing echo and any now-empty
// "[Ahead memory]" marker before the context is used as a system message.
std::string cleanGraphContextForSystem(const std::string &graphContext,
                                       const std::string &text) {
  std::string ctx = graphContext;
  const auto rtrim = [](std::string &s) {
    while (!s.empty() &&
           (s.back() == ' ' || s.back() == '\t' || s.back() == '\n' || s.back() == '\r'))
      s.pop_back();
  };
  if (!text.empty()) {
    std::string tail = text;
    rtrim(tail);
    if (!tail.empty()) {
      const size_t pos = ctx.rfind(tail);
      if (pos != std::string::npos && pos + tail.size() == ctx.size()) {
        ctx = ctx.substr(0, pos);
      }
    }
    rtrim(ctx);
    const std::string marker = "[Ahead memory]";
    const size_t mpos = ctx.rfind(marker);
    if (mpos != std::string::npos) {
      bool onlyMarkerLeft = true;
      for (size_t i = mpos + marker.size(); i < ctx.size(); ++i) {
        if (ctx[i] != ' ' && ctx[i] != '\t' && ctx[i] != '\n' && ctx[i] != '\r') {
          onlyMarkerLeft = false;
          break;
        }
      }
      if (onlyMarkerLeft) {
        ctx = ctx.substr(0, mpos);
        rtrim(ctx);
      }
    }
  }
  return ctx;
}

// Extract token ids from /phx/enc or /tokenize response shapes.
std::vector<int> tokensFromJson(const json &resp) {
  std::vector<int> out;
  const json *arr = nullptr;
  if (resp.is_array()) {
    arr = &resp;
  } else if (resp.is_object()) {
    if (resp.contains("tokens") && resp["tokens"].is_array())
      arr = &resp["tokens"];
    else if (resp.contains("ids") && resp["ids"].is_array())
      arr = &resp["ids"];
  }
  if (!arr) return out;
  for (const auto &t : *arr) {
    if (t.is_number_integer()) out.push_back(t.get<int>());
  }
  return out;
}

// Map one word to token ids via /tokenize. Never /phx/enc here: a
// concurrent enc storm corrupted the board llama (malloc smallbin).
std::vector<int> tokenizeWord(const std::string &host, int port,
                              const std::string &word, int timeoutMs) {
  json resp;
  std::string err;
  if (!postJson(host, port, "/tokenize", json{{"content", word}}, timeoutMs,
                resp, err)) {
    return {};
  }
  return tokensFromJson(resp);
}

json normalizeLogitBias(const std::string &host, int port, const json &rawBias,
                        int timeoutMs);

// Forward sampling / slot / bias keys onto a /phx/generate payload.
void applyGenerateInferenceOptions(json &payload, const std::string &host,
                                   int port, int timeoutMs,
                                   const json &options) {
  if (!options.is_object()) return;
  if (options.contains("temperature") && options["temperature"].is_number())
    payload["temperature"] = options["temperature"];
  if (options.contains("top_p") && options["top_p"].is_number())
    payload["top_p"] = options["top_p"];
  for (const char *key : {"top_k", "min_p", "presence_penalty",
                          "frequency_penalty", "repeat_penalty", "seed"}) {
    if (options.contains(key) && options[key].is_number())
      payload[key] = options[key];
  }
  if (options.contains("n_parallel") && options["n_parallel"].is_number_integer())
    payload["n_parallel"] = options["n_parallel"];
  if (options.contains("parallel_mode") && options["parallel_mode"].is_string())
    payload["parallel_mode"] = options["parallel_mode"];
  if (options.contains("cache_prompt") && options["cache_prompt"].is_boolean())
    payload["cache_prompt"] = options["cache_prompt"].get<bool>();
  if (options.contains("id_slot") && options["id_slot"].is_number_integer())
    payload["id_slot"] = options["id_slot"].get<int>();
  if (options.contains("repeat_last_n") &&
      options["repeat_last_n"].is_number_integer())
    payload["repeat_last_n"] = options["repeat_last_n"].get<int>();
  if (options.contains("max_side_tokens") &&
      options["max_side_tokens"].is_number_integer())
    payload["max_side_tokens"] = options["max_side_tokens"].get<int>();
  if (options.contains("memoryWeight") && options["memoryWeight"].is_number())
    payload["memoryWeight"] = options["memoryWeight"];
  if (options.contains("gnnWeight") && options["gnnWeight"].is_number())
    payload["gnnWeight"] = options["gnnWeight"];
  if (options.contains("rag_beta") && options["rag_beta"].is_number())
    payload["rag_beta"] = options["rag_beta"];
  if (options.contains("leftover_beta") && options["leftover_beta"].is_number())
    payload["leftover_beta"] = options["leftover_beta"];
  if (options.contains("leftover_k") && options["leftover_k"].is_number_integer())
    payload["leftover_k"] = options["leftover_k"].get<int>();
  if (options.contains("ngram_merge") && options["ngram_merge"].is_number_integer())
    payload["ngram_merge"] = options["ngram_merge"].get<int>();
  if (options.contains("ngram_protect_last") &&
      options["ngram_protect_last"].is_number_integer())
    payload["ngram_protect_last"] = options["ngram_protect_last"].get<int>();
  /* pack_prompt / group_n come from the caller. A hard false here made
     main.inference.packPrompt a no-op. Mean-pool is a blend (server
     pack_alpha) so the causal tip rows stay protected. */
  if (options.contains("pack_prompt") && options["pack_prompt"].is_boolean())
    payload["pack_prompt"] = options["pack_prompt"].get<bool>();
  else
    payload["pack_prompt"] = false;
  if (options.contains("group_n") && options["group_n"].is_number_integer())
    payload["group_n"] = options["group_n"].get<int>();
  else
    payload.erase("group_n");
  if (options.contains("speculative") && options["speculative"].is_boolean())
    payload["speculative"] = options["speculative"].get<bool>();
  if (options.contains("rag_mix_cap") && options["rag_mix_cap"].is_number_integer())
    payload["rag_mix_cap"] = options["rag_mix_cap"].get<int>();
  if (options.contains("num_predict") && options["num_predict"].is_number_integer())
    payload["max_tokens"] =
        std::max(minPredictTokens(), options["num_predict"].get<int>());
  if (options.contains("logit_bias") && options["logit_bias"].is_object() &&
      !options["logit_bias"].empty()) {
    json mapped = normalizeLogitBias(host, port, options["logit_bias"], timeoutMs);
    if (!mapped.empty()) payload["logit_bias"] = mapped;
  }
  if (options.contains("loop_mode") && options["loop_mode"].is_string())
    payload["loop_mode"] = options["loop_mode"].get<std::string>();
  if (options.contains("feedback_mode") && options["feedback_mode"].is_string())
    payload["feedback_mode"] = options["feedback_mode"].get<std::string>();
  if (options.contains("prefix_hidden") && options["prefix_hidden"].is_array())
    payload["prefix_hidden"] = options["prefix_hidden"];
  if (options.contains("context_units") && options["context_units"].is_array())
    payload["context_units"] = options["context_units"];
  if (options.contains("gnn_units") && options["gnn_units"].is_array())
    payload["gnn_units"] = options["gnn_units"];
  /* Placement hint for the vendor /phx/generate merge order.  The unit
     pipeline sets this itself in poolPayloadUnitRows; direct callers may pass
     it through inferenceOptions. */
  if (options.contains("unit_position") && options["unit_position"].is_string())
    payload["unit_position"] = options["unit_position"];
  if (options.contains("resume_suffix") && options["resume_suffix"].is_string())
    payload["resume_suffix"] = options["resume_suffix"];
  if (options.contains("stop") && options["stop"].is_array())
    payload["stop"] = options["stop"];
  if (options.contains("return_hidden") && options["return_hidden"].is_boolean())
    payload["return_hidden"] = options["return_hidden"].get<bool>();
  if (options.contains("decode_text") && options["decode_text"].is_boolean())
    payload["decode_text"] = options["decode_text"].get<bool>();
}

std::vector<std::vector<float>> extractHiddenRows(const json &resp) {
  std::vector<std::vector<float>> rows;
  if (!resp.is_object() || !resp.contains("hidden") ||
      !resp["hidden"].is_array())
    return rows;
  return inference::jsonToUnitRows(resp["hidden"]);
}

bool phxEncodePrompt(const std::string &host, int port,
                     const std::string &formattedPrompt, int timeoutMs,
                     std::vector<std::vector<float>> &outHidden,
                     std::string &error) {
  json resp;
  if (!postJson(host, port, "/phx/enc",
                json{{"content", formattedPrompt},
                     {"add_special", true},
                     {"granularity", "token"}},
                timeoutMs, resp, error))
    return false;
  outHidden = extractHiddenRows(resp);
  if (outHidden.empty()) {
    error = "phx/enc: empty hidden";
    return false;
  }
  return true;
}

bool isUnsafeGenerateFallback(const std::string &err) {
  /* Only block fallback while generate may still hold phx_mutex.
     A finished HTTP 500 / llama_phx_* has already released the lock;
     /completion is then the heal path (stock decode resets a dirty
     phx stage that kv_clear alone does not). */
  if (err.find("aborted") != std::string::npos ||
      err.find("timeout") != std::string::npos ||
      err.find("status 0") != std::string::npos)
    return true;
  /* A1: budget rejections and delivery-gate failures are deterministic.
     /completion cannot consume unit rows, so falling back would silently
     turn a "rows" arm into a no-rows run with a 200-looking answer - the
     exact failure mode that made the memetic A/B untestable. */
  return err.find("context_units do not fit") != std::string::npos ||
         err.find("do not fit the context budget") != std::string::npos ||
         err.find("unit-delivery-gate") != std::string::npos;
}

json runPhxGenerate(const std::string &host, int port, json payload,
                    int timeoutMs, std::string &error) {
  if (payload.contains("max_tokens") && payload["max_tokens"].is_number_integer())
    payload["max_tokens"] =
        std::max(minPredictTokens(), payload["max_tokens"].get<int>());
  json genResp;
  if (!postJson(host, port, "/phx/generate", payload, timeoutMs, genResp,
                error))
    return json{{"ok", false}, {"error", error}};
  if (!genResp.is_object() || !genResp.contains("text") ||
      !genResp["text"].is_string()) {
    error = "phx/generate: missing text";
    return json{{"ok", false}, {"error", error}};
  }
  const std::string text = genResp["text"].get<std::string>();
  if (text.empty()) {
    error = "phx/generate: empty text";
    return json{{"ok", false}, {"error", error}};
  }
  return json{{"ok", true}, {"reply", text}, {"raw", genResp}};
}

// Rewrites a string-keyed logit_bias map into the integer-token-id map that
// llama-server accepts.  Entries that cannot be mapped are dropped (never
// send garbage); numeric-string keys are used as-is.
json normalizeLogitBias(const std::string &host, int port,
                        const json &rawBias, int timeoutMs) {
  json out = json::object();
  if (!rawBias.is_object()) return out;
  for (auto it = rawBias.begin(); it != rawBias.end(); ++it) {
    const std::string key = it.key();
    if (!it.value().is_number()) continue;
    const double v = it.value().get<double>();
    bool allDigits = !key.empty();
    for (char ch : key) {
      if (ch < '0' || ch > '9') { allDigits = false; break; }
    }
    if (allDigits) {
      out[key] = v;
      continue;
    }
    for (int id : tokenizeWord(host, port, key, timeoutMs)) {
      out[std::to_string(id)] = v;
    }
  }
  return out;
}

// Optional reachability. Never POST /phx/enc: on --parallel 1 it waits
// on phx_mutex and a probe storm corrupted board llama. The unit path
// encodes inside /phx/generate.
bool splitBackendReachable(const std::string &, int) { return true; }

// Returns token count for content via /tokenize (falls back to chars/4).
int countContentTokens(const std::string &host, int port,
                       const std::string &content, int timeoutMs) {
  json resp;
  std::string err;
  if (!postJson(host, port, "/tokenize", json{{"content", content}}, timeoutMs,
                resp, err)) {
    return static_cast<int>(content.size() / 4);
  }
  return static_cast<int>(tokensFromJson(resp).size());
}

/* Prefix is pin + retrieved + brief + lead. Keep the head (so
   search stays readable) and a tail tip (so continuation is the
   assignment, not a dropped catalog line). Tail-only clip dropped
   retrieved; head-only clip dropped the lead sentence. */
std::string clipPromptHeadAndTail(const std::string &s, size_t charBudget) {
  if (s.size() <= charBudget) return s;
  if (charBudget < 80) return s.substr(0, charBudget);
  const size_t headN = std::max<size_t>(32, (charBudget * 2) / 3);
  const size_t tailN = charBudget - headN;
  return s.substr(0, headN) + "\n" + s.substr(s.size() - tailN);
}

// Truncate formatted prompt so prompt_tokens + genReserve fits ctx budget.
// v10.1 fix 2: explicitBudgetTokens (>0) is the slot-derived budget computed
// from main.inference.slotCtxTokens; the old implicit path used a hard-coded
// 3584-token default, 5.2x the live 682-token slot.  outTruncated reports
// whether the prompt was actually cut so the caller can log an explicit
// [llama] ctx-truncated statistic instead of dropping context silently.
std::string fitPromptToTokenBudget(const std::string &host, int port,
                                   std::string prompt, int ctxTokens,
                                   int genReserve, int timeoutMs,
                                   int ngramMerge = 1,
                                   int explicitBudgetTokens = 0,
                                   bool *outTruncated = nullptr,
                                   int *outBudgetTokens = nullptr) {
  const int fac = ngramMerge >= 2 ? std::min(ngramMerge, 3) : 1;
  const int budget =
      explicitBudgetTokens > 0
          ? std::max(1, explicitBudgetTokens)
          : std::max(256, (ctxTokens - genReserve - 64) * fac);
  if (outBudgetTokens) *outBudgetTokens = budget;
  if (outTruncated) *outTruncated = false;
  int nTok = countContentTokens(host, port, prompt, timeoutMs);
  if (nTok <= budget) return prompt;
  if (outTruncated) *outTruncated = true;
  size_t lo = prompt.size() / 4;
  size_t hi = prompt.size();
  std::string best = clipPromptHeadAndTail(prompt, lo);
  while (lo + 1 < hi) {
    const size_t mid = (lo + hi) / 2;
    const std::string candidate = clipPromptHeadAndTail(prompt, mid);
    nTok = countContentTokens(host, port, candidate, timeoutMs);
    if (nTok <= budget) {
      best = candidate;
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return best;
}

// Native llama-server /completion (slot path + proper sampler).  Text-only;
// keeps /phx/* for hidden-state multimodal unit queries.
json textCompletionFallback(const std::string &host, int port,
                            const std::string &formattedPrompt,
                            int effectiveMaxTokens, int timeoutMs,
                            const json &inferenceOptions) {
  json out;
  json payload = {{"prompt", formattedPrompt},
                  {"n_predict", std::max(minPredictTokens(), effectiveMaxTokens)},
                  {"stream", false},
                  {"cache_prompt", false}};
  if (inferenceOptions.is_object()) {
    if (inferenceOptions.contains("temperature") &&
        inferenceOptions["temperature"].is_number())
      payload["temperature"] = inferenceOptions["temperature"];
    if (inferenceOptions.contains("top_p") &&
        inferenceOptions["top_p"].is_number())
      payload["top_p"] = inferenceOptions["top_p"];
    for (const char *key :
         {"top_k", "min_p", "presence_penalty", "frequency_penalty", "seed"}) {
      if (inferenceOptions.contains(key) &&
          inferenceOptions[key].is_number())
        payload[key] = inferenceOptions[key];
    }
    if (inferenceOptions.contains("num_predict") &&
        inferenceOptions["num_predict"].is_number_integer())
      payload["n_predict"] =
          std::max(minPredictTokens(), inferenceOptions["num_predict"].get<int>());
  }
  std::string error;
  json resp;
  if (!postJson(host, port, "/completion", payload, timeoutMs, resp, error)) {
    out["ok"] = false;
    out["error"] = "completion: " + error;
    return out;
  }
  std::string text;
  if (resp.is_object() && resp.contains("content") &&
      resp["content"].is_string()) {
    text = resp["content"].get<std::string>();
  } else if (resp.is_array() && !resp.empty() && resp[0].is_object() &&
             resp[0].contains("content") &&
             resp[0]["content"].is_string()) {
    text = resp[0]["content"].get<std::string>();
  }
  if (text.empty()) {
    out["ok"] = false;
    out["error"] = "completion: missing content in response";
    return out;
  }
  out["ok"] = true;
  out["reply"] = text;
  return out;
}

// ---- v10.2 unit soft positions: config + pooling (see inference_unit_pipeline.hpp)
static int unitSoftCfgInt(const char *dot, int fallback, const char *env) {
  return phoenix::resolveConfig<int>(dot, fallback, env);
}
static bool unitSoftCfgBool(const char *dot, bool fallback, const char *env) {
  return phoenix::resolveConfig<bool>(dot, fallback, env);
}
static double unitSoftCfgDouble(const char *dot, double fallback,
                                const char *env) {
  return phoenix::resolveConfig<double>(dot, fallback, env);
}
static std::string unitSoftCfgStr(const char *dot, const std::string &fallback,
                                  const char *env) {
  return phoenix::resolveConfig<std::string>(dot, fallback, env);
}
/* Env-only knobs for the v10.1 row-path fixes (no new config dot paths, so the
   production config file and its validator stay untouched). */
static int rowsEnvInt(const char *env, int fallback) {
  const char *v = std::getenv(env);
  if (!v || !*v) return fallback;
  try {
    return std::stoi(v);
  } catch (...) {
    return fallback;
  }
}
static bool rowsEnvBool(const char *env, bool fallback) {
  const char *v = std::getenv(env);
  if (!v || !*v) return fallback;
  const std::string s(v);
  if (s == "0" || s == "false" || s == "no" || s == "off") return false;
  if (s == "1" || s == "true" || s == "yes" || s == "on") return true;
  return fallback;
}
static double rowsEnvDouble(const char *env, double fallback) {
  const char *v = std::getenv(env);
  if (!v || !*v) return fallback;
  try {
    return std::stod(v);
  } catch (...) {
    return fallback;
  }
}
static bool jsonUnitsPresent(const json &opts) {
  if (!opts.is_object()) return false;
  for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
    if (opts.contains(key) && opts[key].is_array() && !opts[key].empty())
      return true;
  }
  return false;
}

/* Positions the current unit payload would occupy after pooling (for prompt
   budgeting, before the actual pool happens). */
static bool fileReadable(const std::string &p) {
  if (p.empty()) return false;
  std::ifstream f(p, std::ios::binary);
  return f.good();
}

/* Resolve a configured artifact path.  The gateway's cwd is normally the
   project root; an isolated sidecar may run elsewhere, so also walk up from
   the cwd and from AI_BASE_DIR the way getProjectRoot does. */
static std::string resolveReadablePath(const std::string &raw) {
  if (raw.empty()) return std::string();
  if (fileReadable(raw)) return raw;
  std::vector<fs::path> starts;
  std::error_code ec;
  starts.push_back(fs::current_path(ec));
  if (const char *base = std::getenv("AI_BASE_DIR")) {
    if (base[0] != '\0') starts.push_back(fs::path(base));
  }
  for (const auto &start : starts) {
    if (start.empty()) continue;
    fs::path cur = start;
    for (int i = 0; i < 5; ++i) {
      const fs::path cand = cur / raw;
      if (fileReadable(cand.string())) return cand.string();
      if (!cur.has_parent_path()) break;
      const fs::path parent = cur.parent_path();
      if (parent == cur) break;
      cur = parent;
    }
  }
  return std::string();
}

/* A4 width bridge: load the 128->n_embd projection artifact once.
   Binary layout: "PHXPROJ1" | int32 inDim | int32 outDim |
   outDim*inDim f32 row-major (out rows) | outDim f32 bias.
   Missing/invalid file => not ready, and 128-d rows keep being dropped. */
static phoenix::inference::UnitProjector &unitProjectorCached() {
  static phoenix::inference::UnitProjector proj;
  static std::once_flag once;
  std::call_once(once, []() {
    const std::string rel = phoenix::resolveConfig<std::string>(
        "io.decomp.projPath",
        std::string("config/io/unit_proj_128_4096.f32"),
        "AI_IO_DECOMP_PROJ_PATH");
    const std::string path = resolveReadablePath(rel);
    if (path.empty()) {
      std::cerr << "[io-matrix] projector-missing path=" << rel
                << " action=drop-128d-rows" << std::endl;
      return;
    }
    std::ifstream f(path, std::ios::binary);
    char magic[8] = {0};
    std::int32_t inDim = 0, outDim = 0;
    phoenix::inference::UnitProjector loaded;
    if (!f.read(magic, 8) || std::memcmp(magic, "PHXPROJ1", 8) != 0 ||
        !f.read(reinterpret_cast<char *>(&inDim), sizeof(inDim)) ||
        !f.read(reinterpret_cast<char *>(&outDim), sizeof(outDim)) ||
        inDim <= 0 || outDim <= 0 || inDim > 65536 || outDim > 65536) {
      std::cerr << "[io-matrix] projector-invalid path=" << path << std::endl;
      return;
    }
    loaded.inDim = static_cast<std::size_t>(inDim);
    loaded.outDim = static_cast<std::size_t>(outDim);
    loaded.w.resize(loaded.inDim * loaded.outDim);
    loaded.bias.resize(loaded.outDim);
    if (!f.read(reinterpret_cast<char *>(loaded.w.data()),
                static_cast<std::streamsize>(loaded.w.size() * sizeof(float))) ||
        !f.read(reinterpret_cast<char *>(loaded.bias.data()),
                static_cast<std::streamsize>(loaded.bias.size() *
                                             sizeof(float))) ||
        !phoenix::inference::unitProjectorShapeOk(
            loaded.inDim, loaded.outDim, loaded.w.size(),
            loaded.bias.size())) {
      std::cerr << "[io-matrix] projector-truncated path=" << path << std::endl;
      return;
    }
    std::cerr << "[io-matrix] projector loaded in=" << loaded.inDim
              << " out=" << loaded.outDim << " path=" << path << std::endl;
    proj = std::move(loaded);
  });
  return proj;
}

/* True when the loaded projector's output width is the model width. */
static bool unitProjectorReadyFor(int nEmbd) {
  const auto &p = unitProjectorCached();
  return p.ready() &&
         static_cast<int>(p.outDim) == nEmbd &&
         static_cast<int>(p.inDim) > 0;
}

/* Shared-vocab table for the producer gate (c): nearest token-embedding id.
   Artifact = raw f32 rows of n_embd floats (see config/io/unit_vocab_64.f32,
   extracted from the serving model's token embeddings).  Ids are an optional
   text file, one integer per row; without it the row index is the id.  A
   missing/short artifact disables only gate (c) - the numeric gates still
   run and are logged with vocabChecked=false. */
struct UnitRowsVocab {
  std::vector<std::vector<float>> rows;
  std::vector<int> ids;
  bool ready = false;
};
static UnitRowsVocab &unitVocabCached(int nEmbd) {
  static UnitRowsVocab voc;
  static std::once_flag once;
  std::call_once(once, [nEmbd]() {
    if (nEmbd <= 0) return;
    const char *envPath = std::getenv("AI_IO_MATRIX_VOCAB_PATH");
    const std::string rel =
        (envPath && *envPath) ? std::string(envPath)
                              : std::string("config/io/unit_vocab_64.f32");
    const std::string path = resolveReadablePath(rel);
    if (path.empty()) {
      std::cerr << "[io-matrix] rows-gate vocab=unavailable path=" << rel
                << " action=numeric-gates-only" << std::endl;
      return;
    }
    std::ifstream f(path, std::ios::binary);
    std::vector<float> flat;
    if (f) {
      f.seekg(0, std::ios::end);
      const std::streamoff bytes = f.tellg();
      f.seekg(0, std::ios::beg);
      if (bytes > 0 && bytes % (std::streamoff)(sizeof(float) * nEmbd) == 0) {
        flat.resize((std::size_t)bytes / sizeof(float));
        f.read(reinterpret_cast<char *>(flat.data()), bytes);
        if (!f) flat.clear();
      }
    }
    if (flat.empty()) {
      std::cerr << "[io-matrix] rows-gate vocab=invalid path=" << path
                << " dim=" << nEmbd << std::endl;
      return;
    }
    const std::size_t n = flat.size() / (std::size_t)nEmbd;
    voc.rows.reserve(n);
    for (std::size_t i = 0; i < n; ++i)
      voc.rows.emplace_back(flat.begin() + (std::ptrdiff_t)(i * nEmbd),
                            flat.begin() + (std::ptrdiff_t)((i + 1) * nEmbd));
    const char *envIds = std::getenv("AI_IO_MATRIX_VOCAB_IDS_PATH");
    const std::string idsRel =
        (envIds && *envIds) ? std::string(envIds)
                            : std::string("config/io/unit_vocab_64.ids.txt");
    const std::string idsPath = resolveReadablePath(idsRel);
    std::vector<int> ids;
    if (!idsPath.empty()) {
      std::ifstream in(idsPath);
      int id = 0;
      while (in >> id) ids.push_back(id);
    }
    if (ids.size() < n) {
      ids.clear();
      for (std::size_t i = 0; i < n; ++i) ids.push_back((int)i);
    }
    ids.resize(n);
    voc.ids = std::move(ids);
    voc.ready = true;
    std::cerr << "[io-matrix] rows-gate vocab loaded rows=" << n
              << " dim=" << nEmbd << " path=" << path << std::endl;
  });
  return voc;
}

/* Real per-slot context from the server (/props -> default_generation_settings
   .n_ctx).  Cached once per endpoint: the slot size only changes on restart.
   Failure (-1) falls back to main.inference.slotCtxTokens. */
static int probeServerSlotCtx(const std::string &host, int port) {
  static std::mutex mu;
  static std::map<std::string, int> cache;
  const std::string key = host + ":" + std::to_string(port);
  {
    std::lock_guard<std::mutex> lock(mu);
    const auto it = cache.find(key);
    if (it != cache.end()) return it->second;
  }
  int nctx = -1;
  /* Two attempts: the first outbound connection from a fresh gateway process
     can lose its 1.2 s budget to AV/loopback warm-up, and caching that as
     "unknown" would hide the real slot for the whole process. */
  for (int attempt = 0; attempt < 2 && nctx <= 0; ++attempt) {
    HttpResult r = httpRequest(host, port, "GET", "/props", "",
                               attempt == 0 ? 1500 : 4000, true);
    std::cerr << "[io-matrix] rows-slot-probe attempt=" << attempt
              << " status=" << r.status << " bytes=" << r.body.size()
              << " err=" << (r.error.empty() ? std::string("-") : r.error)
              << std::endl;
    if (r.status == 200 && !r.body.empty()) {
      try {
        const json props = json::parse(r.body);
        if (props.is_object()) {
          if (props.contains("default_generation_settings") &&
              props["default_generation_settings"].is_object() &&
              props["default_generation_settings"].contains("n_ctx") &&
              props["default_generation_settings"]["n_ctx"].is_number_integer())
            nctx = props["default_generation_settings"]["n_ctx"].get<int>();
          else if (props.contains("n_ctx") &&
                   props["n_ctx"].is_number_integer())
            nctx = props["n_ctx"].get<int>();
        }
      } catch (...) {
        nctx = -1;
      }
    }
    if (nctx <= 0 && attempt == 0)
      std::this_thread::sleep_for(std::chrono::milliseconds(250));
  }
  {
    std::lock_guard<std::mutex> lock(mu);
    cache[key] = nctx;
  }
  std::cerr << "[io-matrix] rows-slot n_ctx_slot="
            << (nctx > 0 ? std::to_string(nctx) : std::string("unknown"))
            << " source=/props endpoint=" << key
            << " action=" << (nctx > 0 ? "use-real-slot" : "use-configured-slot")
            << std::endl;
  return nctx;
}

/* Desired soft positions across all row-bearing packets (before any budget
   clamp), using the same width rules as the pooler.  Used to plan the budget
   and to count rowsBudgetDropped when K must shrink. */
static int desiredRowPositions(const json &payload, int nEmbd, int kNembd,
                               int kOther, bool sendOther, bool projReady) {
  int total = 0;
  for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
    if (!payload.contains(key) || !payload[key].is_array()) continue;
    for (const auto &u : payload[key]) {
      if (!u.is_object() || !u.contains("rows") || !u["rows"].is_array() ||
          u["rows"].empty())
        continue;
      const auto &first = u["rows"][0];
      const std::size_t dim = first.is_array() ? first.size() : 0;
      total += inference::unitSoftPositionsForRows(
          u["rows"].size(), dim, (std::size_t)nEmbd, kNembd, kOther, sendOther,
          projReady);
    }
  }
  return total;
}

/* Positions the current unit payload would occupy after pooling (for prompt
   budgeting, before the actual pool happens). */
static int estimateUnitSoftPositions(const json &opts) {
  if (!jsonUnitsPresent(opts)) return 0;
  const int nEmbd = unitSoftCfgInt("main.inference.llamaEmbDim", 4096,
                                   "AI_LLAMA_EMB_DIM");
  const int kNembd = unitSoftCfgInt("io.matrix.softPositions", 8,
                                    "AI_IO_MATRIX_SOFT_POSITIONS");
  const int kOther = unitSoftCfgInt("io.decomp.softPositions", 16,
                                    "AI_IO_DECOMP_SOFT_POSITIONS");
  const bool sendOther = unitSoftCfgBool("io.decomp.send128", false,
                                         "AI_IO_DECOMP_SEND128");
  const bool projReady = unitProjectorReadyFor(nEmbd);
  int total = 0;
  for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
    if (!opts.contains(key) || !opts[key].is_array()) continue;
    for (const auto &u : opts[key]) {
      if (!u.is_object() || !u.contains("rows") || !u["rows"].is_array() ||
          u["rows"].empty())
        continue;
      const auto &first = u["rows"][0];
      const std::size_t dim = first.is_array() ? first.size() : 0;
      total += inference::unitSoftPositionsForRows(
          u["rows"].size(), dim, (std::size_t)nEmbd, kNembd, kOther, sendOther,
          projReady);
    }
  }
  /* tip placement repeats the text tip after the rows: one extra position. */
  const std::string placement = unitSoftCfgStr(
      "io.matrix.unitPosition", "instruction_head",
      "AI_IO_MATRIX_UNIT_POSITION");
  if (total > 0 && (placement == "tip" || placement == "append_before_tip"))
    total += 1;
  return total;
}

/* Pool every unit's rows to soft positions in place.

   Width (A4): rows of exactly n_embd go straight in.  Rows of any other width
   are only usable when io.decomp.send128 is on AND a 128->n_embd projector is
   loaded (io.decomp.projPath); they are projected into the hidden space first,
   then pooled like matrix rows.  Without a projector they are dropped and the
   reason is logged - shipping them would only make the server report
   context_units_skipped while the model saw nothing.

   Budget (rows_producer_and_path.md §4.5): the plan uses the server's REAL
   per-slot n_ctx (/props) capped by main.inference.slotCtxTokens, minus a
   BOUNDED generation reserve.  The old chars/3 prompt estimate on a 682-token
   slot with a 256-token reserve produced the live 56x `budget-none` drops.
   Now, when rows do not fit, K shrinks (fewer positions) and the difference is
   logged/counted as rowsBudgetDropped; only a genuinely zero budget drops the
   row packets, and that is logged with the real numbers.

   Producer gates: after pooling + norm scaling, the packet is measured
   (PR / max pair cos / shared-vocab ids / norm / one-row-per-position).  On a
   shortfall the request is NOT rejected: rowsDiversityShortfall is counted,
   the reason is logged and K is reduced to the number of independent rows.
   Returns the number of positions actually emitted. */
static int poolPayloadUnitRows(const std::string &host, int port, json &payload,
                               int promptChars, int maxTokens,
                               const std::string &placementOverride =
                                   std::string()) {
  const int nEmbd = unitSoftCfgInt("main.inference.llamaEmbDim", 4096,
                                   "AI_LLAMA_EMB_DIM");
  const int kNembd = unitSoftCfgInt("io.matrix.softPositions", 8,
                                    "AI_IO_MATRIX_SOFT_POSITIONS");
  const int kOther = unitSoftCfgInt("io.decomp.softPositions", 16,
                                    "AI_IO_DECOMP_SOFT_POSITIONS");
  const bool sendOther = unitSoftCfgBool("io.decomp.send128", false,
                                         "AI_IO_DECOMP_SEND128");
  /* Deployment cap; the physical per-slot context comes from /props. */
  const int configuredSlotCtx = unitSoftCfgInt(
      "main.inference.slotCtxTokens", 682, "AI_SLOT_CTX_TOKENS");
  /* unit_rows_signal_tracing: rows arrive at norm ~24.6 while llama token
     embeddings are ~0.55; scale each soft position to the embedding norm.
     target<=0 disables (legacy). */
  const double rowNormTarget = unitSoftCfgDouble(
      "io.matrix.rowNormTarget", 0.55, "AI_IO_MATRIX_ROW_NORM_TARGET");
  /* Redundant rows buy nothing and eat the slot budget. */
  const double dedupCos = unitSoftCfgDouble("io.matrix.dedupCos", 0.99,
                                            "AI_IO_MATRIX_DEDUP_COS");
  /* "gist" = 1 mean position + (K-1) block means (sigtrace recommendation);
     "block" = legacy K block means. */
  const std::string poolMode = unitSoftCfgStr(
      "io.matrix.poolMode", "gist", "AI_IO_MATRIX_POOL_MODE");
  const std::string placementRaw = unitSoftCfgStr(
      "io.matrix.unitPosition", "instruction_head",
      "AI_IO_MATRIX_UNIT_POSITION");
  /* "append_before_tip" is the descriptive alias; anything that is not "tip"
     keeps the legacy prepend default, so the payload only ever carries one of
     the two server-known values. */
  /* A caller may force a placement for one attempt (units-empty guard retry).
     Empty = honour io.matrix.unitPosition as before. */
  const std::string placement =
      !placementOverride.empty()
          ? placementOverride
          : ((placementRaw == "tip" || placementRaw == "append_before_tip")
                 ? std::string("tip")
                 : std::string("instruction_head"));
  const int tipExtra = (placement == "tip") ? 1 : 0;
  const bool projReady = unitProjectorReadyFor(nEmbd);
  const int desiredPositions = desiredRowPositions(
      payload, nEmbd, kNembd, kOther, sendOther, projReady);
  /* Consistent chars/token: the prompt fitter (context_window_pack.hpp) plans
     at ~6 chars per packed token; chars/3 was a 2x over-estimate that alone
     explained the live budget-none drops. */
  const double promptCpt =
      rowsEnvDouble("AI_IO_MATRIX_PROMPT_CPT", 6.0);
  /* Max rows per request for THIS dispatch (not the artifact loader cap
     io.matrix.maxRows / AI_IO_MATRIX_MAX_ROWS, which is a different knob). */
  const int maxRowsOverride = rowsEnvInt("AI_ROWS_BUDGET_MAX_ROWS", 0);
  const int nCtxReal = probeServerSlotCtx(host, port);
  const auto plan = inference::planRowsBudget(
      nCtxReal, configuredSlotCtx, promptChars, promptCpt, maxTokens, tipExtra,
      desiredPositions, maxRowsOverride);
  payload.erase("unit_soft_positions");
  const std::string nCtxLabel =
      nCtxReal > 0 ? std::to_string(nCtxReal) : std::string("unknown");
  std::cerr << "[io-matrix] rows-budget n_ctx_slot=" << nCtxLabel
            << " slotCtxTokens=" << plan.slotCtxTokens
            << " prompt_tokens_est=" << plan.promptTokens
            << " genReserve=" << plan.genReserve
            << " rowsBudget=" << plan.rowsBudget
            << " desired_rows=" << plan.desiredRows
            << " granted_rows=" << plan.grantedRows
            << " rowsBudgetDropped=" << plan.rowsBudgetDropped
            << " placement=" << placement << std::endl;
  if (plan.rowsBudgetDropped > 0 && plan.rowsBudget > 0)
    std::cerr << "[io-matrix] rows-budget-shrink desired=" << plan.desiredRows
              << " rowsBudget=" << plan.rowsBudget
              << " rowsBudgetDropped=" << plan.rowsBudgetDropped
              << " action=send-fewer-rows" << std::endl;
  if (!plan.hasRoom()) {
    /* No room: drop row-bearing packets, keep content-only packets (they are
       not positions and the server ignores them). */
    int dropped = 0;
    for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
      if (!payload.contains(key) || !payload[key].is_array()) continue;
      json kept = json::array();
      for (auto &u : payload[key]) {
        const bool hasRows = u.is_object() && u.contains("rows") &&
                             u["rows"].is_array() && !u["rows"].empty();
        if (hasRows) {
          dropped += (int)u["rows"].size();
          continue;
        }
        kept.push_back(u);
      }
      payload[key] = std::move(kept);
    }
    std::cerr << "[io-matrix] budget-none n_ctx_slot=" << nCtxLabel
              << " slotCtxTokens=" << plan.slotCtxTokens
              << " prompt_tokens_est=" << plan.promptTokens
              << " genReserve=" << plan.genReserve << " rowsBudget=0"
              << " rowsBudgetDropped=" << dropped
              << " dropped_rows=" << dropped << " action=drop-do-not-send"
              << std::endl;
    /* v10.2 UI status: a dispatch that carried rows but had no budget. */
    phoenix::ui_status::recordUnitPipeline(0, static_cast<std::size_t>(dropped),
                                           0, 0, 0, 0,
                                           static_cast<std::size_t>(dropped));
    return 0;
  }
  int budget = std::min(plan.rowsBudget, 256);
  /* Counted per packet below (plan.rowsBudgetDropped is the same total in the
     plan log; do not start from it or the counter double-counts). */
  int rowsBudgetDropped = 0;

  int used = 0;
  int projectedRows = 0;
  int widthDropped = 0;
  int packetsIn = 0;
  int rowsIn = 0;
  int lastDimSeen = 0;
  for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
    if (!payload.contains(key) || !payload[key].is_array()) continue;
    json kept = json::array();
    for (auto &u : payload[key]) {
      if (!u.is_object() || !u.contains("rows") || !u["rows"].is_array() ||
          u["rows"].empty()) {
        kept.push_back(u);
        continue;
      }
      auto rows = inference::jsonToUnitRows(u["rows"]);
      if (rows.empty()) continue;
      const std::size_t dim = rows.front().size();
      ++packetsIn;
      rowsIn += (int)rows.size();
      lastDimSeen = (int)dim;
      const auto action = inference::unitWidthAction(
          dim, (std::size_t)nEmbd, sendOther, projReady);
      if (action == inference::UnitWidthAction::Drop) {
        widthDropped += (int)rows.size();
        std::cerr << "[io-matrix] width-none dim=" << dim
                  << " rows=" << rows.size() << " send128="
                  << (sendOther ? "true" : "false")
                  << " projector=" << (projReady ? "ready" : "missing")
                  << " action=drop" << std::endl;
        continue;
      }
      const auto &proj = unitProjectorCached();
      std::vector<std::vector<float>> sendRows;
      int k = 0;
      if (action == inference::UnitWidthAction::Keep) {
        sendRows = std::move(rows);
        k = std::min(kNembd, (int)sendRows.size());
      } else {
        sendRows.reserve(rows.size());
        for (const auto &r : rows) {
          auto y = inference::applyUnitProjector(proj, r);
          if ((int)y.size() == nEmbd) sendRows.push_back(std::move(y));
        }
        projectedRows += (int)sendRows.size();
        k = std::min(kOther, (int)sendRows.size());
      }
      if (k <= 0) continue; /* nothing usable in this packet */
      const int desiredK = k;
      k = std::min(k, budget - used);
      if (k <= 0) {
        rowsBudgetDropped += desiredK;
        std::cerr << "[io-matrix] budget-exhausted budget=" << budget
                  << " used=" << used << " desired_k=" << desiredK
                  << " rowsBudgetDropped=" << rowsBudgetDropped
                  << " action=stop-pooling" << std::endl;
        break;
      }
      if (k < desiredK) rowsBudgetDropped += desiredK - k;
      /* Dedup near-identical rows before they consume positions. */
      const std::size_t beforeDedup = sendRows.size();
      const std::size_t droppedDup = inference::dedupUnitRows(
          sendRows, static_cast<float>(dedupCos));
      if (droppedDup > 0)
        std::cerr << "[io-matrix] dedup before=" << beforeDedup
                  << " after=" << sendRows.size()
                  << " cos=" << dedupCos << std::endl;
      k = std::min(k, (int)sendRows.size());
      if (k <= 0) continue;
      auto pooled = poolMode == "gist"
                        ? inference::poolUnitRowsWithGist(sendRows,
                                                          (std::size_t)k)
                        : inference::poolUnitRowsToSoftPositions(
                              sendRows, (std::size_t)k);
      if (pooled.empty()) continue;
      /* Row-norm calibration: match the serving model's token-embedding norm. */
      const double rawNorm = inference::meanUnitRowNorm(pooled);
      const std::size_t normScaled = inference::scaleUnitRowsToNorm(
          pooled, static_cast<float>(rowNormTarget));
      const double scaledNorm = inference::meanUnitRowNorm(pooled);
      std::cerr << "[io-matrix] row-norm raw=" << rawNorm
                << " target=" << rowNormTarget << " scaled=" << scaledNorm
                << " positions=" << pooled.size()
                << " scaled_count=" << normScaled << std::endl;
      /* Producer diversity gates (non-destructive): measure the packet that
         would be attached, count the shortfall, reduce K to the number of
         independent rows.  The request still runs; a genuinely rank-1 packet
         becomes the gist row alone instead of K copies. */
      if (rowsEnvBool("AI_ROWS_GATE_ENABLED", true) && pooled.size() >= 2) {
        inference::RowsDiversityConfig gateCfg;
        gateCfg.k = static_cast<int>(pooled.size());
        gateCfg.rowNormTarget = rowNormTarget;
        gateCfg.normTol = rowsEnvDouble("AI_ROWS_GATE_NORM_TOL", 0.10);
        gateCfg.maxPairCos =
            rowsEnvDouble("AI_ROWS_GATE_MAX_PAIR_COS", 0.90);
        gateCfg.minVocabIds = rowsEnvInt("AI_ROWS_GATE_MIN_VOCAB_IDS", 3);
        const auto &voc = unitVocabCached(nEmbd);
        const auto div = inference::measureRowsDiversity(
            pooled, gateCfg, voc.ready ? &voc.rows : nullptr,
            voc.ready ? &voc.ids : nullptr);
        if (!div.ok()) {
          phoenix::ui_status::recordRowsDiversityShortfall();
          const int kBefore = static_cast<int>(pooled.size());
          const int kAfter = inference::reducedKForDiversity(div, kBefore);
          std::cerr << "[io-matrix] rows-diversity shortfall k=" << kBefore
                    << " rows=" << div.rows << " distinct=" << div.distinctRows
                    << " pr=" << div.pr << " max_cos=" << div.maxPairCos
                    << " mean_cos=" << div.meanPairCos
                    << " ids=" << div.distinctVocabIds
                    << " vocab_checked=" << (div.vocabChecked ? 1 : 0)
                    << " gates=" << inference::joinRowsGateNames(div.shortfall)
                    << " action=reduce-k from=" << kBefore << " to=" << kAfter
                    << " rowsDiversityShortfall=1" << std::endl;
          if (kAfter < kBefore) {
            auto reduced =
                poolMode == "gist"
                    ? inference::poolUnitRowsWithGist(sendRows,
                                                      (std::size_t)kAfter)
                    : inference::poolUnitRowsToSoftPositions(
                          sendRows, (std::size_t)kAfter);
            if (!reduced.empty()) {
              inference::scaleUnitRowsToNorm(reduced,
                                             static_cast<float>(rowNormTarget));
              pooled.swap(reduced);
            }
          }
        }
      }
      u["rows"] = inference::unitRowsToJson(pooled);
      u["softPositions"] = (int)pooled.size();
      if (action == inference::UnitWidthAction::Project) {
        u["projected"] = true;
        u["srcDim"] = (int)dim;
      }
      kept.push_back(std::move(u));
      used += (int)pooled.size();
      std::cerr << "[io-matrix] pool mode=" << poolMode << " k=" << k
                << " emitted=" << pooled.size()
                << " rows_in=" << sendRows.size()
                << " placement=" << placement << std::endl;
    }
    payload[key] = std::move(kept);
  }
  if (used > 0) {
    payload["unit_soft_positions"] = used;
    /* Requested placement.  The patched /phx/generate honours "tip" /
       "append_before_tip" by moving rows AFTER the text and BEFORE a repeated
       text tip; "instruction_head" keeps the legacy prepend order. */
    payload["unit_position"] = placement;
  } else {
    payload.erase("unit_position");
  }
  std::cerr << "[io-matrix] unit-soft sent=" << used
            << " projected_rows=" << projectedRows
            << " width_dropped=" << widthDropped << " budget=" << budget
            << " rowsBudget=" << plan.rowsBudget
            << " rowsBudgetDropped=" << rowsBudgetDropped
            << " placement=" << placement
            << " row_norm_target=" << rowNormTarget << std::endl;
  /* v10.2 UI status: what the row channel actually dispatched on this call. */
  phoenix::ui_status::recordUnitPipeline(
      static_cast<std::size_t>(packetsIn), static_cast<std::size_t>(rowsIn),
      static_cast<std::size_t>(used), static_cast<std::size_t>(widthDropped),
      static_cast<std::size_t>(lastDimSeen), 0,
      static_cast<std::size_t>(rowsBudgetDropped));
  return used;
}

// Unified unit iteration: I/O enc -> memory/gnn UQ -> infer -> I/O dec.
json unitIterationPipeline(const std::string &host, int port,
                           const std::string &formattedPrompt,
                           int effectiveMaxTokens, int timeoutMs,
                           const json &inferenceOptions) {
  json out;
  std::string error;
  /* How many soft positions the payload actually carried.  Declared outside
     the try so every return path (including the catch) reports it: the caller
     must be able to tell "rows were prepared but not delivered" apart from a
     text-only failure (row-loss path §2.3 #1). */
  int positionsSent = 0;
  try {
    const auto pipeCfg = inference::pipelineConfigFromJson(inferenceOptions);
    // Encode on the server inside /phx/generate.  Shipping prompt hidden
    // (n_tokens * n_embd floats) over HTTP corrupts long mission prompts.
    double temperature = 0.0;
    double topP = 0.9;
    if (inferenceOptions.is_object()) {
      if (inferenceOptions.contains("temperature") &&
          inferenceOptions["temperature"].is_number())
        temperature = inferenceOptions["temperature"].get<double>();
      if (inferenceOptions.contains("top_p") && inferenceOptions["top_p"].is_number())
        topP = inferenceOptions["top_p"].get<double>();
    }

    /* units-empty guard (window-5 defect): with io.matrix.unitPosition=tip the
       vendored /phx/generate merges [text, rows, repeated_text_tip]; for real
       media rows the 8B's first-token argmax is <|eot_id|>, so the call returns
       ok=true with empty text and the caller falls back to /completion (the
       units are silently lost and context_units_used is never logged).  Retry
       the same request with a short text cue appended: the repeated tip then
       repeats the cue token instead of the document tail, which restores a
       normal continuation.  The final attempt falls back to the legacy
       instruction_head merge (always non-empty in the isolated bisect). */
    /* Env-only flags on purpose: the guard must not add new config dot paths
       (production config/phoenix.json is untouched and the dot-path validator
       stays clean).  Defaults are safe: retry on, newline cue, 2 cue attempts,
       then the legacy instruction_head merge. */
    auto envFlag = [](const char *name, bool fallback) {
      const char *v = std::getenv(name);
      if (!v || !*v) return fallback;
      const std::string s(v);
      if (s == "0" || s == "false" || s == "no" || s == "off") return false;
      if (s == "1" || s == "true" || s == "yes" || s == "on") return true;
      return fallback;
    };
    const bool emptyRetry = envFlag("AI_UNITS_EMPTY_RETRY", true);
    const char *cueEnv = std::getenv("AI_UNITS_EMPTY_CUE");
    const std::string emptyCue =
        (cueEnv && *cueEnv) ? std::string(cueEnv) : std::string("\n");
    int emptyRetryMax = 2;
    if (const char *mx = std::getenv("AI_UNITS_EMPTY_RETRY_MAX"); mx && *mx) {
      try {
        emptyRetryMax = std::stoi(mx);
      } catch (...) {
        emptyRetryMax = 2;
      }
    }
    if (emptyRetryMax < 0) emptyRetryMax = 0;
    if (emptyRetryMax > 4) emptyRetryMax = 4;
    const bool emptyPrependFallback =
        envFlag("AI_UNITS_EMPTY_PREPEND_FALLBACK", true);
    /* Root cause (isolated bisect, build/tmp/tipfix_20261123/bisect2.json):
       "tip" repeats the LAST prompt hidden row as the generation tip.  The
       production prompt ends with a terminal "." (raw_0003), so after the unit
       rows the model sees that sentence-final hidden state again and its first
       sampled token is <|eot_id|> (server stop list contains only EOS; the
       response has context_units_used>0 but text="").  The gateway treats that
       as failure and falls back to /completion.  Appending ONE short cue token
       to the prompt (a newline by default) changes the repeated tip row from
       sentence-final to a continuation state, so the first token is text again.
       This is applied to the FIRST attempt for unit-bearing tip requests (the
       failure is deterministic, so a failed probe call only wastes prefill);
       the retry/prepend guard below remains as the fallback.  No cue is ever
       added when positionsSent==0 or placement!=tip, so text-only and prepend
       payloads are byte-identical to baseline. */
    const bool tipCue = envFlag("AI_UNITS_TIP_CUE", true);
    const char *tipCueEnv = std::getenv("AI_UNITS_TIP_CUE_TEXT");
    const std::string tipCueText =
        (tipCueEnv && *tipCueEnv) ? std::string(tipCueEnv) : emptyCue;

    /* A1 delivery gate state: how many soft positions the prepared payload
       actually carried.  Kept across retries (last build wins). */
    std::string placementRequested = "instruction_head";
    auto buildPayload = [&](const std::string &feedbackMode,
                            const std::string &promptExtra = std::string(),
                            const std::string &placementOverride =
                                std::string(),
                            bool logCfg = true) {
      json payload = {{"content", formattedPrompt + promptExtra},
                      {"max_tokens",
                       std::max(minPredictTokens(), effectiveMaxTokens)},
                      {"temperature", temperature},
                      {"top_p", topP},
                      {"decode_text", true},
                      {"return_hidden", false},
                      {"loop_mode", pipeCfg.loopMode.empty() ? "unit"
                                                             : pipeCfg.loopMode},
                      {"feedback_mode", feedbackMode}};
      applyGenerateInferenceOptions(payload, host, port, timeoutMs,
                                    inferenceOptions);
      payload["loop_mode"] = "unit";
      if (logCfg) {
        const int ngramSent = payload.value("ngram_merge", 1);
        const bool pack = payload.value("pack_prompt", false);
        const int groupN = payload.value("group_n", ngramSent);
        const int npar = payload.value("n_parallel", 1);
        const std::string pmode =
            payload.value("parallel_mode", std::string());
        const bool spec = payload.value("speculative", false);
        std::cerr << "[llama] pack_prompt=" << (pack ? "true" : "false")
                  << " group_n=" << groupN
                  << " n_parallel=" << npar
                  << " parallel_mode=" << pmode
                  << " speculative=" << (spec ? 1 : 0)
                  << " budget_ngram="
                  << phoenix::inference::causalBudgetNgram(pack, ngramSent)
                  << " ngram_merge=" << ngramSent
                  << " loop_mode=" << payload.value("loop_mode", std::string("unit"))
                  << " causal_chars=" << formattedPrompt.size() + promptExtra.size()
                  << " self_kernel="
                  << (formattedPrompt.find("[self-kernel]") == std::string::npos ? 0 : 1)
                  << std::endl;
      }
      payload.erase("prefix_hidden");
      payload.erase("memory_units");
      /* v10.2: unit rows are a tokenizer-like stream; pool them to soft
         positions that fit this slot (682 tokens on the 8B --parallel 3
         server) before the payload leaves the process. */
      if (jsonUnitsPresent(payload)) {
        const int unitPos = poolPayloadUnitRows(
            host, port, payload,
            (int)(formattedPrompt.size() + promptExtra.size()),
            (int)payload.value("max_tokens", effectiveMaxTokens),
            placementOverride);
        positionsSent = unitPos;
        placementRequested =
            payload.value("unit_position", std::string("instruction_head"));
        std::cerr << "[io-decomp] unit_soft_positions=" << unitPos
                  << " placement=" << placementRequested
                  << " prompt_chars="
                  << formattedPrompt.size() + promptExtra.size() << std::endl;
      } else {
        positionsSent = 0;
      }
      /* Module-off must not erase rows that actually survived pooling: with
         positionsSent>0 the row-bearing packets ARE the request (row-loss path
         §2.3 #4).  Content-only packets may still be erased. */
      if (!pipeCfg.memoryEnabled) {
        payload.erase("context_content");
        if (positionsSent == 0) payload.erase("context_units");
      }
      if (!pipeCfg.gnnEnabled) {
        payload.erase("gnn_content");
        if (positionsSent == 0) payload.erase("gnn_units");
      }
      return payload;
    };

    auto isEmptyText = [](const json &a) {
      return !a.value("ok", false) &&
             a.value("error", std::string()).find("empty text") !=
                 std::string::npos;
    };
    std::string unitsRetry;
    bool tipCueApplied = false;
    json attempt;
    {
      /* Build once without the cue to learn the effective placement without
         touching the request that is actually sent (the probe payload is
         discarded; only its pooling result is inspected). */
      json firstPayload = buildPayload(pipeCfg.feedbackMode, std::string(),
                                       std::string(), false);
      if (tipCue && !tipCueText.empty() && positionsSent > 0 &&
          placementRequested == "tip") {
        attempt = runPhxGenerate(
            host, port, buildPayload(pipeCfg.feedbackMode, tipCueText),
            timeoutMs, error);
        tipCueApplied = true;
        unitsRetry = "tip-cue";
        std::cerr << "[io-matrix] units-tip-cue chars=" << tipCueText.size()
                  << " sent=" << positionsSent << " placement=tip ok="
                  << (attempt.value("ok", false) ? "true" : "false")
                  << std::endl;
      } else {
        attempt = runPhxGenerate(host, port, firstPayload, timeoutMs, error);
      }
    }
    if (isEmptyText(attempt) && emptyRetry && positionsSent > 0 &&
        placementRequested == "tip") {
      for (int r = 1; r <= emptyRetryMax && isEmptyText(attempt); ++r) {
        attempt = runPhxGenerate(
            host, port, buildPayload(pipeCfg.feedbackMode, emptyCue),
            timeoutMs, error);
        unitsRetry = tipCueApplied ? "tip-cue-retry" : "cue";
        std::cerr << "[io-matrix] units-empty-retry attempt=" << r
                  << "/" << emptyRetryMax << " cue_chars=" << emptyCue.size()
                  << " sent=" << positionsSent << " placement="
                  << placementRequested << " ok="
                  << (attempt.value("ok", false) ? "true" : "false")
                  << std::endl;
      }
      if (isEmptyText(attempt) && emptyPrependFallback) {
        attempt = runPhxGenerate(
            host, port,
            buildPayload(pipeCfg.feedbackMode, std::string(),
                         "instruction_head"),
            timeoutMs, error);
        unitsRetry = "prepend";
        std::cerr << "[io-matrix] units-empty-retry attempt=prepend sent="
                  << positionsSent << " placement=" << placementRequested
                  << " ok="
                  << (attempt.value("ok", false) ? "true" : "false")
                  << std::endl;
      }
      std::cerr << "[io-matrix] units-empty-guard used=" << unitsRetry
                << " final_ok="
                << (attempt.value("ok", false) ? "true" : "false")
                << " final_placement=" << placementRequested << std::endl;
    }
    if (!attempt.value("ok", false) && !isEmptyText(attempt) &&
        pipeCfg.autoFeedbackFallback && pipeCfg.feedbackMode != "dec_enc") {
      attempt = runPhxGenerate(host, port, buildPayload("dec_enc"), timeoutMs,
                               error);
      if (attempt.value("ok", false))
        attempt["feedbackFallback"] = "dec_enc";
    }
    if (!attempt.value("ok", false)) {
      out["ok"] = false;
      out["error"] = attempt.value("error", error);
      out["positionsSent"] = positionsSent;
      if (!unitsRetry.empty()) out["unitsRetry"] = unitsRetry;
      if (tipCueApplied) out["unitsTipCue"] = true;
      return out;
    }
    out["ok"] = true;
    out["reply"] = attempt.value("reply", std::string());
    out["positionsSent"] = positionsSent;
    if (!unitsRetry.empty()) out["unitsRetry"] = unitsRetry;
    if (tipCueApplied) out["unitsTipCue"] = true;
    if (attempt.contains("feedbackFallback"))
      out["feedbackFallback"] = attempt["feedbackFallback"];
    /* v10.2: server-side proof that unit rows were consumed as positions.
       runPhxGenerate keeps the full server JSON under "raw". */
    const json &raw = attempt.contains("raw") ? attempt["raw"] : attempt;
    const int unitsUsed =
        raw.contains("context_units_used") &&
                raw["context_units_used"].is_number_integer()
            ? raw["context_units_used"].get<int>()
            : -1; /* missing proof: treated as "did not reach the model" */
    const int unitsSkipped =
        raw.contains("context_units_skipped") &&
                raw["context_units_skipped"].is_number_integer()
            ? raw["context_units_skipped"].get<int>()
            : -1;
    if (raw.contains("context_units_used")) {
      out["context_units_used"] = raw["context_units_used"];
      if (raw.contains("context_units_skipped"))
        out["context_units_skipped"] = raw["context_units_skipped"];
      std::cerr << "[io-decomp] context_units_used="
                << raw.value("context_units_used", 0)
                << " skipped="
                << raw.value("context_units_skipped", 0) << std::endl;
    }
    /* A1 hard delivery gate: a tick that prepared soft positions but whose
       response proves the model consumed none did NOT test "rows".  With
       io.matrix.requireDelivery=true it fails loudly; otherwise it always
       logs a counter line so no A/B can silently be a no-rows run. */
    const bool requireDelivery = phoenix::resolveConfig<bool>(
        "io.matrix.requireDelivery", false, "AI_IO_MATRIX_REQUIRE_DELIVERY");
    const auto gate =
        inference::unitDeliveryGate(requireDelivery, positionsSent, unitsUsed);
    static std::atomic<long> deliveryMisses{0};
    const std::string placementEffective =
        raw.value("unit_position", std::string("unknown"));
    const int tipRepeated = raw.value("unit_tip_repeated", 0);
    std::cerr << "[io-matrix] delivery sent=" << positionsSent
              << " used=" << unitsUsed << " skipped=" << unitsSkipped
              << " require_delivery="
              << (requireDelivery ? "true" : "false")
              << " placement=" << placementRequested
              << " effective=" << placementEffective
              << " tip_repeated=" << tipRepeated << std::endl;
    if (positionsSent > 0 && placementRequested == "tip" &&
        placementEffective != "tip") {
      /* Old server: the field is ignored, rows were prepended.  Make the
         silent fallback visible in the per-request line. */
      std::cerr << "[io-matrix] placement-mismatch requested=tip effective="
                << placementEffective
                << " action=server-did-not-honour-tip" << std::endl;
    }
    if (gate != inference::UnitDeliveryGate::Off) {
      const long misses = deliveryMisses.fetch_add(1) + 1;
      std::cerr << "[io-matrix] delivery-gate "
                << (gate == inference::UnitDeliveryGate::Fail ? "FAIL"
                                                              : "miss")
                << " sent=" << positionsSent << " used=" << unitsUsed
                << " misses_total=" << misses << " scope=unit-pipeline"
                << std::endl;
    }
    if (gate == inference::UnitDeliveryGate::Fail) {
      out["ok"] = false;
      out["error"] = "unit-delivery-gate: sent=" +
                     std::to_string(positionsSent) +
                     " used=" + std::to_string(unitsUsed);
      out["context_units_used"] = unitsUsed;
      out["positionsSent"] = positionsSent;
      return out;
    }
    return out;
  } catch (const std::exception &e) {
    out["ok"] = false;
    out["error"] = std::string("unit pipeline exception: ") + e.what();
    out["positionsSent"] = positionsSent;
    return out;
  } catch (...) {
    out["ok"] = false;
    out["error"] = "unit pipeline unknown error";
    out["positionsSent"] = positionsSent;
    return out;
  }
}

std::string trimWsCopy(std::string s) {
  size_t a = 0;
  while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
  size_t b = s.size();
  while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
  return s.substr(a, b - a);
}

/* Raw completion prefix. No ChatML, no system/user/assistant roles.
   One agent cannot be two people; autonomy is a single text stream. */
std::string assembleCausalText(const std::string &prefix,
                               const std::string &body) {
  const std::string a = trimWsCopy(prefix);
  const std::string b = trimWsCopy(body);
  if (a.empty()) return b;
  if (b.empty()) return a;
  if (b.size() >= a.size() && b.compare(0, a.size(), a) == 0) return b;
  std::string out = a;
  if (out.back() != '\n') out.push_back('\n');
  out += b;
  return out;
}

json hiddenStatePipeline(const std::string &host, int port,
                          const std::string &text,
                          const std::string &graphContext, int effectiveMaxTokens,
                          int timeoutMs, const json &inferenceOptions) {
  json out;
  std::string error;
  const auto deadline = std::chrono::steady_clock::now() +
                        std::chrono::milliseconds(std::max(1000, timeoutMs));
  auto remainMs = [&]() -> int {
    return static_cast<int>(
        std::chrono::duration_cast<std::chrono::milliseconds>(
            deadline - std::chrono::steady_clock::now())
            .count());
  };
  try {
    if (remainMs() < 200) {
      out["ok"] = false;
      out["error"] = "generate-timeout";
      return out;
    }
    const std::string cleanCtx = cleanGraphContextForSystem(graphContext, text);
    std::string formattedPrompt =
        assembleCausalText(cleanCtx, text);
    std::string resume;
    if (inferenceOptions.is_object() &&
        inferenceOptions.contains("resume_suffix") &&
        inferenceOptions["resume_suffix"].is_string())
      resume = inferenceOptions["resume_suffix"].get<std::string>();
    /* Causal text is the recent window (working brief and/or draft).
       RAG units only enhance. A newline is last-resort I/O when the
       server rejects 0 tokens — it is not a substitute for context. */
    json genOpts =
        inferenceOptions.is_object() ? inferenceOptions : json::object();
    const bool haveUnits =
        (genOpts.contains("context_units") &&
         genOpts["context_units"].is_array() &&
         !genOpts["context_units"].empty()) ||
        (genOpts.contains("gnn_units") && genOpts["gnn_units"].is_array() &&
         !genOpts["gnn_units"].empty());
    if (formattedPrompt.empty()) {
      if (!resume.empty() || haveUnits)
        formattedPrompt = "\n";
      else {
        out["ok"] = false;
        out["error"] = "empty causal text";
        return out;
      }
    }
    /* The running server binary does not read resume_suffix. The draft
       tail has to be the end of the causal text, or every tick repeats
       the same completion of the goal and never sees its own function. */
    if (!resume.empty()) {
      const std::string r = trimWsCopy(resume);
      const std::string p = trimWsCopy(formattedPrompt);
      const bool already =
          !r.empty() && p.size() >= r.size() &&
          p.compare(p.size() - r.size(), r.size(), r) == 0;
      if (!r.empty() && !already)
        formattedPrompt = assembleCausalText(formattedPrompt, r);
      genOpts.erase("resume_suffix");
    }

    /* v10.1 fix 2 (context starvation): the only authoritative prompt budget
       is the server's real per-slot context.  The old default was 3584 tokens
       while the live 8B server (--ctx-size 2048 --parallel 3) reports
       n_ctx = 682 per slot: a 5.2x mismatch that let the client "fit" a prompt
       to a size the server could never hold, so the tail was cut server-side
       with no client-side statistic.  ctxTokenBudget from the gateway is a
       request, never an override of the physical slot.
       v10.1 rows fix: query /props for the real n_ctx and fit the prompt to
       min(real, configured) - the same limit the rows budget uses - so a
       larger configured slot can no longer make the server reject rows. */
    const int configuredSlotTokens = std::max(
        64, phoenix::resolveConfig<int>("main.inference.slotCtxTokens", 682,
                                        "AI_SLOT_CTX_TOKENS"));
    const int probedSlotTokens = probeServerSlotCtx(host, port);
    const int slotTokens =
        std::max(64, probedSlotTokens > 0
                         ? std::min(configuredSlotTokens, probedSlotTokens)
                         : configuredSlotTokens);
    int ctxBudget = slotTokens;
    if (inferenceOptions.is_object() &&
        inferenceOptions.contains("ctxTokenBudget") &&
        inferenceOptions["ctxTokenBudget"].is_number_integer())
      ctxBudget = inferenceOptions["ctxTokenBudget"].get<int>();
    ctxBudget = std::max(64, std::min(ctxBudget, slotTokens));
    const bool packOn = genOpts.value("pack_prompt", false);
    const int ngramCfg = genOpts.value("ngram_merge", 2);
    const int ngramFit = phoenix::inference::causalBudgetNgram(packOn, ngramCfg);
    /* v10.2: reserve the pooled unit soft positions in the prompt budget. */
    const int unitPositions = estimateUnitSoftPositions(genOpts);
    const auto promptBudget = phoenix::context::slotPromptBudget(
        ctxBudget, effectiveMaxTokens + 64 + unitPositions, 0, ngramFit);
    bool ctxTruncated = false;
    int ctxBudgetTokens = promptBudget.promptTokens;
    const size_t promptCharsBefore = formattedPrompt.size();
    /* Short asks fit in ctx; an extra /tokenize (or worse /phx/enc)
       on --parallel 1 races the generate we are about to run. */
    const bool needsFit =
        formattedPrompt.size() > 2048 ||
        static_cast<int>(formattedPrompt.size()) > promptBudget.promptChars;
    if (needsFit) {
      const int fitMs = std::min(1500, std::max(0, remainMs()));
      if (fitMs < 200) {
        out["ok"] = false;
        out["error"] = "generate-timeout";
        return out;
      }
      formattedPrompt = fitPromptToTokenBudget(
          host, port, std::move(formattedPrompt), ctxBudget,
          effectiveMaxTokens + 64 + unitPositions, fitMs, ngramFit,
          promptBudget.promptTokens, &ctxTruncated, &ctxBudgetTokens);
      if (ctxTruncated) {
        /* Explicit truncation statistic: sent chars, token budget, physical
           slot and the size the prompt would have had.  No silent drop. */
        std::cerr << "[llama] ctx-truncated sent=" << formattedPrompt.size()
                  << " budget=" << ctxBudgetTokens
                  << " slot=" << slotTokens
                  << " orig=" << promptCharsBefore
                  << " gen_reserve="
                  << (effectiveMaxTokens + 64 + unitPositions)
                  << " ngram=" << ngramFit << std::endl;
      }
    } else {
      (void)ctxBudget;
      (void)ngramFit;
    }

    if (phoenix::inference::shutdownRequested()) {
      out["ok"] = false;
      out["error"] = "aborted";
      return out;
    }
    const bool useNative = genOpts.value("useNativeCompletion", false);
    const bool unitPipeline = genOpts.value("unitPipeline", true);

    auto isAbortErr = [](const json &r) {
      const std::string err = r.value("error", std::string());
      return phoenix::inference::shutdownRequested() ||
             err.find("aborted") != std::string::npos;
    };
    const int genMs = std::max(0, remainMs());
    if (genMs < 200) {
      out["ok"] = false;
      out["error"] = "generate-timeout";
      return out;
    }
    if (unitPipeline) {
      json unit = unitIterationPipeline(host, port, formattedPrompt,
                                        effectiveMaxTokens, genMs,
                                        genOpts);
      unit["ctxSentChars"] = static_cast<int>(formattedPrompt.size());
      unit["ctxBudgetTokens"] = ctxBudgetTokens;
      unit["ctxSlotTokens"] = slotTokens;
      unit["ctxTruncated"] = ctxTruncated;
      if (unit.value("ok", false) &&
          !unit.value("reply", std::string()).empty())
        return unit;
      const std::string unitErr = unit.value("error", std::string());
      int rowsSent = unit.value("positionsSent", 0);
      /* v10.1 FAIL CLOSED (row-loss path §2.3 #1): a rows-bearing request may
         never fall through to /completion - the text endpoint cannot consume
         rows, so the answer would silently be a no-rows run.  Retry the unit
         path once for transient errors; otherwise return the unit path's
         error.  `rowsDroppedOnFallback` counts the rows that did not reach the
         model. */
      if (rowsSent > 0) {
        const bool retryEnabled = rowsEnvBool("AI_ROWS_FAIL_RETRY", true);
        const auto policy = inference::rowsFailurePolicy(
            rowsSent, isAbortErr(unit), unitErr, retryEnabled);
        if (policy.retry && remainMs() >= 1000) {
          const int retryMs = std::max(0, remainMs());
          std::cerr << "[io-matrix] rows-unit-retry sent=" << rowsSent
                    << " err="
                    << (unitErr.empty() ? std::string("empty reply") : unitErr)
                    << " action=retry-unit-path" << std::endl;
          json retry = unitIterationPipeline(host, port, formattedPrompt,
                                             effectiveMaxTokens, retryMs,
                                             genOpts);
          retry["ctxSentChars"] = static_cast<int>(formattedPrompt.size());
          retry["ctxBudgetTokens"] = ctxBudgetTokens;
          retry["ctxSlotTokens"] = slotTokens;
          retry["ctxTruncated"] = ctxTruncated;
          if (retry.value("ok", false) &&
              !retry.value("reply", std::string()).empty()) {
            std::cerr << "[io-matrix] rows-unit-retry sent=" << rowsSent
                      << " ok=true action=unit-path-recovered" << std::endl;
            return retry;
          }
          const int retrySent = retry.value("positionsSent", rowsSent);
          if (retrySent > rowsSent) rowsSent = retrySent;
          std::cerr << "[io-matrix] rows-unit-retry sent=" << rowsSent
                    << " ok=false action=fail-closed" << std::endl;
        }
        std::cerr << "[io-matrix] rows-drop reason=unit-path-failed sent="
                  << rowsSent << " rowsDroppedOnFallback=" << rowsSent
                  << " err="
                  << (unitErr.empty() ? std::string("empty reply") : unitErr)
                  << " action=fail-closed-no-text-answer" << std::endl;
        phoenix::ui_status::recordRowsFallbackDropped(
            static_cast<std::size_t>(rowsSent));
        out["ok"] = false;
        out["error"] = "unit-path-failed: context_units sent=" +
                       std::to_string(rowsSent) +
                       " but not delivered: " +
                       (unitErr.empty() ? std::string("empty reply") : unitErr);
        out["positionsSent"] = rowsSent;
        out["rowsDroppedOnFallback"] = rowsSent;
        out["rowsFailClosed"] = true;
        return out;
      }
      /* No rows were prepared: the text heal path is still allowed for the
         deterministic errors / abort, exactly as before. */
      if (isAbortErr(unit) || isUnsafeGenerateFallback(unitErr)) {
        if (!isAbortErr(unit))
          std::cerr << "[io-matrix] fallback-blocked reason="
                    << (unitErr.empty() ? std::string("empty reply") : unitErr)
                    << std::endl;
        out["ok"] = false;
        out["error"] = isAbortErr(unit) ? std::string("aborted")
                                        : (unitErr.empty() ? "phx/generate failed"
                                                           : unitErr);
        return out;
      }
      std::cerr << "[llama] unit /phx/generate failed; falling back to "
                   "/completion: "
                << (unitErr.empty() ? std::string("empty reply") : unitErr)
                << std::endl;
    }
    if (phoenix::inference::shutdownRequested()) {
      out["ok"] = false;
      out["error"] = "aborted";
      return out;
    }
    const int restMs = std::max(0, remainMs());
    if (restMs < 200) {
      out["ok"] = false;
      out["error"] = "generate-timeout";
      return out;
    }
    if (useNative || unitPipeline) {
      json native = textCompletionFallback(host, port, formattedPrompt,
                                           effectiveMaxTokens, restMs,
                                           genOpts);
      const std::string nativeErr = native.value("error", std::string());
      if (!native.value("ok", false) &&
          nativeErr.find("status 0") != std::string::npos &&
          remainMs() >= 200) {
        native = textCompletionFallback(host, port, formattedPrompt,
                                        effectiveMaxTokens, remainMs(),
                                        genOpts);
      }
      if (native.value("ok", false)) {
        native["ctxSentChars"] = static_cast<int>(formattedPrompt.size());
        native["ctxBudgetTokens"] = ctxBudgetTokens;
        native["ctxSlotTokens"] = slotTokens;
        native["ctxTruncated"] = ctxTruncated;
        return native;
      }
      if (isAbortErr(native)) {
        out["ok"] = false;
        out["error"] = "aborted";
        return out;
      }
      if (useNative) {
        out["ok"] = false;
        out["error"] =
            "completion: " + native.value("error", std::string("failed"));
        return out;
      }
    }

    double temperature = 0.0;
    double topP = 0.9;
    if (inferenceOptions.is_object()) {
      if (inferenceOptions.contains("temperature") &&
          inferenceOptions["temperature"].is_number())
        temperature = inferenceOptions["temperature"].get<double>();
      if (inferenceOptions.contains("top_p") && inferenceOptions["top_p"].is_number())
        topP = inferenceOptions["top_p"].get<double>();
    }

    json generatePayload = {{"content", formattedPrompt},
                            {"max_tokens",
                             std::max(minPredictTokens(), effectiveMaxTokens)},
                            {"temperature", temperature},
                            {"top_p", topP},
                            {"decode_text", true},
                            {"loop_mode", "token"}};
    const int lastMs = std::max(0, remainMs());
    if (lastMs < 200) {
      out["ok"] = false;
      out["error"] = "generate-timeout";
      return out;
    }
    applyGenerateInferenceOptions(generatePayload, host, port, lastMs,
                                  genOpts);

    json genResp;
    if (!postJson(host, port, "/phx/generate", generatePayload, lastMs, genResp,
                  error)) {
      out["ok"] = false;
      out["error"] = "phx/generate: " + error;
      return out;
    }
    if (!genResp.is_object() || !genResp.contains("text") ||
        !genResp["text"].is_string()) {
      out["ok"] = false;
      out["error"] = "phx/generate: missing text in response";
      return out;
    }

    out["ok"] = true;
    out["reply"] = genResp["text"].get<std::string>();
    return out;
  } catch (const std::exception &e) {
    out["ok"] = false;
    out["error"] = std::string("exception: ") + e.what();
    return out;
  } catch (...) {
    out["ok"] = false;
    out["error"] = "unknown error";
    return out;
  }
}

}  // namespace

void cancelPhxGenerate(const std::string &baseUrl) {
  std::string host;
  int port = 8082;
  splitHostPort(baseUrl.empty() ? "http://127.0.0.1:8082" : baseUrl, host,
                port);
  std::thread([host, port]() {
    struct NotifyDone {
      ~NotifyDone() { phoenix::inference::notifyAbortFinished(); }
    } done;
    json resp;
    std::string err;
    /* Cancel the in-flight generate only. Do not /slots/0?action=release:
       report/stop used to release slot 0 after the last tick was already
       gone, and the next short ask inherited an empty/aborted slot. */
    postJson(host, port, "/phx/cancel", json::object(), 1500, resp, err, true);
  }).detach();
}

json llamaSplitChat(const std::string &baseUrl, int timeoutMs,
                     const std::string &model, const std::string &text,
                     const std::string &graphContext, int maxTokens,
                     const json &inferenceOptions) {
  json out;
  out["provider"] = "llamacpp";
  std::string selectedModel = model.empty() ? std::string("llamacpp") : model;
  out["model"] = selectedModel;
  out["reply"] = "";

  std::string host;
  int port = 8082;
  std::string endpoint = baseUrl.empty() ? "http://127.0.0.1:8082" : baseUrl;
  splitHostPort(endpoint, host, port);
  static std::once_flag cancelOnce;
  std::call_once(cancelOnce, [endpoint]() {
    phoenix::inference::setAbortNotify([]() {
      cancelPhxGenerate("http://127.0.0.1:8082");
    });
  });

  int effectiveMaxTokens = std::max(minPredictTokens(), maxTokens);
  if (inferenceOptions.is_object()) {
    if (inferenceOptions.contains("num_predict") &&
        inferenceOptions["num_predict"].is_number_integer())
      effectiveMaxTokens = std::max(
          minPredictTokens(), inferenceOptions["num_predict"].get<int>());
  }
  int callTimeoutMs = timeoutMs;
  if (inferenceOptions.is_object() &&
      inferenceOptions.contains("timeoutMs") &&
      inferenceOptions["timeoutMs"].is_number_integer()) {
    callTimeoutMs = std::max(1000, inferenceOptions["timeoutMs"].get<int>());
  }
  /* Short user ask (≤32 tokens) keeps the 90–120s cap. Mission /
     autonomy / deliberateMaxTokens≥64 / maxTokens>32 keep the caller
     budget. The old `lowPriority && maxTokens>256` missed default 256. */
  callTimeoutMs = resolveGenerateTimeoutMs(
      callTimeoutMs, effectiveMaxTokens,
      inferenceOptions.is_object() ? inferenceOptions : json::object());

  /* Prefix is the mission document head (system_content). Interactive
     chat keeps memory/CCM/GNN/self-kernel off the causal string. */
  json shortOpts = inferenceOptions.is_object() ? inferenceOptions
                                                : json::object();
  std::string ctxForPipeline =
      phoenix::inference::selectCausalPrefix(shortOpts, graphContext);
  std::cerr << "[llama] causal_prefix_chars=" << ctxForPipeline.size()
            << " skip_graph=" << (shortOpts.value("skipGraphContext", false) ? 1 : 0)
            << " low_priority=" << (shortOpts.value("lowPriority", false) ? 1 : 0)
            << std::endl;
  /* Short ask: do not ship cognition/GNN units or a long prefix.
     Board chat was returning empty text at the 90s cap; the same
     llama finishes the bare prompt in ~26s. */
  if (effectiveMaxTokens <= 32) {
    ctxForPipeline.clear();
    /* Row-loss path §2.3 #3: a short ask used to erase the unit rows even when
       the request carried them.  Keep row-bearing packets; only a text-only
       unit list is stripped. */
    if (!phoenix::inference::unitOptionsHaveRows(shortOpts)) {
      shortOpts.erase("context_units");
      shortOpts.erase("gnn_units");
    } else {
      std::cerr << "[io-matrix] short-ask rows-kept sent_pending=1 max_tokens="
                << effectiveMaxTokens << " action=no-erase" << std::endl;
    }
    shortOpts.erase("logit_bias");
    shortOpts.erase("system_content");
    shortOpts.erase("resume_suffix");
  }

  /* Do not POST /phx/enc as a reachability probe. On --parallel 1 it
     waits on phx_mutex behind an in-flight generate and ate 8s of the
     chat budget (board short-ask 32s = 8s probe + 20s generate). */

  json pipelineResult = hiddenStatePipeline(
      host, port, text, ctxForPipeline, effectiveMaxTokens, callTimeoutMs,
      shortOpts);
  if (pipelineResult.is_object() && pipelineResult.value("ok", false)) {
    out["ok"] = true;
    out["reply"] = pipelineResult.value("reply", std::string());
    if (pipelineResult.contains("feedbackFallback"))
      out["feedbackFallback"] = pipelineResult["feedbackFallback"];
    return out;
  }

  std::string pipelineError =
      pipelineResult.is_object() ? pipelineResult.value("error", std::string())
                                  : std::string("unit pipeline failed");
  out["ok"] = false;
  out["error"] = "split pipeline failed: " + pipelineError;
  /* Do not copy the error into reply. That made generate-timeout look
     like a 39-char model completion on August handlers. */
  out["reply"] = "";
  return out;
}

/* Text-only completion: same causal prompt as the split pipeline, posted to
   the stock /completion endpoint.  See the header for why the old
   `return chatWithLlamaCpp(...)` redirect was a slot-leaking recursion. */
json llamaTextChat(const std::string &baseUrl, int timeoutMs,
                   const std::string &model, const std::string &text,
                   const std::string &graphContext, int maxTokens,
                   const json &inferenceOptions) {
  json out;
  out["provider"] = "llamacpp";
  out["model"] = model.empty() ? std::string("llamacpp") : model;
  out["reply"] = "";

  std::string host;
  int port = 8082;
  splitHostPort(baseUrl.empty() ? std::string("http://127.0.0.1:8082") : baseUrl,
                host, port);

  json opts = inferenceOptions.is_object() ? inferenceOptions : json::object();
  /* A5 delivery instrument: the text path cannot consume context_units at
     all (only the row-oriented /phx path can).  Count the text-only units
     that are silently dropped here so an A5 run cannot mistake outline
     generation for outline consumption.  Observability only. */
  int contextUnitsTotal = 0;
  int contextUnitsTextOnly = 0;
  int contextUnitsRowBearing = 0;
  if (opts.contains("context_units") && opts["context_units"].is_array()) {
    for (const auto &u : opts["context_units"]) {
      if (!u.is_object())
        continue;
      ++contextUnitsTotal;
      const bool hasRows =
          u.contains("rows") && u["rows"].is_array() && !u["rows"].empty();
      if (hasRows)
        ++contextUnitsRowBearing;
      else
        ++contextUnitsTextOnly;
    }
  }
  const std::string deliveryScope =
      opts.contains("a5_delivery_scope") && opts["a5_delivery_scope"].is_string()
          ? opts["a5_delivery_scope"].get<std::string>()
          : std::string();
  int effectiveMaxTokens = std::max(minPredictTokens(), maxTokens);
  if (opts.contains("num_predict") && opts["num_predict"].is_number_integer())
    effectiveMaxTokens =
        std::max(minPredictTokens(), opts["num_predict"].get<int>());

  int callTimeoutMs = timeoutMs;
  if (opts.contains("timeoutMs") && opts["timeoutMs"].is_number_integer())
    callTimeoutMs = std::max(1000, opts["timeoutMs"].get<int>());
  callTimeoutMs = resolveGenerateTimeoutMs(callTimeoutMs, effectiveMaxTokens, opts);

  /* Interactive short asks keep memory/GNN units off the causal string,
     exactly like llamaSplitChat. */
  std::string ctx = phoenix::inference::selectCausalPrefix(opts, graphContext);
  if (effectiveMaxTokens <= 32) ctx.clear();

  const std::string cleanCtx = cleanGraphContextForSystem(ctx, text);
  std::string prompt = assembleCausalText(cleanCtx, text);
  if (opts.contains("resume_suffix") && opts["resume_suffix"].is_string()) {
    const std::string resume = opts["resume_suffix"].get<std::string>();
    if (!resume.empty()) prompt = assembleCausalText(prompt, resume);
  }
  const bool outlineMarkerInPrompt =
      prompt.find("[OUTLINE - stable key-meme skeleton from long-term memory]") !=
      std::string::npos;
  if (outlineMarkerInPrompt ||
      (std::getenv("AI_A5_DELIVERY_LOG") != nullptr && contextUnitsTotal > 0)) {
    std::cerr << "[a5-delivery] llamaTextChat context_units total="
              << contextUnitsTotal
              << " text_only_dropped=" << contextUnitsTextOnly
              << " row_bearing_dropped=" << contextUnitsRowBearing
              << " prompt_chars=" << prompt.size()
              << " outline_marker=" << (outlineMarkerInPrompt ? 1 : 0)
              << " delivery_scope="
              << (deliveryScope.empty() ? std::string("-") : deliveryScope)
              << std::endl;
  }
  if (prompt.empty()) {
    out["ok"] = false;
    out["error"] = "empty causal text";
    return out;
  }
  std::cerr << "[llama] text_path=completion prompt_chars=" << prompt.size()
            << " n_predict=" << effectiveMaxTokens
            << " timeout_ms=" << callTimeoutMs << std::endl;

  const json r = textCompletionFallback(host, port, prompt, effectiveMaxTokens,
                                        callTimeoutMs, opts);
  out["ok"] = r.value("ok", false);
  if (out["ok"].get<bool>())
    out["reply"] = r.value("reply", std::string());
  else
    out["error"] = r.value("error", std::string("completion failed"));
  return out;
}

}  // namespace v7
}  // namespace phoenix