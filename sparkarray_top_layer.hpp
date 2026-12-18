// sparkarray_top_layer.hpp
//
// P1 isolated top-layer aggregator for SparkArray (header-only, no production
// wiring).  This is the executable form of the contract in
// doc/v10.1/sparkarray_top_layer_20261212.md section 2.3 and of the simulator
// rules in build/tmp/sparkarray_top_20261212/scripts/sa_common.py.
//
// Design invariants (doc section 5.3):
//   I1  pure function: never calls a producer, never locks, never does I/O
//   I2  per-candidate deadline + total cost budget
//   I3  no blocking/waiting anywhere
//   I4  bounded candidate count and payload size
//   I5  fail-open: invalid input / exceptions return abstained=true
//   I6  cancellation/deadline checked before and during aggregation
//   I7  deterministic and idempotent (explicit tie-break, no RNG/time)
//   I8  zero dependency on controller state (no stateMu_, no respondByName)
//   I9  bounded result (provenance capped, no unbounded output)
//   I10 calibrated probabilities required (score in [0,1]; caller marks
//       Candidate::calibrated after an offline calibration step)
//
// The aggregator receives *already produced* candidates.  It does not create,
// rank or execute channels.  If it abstains the caller keeps its primary reply.
//
// Usage:
//   std::vector<phoenix::spark::Candidate> cs = ...;   // already paid outputs
//   auto r = phoenix::spark::aggregate(cs, {}, nowMs);
//   if (!r.abstained) finalReply = r.reply;            // else keep primary
//
#ifndef PHOENIX_SPARKARRAY_TOP_LAYER_HPP
#define PHOENIX_SPARKARRAY_TOP_LAYER_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace phoenix::spark {

enum class Channel : int {
  Chat = 0,
  Vision = 1,
  Memory = 2,
  Tool = 3,
  Judge = 4,
  Gnn = 5,
};

inline constexpr std::size_t kChannelCount = 6;
inline constexpr std::size_t kDefaultMaxCandidates = 32;
inline constexpr std::size_t kHardMaxCandidates = 64;
inline constexpr std::size_t kDefaultMaxPayloadBytes = 8192;
inline constexpr std::size_t kMaxProvenance = 16;

// One typed producer result.  `score` is a calibrated P(payload is correct),
// NOT a raw cosine/affinity.  Producers set `calibrated=true` only after their
// offline calibration curve has been applied; the default is false so a raw
// score fails closed under the default policy.
struct Candidate {
  Channel channel = Channel::Chat;
  std::string source;         // model / controller / tool id (provenance)
  std::string payload;        // canonical answer text, or JSON-encoded value
  double score = 0.0;         // calibrated P(payload is correct), in [0,1]
  double uncertainty = 0.0;   // standard deviation / calibration uncertainty, >=0
  double costMs = 0.0;        // measured cost of producing this candidate, >=0
  int64_t deadlineMs = 0;     // absolute steady-clock deadline; 0 = none
  bool abstain = false;       // producer declines to answer
  bool calibrated = false;    // true only if `score` came from a calibration
};

struct AggregatePolicy {
  std::size_t minChannels = 2;          // distinct channels that must contribute
  double minConfidence = 0.55;          // sigmoid(S_win - S_second)
  double minMargin = 0.10;              // normalised margin in [0,1]
  double maxDisagreement = 0.45;        // 1 - normalised margin
  double maxCostMs = 1500.0;            // 0 disables the total-cost check
  std::size_t maxCandidates = kDefaultMaxCandidates;  // hard-clamped to 64
  std::size_t maxPayloadBytes = kDefaultMaxPayloadBytes;  // 0 -> default
  double uncertaintyPenalty = 1.0;      // kappa in 1/(1 + kappa*uncertainty)
  std::array<double, kChannelCount> channelReliability{1.0, 1.0, 1.0, 1.0, 1.0, 1.0};
  bool requireCalibrated = true;        // reject candidates with calibrated=false
  bool abstainOnTimeout = true;         // apply AggregatePolicy::deadlineMs
  int64_t deadlineMs = 0;               // absolute aggregation deadline; 0 = none
};

