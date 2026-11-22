/* corpus_dedupe.hpp - unit-identity dedupe for the robots/wikitext ingest.
 *
 * Why this exists (v10.1 A15 follow-up):
 *   seedGnnGraphFromRobotsCorpus() re-ingested the same robots/seeds.txt unit
 *   every heartbeat tick.  The emotion_history rows were therefore the same
 *   one corpus unit repeated with an ever-increasing turn number: storage was
 *   temporally real but the "corpus" channel carried no new data.
 *
 * The dedupe key is the CONTENT (file name + unit text), never the unit index:
 * a robots file can be re-chunked/re-ordered without resurrecting old units,
 * and genuinely new/changed units still get one ingest + one history row.
 *
 * The cursor is the offset into the deterministic corpus order (collect() has
 * an "offset" option); unit keys are kept as a bounded FIFO set so a cursor
 * reset (file changed) does not re-persist already-seen units.
 *
 * This header is header-only and has no Phoenix runtime dependency so the
 * dedupe contract can be unit-tested in a sidecar harness.
 */
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

namespace phoenix {
namespace corpus {

/* FNV-1a 64-bit.  Stable across runs/platforms (no std::hash randomisation). */
inline uint64_t fnv1a64(const std::string &data,
                        uint64_t seed = 1469598103934665603ull) {
  uint64_t h = seed;
  for (unsigned char c : data) {
    h ^= static_cast<uint64_t>(c);
    h *= 1099511628211ull;
  }
  return h;
}

inline std::string fnv1a64Hex(const std::string &data,
                              uint64_t seed = 1469598103934665603ull) {
  char buf[17];
  std::snprintf(buf, sizeof(buf), "%016llx",
                static_cast<unsigned long long>(fnv1a64(data, seed)));
  buf[16] = '\0';
  return std::string(buf);
}

/* Unit identity: file + content.  Ids/indices are deliberately excluded. */
inline std::string unitKey(const std::string &file, const std::string &text) {
  const std::string seed = file + "\x1f";
  return fnv1a64Hex(seed, 1469598103934665603ull) + fnv1a64Hex(text);
}

/* One file in the corpus fingerprint. */
struct CorpusFileStamp {
  std::string name;
  uint64_t size{0};
  int64_t mtimeMs{0};
};

/* Fingerprint of the corpus layout + mtimes.  A change means a re-scan is
 * needed (cursor reset); unit keys still prevent duplicate persistence. */
inline std::string corpusFingerprint(std::vector<CorpusFileStamp> files) {
  std::sort(files.begin(), files.end(),
            [](const CorpusFileStamp &a, const CorpusFileStamp &b) {
              return a.name < b.name;
            });
  std::string acc;
  for (const auto &f : files) {
    acc += f.name;
    acc += '|';
    acc += std::to_string(f.size);
    acc += '|';
    acc += std::to_string(f.mtimeMs);
    acc += '\n';
  }
  return fnv1a64Hex(acc);
}

/* Is this unit key already recorded in the stamp's bounded key set? */
inline bool stampHasUnitKey(const nlohmann::json &stamp,
                            const std::string &key) {
  if (!stamp.is_object()) return false;
  auto it = stamp.find("unit_keys");
  if (it == stamp.end() || !it->is_array()) return false;
  for (const auto &v : *it) {
    if (v.is_string() && v.get_ref<const std::string &>() == key) return true;
  }
  return false;
}

/* Record a key (FIFO eviction beyond cap so the stamp stays small). */
inline void stampRememberUnitKey(nlohmann::json &stamp, const std::string &key,
                                 size_t cap = 8192) {
  if (!stamp.is_object()) stamp = nlohmann::json::object();
  auto &keys = stamp["unit_keys"];
  if (!keys.is_array()) keys = nlohmann::json::array();
  for (const auto &v : keys) {
    if (v.is_string() && v.get_ref<const std::string &>() == key) return;
  }
  keys.push_back(key);
  if (keys.size() > cap) {
    nlohmann::json trimmed = nlohmann::json::array();
    const size_t first = keys.size() - cap;
    for (size_t i = first; i < keys.size(); ++i) trimmed.push_back(keys[i]);
    keys = std::move(trimmed);
  }
}

/* Decision for one collected page. */
struct CorpusPagePlan {
  /* Indices into the page whose unit is genuinely new (persist these). */
  std::vector<size_t> ingest;
  /* Page entries whose key was already recorded (skip persistence). */
  size_t duplicates{0};
  /* Offset to pass to collect() next time when the page was full. */
  int nextCursor{0};
  /* The page ended early: this file has been consumed up to its end. */
  bool endOfCorpus{false};
};

/* planCorpusPage(stamp, pageKeys, cursor, maxDocs)
 *
 * pageKeys[i] is the unit key of the i-th document of the page returned by
 * collect({offset=cursor, limit=maxDocs}).  The cursor advances by the page
 * size even when every unit is a duplicate, so a re-scan makes progress.
 */
inline CorpusPagePlan planCorpusPage(const nlohmann::json &stamp,
                                     const std::vector<std::string> &pageKeys,
                                     int cursor, int maxDocs) {
  CorpusPagePlan plan;
  const int n = static_cast<int>(pageKeys.size());
  plan.nextCursor = cursor + n;
  plan.endOfCorpus = (maxDocs > 0 && n < maxDocs) || n == 0;
  for (int i = 0; i < n; ++i) {
    if (stampHasUnitKey(stamp, pageKeys[static_cast<size_t>(i)])) {
      ++plan.duplicates;
    } else {
      plan.ingest.push_back(static_cast<size_t>(i));
    }
  }
  return plan;
}

}  // namespace corpus
}  // namespace phoenix
