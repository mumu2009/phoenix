/* cross_context_memory.hpp - explicit cross-context long-term memory (v8.x)

   Context isolation rule (see doc/v8.3/context_isolation.md):
   - PER-CONTEXT state (workspace, deliverable, plan, sensations, appraisal)
     is strictly separated by contextTag (mission:<id> / chat:<session>);
   - CROSS-CONTEXT memory (this module + GNN graph + mission experience)
     is the ONE place contexts may exchange knowledge.  Chat turns and
     finished missions deposit captions + optional unit-query rows; new
     contexts recall entries and inject them as unit-query I/O (not
     prompt text). Live per-context state never leaks.

   Storage: one JSON file (default runtime_store/cross_context_memory.json),
   capped at 500 entries.  Retrieval: word-set overlap (cheap, no external
   embedding dependency - safe for header-only / gtest compilation). */
#pragma once

#include <algorithm>
#include <cctype>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "replica_trace.hpp"

namespace phoenix {
namespace memory {

struct CcmEntry {
    std::string sourceTag;  /* "chat:<session>" or "mission:<id>" */
    std::string text;       /* retrieval key / caption — not infer I/O */
    uint64_t atMs{0};
    std::string modality{"text"}; /* text | audio | video | image | unit */
    std::vector<std::vector<float>> unitQuery; /* E-space rows when already enc'd */
    /* Copy lineage. Overlap retrieval does not set these. */
    int fecundity{0};
    int longevity{1};
    int streak{0};
    /* Value prior (2026-12-12, default-off): imp_value + imp_rare, clamped to
       [0,2] and computed once at write time.  It is only read by ccmRecall()
       when crossContextMemory.importanceBias > 0; 0.0 keeps the old ranking
       byte-for-byte.  Legacy entries load with 0.0. */
    float importance{0.f};
};

inline std::vector<CcmEntry> ccmLoad(const std::string &storePath) {
    std::vector<CcmEntry> out;
    std::ifstream in(storePath);
    if (!in) return out;
    nlohmann::json j;
    /* A 0-byte / truncated store (interrupted save) used to throw
       parse_error.101 out of every post-draft mission tick, starving the
       loop before any LLM call.  Recall nothing instead. */
    try {
        in >> j;
    } catch (const std::exception &) {
        return out;
    }
    if (!j.is_array()) return out;
    for (const auto &e : j) {
        if (!e.is_object()) continue;
        CcmEntry ce{e.value("sourceTag", std::string()),
                    e.value("text", std::string()),
                    e.value("atMs", 0ull),
                    e.value("modality", std::string("text")),
                    {},
                    e.value("fecundity", 0),
                    e.value("longevity", 1),
                    e.value("streak", 0)};
        if (e.contains("unitQuery") && e["unitQuery"].is_array()) {
            for (const auto &row : e["unitQuery"]) {
                if (!row.is_array()) continue;
                std::vector<float> v;
                for (const auto &x : row) {
                    if (x.is_number())
                        v.push_back(static_cast<float>(x.get<double>()));
                }
                if (!v.empty()) ce.unitQuery.push_back(std::move(v));
            }
        }
        double imp = e.value("importance", 0.0);
        if (!std::isfinite(imp)) imp = 0.0;
        ce.importance = static_cast<float>(std::max(0.0, std::min(2.0, imp)));
        out.push_back(std::move(ce));
    }
    return out;
}

inline void ccmSave(const std::string &storePath,
                    const std::vector<CcmEntry> &entries) {
    std::filesystem::create_directories(
        std::filesystem::path(storePath).parent_path());
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &e : entries) {
        nlohmann::json item{{"sourceTag", e.sourceTag},
                            {"text", e.text},
                            {"atMs", e.atMs},
                            {"modality", e.modality.empty() ? "text" : e.modality},
                            {"fecundity", e.fecundity},
                            {"longevity", e.longevity},
                            {"streak", e.streak},
                            {"importance", e.importance}};
        if (!e.unitQuery.empty())
            item["unitQuery"] = e.unitQuery;
        arr.push_back(std::move(item));
    }
    std::ofstream out(storePath);
    out << arr.dump(2);
}

/* Lower-cased alphanumeric word tokens.  Shared by overlap and by the value
   prior so both use exactly the same tokenisation. */
inline std::vector<std::string> ccmWords(const std::string &s) {
    std::vector<std::string> w;
    std::string cur;
    for (const char c : s) {
        const bool alpha = (c >= 'a' && c <= 'z') ||
                           (c >= 'A' && c <= 'Z') ||
                           (c >= '0' && c <= '9');
        if (alpha) {
            cur.push_back(static_cast<char>(::tolower(c)));
        } else if (!cur.empty()) {
            w.push_back(cur);
            cur.clear();
        }
    }
    if (!cur.empty()) w.push_back(cur);
    return w;
}

/* Word-set overlap between two texts (same cheap metric as the mission
   experience store). */
inline double ccmOverlap(const std::string &a, const std::string &b) {
    auto va = ccmWords(a);
    auto vb = ccmWords(b);
    if (va.empty() || vb.empty()) return 0.0;
    std::sort(va.begin(), va.end());
    std::sort(vb.begin(), vb.end());
    size_t i = 0, j = 0, inter = 0;
    while (i < va.size() && j < vb.size()) {
        if (va[i] == vb[j]) { ++inter; ++i; ++j; }
        else if (va[i] < vb[j]) ++i;
        else ++j;
    }
    const size_t un = va.size() + vb.size() - inter;
    return un == 0 ? 0.0 : static_cast<double>(inter) / static_cast<double>(un);
}

/* imp_value: fraction of word tokens that carry a checkable value (a token
   with an ASCII digit; percent / date / money tokens reduce to their digit
   runs, so each counts).  Range [0,1]. */
inline double ccmValueDensity(const std::string &text) {
    const auto w = ccmWords(text);
    if (w.empty()) return 0.0;
    size_t hit = 0;
    for (const auto &t : w) {
        for (const char c : t) {
            if (c >= '0' && c <= '9') { ++hit; break; }
        }
    }
    return static_cast<double>(hit) / static_cast<double>(w.size());
}

/* imp_rare: mean inverse document frequency of the text's unique tokens in
   `corpusTok` (the store at write time, including this deposit), normalised by
   log2(N+1) so the whole importance stays in [0,2].  Deterministic; no corpus
   file and no embedding model needed. */
inline double ccmRarityDensity(
    const std::string &text,
    const std::vector<std::vector<std::string>> &corpusTok) {
    const auto mine = ccmWords(text);
    if (mine.empty()) return 0.0;
    std::map<std::string, int> df;
    for (const auto &set : corpusTok) {
        std::vector<std::string> u = set;
        std::sort(u.begin(), u.end());
        u.erase(std::unique(u.begin(), u.end()), u.end());
        for (const auto &t : u) ++df[t];
    }
    std::vector<std::string> uniq = mine;
    std::sort(uniq.begin(), uniq.end());
    uniq.erase(std::unique(uniq.begin(), uniq.end()), uniq.end());
    const double n = static_cast<double>(std::max<size_t>(corpusTok.size(), 1));
    double r = 0.0;
    for (const auto &t : uniq) {
        const auto it = df.find(t);
        const double d = (it == df.end()) ? 0.0 : static_cast<double>(it->second);
        r += -std::log2((d + 1.0) / (n + 1.0));
    }
    r /= static_cast<double>(uniq.size());
    if (n <= 1.0) return 0.0;
    return std::max(0.0, std::min(1.0, r / std::log2(n + 1.0)));
}

/* importance = imp_value + imp_rare, clamped to [0,2] (the peer's value prior,
   computed at deposit time and stored on the entry). */
inline double ccmImportanceScore(
    const std::string &text,
    const std::vector<std::vector<std::string>> &corpusTok) {
    return std::max(0.0, std::min(2.0,
                                  ccmValueDensity(text) +
                                      ccmRarityDensity(text, corpusTok)));
}

/* Deposit one cross-context memory entry (cap 500, newest kept).  Callers:
   chat pipeline after each turn, mission done branch after completion. */
inline void ccmRememberUnit(const std::string &storePath,
                            const std::string &sourceTag,
                            const std::string &text,
                            const std::string &modality,
                            const std::vector<std::vector<float>> &unitQuery) {
    static std::mutex mu;
    std::lock_guard<std::mutex> lock(mu);
    auto entries = ccmLoad(storePath);
    /* A new deposit is a later text. It can copy an older entry. Word
       overlap is not that event. */
    for (auto &older : entries) {
        phoenix::memetic::LineageState life{older.fecundity, older.longevity,
                                            older.streak};
        phoenix::memetic::lineageObserve(
            life, phoenix::memetic::judgeCopy(older.text, text),
            !sourceTag.empty() && sourceTag != older.sourceTag);
        older.fecundity = life.fecundity;
        older.longevity = life.longevity;
        older.streak = life.streak;
    }
    /* Value prior at write time: imp_value + imp_rare over the store as it is
       now (plus this deposit).  Stored on the entry; retrieval ignores it
       unless the caller asks for a non-zero importanceBias. */
    std::vector<std::vector<std::string>> tokSets;
    tokSets.reserve(entries.size() + 1);
    for (const auto &older : entries) tokSets.push_back(ccmWords(older.text));
    tokSets.push_back(ccmWords(text));
    const float imp = static_cast<float>(ccmImportanceScore(text, tokSets));
    entries.push_back({sourceTag, text, 0,
                       modality.empty() ? "text" : modality, unitQuery, 0, 1,
                       0});
    entries.back().importance = imp;
    if (entries.size() > 500) entries.erase(entries.begin());
    ccmSave(storePath, entries);
}

inline void ccmRemember(const std::string &storePath,
                        const std::string &sourceTag,
                        const std::string &text) {
    ccmRememberUnit(storePath, sourceTag, text, "text", {});
}

/* Mission write-path gate (eng_fix_recall_contamination): mission text
   that shares no vocabulary with the mission goal is a foreign theme
   bled in from another mission's recall. Refuse to store it under this
   mission's tag. Chat deposits have no goal and never use this gate. */
inline bool ccmMissionTextRelevant(const std::string &goal,
                                   const std::string &text) {
    if (goal.empty() || text.empty()) return false;
    return ccmOverlap(goal, text) > 0.0;
}

inline std::string chatSourceTag(const std::string &sessionId) {
    if (sessionId.empty())
        return {};
    if (sessionId.rfind("chat:", 0) == 0)
        return sessionId;
    return std::string("chat:") + sessionId;
}

/* Live chat increments stay in their own session. Mission / corpus /
   finished-mission tags may still cross. An empty callerTag is a
   mission-style recall: skip every chat:* deposit. */
inline bool ccmAllowForCaller(const CcmEntry &e, const std::string &callerTag) {
    if (e.sourceTag.rfind("chat:", 0) != 0)
        return true;
    if (callerTag.rfind("chat:", 0) != 0)
        return false;
    return e.sourceTag == callerTag;
}

inline constexpr const char kScopeCanaryPrefix[] = "SCOPECANARY-";
inline constexpr size_t kScopeCanaryPrefixLen = 12;

inline size_t scopeCanaryTokenEnd(const std::string &s, size_t pos) {
    size_t end = pos + kScopeCanaryPrefixLen;
    while (end < s.size()) {
        const unsigned char c = static_cast<unsigned char>(s[end]);
        if (!(std::isalnum(c) || c == '-' || c == '_'))
            break;
        ++end;
    }
    return end;
}

inline bool isMissionScopeCanary(const std::string &tok) {
    return tok.rfind("SCOPECANARY-MISSION-", 0) == 0;
}

inline bool isChatScopeCanary(const std::string &tok) {
    return tok.rfind("SCOPECANARY-CHAT-", 0) == 0;
}

/* Chat must not inject or echo a just-finished mission canary.
   SCOPECANARY-MISSION-* is always foreign on the chat path.
   SCOPECANARY-CHAT-* stays only when the current user text asked for it. */
inline bool isForeignScopeCanary(const std::string &tok,
                                 const std::string &ownUserText) {
    if (tok.size() < kScopeCanaryPrefixLen ||
        tok.compare(0, kScopeCanaryPrefixLen, kScopeCanaryPrefix) != 0)
        return false;
    if (isMissionScopeCanary(tok))
        return true;
    if (isChatScopeCanary(tok))
        return ownUserText.find(tok) == std::string::npos;
    return ownUserText.find(tok) == std::string::npos;
}

/* Drop dialog increments that belong to another chat session, and any
   line that still carries SCOPECANARY-MISSION-*. Used on contextHint /
   graph leftovers so a stale frontend dump cannot put B/C or a finished
   mission canary into the next generate context. */
inline std::string retainOwnChatIncrements(const std::string &text,
                                           const std::string &ownUserText) {
    if (text.empty())
        return text;
    std::istringstream in(text);
    std::ostringstream out;
    std::string line;
    bool wrote = false;
    while (std::getline(in, line)) {
        if (line.find("[Cross-session history]") != std::string::npos)
            continue;
        bool dropForeign = false;
        for (size_t pos = line.find(kScopeCanaryPrefix);
             pos != std::string::npos;
             pos = line.find(kScopeCanaryPrefix, pos + kScopeCanaryPrefixLen)) {
            const size_t end = scopeCanaryTokenEnd(line, pos);
            const std::string tok = line.substr(pos, end - pos);
            if (isForeignScopeCanary(tok, ownUserText)) {
                dropForeign = true;
                break;
            }
        }
        if (dropForeign)
            continue;
        if (wrote)
            out << '\n';
        out << line;
        wrote = true;
    }
    return out.str();
}

/* Strip SCOPECANARY-MISSION-<id> tokens that belong to OTHER missions.
   A recalled foreign deposit must not carry its mission canary into the
   new mission's prompt — the model echoes it and the old mission's
   marker pollutes the new deliverable. ownMissionId is the bare id
   (no "mission:" prefix); children share the parent id. */
inline std::string eraseForeignMissionCanaries(const std::string &text,
                                               const std::string &ownMissionId) {
    if (text.empty() || ownMissionId.empty())
        return text;
    const std::string ownCanary =
        std::string("SCOPECANARY-MISSION-") + ownMissionId;
    std::string out = text;
    for (size_t pos = 0;
         (pos = out.find(kScopeCanaryPrefix, pos)) != std::string::npos;) {
        const size_t end = scopeCanaryTokenEnd(out, pos);
        const std::string tok = out.substr(pos, end - pos);
        if (isMissionScopeCanary(tok) && tok != ownCanary) {
            out.erase(pos, end - pos);
            continue;
        }
        pos = end;
    }
    return out;
}

/* Remove foreign SCOPECANARY-* tokens. Covers CHAT and MISSION: prompt,
   CCM captions, units, and the visible reply. Mission canaries are
   always erased on the chat path. */
inline std::string eraseForeignChatCanaries(const std::string &text,
                                            const std::string &ownUserText) {
    if (text.empty())
        return text;
    std::string out = text;
    for (size_t pos = 0; (pos = out.find(kScopeCanaryPrefix, pos)) !=
                         std::string::npos;) {
        const size_t end = scopeCanaryTokenEnd(out, pos);
        const std::string tok = out.substr(pos, end - pos);
        if (isForeignScopeCanary(tok, ownUserText)) {
            out.erase(pos, end - pos);
            continue;
        }
        pos = end;
    }
    return out;
}

/* Recall the top-k entries the query touches. Overlap is the index.
   An admitted lineage (copied by two distinct carriers, and alive for at
   least one copy) sorts ahead of a one-off entry with the same
   overlap floor. callerTag isolates chat<->chat. Chat callers also lose
   SCOPECANARY-MISSION-* from mission deposits.

   Value prior (default OFF, 2026-12-12): when importanceBias > 0 the sort key
   is `ccmOverlap(...) + importanceBias * e.importance`; with importanceBias =
   0.0 (the default and the production config) the key is exactly the raw
   overlap, so the old ranking is reproduced bit-for-bit.  The 0.05 admission
   floor stays on the raw overlap: the prior reorders what the query already
   touches, it does not pull in unrelated entries. */
inline std::vector<CcmEntry> ccmRecall(const std::string &storePath,
                                       const std::string &query, size_t k = 3,
                                       const std::string &callerTag = {},
                                       double importanceBias = 0.0) {
    const auto entries = ccmLoad(storePath);
    const double bias = std::isfinite(importanceBias) ? importanceBias : 0.0;
    struct Scored {
        double rank;
        double overlap;
        CcmEntry entry;
    };
    std::vector<Scored> scored;
    for (const auto &e : entries) {
        if (!ccmAllowForCaller(e, callerTag))
            continue;
        const double ov = ccmOverlap(query, e.text);
        /* Admission floor on the RAW overlap, applied before the prior: the
           value bias may reorder touched entries, never admit an unrelated
           one.  At bias 0 this is equivalent to the old in-loop break (the
           sort is overlap-descending, so every later entry was <= 0.05 too). */
        if (ov <= 0.05)
            continue;
        const double imp = std::isfinite(e.importance)
                               ? static_cast<double>(e.importance)
                               : 0.0;
        scored.push_back({ov + bias * imp, ov, e});
    }
    std::sort(scored.begin(), scored.end(),
              [](const Scored &a, const Scored &b) {
                const bool am = phoenix::memetic::lineageAdmitted(
                    {a.entry.fecundity, a.entry.longevity, a.entry.streak});
                const bool bm = phoenix::memetic::lineageAdmitted(
                    {b.entry.fecundity, b.entry.longevity, b.entry.streak});
                if (am != bm)
                  return am;
                if (a.rank != b.rank)
                  return a.rank > b.rank;
                if (a.overlap != b.overlap)
                  return a.overlap > b.overlap;
                /* Same overlap. Among admitted lineages the two-type
                   replicator step ranks fecundity * longevity first.
                   Fitness is longevity. Frequency is fecundity. */
                if (am && bm) {
                  const double as =
                      static_cast<double>(a.entry.fecundity) *
                      static_cast<double>(a.entry.longevity);
                  const double bs =
                      static_cast<double>(b.entry.fecundity) *
                      static_cast<double>(b.entry.longevity);
                  if (as != bs) return as > bs;
                }
                return false;
              });
    std::vector<CcmEntry> out;
    const bool chatCaller = callerTag.rfind("chat:", 0) == 0;
    for (size_t i = 0; i < scored.size() && i < k; ++i) {
        CcmEntry e = scored[i].entry;
        if (chatCaller)
            e.text = eraseForeignChatCanaries(e.text, query);
        out.push_back(std::move(e));
    }
    return out;
}

}  // namespace memory
}  // namespace phoenix
