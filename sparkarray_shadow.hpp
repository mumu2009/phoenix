// sparkarray_shadow.hpp
//
// P2 shadow-mode staging helper for the SparkArray top layer.
// NOT wired into production.  The staged /api/chat patch calls runShadow()
// only when spark.topLayer.mode == "shadow" (default "off"), and returns the
// primary reply unchanged.
//
// The shadow path is deliberately side-effect free with respect to the reply:
//   * it reads already-paid outputs only (primary, sparkReply, graph reply,
//     tool result);
//   * it never calls a producer, never takes a lock, never sleeps;
//   * it writes at most one bounded JSONL line per request.
//
// Scores in ShadowConfig are PLACEHOLDERS for plumbing/latency testing.  They
// are not calibrated; candidates are marked calibrated=false and the policy is
// forced to requireCalibrated=false for shadow.  Do not enable gating from
// these numbers.
#ifndef PHOENIX_SPARKARRAY_SHADOW_HPP
#define PHOENIX_SPARKARRAY_SHADOW_HPP

#include "sparkarray_top_layer.hpp"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>

namespace phoenix::spark {

struct GnnCandidate {
  std::string source;   // controller name, e.g. "G1:a0"
  std::string reply;
  double affinity = 0.0;
  double latencyMs = 0.0;
};

struct ShadowInput {
  std::string primary;
  std::string sparkReply;
  std::string graphReply;
  std::string toolReply;
  bool toolUsed = false;
  // Already-computed verifier score from transformer_.verify(), if the backend
  // provides one.  Logged for calibration; not used as a score yet.
  double verifierScore = 0.0;
  bool verifierAvailable = false;
  // Join keys for the frozen labelled shadow set.
  std::string requestText;
  std::string sessionId;
  // JSON string if the primary backend exposes token logprobs
  // (llama.cpp/Ollama currently do not); logged as a string for later parsing.
  std::string primaryLogprobsJson;
  // Per-controller GNN replies + raw affinity from sparkResult["layers"].
  std::vector<GnnCandidate> gnnCandidates;
};

struct ShadowScores {
  double primary = 0.60;  // placeholder, uncalibrated
  double spark = 0.50;    // placeholder, uncalibrated
  double memory = 0.50;   // placeholder, uncalibrated
  double tool = 0.90;     // placeholder, uncalibrated
  double uncertainty = 0.0;
};

struct ShadowConfig {
  std::string path = "runtime_store/spark_top_layer/shadow.jsonl";
  std::size_t maxChars = 512;
  std::size_t maxLogprobsChars = 4096;
  std::size_t maxGnnCandidates = 16;
  ShadowScores scores;
  AggregatePolicy policy;
};

struct ShadowOutcome {
  AggregateResult agg;
  bool logged = false;
  bool writeError = false;
};

namespace detail {

inline std::string shadow_truncate_utf8(const std::string& s, std::size_t maxBytes) {
  if (s.size() <= maxBytes) return s;
  std::size_t n = maxBytes;
  // Do not cut in the middle of a UTF-8 continuation byte.
  while (n > 0 &&
         (static_cast<unsigned char>(s[n]) & 0xC0) == 0x80) {
    --n;
  }
  // s[n] is now not a continuation byte (or n == 0).  Dropping s[n..] keeps
  // the prefix valid even when s[n] is the leading byte of a multi-byte seq.
  return s.substr(0, n);
}

inline std::string shadow_json_escape(std::string_view in) {
  std::string out;
  out.reserve(in.size() + 8);
  static const char* hex = "0123456789abcdef";
  for (unsigned char c : in) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      case '\b': out += "\\b"; break;
      case '\f': out += "\\f"; break;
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
  return out;
}

inline std::string shadow_provenance_json(const std::vector<std::string>& p) {
  std::string out = "[";
  for (std::size_t i = 0; i < p.size(); ++i) {
    if (i) out.push_back(',');
    out.push_back('"');
    out += shadow_json_escape(p[i]);
    out.push_back('"');
  }
  out.push_back(']');
  return out;
}

inline bool shadow_append_line(const std::string& path, const std::string& line,
                               bool& writeError) {
  if (path.empty()) return false;
  std::error_code ec;
  const std::filesystem::path p(path);
  if (p.has_parent_path()) {
    std::filesystem::create_directories(p.parent_path(), ec);
  }
  std::ofstream f(path, std::ios::app | std::ios::binary);
  if (!f) {
    writeError = true;
    return false;
  }
  f << line << '\n';
  if (!f.good()) {
    writeError = true;
    return false;
  }
  return true;
}

}  // namespace detail

// Run one shadow evaluation.  Never throws; never changes ShadowInput; never
// waits for a producer.
inline ShadowOutcome runShadow(const ShadowInput& in, const ShadowConfig& cfg,
                               int64_t nowMs) {
  ShadowOutcome out;
  try {
    AggregatePolicy p = cfg.policy;
    // Placeholder shadow scores are uncalibrated on purpose.  The production
    // default policy stays requireCalibrated=true; shadow is the one place
    // where we explicitly relax it to exercise the plumbing.
    p.requireCalibrated = false;

    std::vector<Candidate> cs;
    cs.reserve(4);
    auto add = [&](Channel ch, const char* source, const std::string& text,
                   double score) {
      if (text.empty()) return;
      Candidate c;
      c.channel = ch;
      c.source = source;
      c.payload = text;
      c.score = score;
      c.uncertainty = cfg.scores.uncertainty;
      c.costMs = 0.0;
      c.deadlineMs = 0;
      c.abstain = false;
      c.calibrated = false;  // placeholder score
      cs.push_back(std::move(c));
    };
    add(Channel::Chat, "primary", in.primary, cfg.scores.primary);
    add(Channel::Gnn, "sparkarray", in.sparkReply, cfg.scores.spark);
    add(Channel::Memory, "graph", in.graphReply, cfg.scores.memory);
    if (in.toolUsed) add(Channel::Tool, "tool", in.toolReply, cfg.scores.tool);

    out.agg = aggregate(std::span<const Candidate>(cs), p, nowMs);

    const std::string qmax = detail::shadow_truncate_utf8(in.primary, cfg.maxChars);
    const std::string qspark = detail::shadow_truncate_utf8(in.sparkReply, cfg.maxChars);
    const std::string qgraph = detail::shadow_truncate_utf8(in.graphReply, cfg.maxChars);
    const std::string qtool = detail::shadow_truncate_utf8(in.toolReply, cfg.maxChars);
    const std::string qagg = detail::shadow_truncate_utf8(out.agg.reply, cfg.maxChars);

    std::string line;
    line.reserve(512 + qmax.size() + qspark.size() + qgraph.size() + qtool.size() + qagg.size());
    line += "{\"mode\":\"shadow\"";
    line += ",\"now_ms\":" + std::to_string(nowMs);
    line += ",\"request\":\"" +
            detail::shadow_json_escape(
                detail::shadow_truncate_utf8(in.requestText, cfg.maxChars)) + "\"";
    line += ",\"session\":\"" +
            detail::shadow_json_escape(
                detail::shadow_truncate_utf8(in.sessionId, 128)) + "\"";
    line += ",\"primary\":\"" + detail::shadow_json_escape(qmax) + "\"";
    line += ",\"spark\":\"" + detail::shadow_json_escape(qspark) + "\"";
    line += ",\"graph\":\"" + detail::shadow_json_escape(qgraph) + "\"";
    line += ",\"tool\":\"" + detail::shadow_json_escape(qtool) + "\"";
    line += ",\"agg\":\"" + detail::shadow_json_escape(qagg) + "\"";
    line += ",\"confidence\":" + std::to_string(out.agg.confidence);
    line += ",\"margin\":" + std::to_string(out.agg.margin);
    line += ",\"disagreement\":" + std::to_string(out.agg.disagreement);
    line += ",\"abstained\":";
    line += out.agg.abstained ? "true" : "false";
    line += ",\"reason\":\"" + detail::shadow_json_escape(out.agg.reason) + "\"";
    line += ",\"used\":" + std::to_string(out.agg.usedCandidates);
    line += ",\"dropped\":" + std::to_string(out.agg.droppedCandidates);
    line += ",\"channels\":" + std::to_string(out.agg.contributingChannels);
    line += ",\"provenance\":" + detail::shadow_provenance_json(out.agg.provenance);
    line += ",\"scores\":{\"primary\":" + std::to_string(cfg.scores.primary) +
            ",\"spark\":" + std::to_string(cfg.scores.spark) +
            ",\"memory\":" + std::to_string(cfg.scores.memory) +
            ",\"tool\":" + std::to_string(cfg.scores.tool) + "}";
    line += ",\"verifier\":{\"available\":";
    line += in.verifierAvailable ? "true" : "false";
    line += ",\"score\":" + std::to_string(in.verifierScore) + "}";
    line += ",\"primary_logprobs\":";
    if (in.primaryLogprobsJson.empty()) {
      line += "null";
    } else {
      line += "\"" +
              detail::shadow_json_escape(detail::shadow_truncate_utf8(
                  in.primaryLogprobsJson, cfg.maxLogprobsChars)) +
              "\"";
    }
    line += ",\"gnn_candidates\":[";
    for (std::size_t i = 0;
         i < in.gnnCandidates.size() && i < cfg.maxGnnCandidates; ++i) {
      if (i) line.push_back(',');
      const GnnCandidate& g = in.gnnCandidates[i];
      line += "{\"source\":\"" +
              detail::shadow_json_escape(
                  detail::shadow_truncate_utf8(g.source, 128)) + "\"";
      line += ",\"reply\":\"" +
              detail::shadow_json_escape(
                  detail::shadow_truncate_utf8(g.reply, cfg.maxChars)) + "\"";
      line += ",\"affinity\":" + std::to_string(g.affinity);
      line += ",\"latency_ms\":" + std::to_string(g.latencyMs) + "}";
    }
    line += "]";
    line += ",\"calibrated\":false";
    line += "}";

    out.logged = detail::shadow_append_line(cfg.path, line, out.writeError);
    return out;
  } catch (...) {
    out.writeError = true;
    return out;
  }
}

}  // namespace phoenix::spark

#endif  // PHOENIX_SPARKARRAY_SHADOW_HPP
