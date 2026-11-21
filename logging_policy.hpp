/* logging_policy.hpp - pure volume-control policy for LoggerCXX (v10.4).

   Problem: the debug log (`runtime_debug.log`) is dominated by high-frequency
   COMPUTE lines from the sqlite KV wrapper (`kv get/put/del/entries ns=...`,
   `db infer cache ...`).  With `main.logMode=debug` that is ~7-11 MB/min of
   mostly duplicate forensic noise, while crash-relevant lines are rare.

   Policy (all pure, unit-testable; LoggerCXX applies it while holding its mu_):

     - `logging.debugSampleRate` (default 1.0): deterministic decimation for
       non-crash lines.  rate<=0 drops all sampled lines, rate>=1 keeps all.
       Sampling is deterministic (every Nth line) so a sample is reproducible.
     - `logging.verboseTags` (default: kv/db-infer/io-matrix/mission-genome):
       comma-separated substrings.  A non-crash line whose value matches one is
       DEMOTED to the separate `runtime_debug.verbose.log` sink instead of the
       main debug log (crash evidence is preserved, the main log stays small).
     - `logging.verboseSampleRate` (default 0.1): decimation inside the
       `.verbose` sink so even the demoted firehose does not fill the disk.
     - crash-relevant types (FATAL/ERROR/WARNING/SECURITY) are NEVER sampled or
       demoted.  Rotation notes are written to the main log verbatim.
*/
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace phoenix {
namespace logging {

inline double clampSampleRate(double rate) {
  if (!(rate > 0.0)) return 0.0;
  if (rate > 1.0) return 1.0;
  return rate;
}

/* Number of lines per kept line (1 = keep all, 10 = keep 1 in 10).  Returns 0
   when the rate disables the sink entirely (rate <= 0). */
inline std::uint64_t sampleDivisor(double rate) {
  const double r = clampSampleRate(rate);
  if (r <= 0.0) return 0;
  if (r >= 1.0) return 1;
  double d = 1.0 / r;
  if (d < 1.0) d = 1.0;
  return static_cast<std::uint64_t>(d + 0.5);
}

/* Deterministic sampling: seq is a 1-based per-sink counter. */
inline bool shouldEmitSample(std::uint64_t seq, double rate) {
  const std::uint64_t divisor = sampleDivisor(rate);
  if (divisor == 0) return false;
  if (divisor == 1) return true;
  return (seq % divisor) == 0;
}

inline std::vector<std::string> splitTagList(const std::string &csv) {
  std::vector<std::string> out;
  std::string cur;
  for (char ch : csv) {
    if (ch == ',') {
      if (!cur.empty()) out.push_back(cur);
      cur.clear();
    } else {
      cur.push_back(ch);
    }
  }
  if (!cur.empty()) out.push_back(cur);
  return out;
}

inline std::string toLowerAscii(const std::string &s) {
  std::string out = s;
  for (char &c : out) {
    if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
  }
  return out;
}

/* Case-insensitive substring match against the comma-separated tag list. */
inline bool matchesVerboseTag(const std::string &value,
                              const std::string &tagsCsv) {
  if (tagsCsv.empty() || value.empty()) return false;
  const std::string lowerValue = toLowerAscii(value);
  for (const std::string &tag : splitTagList(tagsCsv)) {
    if (tag.empty()) continue;
    if (lowerValue.find(toLowerAscii(tag)) != std::string::npos) return true;
  }
  return false;
}

inline std::string defaultVerboseTags() {
  return "kv put,kv get,kv del,kv entries,db infer cache,[io-matrix],[mission-genome]";
}
inline double defaultDebugSampleRate() { return 1.0; }
inline double defaultVerboseSampleRate() { return 0.1; }

}  // namespace logging
}  // namespace phoenix