struct AggregateResult {
  std::string reply;                    // empty when abstained
  double confidence = 0.0;              // sigmoid(S_win - S_second)
  double margin = 0.0;                  // normalised margin in [0,1]
  double disagreement = 0.0;            // 1 - margin, in [0,1]
  double totalCostMs = 0.0;             // sum of used candidates' costMs
  bool abstained = true;
  std::string reason = "no-channel";    // see aggregate() for the full set
  int usedCandidates = 0;
  int droppedCandidates = 0;
  int contributingChannels = 0;
  std::vector<std::string> provenance;  // sources in the winning group (bounded)
};

namespace detail {

inline double clamp01(double v) { return v < 0.0 ? 0.0 : (v > 1.0 ? 1.0 : v); }

// Stable sigmoid for arbitrarily large |x| (no overflow).
inline double sigmoid(double x) {
  if (x >= 0.0) {
    const double z = std::exp(-x);
    return 1.0 / (1.0 + z);
  }
  const double z = std::exp(x);
  return z / (1.0 + z);
}

inline double logit_from_prob(double p) {
  const double q = std::min(std::max(p, 1e-3), 1.0 - 1e-3);
  return std::log(q / (1.0 - q));
}

inline bool finite_nonneg(double v) {
  return std::isfinite(v) && v >= 0.0;
}

inline std::size_t channel_index(Channel c) {
  const int v = static_cast<int>(c);
  if (v < 0 || v >= static_cast<int>(kChannelCount)) {
    return kChannelCount;  // invalid marker
  }
  return static_cast<std::size_t>(v);
}

// Trim ASCII whitespace, ASCII-lowercase, collapse internal whitespace runs.
// Locale-independent and deterministic.  Non-ASCII bytes are left untouched
// (they are only compared byte-for-byte, deliberately conservative).
inline std::string canonicalize(std::string_view in) {
  auto is_ws = [](unsigned char ch) {
    return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' ||
           ch == '\f' || ch == '\v';
  };
  std::string out;
  out.reserve(in.size());
  bool pending_space = false;
  bool wrote_any = false;
  for (unsigned char ch : in) {
    if (is_ws(ch)) {
      if (wrote_any) pending_space = true;
      continue;
    }
    if (pending_space) {
      out.push_back(' ');
      pending_space = false;
    }
    if (ch >= 'A' && ch <= 'Z') {
      ch = static_cast<unsigned char>(ch - 'A' + 'a');
    }
    out.push_back(static_cast<char>(ch));
    wrote_any = true;
  }
  return out;
}

}  // namespace detail

