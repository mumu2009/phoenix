/* row_producer_gates.hpp - producer-side row-set diversity gates + slot budget.
 *
 * Why: doc/v10.1/rows_producer_and_path.md measures the shipped 16-position
 * packet at participation ratio 1.746/16, max pairwise cosine 0.984 and a
 * norm far from the model's token-embedding scale.  Such a packet is one
 * direction repeated: it cannot carry K distinct rows and decodes as a
 * generic prior.  The producer (`poolPayloadUnitRows` in
 * module_overrides/llama_split_backend_client.cpp) is where a packet can be
 * measured before it reaches the model.
 *
 * v10.1 in-product contract (rows_producer_and_path.md §4, applied):
 *   - the five gates are measured on the packet that would be attached:
 *       (a) participation ratio >= K/4
 *       (b) max pairwise cosine <= 0.90
 *       (c) >= 3 distinct shared-vocab ids
 *       (d) per-row norm == rowNormTarget +/- 10% (the producer already
 *           rescales, so this gate normally passes)
 *       (e) no row repeated xK / >= 2 distinct rows
 *   - the gates are NON-DESTRUCTIVE for the request: on shortfall the packet
 *     is recorded (`rowsDiversityShortfall`) and its K is REDUCED (fewer,
 *     more distinct rows) instead of dropping the whole request.  Failing
 *     closed is reserved for delivery failures (see RowsFailurePolicy).
 *   - the slot budget is planned from the server's real per-slot n_ctx and a
 *     bounded generation reserve; when rows do not fit, K shrinks and the
 *     shortfall is counted as rowsBudgetDropped (never "drop all rows" as the
 *     first resort).
 *
 * The header is header-only and pure (apart from std) so the gateway TUs and
 * the golden tests compile the exact same rules.
 */
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <string>
#include <vector>

#include "inference_unit_pipeline.hpp"

namespace phoenix {
namespace inference {

struct RowsDiversityConfig {
  int k = 8;                    /* positions the producer will emit        */
  double rowNormTarget = 0.55;  /* token-embedding scale                   */
  double normTol = 0.10;        /* +/-10% around the target                */
  double maxPairCos = 0.90;     /* two rows above this are one direction   */
  double repeatCos = 0.9995;    /* "same row" (one row repeated to fill K) */
  int minDistinctRows = 2;      /* K>=2 positions must be >=2 distinct rows */
  int minVocabIds = 3;          /* distinct shared-vocab ids per packet    */
  double vocabCos = 0.0;        /* floor for an id hit; 0 = pure argmax    */
};

struct RowsDiversity {
  int k = 0;
  int rows = 0;
  int distinctRows = 0;        /* distinct at repeatCos (exact duplicates) */
  int distinctRowsCos90 = 0;   /* distinct at maxPairCos (near-duplicates) */
  int distinctVocabIds = 0;
  bool vocabChecked = false;   /* false = no shared-vocab table available */
  double meanVocabCos = 0.0;
  double pr = 0.0;             /* participation ratio of the row Gram     */
  double maxPairCos = 0.0;
  double meanPairCos = 0.0;
  double meanNorm = 0.0;
  std::vector<std::string> shortfall;

