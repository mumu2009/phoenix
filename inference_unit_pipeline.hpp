/* inference_unit_pipeline.hpp - single-instance unit-query workflow

   One protocol on every module dash: unit query. A unit is a signal
   matrix; it appears as one packet. Token is only text-mode I/O
   (enc in / dec out). Direct matrix math is allowed only when both
   sides confirm the matrices are aligned; otherwise compute with
   the unit as a whole.
   Single-instance shapes (every module except infer is optional):
     enc - infer - dec
     enc - memory - infer(RAG) - dec
     enc - memory - gnn - infer(RAG) - dec
     enc - emotion/affect (not memory) - infer(matrix-control) - dec
     after first-layer input: infer - dec - enc - infer
   Enc of a paragraph is still a unit-query sequence (one row per
   token), not one pooled vector. After enc, N-gram merge (2-3) is
   the same step on every unit stream. Graph-node rows are already
   units and are not merged again.
   Infer interfaces (not a second text protocol):
     causal units = enc(document I/O); only this is decoded
     RAG units    = memory / GNN residual (same unit type, no sequence slot)
     matrix-control = emotion / sampling (not unit exchange)
   Infer never sees memory as prompt text. */
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "inference_backend_router.hpp"
#include "memetic_frame.hpp"

namespace phoenix {
namespace inference {

inline std::vector<float> poolUnitRows(
    const std::vector<std::vector<float>> &rows) {
  if (rows.empty()) return {};
  const size_t dim = rows[0].size();
  if (dim == 0) return {};
  std::vector<float> out(dim, 0.f);
  size_t n = 0;
  for (const auto &r : rows) {
    if (r.size() != dim) continue;
    for (size_t i = 0; i < dim; ++i) out[i] += r[i];
    ++n;
  }
  if (n == 0) return {};
  const float inv = 1.f / static_cast<float>(n);
  for (float &v : out) v *= inv;
  return out;
}

inline bool moduleArmed(bool enabled, float weight) {
  return enabled && weight > 0.f;
}

inline nlohmann::json unitRowsToJson(
    const std::vector<std::vector<float>> &rows);

inline std::string joinUnitQueryTexts(const std::vector<std::string> &parts) {
  std::string out;
  for (const auto &p : parts) {
    if (p.empty()) continue;
    if (!out.empty()) out.push_back('\n');
    out += p;
  }
  return out;
}

/** I/O batch = one paragraph. Enc of that paragraph is still a unit-query
    sequence (one row per token), not one pooled vector. */
inline std::string trimIoParagraph(std::string s) {
  const auto a = s.find_first_not_of(" \t\r\n");
  if (a == std::string::npos) return {};
  const auto b = s.find_last_not_of(" \t\r\n");
  return s.substr(a, b - a + 1);
}

inline std::vector<std::string> splitIoParagraphs(const std::string &text) {
  std::string norm;
  norm.reserve(text.size());
  for (size_t i = 0; i < text.size(); ++i) {
    if (text[i] == '\r') {
      if (i + 1 < text.size() && text[i + 1] == '\n') continue;
      norm.push_back('\n');
    } else {
      norm.push_back(text[i]);
    }
  }
  std::vector<std::string> out;
  size_t pos = 0;
  while (pos < norm.size()) {
    const size_t eol = norm.find("\n\n", pos);
    const std::string raw = eol == std::string::npos
                                ? norm.substr(pos)
                                : norm.substr(pos, eol - pos);
    const std::string para = trimIoParagraph(raw);
    if (!para.empty()) out.push_back(para);
    if (eol == std::string::npos) break;
    pos = eol + 2;
  }
  return out;
}

/** Memory / GNN I/O as seen by infer: unit-query packets, not prompt text.
    Fair across text/audio/video — infer only concatenates E-space rows.
    rows: already encoded (LLaVA / Qwen2-Audio / llama enc).
    content: payload for the matching enc when rows are empty.
    audio/video/image without rows are skipped (must not be tokenized). */
struct UnitQueryIO {
  std::string modality{"text"};
  std::vector<std::vector<float>> rows;
  std::string content;
};

/** One packet = one paragraph. Split multi-paragraph blobs first. */
inline UnitQueryIO unitQueryFromText(const std::string &text,
                                     const std::string &modality = "text") {
  UnitQueryIO p;
  p.modality = modality.empty() ? "text" : modality;
  p.content = trimIoParagraph(text);
  return p;
}

inline UnitQueryIO unitQueryFromRows(std::vector<std::vector<float>> rows,
                                     const std::string &modality = "unit") {
  UnitQueryIO p;
  p.modality = modality.empty() ? "unit" : modality;
  p.rows = std::move(rows);
  return p;
}

/* A4 (v10.1 io-decomp): meme-set -> unit-query rows fallback.
   Precedence is strict: if the unit already has matrix rows they win and this
   returns false (no memeSet work).  Otherwise, when the io.decomp flag is on
   and the set is non-empty, emit the fused frame's rows exactly ONCE
   (one row per MemeHit, `unitQueryDim` floats each) and return true.
   Hence "one injection per fused frame, never per extractor". */
inline bool unitRowsFromMemeSetFallback(
    const std::vector<std::vector<float>> &existingRows,
    const phoenix::memetic::FrameMemeSet &memeSet, bool decompEnabled,
    std::size_t unitQueryDim, std::vector<std::vector<float>> &outRows) {
  if (!existingRows.empty()) return false; /* rows path takes precedence */
  if (!decompEnabled || memeSet.empty() || unitQueryDim == 0) return false;
  std::vector<std::vector<float>> rows =
      phoenix::memetic::memeSetToUnitQuery(memeSet, unitQueryDim);
  if (rows.empty()) return false;
  outRows = std::move(rows);
  return true;
}

inline bool unitQueryEmpty(const UnitQueryIO &p) {
  return p.rows.empty() && p.content.empty();
}

inline nlohmann::json unitQueryIOToJson(const UnitQueryIO &p) {
  nlohmann::json j = nlohmann::json::object();
  j["modality"] = p.modality.empty() ? "text" : p.modality;
  if (!p.rows.empty())
    j["rows"] = unitRowsToJson(p.rows);
  if (!p.content.empty())
    j["content"] = p.content;
  return j;
}

inline nlohmann::json unitQueryListToJson(
    const std::vector<UnitQueryIO> &items) {
  nlohmann::json arr = nlohmann::json::array();
  for (const auto &p : items) {
    if (unitQueryEmpty(p)) continue;
    arr.push_back(unitQueryIOToJson(p));
  }
  return arr;
}

inline void appendUnitQuery(std::vector<UnitQueryIO> &dst, UnitQueryIO p) {
  if (!unitQueryEmpty(p))
    dst.push_back(std::move(p));
}

/** I/O enc payload: one UnitQueryIO per paragraph. */
inline void appendUnitQueriesFromParagraphs(std::vector<UnitQueryIO> &dst,
                                            const std::string &text,
                                            const std::string &modality = "text") {
  const auto paras = splitIoParagraphs(text);
  if (paras.empty()) {
    const std::string t = trimIoParagraph(text);
    if (!t.empty())
      appendUnitQuery(dst, unitQueryFromText(t, modality));
    return;
  }
  for (const auto &p : paras)
    appendUnitQuery(dst, unitQueryFromText(p, modality));
}

inline std::vector<std::vector<float>> concatUnitRows(
    const std::vector<std::vector<float>> &left,
    const std::vector<std::vector<float>> &right) {
  std::vector<std::vector<float>> out;
  out.reserve(left.size() + right.size());
  out.insert(out.end(), left.begin(), left.end());
  out.insert(out.end(), right.begin(), right.end());
  return out;
}

/** Cross-attend one causal query onto RAG keys/values (embedding space). */
inline std::vector<float> ragAttend(
    const std::vector<float> &query,
    const std::vector<std::vector<float>> &keys) {
  std::vector<float> out(query.size(), 0.f);
  if (keys.empty() || query.empty()) return out;
  const float inv = 1.f / std::sqrt(static_cast<float>(query.size()));
  std::vector<float> score(keys.size(), 0.f);
  float mx = -1e30f;
  for (size_t j = 0; j < keys.size(); ++j) {
    double s = 0.0;
    const size_t n = std::min(query.size(), keys[j].size());
    for (size_t d = 0; d < n; ++d)
      s += static_cast<double>(query[d]) * static_cast<double>(keys[j][d]);
    score[j] = static_cast<float>(s) * inv;
    if (score[j] > mx) mx = score[j];
  }
  float sum = 0.f;
  for (float &s : score) {
    s = std::exp(s - mx);
    sum += s;
  }
  if (sum <= 0.f) return out;
  for (size_t j = 0; j < keys.size(); ++j) {
    const float w = score[j] / sum;
    const size_t n = std::min(out.size(), keys[j].size());
    for (size_t d = 0; d < n; ++d)
      out[d] += w * keys[j][d];
  }
  return out;
}

/** Adjacent token rows -> one equivalent unit (mean of the window).
    Default off (packPrompt=false): callers must not run this on the
    live prompt. ngram 0/1 = no-op. ngram 2 or 3. Values above 3 clamp
    to 3. Last protectLast rows stay raw so the continuation tip is
    still one unit per token. */
inline void mergeNgramUnits(std::vector<std::vector<float>> &rows, int ngram,
                            int protectLast = 0) {
  if (ngram < 2 || rows.size() < 2) return;
  ngram = std::min(ngram, 3);
  const int n = static_cast<int>(rows.size());
  const int prot = std::max(0, std::min(protectLast, n));
  const int head = n - prot;
  if (head < ngram) return;
  std::vector<std::vector<float>> out;
  out.reserve(static_cast<size_t>(head / ngram + prot + 1));
  int i = 0;
  while (i < head) {
    int take = ngram;
    if (i + take > head) take = head - i;
    if (take <= 0) break;
    if (take == 1) {
      out.push_back(std::move(rows[static_cast<size_t>(i)]));
      ++i;
      continue;
    }
    const size_t dim = rows[static_cast<size_t>(i)].size();
    std::vector<float> acc(dim, 0.f);
    int got = 0;
    for (int k = 0; k < take; ++k) {
      const auto &r = rows[static_cast<size_t>(i + k)];
      const size_t nd = std::min(dim, r.size());
      for (size_t d = 0; d < nd; ++d)
        acc[d] += r[d];
      ++got;
    }
    if (got > 0) {
      const float inv = 1.f / static_cast<float>(got);
      for (float &v : acc) v *= inv;
    }
    out.push_back(std::move(acc));
    i += take;
  }
  for (int j = head; j < n; ++j)
    out.push_back(std::move(rows[static_cast<size_t>(j)]));
  rows.swap(out);
}

inline int ngramMergeFactor(int ngram) {
  return ngram >= 2 ? std::min(ngram, 3) : 1;
}

/* Long-prompt budget multiplier. When packPrompt is on, an ngram window
   of 2 or 3 widens the slot budget by that factor. */
inline int causalBudgetNgram(bool packPrompt, int ngramMerge) {
  if (!packPrompt) return 1;
  int n = ngramMerge;
  if (n < 0) n = 0;
  if (n > 3) n = 3;
  return ngramMergeFactor(n);
}

/* Prefix ahead of the user/mission body on /phx/generate content.
   system_content is the mission document head. Interactive chat and
   skipGraphContext leave memory, CCM, GNN, and [self-kernel] off. */
inline std::string selectCausalPrefix(const nlohmann::json &opts,
                                      const std::string &graphContext) {
  if (opts.is_object() && opts.contains("system_content") &&
      opts["system_content"].is_string())
    return opts["system_content"].get<std::string>();
  const bool skipGraph =
      opts.is_object() && opts.value("skipGraphContext", false);
  const bool lowPriority =
      opts.is_object() && opts.value("lowPriority", false);
  if (skipGraph || !lowPriority) return std::string();
  return graphContext;
}

/** How many trailing causal units stay unmixed.
    Empty / tiny resume (first tick): 0 — assignment RAG must reach the
    last position, or the first sampled token ignores the task.
    Long resume: only a short continuation tip, never the whole prefix. */
inline int ragProtectUnits(int nUnits, int resumeUnits, int tip = 16) {
  if (nUnits <= 0) return 0;
  if (resumeUnits < 24) return 0;
  const int t = std::max(1, tip);
  return std::min(t, std::max(0, nUnits / 4));
}

/** Residual RAG mix. Last protectLast causal rows stay clean (continuation). */
inline void ragMixIntoCausal(std::vector<std::vector<float>> &causal,
                             const std::vector<std::vector<float>> &rag,
                             float beta, int protectLast) {
  if (causal.empty() || rag.empty() || beta <= 0.f) return;
  const int n = static_cast<int>(causal.size());
  const int prot = std::max(0, std::min(protectLast, n));
  const int last = n - prot;
  for (int i = 0; i < last; ++i) {
    const auto add = ragAttend(causal[static_cast<size_t>(i)], rag);
    auto &row = causal[static_cast<size_t>(i)];
    const size_t dmax = std::min(row.size(), add.size());
    for (size_t d = 0; d < dmax; ++d)
      row[d] += beta * add[d];
  }
}

/** Legacy name: two-stream mix, not concat onto the causal tail. */
inline std::vector<std::vector<float>> modulateEncHidden(
    const std::vector<std::vector<float>> &encHidden,
    const std::vector<std::vector<float>> &memoryUnits,
    const std::vector<std::vector<float>> &gnnUnits, float memoryWeight,
    float gnnWeight) {
  auto out = encHidden;
  if (moduleArmed(true, memoryWeight) && !memoryUnits.empty())
    ragMixIntoCausal(out, memoryUnits, memoryWeight * 0.18f, 48);
  if (moduleArmed(true, gnnWeight) && !gnnUnits.empty())
    ragMixIntoCausal(out, gnnUnits, gnnWeight * 0.12f, 48);
  return out;
}

inline std::vector<std::vector<float>> jsonToUnitRows(const nlohmann::json &arr) {
  std::vector<std::vector<float>> out;
  if (!arr.is_array()) return out;
  for (const auto &row : arr) {
    if (!row.is_array()) continue;
    std::vector<float> v;
    for (const auto &x : row) {
      if (x.is_number()) v.push_back(static_cast<float>(x.get<double>()));
    }
    if (!v.empty()) out.push_back(std::move(v));
  }
  return out;
}

inline nlohmann::json unitRowsToJson(
    const std::vector<std::vector<float>> &rows) {
  nlohmann::json arr = nlohmann::json::array();
  for (const auto &r : rows) arr.push_back(r);
  return arr;
}

/* ---- v10.2 soft-position pooling (unit rows -> tokenizer-like positions) ----
   Unit rows from the matrix bridge are n_embd-wide "soft tokens"; they are fed
   to /phx/generate as hidden positions. The 8B slot context is small
   (--ctx-size 2048 --parallel 3 => 682 tokens/slot), so N rows are block-mean
   pooled to K positions (partition of unity over the rows). Pure functions so
   the pooling + budgeting contract is unit-tested. */

/** Block-mean pool rows -> at most K positions; every position is the mean of
    a contiguous, near-equal block of rows. K >= rows.size() returns rows. */
inline std::vector<std::vector<float>> poolUnitRowsToSoftPositions(
    const std::vector<std::vector<float>> &rows, std::size_t K) {
  std::vector<std::vector<float>> out;
  if (rows.empty() || K == 0) return out;
  if (K >= rows.size()) return rows;
  const std::size_t dim = rows.front().size();
  out.reserve(K);
  for (std::size_t k = 0; k < K; ++k) {
    const std::size_t a = (std::size_t)((double)k * (double)rows.size() / (double)K);
    std::size_t b = (std::size_t)((double)(k + 1) * (double)rows.size() / (double)K);
    if (b <= a) b = a + 1;
    if (b > rows.size()) b = rows.size();
    std::vector<float> acc(dim, 0.0f);
    std::size_t n = 0;
    for (std::size_t i = a; i < b; ++i) {
      if (rows[i].size() != dim) continue;
      for (std::size_t d = 0; d < dim; ++d) acc[d] += rows[i][d];
      ++n;
    }
    if (n == 0) continue;
    for (float &v : acc) v /= (float)n;
    out.push_back(std::move(acc));
  }
  return out;
}

/** Width policy for one unit's rows (A1/A4).
    Keep    - width == n_embd (matrix artifact): pool and send as-is.
    Project - width != n_embd, io.decomp.send128 on AND a 128->n_embd
              projector is loaded: project into the hidden space first.
    Drop    - no projector (or flag off): the rows must NOT go on the wire.
              Shipping them only increments the server's
              context_units_skipped and the model sees nothing. */
enum class UnitWidthAction { Keep, Project, Drop };

inline UnitWidthAction unitWidthAction(std::size_t rowDim, std::size_t nEmbd,
                                       bool sendOther, bool projectorReady) {
  if (rowDim == 0 || nEmbd == 0) return UnitWidthAction::Drop;
  if (rowDim == nEmbd) return UnitWidthAction::Keep;
  if (!sendOther) return UnitWidthAction::Drop;
  return projectorReady ? UnitWidthAction::Project : UnitWidthAction::Drop;
}

/** Gateway-side 128->n_embd projector (A4 width bridge).  `w` is outDim rows
    of inDim floats (row-major), so y = P x + bias.  The artifact is loaded
    from io.decomp.projPath (binary: magic "PHXPROJ1", int32 inDim, int32
    outDim, outDim*inDim f32, outDim f32 bias); see tools/train_unit_projector.py.
    Never a per-request multi-MB JSON field. */
struct UnitProjector {
  std::size_t inDim{0};
  std::size_t outDim{0};
  std::vector<float> w;     // outDim x inDim, row-major
  std::vector<float> bias;  // outDim
  bool ready() const {
    return inDim > 0 && outDim > 0 && w.size() == inDim * outDim &&
           bias.size() == outDim;
  }
};

inline bool unitProjectorShapeOk(std::size_t inDim, std::size_t outDim,
                                 std::size_t wSize, std::size_t biasSize) {
  return inDim > 0 && outDim > 0 && wSize == inDim * outDim &&
         biasSize == outDim;
}

/** y = P x + b.  A wrong-width input yields {} (never garbage rows). */
inline std::vector<float> applyUnitProjector(const UnitProjector &p,
                                             const std::vector<float> &x) {
  std::vector<float> y;
  if (!p.ready() || x.size() != p.inDim) return y;
  y.assign(p.outDim, 0.f);
  for (std::size_t o = 0; o < p.outDim; ++o) {
    const float *row = p.w.data() + o * p.inDim;
    double acc = static_cast<double>(p.bias[o]);
    for (std::size_t i = 0; i < p.inDim; ++i)
      acc += static_cast<double>(row[i]) * static_cast<double>(x[i]);
    y[o] = static_cast<float>(acc);
  }
  return y;
}

/** Mean L2 norm over the rows (0 when empty). */
inline double meanUnitRowNorm(const std::vector<std::vector<float>> &rows) {
  if (rows.empty()) return 0.0;
  double acc = 0.0;
  std::size_t n = 0;
  for (const auto &r : rows) {
    double s = 0.0;
    for (float v : r) s += static_cast<double>(v) * static_cast<double>(v);
    acc += std::sqrt(s);
    ++n;
  }
  return n ? acc / static_cast<double>(n) : 0.0;
}

/** Scale every row to L2 norm == target.  target<=0 disables (returns 0).
    Rows with norm <= 1e-6 are left untouched (never amplify noise).
    Why: llama token embeddings live at norm ~0.34-0.81 (mean ~0.55) while our
    matrix/unit rows arrive at ~24.6 (doc/v10.1/unit_rows_signal_tracing.md);
    feeding that ~45x mismatch makes rows decode as noise.  Returns the number
    of rows that were actually scaled. */
inline std::size_t scaleUnitRowsToNorm(std::vector<std::vector<float>> &rows,
                                       float target) {
  if (rows.empty() || !(target > 0.f)) return 0;
  std::size_t scaled = 0;
  for (auto &r : rows) {
    double s = 0.0;
    for (float v : r) s += static_cast<double>(v) * static_cast<double>(v);
    const double n = std::sqrt(s);
    if (n <= 1e-6) continue;
    const float f = static_cast<float>(static_cast<double>(target) / n);
    for (float &v : r) v *= f;
    ++scaled;
  }
  return scaled;
}

/** Drop rows whose cosine to an already-kept row exceeds cosThreshold
    (keep-first order; cosThreshold<=0 disables).  Redundant rows buy nothing
    and eat the slot budget.  Returns the number of rows dropped. */
inline std::size_t dedupUnitRows(std::vector<std::vector<float>> &rows,
                                 float cosThreshold) {
  if (rows.size() < 2 || !(cosThreshold > 0.f)) return 0;
  std::vector<std::vector<float>> kept;
  kept.reserve(rows.size());
  std::size_t dropped = 0;
  for (auto &r : rows) {
    double rn = 0.0;
    for (float v : r) rn += static_cast<double>(v) * static_cast<double>(v);
    const double rnorm = std::sqrt(rn);
    bool dup = false;
    if (rnorm > 1e-9) {
      for (const auto &k : kept) {
        if (k.size() != r.size()) continue;
        double dot = 0.0;
        double kn = 0.0;
        for (std::size_t i = 0; i < r.size(); ++i) {
          dot += static_cast<double>(r[i]) * static_cast<double>(k[i]);
          kn += static_cast<double>(k[i]) * static_cast<double>(k[i]);
        }
        const double knorm = std::sqrt(kn);
        if (knorm <= 1e-9) continue;
        if (dot / (rnorm * knorm) > static_cast<double>(cosThreshold)) {
          dup = true;
          break;
        }
      }
    }
    if (dup) {
      ++dropped;
      continue;
    }
    kept.push_back(std::move(r));
  }
  rows.swap(kept);
  return dropped;
}

/** "1 gist + (K-1) detail" soft positions (unit_rows_signal_tracing):
    position 0 is the mean of every row (gist), positions 1..K-1 are contiguous
    block means (detail).  K==1 -> the gist only; K>=rows -> rows unchanged. */
inline std::vector<std::vector<float>> poolUnitRowsWithGist(
    const std::vector<std::vector<float>> &rows, std::size_t K) {
  std::vector<std::vector<float>> out;
  if (rows.empty() || K == 0) return out;
  if (K == 1) {
    auto gist = poolUnitRows(rows);
    if (!gist.empty()) out.push_back(std::move(gist));
    return out;
  }
  if (K >= rows.size()) return rows;
  auto gist = poolUnitRows(rows);
  if (!gist.empty()) out.push_back(std::move(gist));
  auto detail = poolUnitRowsToSoftPositions(rows, K - 1);
  out.insert(out.end(), detail.begin(), detail.end());
  return out;
}

/** A1 hard delivery gate.  A tick that sends soft positions but whose server
    response reports context_units_used == 0 (or omits it, coded -1) did NOT
    reach the model; such an arm must not be reported as "rows were tested".
      Off     - nothing was sent, or the server consumed the rows.
      Counter - would fail, but io.matrix.requireDelivery=false: log only
                (so even default runs cannot be silently counted as ON).
      Fail    - io.matrix.requireDelivery=true: fail the request loudly. */
enum class UnitDeliveryGate { Off, Counter, Fail };

inline UnitDeliveryGate unitDeliveryGate(bool requireDelivery,
                                         int positionsSent, int unitsUsed) {
  if (positionsSent <= 0) return UnitDeliveryGate::Off;
  if (unitsUsed > 0) return UnitDeliveryGate::Off;
  return requireDelivery ? UnitDeliveryGate::Fail : UnitDeliveryGate::Counter;
}

/** True when `opts` carries at least one unit packet that actually has rows.
    Missions inject rows through context_units / memory_units / gnn_units;
    text-only packets (tool feedback, concept notes) are units too but carry
    no positions.  This is the trigger for main.inference.splitWhenUnits: the
    split /phx path only buys anything when there are rows for it to consume. */
inline bool unitOptionsHaveRows(const nlohmann::json &opts) {
  if (!opts.is_object()) return false;
  for (const char *key : {"context_units", "memory_units", "gnn_units"}) {
    if (!opts.contains(key) || !opts[key].is_array()) continue;
    for (const auto &u : opts[key]) {
      if (u.is_object() && u.contains("rows") && u["rows"].is_array() &&
          !u["rows"].empty())
        return true;
    }
  }
  return false;
}

/** Positions a unit's rows would occupy after pooling.
    Width==n_embd (matrix artifacts) -> min(kNembd, rows).
    Width!=n_embd (A4 128-d) -> 0 unless io.decomp.send128 is on AND a
    128->n_embd projector is loaded (unitRowWidthAction == Project); then the
    projected rows are n_embd wide and pool like matrix rows (min(kOther, rows)).
    Without a projector the rows are dropped: shipping them would only make the
    server count context_units_skipped and the model would see nothing. */
inline int unitSoftPositionsForRows(std::size_t rows, std::size_t rowDim,
                                    std::size_t n_embd, int kNembd,
                                    int kOther, bool sendOther,
                                    bool projectorReady = false) {
  if (rows == 0 || n_embd == 0) return 0;
  const UnitWidthAction action =
      unitWidthAction(rowDim, n_embd, sendOther, projectorReady);
  if (action == UnitWidthAction::Keep)
    return (int)std::min<std::size_t>((std::size_t)std::max(1, kNembd), rows);
  if (action == UnitWidthAction::Project)
    return (int)std::min<std::size_t>((std::size_t)std::max(1, kOther), rows);
  return 0;
}

/** Soft positions that fit: slotCtx - promptTokens - genReserve.
    Positive = room.  **-1 = NO ROOM**: callers must DROP the rows and must NOT
    send them.  This used to return 0 for "no room" while callers treated 0 as
    "unlimited", so over-budget payloads were sent, the server answered HTTP 500
    ("context_units do not fit the context budget") and the request silently
    fell back to /completion (arch_backlog A1/A6). */
inline int unitSoftPositionBudget(int slotCtx, int promptTokens,
                                  int genReserve) {
  const int avail = slotCtx - promptTokens - genReserve;
  return avail > 0 ? avail : -1;
}

/** Explicit "the budget has room" test; keeps the negative sentinel from
    leaking into min()/clamp() call sites as if it were a position count. */
inline bool unitBudgetHasRoom(int budget) { return budget > 0; }

/** v10.2 routing rule: use the /phx/generate split path when units are present
    and the dedicated flag is on, even if the profile disabled llamaUseSplitBackend. */
inline bool shouldRouteUnitsToSplit(bool splitBackend, bool splitWhenUnits,
                                    bool unitsPresent) {
  return splitBackend || (splitWhenUnits && unitsPresent);
}

/** Plugin / module exchange is this packet: text content (enc payload)
    or already-encoded rows. No third protocol. */
inline void appendUnitQueryFromJson(std::vector<UnitQueryIO> &dst,
                                    const nlohmann::json &item) {
  if (item.is_string()) {
    appendUnitQuery(dst, unitQueryFromText(item.get<std::string>(), "text"));
    return;
  }
  if (!item.is_object()) return;
  if (item.contains("rows") && item["rows"].is_array()) {
    auto rows = jsonToUnitRows(item["rows"]);
    if (!rows.empty()) {
      appendUnitQuery(dst, unitQueryFromRows(std::move(rows),
                                             item.value("modality", "unit")));
      return;
    }
  }
  const std::string content = item.value("content", std::string());
  const std::string mod = item.value("modality", std::string("text"));
  if (!content.empty() && mod != "audio" && mod != "video" &&
      mod != "image")
    appendUnitQuery(dst, unitQueryFromText(content, mod));
}

inline void appendUnitQueriesFromJsonArray(std::vector<UnitQueryIO> &dst,
                                           const nlohmann::json &arr) {
  if (!arr.is_array()) return;
  for (const auto &item : arr)
    appendUnitQueryFromJson(dst, item);
}

/** Stable slot for chat / mission isolation on llama-server parallel slots. */
inline int slotFromInstanceKey(const std::string &key, int maxSlots) {
  maxSlots = std::max(1, maxSlots);
  std::hash<std::string> h;
  const size_t bucket = h(key) % static_cast<size_t>(maxSlots);
  return static_cast<int>(bucket);
}

inline int chatSlotId(const std::string &sessionId, int maxSlots) {
  return slotFromInstanceKey(std::string("chat:") + sessionId, maxSlots);
}

inline int missionSlotId(const std::string &scope, int maxSlots) {
  return slotFromInstanceKey(std::string("mission:") + scope, maxSlots);
}

struct UnitPipelineConfig {
  std::string loopMode{"unit"};
  std::string feedbackMode{"dec_enc"};
  bool autoFeedbackFallback{true};
  bool memoryEnabled{true};
  bool gnnEnabled{true};
  float memoryWeight{1.0f};
  float gnnWeight{1.0f};
  int ngramMerge{2};          /* window if packPrompt; 0/1 off, 2 or 3 */
  int ngramProtectLast{16};
  bool packPrompt{false};     /* default off: do not mean-pool token rows */
};

inline UnitPipelineConfig pipelineConfigFromJson(const nlohmann::json &opts) {
  UnitPipelineConfig cfg;
  if (!opts.is_object()) return cfg;
  if (opts.contains("loop_mode") && opts["loop_mode"].is_string())
    cfg.loopMode = opts["loop_mode"].get<std::string>();
  if (opts.contains("feedback_mode") && opts["feedback_mode"].is_string())
    cfg.feedbackMode = opts["feedback_mode"].get<std::string>();
  if (opts.contains("autoFeedbackFallback") &&
      opts["autoFeedbackFallback"].is_boolean())
    cfg.autoFeedbackFallback = opts["autoFeedbackFallback"].get<bool>();
  if (opts.contains("memoryEnabled") && opts["memoryEnabled"].is_boolean())
    cfg.memoryEnabled = opts["memoryEnabled"].get<bool>();
  if (opts.contains("gnnEnabled") && opts["gnnEnabled"].is_boolean())
    cfg.gnnEnabled = opts["gnnEnabled"].get<bool>();
  if (opts.contains("memoryWeight") && opts["memoryWeight"].is_number())
    cfg.memoryWeight = static_cast<float>(opts["memoryWeight"].get<double>());
  if (opts.contains("gnnWeight") && opts["gnnWeight"].is_number())
    cfg.gnnWeight = static_cast<float>(opts["gnnWeight"].get<double>());
  if (opts.contains("ngram_merge") && opts["ngram_merge"].is_number_integer())
    cfg.ngramMerge = opts["ngram_merge"].get<int>();
  if (opts.contains("ngramMerge") && opts["ngramMerge"].is_number_integer())
    cfg.ngramMerge = opts["ngramMerge"].get<int>();
  if (opts.contains("ngram_protect_last") &&
      opts["ngram_protect_last"].is_number_integer())
    cfg.ngramProtectLast = opts["ngram_protect_last"].get<int>();
  if (opts.contains("pack_prompt") && opts["pack_prompt"].is_boolean())
    cfg.packPrompt = opts["pack_prompt"].get<bool>();
  if (opts.contains("packPrompt") && opts["packPrompt"].is_boolean())
    cfg.packPrompt = opts["packPrompt"].get<bool>();
  if (cfg.memoryWeight <= 0.f) cfg.memoryEnabled = false;
  if (cfg.gnnWeight <= 0.f) cfg.gnnEnabled = false;
  if (cfg.ngramMerge < 0) cfg.ngramMerge = 0;
  if (cfg.ngramMerge > 3) cfg.ngramMerge = 3;
  if (cfg.ngramProtectLast < 0) cfg.ngramProtectLast = 0;
  if (cfg.ngramProtectLast > 128) cfg.ngramProtectLast = 128;
  return cfg;
}

}  // namespace inference
}  // namespace phoenix