// Aggregate a bounded set of typed candidates.
//
// Returns abstained=true (reply empty) with a machine-readable reason:
//   "ok"             - accepted; only used with abstained=false
//   "no-channel"     - no usable candidate, or fewer than minChannels distinct
//   "low-confidence" - confidence < minConfidence
//   "low-margin"     - normalised margin < minMargin
//   "disagreement"   - 1 - margin > maxDisagreement
//   "deadline"       - all candidates were expired, or the policy deadline passed
//   "cost"           - sum of used candidates' costMs > maxCostMs
//   "invalid-input"  - no usable candidate because all processed input was
//                      malformed / uncalibrated (fail-open)
//
// The fusion is calibrated log-odds pooling:
//   w_i = logit(clamp(score_i, 1e-3, 1-1e-3)) / (1 + kappa*uncertainty_i)
//         * channelReliability[channel_i]
//   S_a = sum_{i -> a} w_i; winner = argmax S_a
//   S_second = second-best answer sum (or 0 if only one answer)
//   confidence = sigmoid(S_win - max(S_second, 0))
//   margin = clamp((S_win - max(S_second,0)) / sum|w_i|, 0, 1)
//   disagreement = 1 - margin
// Answers are grouped by canonicalized payload (trim/lower/collapse spaces).
// Ties are broken deterministically by (score desc, costMs asc, channel enum
// asc, source lexicographic asc); there is no RNG, clock or hash-order input.
inline AggregateResult aggregate(std::span<const Candidate> candidates,
                                 const AggregatePolicy& policy,
                                 int64_t nowMs) {
  AggregateResult res;
  try {
    // Policy-level deadline (I2/I6).  Candidate deadlines are handled below.
    if (policy.abstainOnTimeout && policy.deadlineMs != 0 &&
        nowMs > policy.deadlineMs) {
      res.reason = "deadline";
      return res;
    }

    // Bounded work (I4).  Candidates beyond maxCandidates in input order are
    // dropped; the hard cap prevents a caller from bypassing the bound.
    std::size_t kMax = policy.maxCandidates;
    if (kMax > kHardMaxCandidates) kMax = kHardMaxCandidates;
    const std::size_t inputCount = candidates.size();
    const std::size_t processed = std::min(inputCount, kMax);
    res.droppedCandidates = static_cast<int>(inputCount - processed);

    const std::size_t maxPayload = policy.maxPayloadBytes == 0
                                       ? kDefaultMaxPayloadBytes
                                       : policy.maxPayloadBytes;
    const double kappa = std::isfinite(policy.uncertaintyPenalty)
                             ? std::max(0.0, policy.uncertaintyPenalty)
                             : 0.0;
    const std::size_t minChannels =
        std::max<std::size_t>(1, policy.minChannels);

    struct Usable {
      const Candidate* c = nullptr;
      double w = 0.0;
    };
    std::vector<Usable> usable;
    usable.reserve(processed);

    std::uint32_t channelMask = 0;
    int invalidCount = 0;
    int expiredCount = 0;
    double totalCost = 0.0;

    for (std::size_t i = 0; i < processed; ++i) {
      const Candidate& c = candidates[i];
      if (c.abstain) {
        ++res.droppedCandidates;
        continue;
      }
      const std::size_t ci = detail::channel_index(c.channel);
      if (ci >= kChannelCount) {
        ++invalidCount;
        ++res.droppedCandidates;
        continue;
      }
      if (c.payload.empty() || c.payload.size() > maxPayload) {
        ++invalidCount;
        ++res.droppedCandidates;
        continue;
      }
      if (!std::isfinite(c.score) || c.score < 0.0 || c.score > 1.0 ||
          !detail::finite_nonneg(c.uncertainty) ||
          !detail::finite_nonneg(c.costMs) || c.deadlineMs < 0) {
        ++invalidCount;
        ++res.droppedCandidates;
        continue;
      }
      if (policy.requireCalibrated && !c.calibrated) {
        ++invalidCount;
        ++res.droppedCandidates;
        continue;
      }
      if (c.deadlineMs != 0 && nowMs > c.deadlineMs) {
        ++expiredCount;
        ++res.droppedCandidates;
        continue;
      }
      double rel = policy.channelReliability[ci];
      if (!std::isfinite(rel) || rel < 0.0) rel = 0.0;
      const double w = detail::logit_from_prob(c.score) /
                       (1.0 + kappa * c.uncertainty) * rel;
      usable.push_back(Usable{&c, w});
      channelMask |= (std::uint32_t{1} << ci);
      totalCost += c.costMs;
    }

    res.totalCostMs = totalCost;
    res.usedCandidates = static_cast<int>(usable.size());
    int nChannels = 0;
    for (std::size_t bi = 0; bi < kChannelCount; ++bi) {
      if (channelMask & (std::uint32_t{1} << bi)) ++nChannels;
    }
    res.contributingChannels = nChannels;

    if (usable.empty()) {
      if (invalidCount > 0) {
        res.reason = "invalid-input";
      } else if (expiredCount > 0) {
        res.reason = "deadline";
      } else {
        res.reason = "no-channel";
      }
      return res;
    }

    if (static_cast<std::size_t>(res.contributingChannels) < minChannels) {
      res.reason = "no-channel";
      return res;
    }

    // Group by canonical answer.  O(K^2) linear scan is fine for K <= 64.
    struct Group {
      std::string key;
      double sum = 0.0;
      int best = -1;  // index into usable
      std::vector<std::string> sources;
    };
    std::vector<Group> groups;
    double sumAbs = 0.0;

    auto better = [&](const Usable& a, const Usable& b) {
      // (score desc, costMs asc, channel enum asc, source lexicographic asc)
      if (a.c->score != b.c->score) return a.c->score > b.c->score;
      if (a.c->costMs != b.c->costMs) return a.c->costMs < b.c->costMs;
      const std::size_t ca = detail::channel_index(a.c->channel);
      const std::size_t cb = detail::channel_index(b.c->channel);
      if (ca != cb) return ca < cb;
      return a.c->source < b.c->source;
    };

    for (std::size_t i = 0; i < usable.size(); ++i) {
      const Usable& u = usable[i];
      const std::string key = detail::canonicalize(u.c->payload);
      sumAbs += std::abs(u.w);
      Group* g = nullptr;
      for (Group& existing : groups) {
        if (existing.key == key) {
          g = &existing;
          break;
        }
      }
      if (g == nullptr) {
        groups.push_back(Group{key, 0.0, static_cast<int>(i), {}});
        g = &groups.back();
      }
      g->sum += u.w;
      if (better(u, usable[static_cast<std::size_t>(g->best)])) {
        g->best = static_cast<int>(i);
      }
      if (g->sources.size() < kMaxProvenance && !u.c->source.empty()) {
        g->sources.push_back(u.c->source);
      }
    }

    // Deterministic order: answer sum desc, then best-candidate priority.
    std::vector<std::size_t> order(groups.size());
    for (std::size_t i = 0; i < order.size(); ++i) order[i] = i;
    std::sort(order.begin(), order.end(), [&](std::size_t ia, std::size_t ib) {
      const Group& a = groups[ia];
      const Group& b = groups[ib];
      if (a.sum != b.sum) return a.sum > b.sum;
      return better(usable[static_cast<std::size_t>(a.best)],
                    usable[static_cast<std::size_t>(b.best)]);
    });

    const Group& win = groups[order[0]];
    const double second =
        groups.size() > 1 ? groups[order[1]].sum : 0.0;
    const double competitor = std::max(second, 0.0);
    const double diff = win.sum - competitor;
    const double conf = detail::sigmoid(diff);
    const double margin =
        sumAbs > 0.0 ? detail::clamp01(diff / sumAbs) : 0.0;

    res.confidence = conf;
    res.margin = margin;
    res.disagreement = 1.0 - margin;

    // Abstention contract, in the doc's order.
    if (res.contributingChannels < static_cast<int>(minChannels)) {
      res.reason = "no-channel";
      return res;
    }
    if (conf < policy.minConfidence) {
      res.reason = "low-confidence";
      return res;
    }
    if (margin < policy.minMargin) {
      res.reason = "low-margin";
      return res;
    }
    if (res.disagreement > policy.maxDisagreement) {
      res.reason = "disagreement";
      return res;
    }
    if (policy.maxCostMs > 0.0 && totalCost > policy.maxCostMs) {
      res.reason = "cost";
      return res;
    }

    res.reply = usable[static_cast<std::size_t>(win.best)].c->payload;
    res.provenance = win.sources;
    res.abstained = false;
    res.reason = "ok";
    return res;
  } catch (...) {
    // Fail-open (I5): never let an exception escape to the request path.
    AggregateResult failed;
    failed.reason = "invalid-input";
    return failed;
  }
}

}  // namespace phoenix::spark

#endif  // PHOENIX_SPARKARRAY_TOP_LAYER_HPP