  bool ok() const { return shortfall.empty(); }
};

inline double rowL2Norm(const std::vector<float> &r) {
  double s = 0.0;
  for (float v : r) s += static_cast<double>(v) * static_cast<double>(v);
  return std::sqrt(s);
}

inline double rowPairCos(const std::vector<float> &a,
                         const std::vector<float> &b) {
  const std::size_t n = std::min(a.size(), b.size());
  if (n == 0) return 0.0;
  double dot = 0.0, na = 0.0, nb = 0.0;
  for (std::size_t i = 0; i < n; ++i) {
    dot += static_cast<double>(a[i]) * static_cast<double>(b[i]);
    na += static_cast<double>(a[i]) * static_cast<double>(a[i]);
    nb += static_cast<double>(b[i]) * static_cast<double>(b[i]);
  }
  if (na <= 1e-12 || nb <= 1e-12) return 0.0;
  return dot / (std::sqrt(na) * std::sqrt(nb));
}

/* Jacobi eigenvalues of a small symmetric matrix (K <= 32 in practice). */
inline std::vector<double> rowsSymmetricEigenvalues(std::vector<double> a,
                                                    int n) {
  std::vector<double> out;
  if (n <= 0) return out;
  std::vector<std::vector<double>> m(n, std::vector<double>(n, 0.0));
  for (int i = 0; i < n; ++i)
    for (int j = 0; j < n; ++j) m[i][j] = a[(size_t)i * n + j];
  for (int sweep = 0; sweep < 64; ++sweep) {
    double off = 0.0;
    for (int i = 0; i < n; ++i)
      for (int j = i + 1; j < n; ++j) off += m[i][j] * m[i][j];
    if (off < 1e-18) break;
    for (int p = 0; p < n; ++p) {
      for (int q = p + 1; q < n; ++q) {
        if (std::fabs(m[p][q]) < 1e-15) continue;
        const double theta = (m[q][q] - m[p][p]) / (2.0 * m[p][q]);
        const double t = (theta >= 0 ? 1.0 : -1.0) /
                         (std::fabs(theta) + std::sqrt(theta * theta + 1.0));
        const double c = 1.0 / std::sqrt(t * t + 1.0);
        const double s = t * c;
        for (int r = 0; r < n; ++r) {
          const double mrp = m[r][p], mrq = m[r][q];
          m[r][p] = c * mrp - s * mrq;
          m[r][q] = s * mrp + c * mrq;
        }
        for (int r = 0; r < n; ++r) {
          const double mpr = m[p][r], mqr = m[q][r];
          m[p][r] = c * mpr - s * mqr;
          m[q][r] = s * mpr + c * mqr;
        }
      }
    }
  }
  for (int i = 0; i < n; ++i) out.push_back(m[i][i] > 0.0 ? m[i][i] : 0.0);
  return out;
}

/* Participation ratio: (sum lambda)^2 / sum lambda^2, lambda = eigenvalues of
   rows*rows^T.  Exactly 1.0 for one direction repeated, ~K for K orthogonal
   rows. */
inline double rowsParticipationRatio(
    const std::vector<std::vector<float>> &rows) {
  const int n = static_cast<int>(rows.size());
  if (n == 0) return 0.0;
  std::vector<double> gram((size_t)n * n, 0.0);
  for (int i = 0; i < n; ++i) {
    for (int j = i; j < n; ++j) {
      const double c = rowPairCos(rows[i], rows[j]);
      const double v = c * rowL2Norm(rows[i]) * rowL2Norm(rows[j]);
      gram[(size_t)i * n + j] = v;
      gram[(size_t)j * n + i] = v;
    }
  }
  const auto ev = rowsSymmetricEigenvalues(gram, n);
  double s1 = 0.0, s2 = 0.0;
  for (double v : ev) {
    s1 += v;
    s2 += v * v;
  }
  if (s2 <= 1e-30) return 0.0;
  return (s1 * s1) / s2;
}

/* Map one row to the nearest shared-vocab id (cosine against the embedding
   table).  Returns -1 when no vocab row reaches cfg.vocabCos. */
inline int nearestRowsVocabId(const std::vector<float> &row,
                              const std::vector<std::vector<float>> &vocab,
                              const std::vector<int> &ids,
                              const RowsDiversityConfig &cfg,
                              double *outCos = nullptr) {
  double best = -2.0;
  int bestId = -1;
  for (std::size_t i = 0; i < vocab.size(); ++i) {
    const double c = rowPairCos(row, vocab[i]);
    if (c > best) {
      best = c;
      bestId = i < ids.size() ? ids[i] : static_cast<int>(i);
    }
  }
  if (outCos) *outCos = best;
  return best >= cfg.vocabCos ? bestId : -1;
}

inline int countDistinctRowsAtCos(const std::vector<std::vector<float>> &rows,
                                  double threshold) {
  std::vector<int> seen;
  for (std::size_t i = 0; i < rows.size(); ++i) {
    bool same = false;
    for (int j : seen) {
      if (rowPairCos(rows[i], rows[j]) >= threshold) {
        same = true;
        break;
      }
    }
    if (!same) seen.push_back(static_cast<int>(i));
  }
  return static_cast<int>(seen.size());
}

inline RowsDiversity measureRowsDiversity(
    const std::vector<std::vector<float>> &rows,
    const RowsDiversityConfig &cfg,
    const std::vector<std::vector<float>> *vocab = nullptr,
    const std::vector<int> *vocabIds = nullptr) {
  RowsDiversity d;
  d.k = cfg.k;
  d.rows = static_cast<int>(rows.size());
  if (rows.empty()) {
    d.shortfall.push_back("empty");
    return d;
  }
  /* (d) per-row norm */
  d.meanNorm = meanUnitRowNorm(rows);
  const double lo = cfg.rowNormTarget * (1.0 - cfg.normTol);
  const double hi = cfg.rowNormTarget * (1.0 + cfg.normTol);
  bool normBad = false;
  for (const auto &r : rows) {
    const double n = rowL2Norm(r);
    if (n < lo || n > hi) normBad = true;
  }
  if (normBad) d.shortfall.push_back("row-norm");
  /* (b) pairwise cosine */
  double mx = -2.0, sum = 0.0;
  int pairs = 0;
  bool repeated = false;
  for (std::size_t i = 0; i < rows.size(); ++i) {
    for (std::size_t j = i + 1; j < rows.size(); ++j) {
      const double c = rowPairCos(rows[i], rows[j]);
      if (c > mx) mx = c;
      sum += c;
      ++pairs;
      if (c >= cfg.repeatCos) repeated = true;
    }
  }
  /* A single-row packet has no pair cosine; do not fail it on gate (b). */
  d.maxPairCos = pairs ? mx : 0.0;
  d.meanPairCos = pairs ? sum / pairs : 0.0;
  if (pairs && d.maxPairCos > cfg.maxPairCos)
    d.shortfall.push_back("max-pair-cos");
  /* (e) one row per position / no row repeated xK */
  d.distinctRows = countDistinctRowsAtCos(rows, cfg.repeatCos);
  d.distinctRowsCos90 = countDistinctRowsAtCos(rows, cfg.maxPairCos);
  const bool repeatedFill =
      repeated && d.distinctRows <= 1 && d.rows >= std::max(2, cfg.k);
  if (repeatedFill) d.shortfall.push_back("row-repeated-xK");
  if (d.distinctRows < std::min(cfg.minDistinctRows, d.rows))
    d.shortfall.push_back("too-few-distinct-rows");
  /* (a) participation ratio */
  d.pr = rowsParticipationRatio(rows);
  const double prMin = rows.size() >= 2 ? cfg.k / 4.0 : 0.0;
  if (rows.size() >= 2 && d.pr < prMin) d.shortfall.push_back("participation");
  /* (c) distinct shared-vocab ids (only when a vocab table is available) */
  if (vocab && vocabIds && !vocab->empty()) {
    d.vocabChecked = true;
    std::vector<int> ids;
    double cosSum = 0.0;
    for (const auto &r : rows) {
      double nc = 0.0;
      const int id = nearestRowsVocabId(r, *vocab, *vocabIds, cfg, &nc);
      cosSum += nc;
      if (id >= 0 && std::find(ids.begin(), ids.end(), id) == ids.end())
        ids.push_back(id);
    }
    d.meanVocabCos = cosSum / (double)rows.size();
    d.distinctVocabIds = static_cast<int>(ids.size());
    if (d.distinctVocabIds < cfg.minVocabIds)
      d.shortfall.push_back("shared-vocab-ids");
  }
  return d;
}

inline std::string joinRowsGateNames(const std::vector<std::string> &names) {
  std::string out;
  for (const auto &n : names) {
    if (!out.empty()) out.push_back(',');
    out += n;
  }
  return out;
}

/* K after a diversity shortfall.  The packet is not thrown away: it is
   reduced to the number of independent rows it actually carries.  A rank-1
   packet therefore becomes the gist row alone (K=1) instead of K copies. */
inline int reducedKForDiversity(const RowsDiversity &d, int k) {
  if (k <= 1) return 1;
  int target = k;
  if (!d.ok()) {
    if (d.pr > 0.0) {
      const int byPr = static_cast<int>(std::floor(d.pr * 4.0));
      target = std::min(target, std::max(1, byPr));
    }
    target = std::min(target, std::max(1, d.distinctRowsCos90));
    if (!d.shortfall.empty() && target >= k) target = std::max(1, k - 1);
  }
  return std::max(1, std::min(k, target));
}

/* Drop exact duplicates (keep first) and rescale to the target norm.  This is
   the only repair the producer applies to the packet itself; diversity comes
   from the reduction above (or substitute rows at the call site). */
inline std::vector<std::vector<float>> normalizeAndDedupRows(
    std::vector<std::vector<float>> rows, const RowsDiversityConfig &cfg,
    std::vector<std::string> *actions) {
  std::vector<std::vector<float>> out;
  for (auto &r : rows) {
    bool dup = false;
    for (const auto &k : out) {
      if (rowPairCos(r, k) >= cfg.repeatCos) {
        dup = true;
        break;
      }
    }
    if (!dup) out.push_back(std::move(r));
  }
  if (out.size() != rows.size() && actions)
    actions->push_back("dropped-exact-duplicates");
  const std::size_t scaled = scaleUnitRowsToNorm(out, (float)cfg.rowNormTarget);
  if (scaled > 0 && actions) actions->push_back("rescaled-to-target-norm");
  return out;
}

/* ---------------------------------------------------------------- budget --- */

/* Adaptive rows budget (rows_producer_and_path.md §4.5 / user fix 2).
   `nCtxSlot` is the server's REAL per-slot n_ctx (from /props).  The
   configured slot is a conservative cap (a deployment can promise less than
   the server holds; the server can also be restarted with more parallel
   slots than the client expects).  Generation gets a bounded reserve, then
   rows get what is left; when rows do not fit, K shrinks (grantedRows) and
   the difference is rowsBudgetDropped. */
struct RowsBudgetPlan {
  int nCtxSlot = 0;        /* real per-slot n_ctx (server)                  */
  int slotCtxTokens = 0;   /* effective slot: min(real, configured)        */
  int promptTokens = 0;    /* prompt estimate used by the plan             */
  int genReserve = 0;      /* bounded generation reserve                   */
  int rowsBudget = 0;      /* positions available for rows (0 = none)      */
  int desiredRows = 0;
  int grantedRows = 0;
  int rowsBudgetDropped = 0;

  bool hasRoom() const { return rowsBudget > 0; }
};

inline RowsBudgetPlan planRowsBudget(int nCtxSlot, int configuredSlot,
                                     int promptChars, double charsPerToken,
                                     int maxTokens, int tipExtra,
                                     int desiredRows, int maxRowsOverride) {
  RowsBudgetPlan p;
  p.nCtxSlot = std::max(64, nCtxSlot > 0 ? nCtxSlot : 682);
  const int configured = configuredSlot > 0 ? configuredSlot : p.nCtxSlot;
  p.slotCtxTokens = std::max(64, std::min(p.nCtxSlot, configured));
  const double cpt = charsPerToken > 0.5 ? charsPerToken : 6.0;
  p.promptTokens = promptChars > 0
                       ? static_cast<int>(
                             std::ceil(static_cast<double>(promptChars) / cpt))
                       : 1;
  const int tip = tipExtra > 0 ? tipExtra : 0;
  /* Bounded reserve: generation is real, but it may not eat more than half
     the slot.  This is what stopped the "256 reserve on a 682 slot leaves no
     room for 16 rows" failure. */
  const int wantedReserve = std::max(1, maxTokens) + 8 + tip;
  const int halfSlot = std::max(16, p.slotCtxTokens / 2);
  p.genReserve = std::max(16, std::min(wantedReserve, halfSlot));
  int rows = p.slotCtxTokens - p.promptTokens - p.genReserve;
  if (rows <= 0) {
    /* Second chance with a floor reserve (still non-zero generation): send
       fewer rows rather than all-or-nothing. */
    const int floorReserve = std::min(p.genReserve, 32 + tip);
    rows = p.slotCtxTokens - p.promptTokens - floorReserve;
  }
  if (maxRowsOverride > 0) rows = std::min(rows, maxRowsOverride);
  p.desiredRows = std::max(0, desiredRows);
  p.rowsBudget = std::max(0, rows);
  p.grantedRows = std::min(p.desiredRows, p.rowsBudget);
  p.rowsBudgetDropped = std::max(0, p.desiredRows - p.grantedRows);
  return p;
}

/* ----------------------------------------------------- delivery fail-closed --- */

/* What to do when the unit path did not deliver while rows were prepared.
   positionsSent <= 0: the text heal path may run (nothing to lose).
   positionsSent > 0 : retry the unit path if the error looks transient, and
   otherwise FAIL CLOSED - never let a /completion text answer stand in for a
   rows run.  `fallbackAllowed` stays false for every rows-bearing failure;
   the only allowed "fallback" is the retry itself. */
struct RowsFailurePolicy {
  bool retry = false;
  bool failClosed = false;
  bool fallbackAllowed = false;
};

inline bool isRetryableRowsError(const std::string &err) {
  return err.find("status 5") != std::string::npos ||
         err.find("status 429") != std::string::npos ||
         err.find("connect") != std::string::npos ||
         err.find("connection") != std::string::npos ||
         err.find("reset") != std::string::npos ||
         err.find("broken pipe") != std::string::npos;
}

inline RowsFailurePolicy rowsFailurePolicy(int positionsSent, bool aborted,
                                           const std::string &error,
                                           bool retryEnabled) {
  RowsFailurePolicy p;
  if (positionsSent <= 0) {
    p.fallbackAllowed = true; /* text path: nothing to drop */
    return p;
  }
  if (aborted) {
    p.failClosed = true;
    return p;
  }
  p.retry = retryEnabled && isRetryableRowsError(error);
  p.failClosed = true; /* always: no silent text answer for a rows run */
  return p;
}

}  // namespace inference
}  // namespace phoenix
