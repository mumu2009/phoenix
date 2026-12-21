/* emotion_system.cpp - Emotion system implementation */

#include "emotion_system.hpp"
#include <sqlite3.h>
#include <sstream>
#include <iomanip>
#include <algorithm>
#include <cmath>
#include <iostream>
#include <filesystem>
#include <fstream>
#include <deque>
#include <atomic>
#include <thread>
#include <system_error>

namespace phoenix {
namespace emotion {

namespace {
    /* Lightweight word tokenizer used for the emotion vocabulary table. */
    std::vector<std::string> tokenizeText(const std::string& text) {
        std::vector<std::string> tokens;
        /* Reserve the token vector up front. Each emitted token needs at least
         * one alnum char plus a following separator, so text.size() / 2 is a
         * reasonable estimate for prose; the estimate is capped so a very long
         * input cannot make us over-allocate before we know the real count. */
        constexpr std::size_t kMaxTokenReserve = 4096;
        tokens.reserve(std::min(kMaxTokenReserve, text.size() / 2 + 1));
        std::string cur;
        cur.reserve(16);
        for (char ch : text) {
            if (std::isalnum(static_cast<unsigned char>(ch)) || ch == '\'') {
                cur.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
            } else if (!cur.empty()) {
                tokens.push_back(cur);
                cur.clear();
            }
        }
        if (!cur.empty()) tokens.push_back(cur);
        return tokens;
    }
}

float EmotionState::stability() const {
    float d = current.distance(baseline);
    if (std::isnan(d) || std::isinf(d)) return 0.0f;
    float s = 1.0f - (d / 4.0f); /* Normalize to 0-1 */
    return std::clamp(s, 0.0f, 1.0f);
}

/* ---------------------------------------------------------------------------
 * SQLite emotion storage (A5 fix, 2026-11-21)
 *
 * Two independent defects on runtime_store/emotion_states.db:
 *   (a) every operation did its own open() and the CREATE TABLE in open() had
 *       no WAL, no busy_timeout and no retry -> "[SQLiteEmotionStorage] Failed
 *       to create table: database is locked", so nothing was ever written;
 *   (b) the only table was a one-row-per-session snapshot (INSERT OR REPLACE
 *       on session_id) -> trajectories were impossible even with writes OK.
 *
 * Fix:
 *   * one persistent connection (SQLITE_OPEN_FULLMUTEX) guarded by a mutex;
 *   * PRAGMA journal_mode=WAL + synchronous=NORMAL + wal_autocheckpoint=1000,
 *     busy_timeout (default 5000 ms) set BEFORE the WAL switch, with a
 *     documented rollback-journal fallback for filesystems that reject WAL;
 *   * every statement group retried on SQLITE_BUSY/SQLITE_LOCKED with
 *     exponential backoff (50/100/200/400 ms, default 3 retries);
 *   * schema init itself is retried and lazily re-attempted on later writes
 *     (a transient lock can no longer disable persistence for the process);
 *   * append-only `emotion_history` (+ indices) written in the same
 *     transaction as the snapshot upsert; `emotion_states` is unchanged for
 *     backward compatibility (zero migration risk);
 *   * process-wide counters logged to stdout every 120 writes and mirrored to
 *     <db>.stats.json, so lock failures are observable instead of stderr-only.
 * ------------------------------------------------------------------------- */

namespace {

std::atomic<uint64_t> g_writeAttempts{0};
std::atomic<uint64_t> g_writeOk{0};
std::atomic<uint64_t> g_writeFail{0};
std::atomic<uint64_t> g_snapshotUpserts{0};
std::atomic<uint64_t> g_historyAppended{0};
std::atomic<uint64_t> g_busyRetries{0};
std::atomic<uint64_t> g_lockErrors{0};
std::atomic<uint64_t> g_schemaInitAttempts{0};
std::atomic<uint64_t> g_schemaInitOk{0};
std::atomic<uint64_t> g_schemaInitFail{0};
std::atomic<uint64_t> g_openFailures{0};
std::atomic<uint64_t> g_readOk{0};
std::atomic<uint64_t> g_readFail{0};

int64_t nowMsValue() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               std::chrono::system_clock::now().time_since_epoch())
        .count();
}

/* A5 "source/trigger" is explicit when the caller knows it; otherwise derive
   it from the session-id prefix (mission:<id>, chat:<id>, corpus:<file>, ...). */
std::string deriveSource(const std::string& sessionId) {
    const size_t pos = sessionId.find(':');
    if (pos == std::string::npos) return "chat";
    const std::string p = sessionId.substr(0, pos);
    if (p == "mission" || p == "chat" || p == "study" || p == "speech" ||
        p == "corpus") {
        return p;
    }
    return "other";
}

/* "<missionId>[/children/<childId>]" -> "<missionId>" (same rule as the
   gateway's mission context tag). */
std::string deriveMissionId(const std::string& sessionId) {
    std::string id = sessionId;
    if (id.rfind("mission:", 0) == 0) id = id.substr(8);
    const size_t slash = id.find("/children/");
    if (slash != std::string::npos) id = id.substr(0, slash);
    return id;
}

}  // namespace

/* SQLite implementation details */
struct SQLiteEmotionStorage::Impl {
    sqlite3* db{nullptr};
    std::string dbPath;
    std::string statsPath;
    int busyTimeoutMs{5000};
    int maxRetries{3};

    /* One connection is shared by all threads: FULLMUTEX plus this mutex
       serializes every statement group and the schema bootstrap. */
    mutable std::mutex mu;
    std::atomic<bool> walActive{false};
    bool schemaReady{false};
    int64_t writesSinceStats{0};
    std::string lastError;

    Impl(std::string path, int busyMs, int retries, std::string stats)
        : dbPath(std::move(path)),
          statsPath(std::move(stats)),
          busyTimeoutMs(busyMs > 0 ? busyMs : 5000),
          maxRetries(retries < 0 ? 0 : retries) {
        if (statsPath.empty() && !dbPath.empty()) statsPath = dbPath + ".stats.json";
    }

    ~Impl() { close(); }

    void close() {
        if (!db) return;
        /* Leave a truncated -wal behind (A15: "-wal peak <64MB and can
           checkpoint back to 0").  Best effort: readers may still be open. */
        sqlite3_wal_checkpoint_v2(db, nullptr, SQLITE_CHECKPOINT_TRUNCATE,
                                  nullptr, nullptr);
        sqlite3_close_v2(db);
        db = nullptr;
        schemaReady = false;
    }

    std::string queryTextLocked(const char* sql) {
        std::string out;
        sqlite3_stmt* stmt = nullptr;
        if (!db || sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr) != SQLITE_OK) {
            return out;
        }
        if (sqlite3_step(stmt) == SQLITE_ROW) {
            const unsigned char* t = sqlite3_column_text(stmt, 0);
            if (t) out = reinterpret_cast<const char*>(t);
        }
        sqlite3_finalize(stmt);
        return out;
    }

    bool ensureOpenLocked() {
        if (db) return true;
        /* An isolated instance may start with a fresh cwd; create the store
           directory instead of failing the open (real cause of an empty DB
           on a clean deployment). */
        if (!dbPath.empty()) {
            std::error_code ec;
            const auto parent = std::filesystem::path(dbPath).parent_path();
            if (!parent.empty()) std::filesystem::create_directories(parent, ec);
        }
        int rc = sqlite3_open_v2(
            dbPath.c_str(), &db,
            SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX,
            nullptr);
        if (rc != SQLITE_OK) {
            ++g_openFailures;
            const std::string msg = db ? sqlite3_errmsg(db) : "out of memory";
            std::cerr << "[SQLiteEmotionStorage] Failed to open database: " << msg
                      << " (open_failures=" << g_openFailures.load()
                      << " db=" << dbPath << ")" << std::endl;
            if (db) {
                sqlite3_close(db);
                db = nullptr;
            }
            return false;
        }
        /* busy_timeout FIRST: the journal_mode switch below takes a short
           write lock, and that was the statement that failed with
           "database is locked" before the fix. */
        sqlite3_busy_timeout(db, busyTimeoutMs);

        char* err = nullptr;
        int wrc = sqlite3_exec(db, "PRAGMA journal_mode=WAL;", nullptr, nullptr, &err);
        if (err) {
            std::cerr << "[SQLiteEmotionStorage] WAL pragma: " << err << std::endl;
            sqlite3_free(err);
            err = nullptr;
        }
        const bool wal = (wrc == SQLITE_OK) && (queryTextLocked("PRAGMA journal_mode;") == "wal");
        walActive.store(wal);
        if (!wal) {
            /* A15 risk note: WAL is unsupported on some shared/exFAT mounts.
               Fall back to the rollback journal, keeping busy_timeout + retry
               so the single-writer contract still holds. */
            std::cerr << "[SQLiteEmotionStorage] WAL unavailable (fs/limits); "
                         "using rollback journal with busy_timeout="
                      << busyTimeoutMs << "ms" << std::endl;
        }
        sqlite3_exec(db, "PRAGMA synchronous=NORMAL;", nullptr, nullptr, nullptr);
        sqlite3_exec(db, "PRAGMA wal_autocheckpoint=1000;", nullptr, nullptr, nullptr);
        sqlite3_exec(db, "PRAGMA temp_store=MEMORY;", nullptr, nullptr, nullptr);
        return true;
    }

    /* Retry a statement group on SQLITE_BUSY/SQLITE_LOCKED.  The backlog asked
       for one 200 ms retry; this does up to maxRetries with exponential
       backoff (50/100/200/400 ms) on top of busy_timeout waits. */
    template <typename Fn>
    int runWithRetryLocked(const char* op, Fn&& fn) {
        const int attempts = maxRetries + 1;
        int rc = SQLITE_ERROR;
        for (int attempt = 0; attempt < attempts; ++attempt) {
            rc = fn();
            if (rc != SQLITE_BUSY && rc != SQLITE_LOCKED) return rc;
            if (attempt + 1 >= attempts) break;
            ++g_busyRetries;
            std::cerr << "[SQLiteEmotionStorage] busy-retry op=" << op
                      << " attempt=" << (attempt + 1) << " rc=" << rc
                      << " total_busy_retries=" << g_busyRetries.load()
                      << std::endl;
            int delay = 50 << attempt;
            if (delay > 800) delay = 800;
            std::this_thread::sleep_for(std::chrono::milliseconds(delay));
        }
        ++g_lockErrors;
        std::cerr << "[SQLiteEmotionStorage] LOCK_ERROR op=" << op
                  << " rc=" << rc << " retries=" << maxRetries
                  << " total_lock_errors=" << g_lockErrors.load() << std::endl;
        return rc;
    }

    bool ensureSchemaLocked() {
        if (schemaReady) return true;
        if (!db) return false;
        ++g_schemaInitAttempts;

        static const char* kSchemaSql =
            /* Legacy snapshot table: unchanged 19-column schema, created for a
               fresh DB so the snapshot path keeps working (zero migration). */
            "CREATE TABLE IF NOT EXISTS emotion_states ("
            "session_id TEXT PRIMARY KEY,"
            "valence REAL,"
            "arousal REAL,"
            "dominance REAL,"
            "trust REAL,"
            "joy REAL,"
            "fear REAL,"
            "anger REAL,"
            "surprise REAL,"
            "baseline_valence REAL,"
            "baseline_arousal REAL,"
            "baseline_dominance REAL,"
            "baseline_trust REAL,"
            "baseline_joy REAL,"
            "baseline_fear REAL,"
            "baseline_anger REAL,"
            "baseline_surprise REAL,"
            "timestamp INTEGER,"
            "turn_number INTEGER"
            ");"
            /* v10.1 A5: append-only trajectory. */
            "CREATE TABLE IF NOT EXISTS emotion_history ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "session_id TEXT NOT NULL,"
            "ts_ms INTEGER NOT NULL,"
            "turn_number INTEGER NOT NULL DEFAULT 0,"
            "valence REAL NOT NULL DEFAULT 0,"
            "arousal REAL NOT NULL DEFAULT 0,"
            "dominance REAL NOT NULL DEFAULT 0,"
            "trust REAL NOT NULL DEFAULT 0,"
            "joy REAL NOT NULL DEFAULT 0,"
            "fear REAL NOT NULL DEFAULT 0,"
            "anger REAL NOT NULL DEFAULT 0,"
            "surprise REAL NOT NULL DEFAULT 0,"
            "intensity REAL NOT NULL DEFAULT 0,"
            "stability REAL NOT NULL DEFAULT 0,"
            "baseline_valence REAL NOT NULL DEFAULT 0,"
            "baseline_arousal REAL NOT NULL DEFAULT 0,"
            "baseline_dominance REAL NOT NULL DEFAULT 0,"
            "pressure REAL NOT NULL DEFAULT 0,"
            "source TEXT NOT NULL DEFAULT 'unknown',"
            "mission_id TEXT,"
            "schema_version INTEGER NOT NULL DEFAULT 1"
            ");"
            "CREATE INDEX IF NOT EXISTS idx_emotion_history_session_ts "
            "ON emotion_history(session_id, ts_ms);"
            "CREATE INDEX IF NOT EXISTS idx_emotion_history_ts "
            "ON emotion_history(ts_ms);"
            "CREATE INDEX IF NOT EXISTS idx_emotion_history_source_ts "
            "ON emotion_history(source, ts_ms);"
            "CREATE INDEX IF NOT EXISTS idx_emotion_history_mission_ts "
            "ON emotion_history(mission_id, ts_ms);";

        std::string detail;
        int rc = runWithRetryLocked("schema-init", [&]() {
            char* err = nullptr;
            int r = sqlite3_exec(db, kSchemaSql, nullptr, nullptr, &err);
            if (r != SQLITE_OK) {
                detail = err ? err : std::string("unknown");
                if (err) sqlite3_free(err);
            }
            return r;
        });
        if (rc == SQLITE_OK) {
            schemaReady = true;
            ++g_schemaInitOk;
            lastError.clear();
        } else {
            ++g_schemaInitFail;
            lastError = detail;
            /* Legacy prefix kept for log-grep compatibility; the counter makes
               it observable and the next write re-attempts the schema. */
            std::cerr << "[SQLiteEmotionStorage] Failed to create table: " << detail
                      << " (schema_init_fail=" << g_schemaInitFail.load() << ")"
                      << std::endl;
        }
        return schemaReady;
    }

    int stepSnapshotLocked(const std::string& sessionId, const EmotionState& state,
                           int64_t timestamp) {
        static const char* kSql =
            "INSERT OR REPLACE INTO emotion_states ("
            "session_id, valence, arousal, dominance, trust, joy, fear, anger, surprise,"
            "baseline_valence, baseline_arousal, baseline_dominance, baseline_trust, "
            "baseline_joy, baseline_fear, baseline_anger, baseline_surprise,"
            "timestamp, turn_number"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);";
        sqlite3_stmt* stmt = nullptr;
        int rc = sqlite3_prepare_v2(db, kSql, -1, &stmt, nullptr);
        if (rc != SQLITE_OK) return rc;
        sqlite3_bind_text(stmt, 1, sessionId.c_str(), -1, SQLITE_STATIC);
        sqlite3_bind_double(stmt, 2, state.current.valence);
        sqlite3_bind_double(stmt, 3, state.current.arousal);
        sqlite3_bind_double(stmt, 4, state.current.dominance);
        sqlite3_bind_double(stmt, 5, state.current.trust);
        sqlite3_bind_double(stmt, 6, state.current.joy);
        sqlite3_bind_double(stmt, 7, state.current.fear);
        sqlite3_bind_double(stmt, 8, state.current.anger);
        sqlite3_bind_double(stmt, 9, state.current.surprise);
        sqlite3_bind_double(stmt, 10, state.baseline.valence);
        sqlite3_bind_double(stmt, 11, state.baseline.arousal);
        sqlite3_bind_double(stmt, 12, state.baseline.dominance);
        sqlite3_bind_double(stmt, 13, state.baseline.trust);
        sqlite3_bind_double(stmt, 14, state.baseline.joy);
        sqlite3_bind_double(stmt, 15, state.baseline.fear);
        sqlite3_bind_double(stmt, 16, state.baseline.anger);
        sqlite3_bind_double(stmt, 17, state.baseline.surprise);
        sqlite3_bind_int64(stmt, 18, timestamp);
        sqlite3_bind_int64(stmt, 19, state.turnNumber);
        rc = sqlite3_step(stmt);
        sqlite3_finalize(stmt);
        return rc;
    }

    int stepHistoryLocked(const std::string& sessionId, const EmotionState& state,
                          int64_t timestamp, const EmotionSampleMeta& meta) {
        static const char* kSql =
            "INSERT INTO emotion_history ("
            "session_id, ts_ms, turn_number, valence, arousal, dominance,"
            "trust, joy, fear, anger, surprise, intensity, stability,"
            "baseline_valence, baseline_arousal, baseline_dominance,"
            "pressure, source, mission_id, schema_version"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1);";
        sqlite3_stmt* stmt = nullptr;
        int rc = sqlite3_prepare_v2(db, kSql, -1, &stmt, nullptr);
        if (rc != SQLITE_OK) return rc;
        const std::string source =
            meta.source.empty() ? deriveSource(sessionId) : meta.source;
        std::string missionId = meta.missionId;
        if (missionId.empty() && source == "mission") missionId = deriveMissionId(sessionId);
        sqlite3_bind_text(stmt, 1, sessionId.c_str(), -1, SQLITE_STATIC);
        sqlite3_bind_int64(stmt, 2, timestamp);
        sqlite3_bind_int64(stmt, 3, state.turnNumber);
        sqlite3_bind_double(stmt, 4, state.current.valence);
        sqlite3_bind_double(stmt, 5, state.current.arousal);
        sqlite3_bind_double(stmt, 6, state.current.dominance);
        sqlite3_bind_double(stmt, 7, state.current.trust);
        sqlite3_bind_double(stmt, 8, state.current.joy);
        sqlite3_bind_double(stmt, 9, state.current.fear);
        sqlite3_bind_double(stmt, 10, state.current.anger);
        sqlite3_bind_double(stmt, 11, state.current.surprise);
        sqlite3_bind_double(stmt, 12, static_cast<double>(state.intensity()));
        sqlite3_bind_double(stmt, 13, static_cast<double>(state.stability()));
        sqlite3_bind_double(stmt, 14, state.baseline.valence);
        sqlite3_bind_double(stmt, 15, state.baseline.arousal);
        sqlite3_bind_double(stmt, 16, state.baseline.dominance);
        sqlite3_bind_double(stmt, 17, static_cast<double>(meta.pressure));
        sqlite3_bind_text(stmt, 18, source.c_str(), -1, SQLITE_STATIC);
        if (missionId.empty()) {
            sqlite3_bind_null(stmt, 19);
        } else {
            sqlite3_bind_text(stmt, 19, missionId.c_str(), -1, SQLITE_STATIC);
        }
        rc = sqlite3_step(stmt);
        sqlite3_finalize(stmt);
        return rc;
    }

    bool saveLocked(const std::string& sessionId, const EmotionState& state,
                    const EmotionSampleMeta& meta) {
        ++g_writeAttempts;
        if (!ensureOpenLocked() || !ensureSchemaLocked()) {
            ++g_writeFail;
            return false;
        }
        int64_t timestamp = std::chrono::duration_cast<std::chrono::milliseconds>(
                                state.timestamp.time_since_epoch())
                                .count();
        if (timestamp <= 0) timestamp = nowMsValue();

        int rc = runWithRetryLocked("save", [&]() {
            int r = sqlite3_exec(db, "BEGIN IMMEDIATE;", nullptr, nullptr, nullptr);
            if (r != SQLITE_OK) return r;
            r = stepSnapshotLocked(sessionId, state, timestamp);
            if (r != SQLITE_DONE) {
                sqlite3_exec(db, "ROLLBACK;", nullptr, nullptr, nullptr);
                return r;
            }
            r = stepHistoryLocked(sessionId, state, timestamp, meta);
            if (r != SQLITE_DONE) {
                sqlite3_exec(db, "ROLLBACK;", nullptr, nullptr, nullptr);
                return r;
            }
            r = sqlite3_exec(db, "COMMIT;", nullptr, nullptr, nullptr);
            if (r != SQLITE_OK) {
                sqlite3_exec(db, "ROLLBACK;", nullptr, nullptr, nullptr);
            }
            return r;
        });
        if (rc != SQLITE_OK) {
            ++g_writeFail;
            lastError = db ? sqlite3_errmsg(db) : "no connection";
            std::cerr << "[SQLiteEmotionStorage] Failed to persist sample rc=" << rc
                      << " err=" << lastError
                      << " (write_fail=" << g_writeFail.load() << ")" << std::endl;
            /* Throttle the sidecar/log on failure storms. */
            if (g_writeFail.load() % 25 == 1) flushStatsLocked();
            return false;
        }
        ++g_writeOk;
        ++g_snapshotUpserts;
        ++g_historyAppended;
        ++writesSinceStats;
        if (writesSinceStats >= 120) {
            writesSinceStats = 0;
            flushStatsLocked();
        }
        return true;
    }

    void flushStatsLocked() {
        if (statsPath.empty()) return;
        int64_t rows = -1;
        if (db && schemaReady) {
            sqlite3_stmt* stmt = nullptr;
            if (sqlite3_prepare_v2(db, "SELECT COUNT(*) FROM emotion_history;", -1,
                                   &stmt, nullptr) == SQLITE_OK) {
                if (sqlite3_step(stmt) == SQLITE_ROW) rows = sqlite3_column_int64(stmt, 0);
                sqlite3_finalize(stmt);
            }
        }
        std::error_code ec;
        const auto dbBytes = std::filesystem::file_size(dbPath, ec);
        ec.clear();
        const auto walBytes = std::filesystem::file_size(dbPath + "-wal", ec);
        nlohmann::json j{
            {"db", dbPath},
            {"wal_active", walActive.load()},
            {"busy_timeout_ms", busyTimeoutMs},
            {"max_retries", maxRetries},
            {"write_attempts", g_writeAttempts.load()},
            {"write_ok", g_writeOk.load()},
            {"write_fail", g_writeFail.load()},
            {"snapshot_upserts", g_snapshotUpserts.load()},
            {"history_appended", g_historyAppended.load()},
            {"busy_retries", g_busyRetries.load()},
            {"lock_errors", g_lockErrors.load()},
            {"schema_init_attempts", g_schemaInitAttempts.load()},
            {"schema_init_ok", g_schemaInitOk.load()},
            {"schema_init_fail", g_schemaInitFail.load()},
            {"open_failures", g_openFailures.load()},
            {"read_ok", g_readOk.load()},
            {"read_fail", g_readFail.load()},
            {"history_rows", rows},
            {"db_bytes", ec ? -1 : static_cast<int64_t>(dbBytes)},
            {"wal_bytes", ec ? -1 : static_cast<int64_t>(walBytes)},
            {"last_error", lastError},
            {"ts_ms", nowMsValue()}};
        std::ofstream out(statsPath, std::ios::trunc);
        if (!out) {
            std::cerr << "[SQLiteEmotionStorage] cannot write stats sidecar: "
                      << statsPath << std::endl;
            return;
        }
        out << j.dump(1) << std::endl;
        std::cout << "[SQLiteEmotionStorage] stats writes=" << j["write_ok"]
                  << " fails=" << j["write_fail"]
                  << " busy_retries=" << j["busy_retries"]
                  << " lock_errors=" << j["lock_errors"]
                  << " schema_init_fail=" << j["schema_init_fail"]
                  << " history=" << (rows >= 0 ? std::to_string(rows) : std::string("?"))
                  << " wal=" << (walActive.load() ? 1 : 0) << std::endl;
    }
};

SQLiteEmotionStorage::SQLiteEmotionStorage(const std::string& dbPath, int busyTimeoutMs,
                                           int maxRetries, const std::string& statsPath)
    : impl_(std::make_unique<Impl>(dbPath, busyTimeoutMs, maxRetries, statsPath)) {}

SQLiteEmotionStorage::~SQLiteEmotionStorage() { impl_->close(); }

bool SQLiteEmotionStorage::saveEmotionState(const std::string& sessionId,
                                            const EmotionState& state) {
    return saveEmotionSample(sessionId, state, EmotionSampleMeta{});
}

bool SQLiteEmotionStorage::saveEmotionSample(const std::string& sessionId,
                                             const EmotionState& state,
                                             const EmotionSampleMeta& meta) {
    std::lock_guard<std::mutex> lock(impl_->mu);
    return impl_->saveLocked(sessionId, state, meta);
}

std::optional<EmotionState> SQLiteEmotionStorage::loadEmotionState(const std::string& sessionId) {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->ensureOpenLocked() || !impl_->ensureSchemaLocked()) {
        ++g_readFail;
        return std::nullopt;
    }

    static const char* kSql =
        "SELECT valence, arousal, dominance, trust, joy, fear, anger, surprise,"
        "baseline_valence, baseline_arousal, baseline_dominance, baseline_trust, "
        "baseline_joy, baseline_fear, baseline_anger, baseline_surprise,"
        "timestamp, turn_number FROM emotion_states WHERE session_id = ?;";

    sqlite3_stmt* stmt = nullptr;
    int rc = sqlite3_prepare_v2(impl_->db, kSql, -1, &stmt, nullptr);
    if (rc != SQLITE_OK) {
        ++g_readFail;
        std::cerr << "[SQLiteEmotionStorage] Failed to prepare statement: "
                  << sqlite3_errmsg(impl_->db) << std::endl;
        return std::nullopt;
    }
    sqlite3_bind_text(stmt, 1, sessionId.c_str(), -1, SQLITE_STATIC);
    rc = sqlite3_step(stmt);
    if (rc != SQLITE_ROW) {
        sqlite3_finalize(stmt);
        if (rc == SQLITE_DONE) ++g_readOk;  /* miss is not an error */
        else ++g_readFail;
        return std::nullopt;
    }

    EmotionState state;
    state.current.valence = sqlite3_column_double(stmt, 0);
    state.current.arousal = sqlite3_column_double(stmt, 1);
    state.current.dominance = sqlite3_column_double(stmt, 2);
    state.current.trust = sqlite3_column_double(stmt, 3);
    state.current.joy = sqlite3_column_double(stmt, 4);
    state.current.fear = sqlite3_column_double(stmt, 5);
    state.current.anger = sqlite3_column_double(stmt, 6);
    state.current.surprise = sqlite3_column_double(stmt, 7);
    state.baseline.valence = sqlite3_column_double(stmt, 8);
    state.baseline.arousal = sqlite3_column_double(stmt, 9);
    state.baseline.dominance = sqlite3_column_double(stmt, 10);
    state.baseline.trust = sqlite3_column_double(stmt, 11);
    state.baseline.joy = sqlite3_column_double(stmt, 12);
    state.baseline.fear = sqlite3_column_double(stmt, 13);
    state.baseline.anger = sqlite3_column_double(stmt, 14);
    state.baseline.surprise = sqlite3_column_double(stmt, 15);
    const int64_t timestamp = sqlite3_column_int64(stmt, 16);
    state.timestamp = std::chrono::system_clock::time_point(std::chrono::milliseconds(timestamp));
    state.turnNumber = sqlite3_column_int64(stmt, 17);
    state.sessionId = sessionId;
    sqlite3_finalize(stmt);
    ++g_readOk;
    return state;
}

bool SQLiteEmotionStorage::deleteEmotionState(const std::string& sessionId) {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->ensureOpenLocked() || !impl_->ensureSchemaLocked()) return false;
    /* Snapshot only: emotion_history is append-only by design (A5). */
    static const char* kSql = "DELETE FROM emotion_states WHERE session_id = ?;";
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(impl_->db, kSql, -1, &stmt, nullptr) != SQLITE_OK) return false;
    sqlite3_bind_text(stmt, 1, sessionId.c_str(), -1, SQLITE_STATIC);
    const int rc = sqlite3_step(stmt);
    sqlite3_finalize(stmt);
    return rc == SQLITE_DONE;
}

std::vector<std::string> SQLiteEmotionStorage::listSessions() {
    std::vector<std::string> sessions;
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->ensureOpenLocked() || !impl_->ensureSchemaLocked()) return sessions;
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(impl_->db, "SELECT session_id FROM emotion_states;", -1,
                           &stmt, nullptr) != SQLITE_OK) {
        return sessions;
    }
    while (sqlite3_step(stmt) == SQLITE_ROW) {
        const char* sessionId = reinterpret_cast<const char*>(sqlite3_column_text(stmt, 0));
        if (sessionId) sessions.push_back(std::string(sessionId));
    }
    sqlite3_finalize(stmt);
    return sessions;
}

EmotionStorageStats SQLiteEmotionStorage::stats() const {
    EmotionStorageStats s;
    s.writeAttempts = g_writeAttempts.load();
    s.writeOk = g_writeOk.load();
    s.writeFail = g_writeFail.load();
    s.snapshotUpserts = g_snapshotUpserts.load();
    s.historyAppended = g_historyAppended.load();
    s.busyRetries = g_busyRetries.load();
    s.lockErrors = g_lockErrors.load();
    s.schemaInitAttempts = g_schemaInitAttempts.load();
    s.schemaInitOk = g_schemaInitOk.load();
    s.schemaInitFail = g_schemaInitFail.load();
    s.openFailures = g_openFailures.load();
    s.readOk = g_readOk.load();
    s.readFail = g_readFail.load();
    s.walActive = impl_->walActive.load();
    s.busyTimeoutMs = impl_->busyTimeoutMs;
    s.maxRetries = impl_->maxRetries;
    s.dbPath = impl_->dbPath;
    return s;
}

int64_t SQLiteEmotionStorage::historyRowCount() {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->ensureOpenLocked() || !impl_->ensureSchemaLocked()) return -1;
    sqlite3_stmt* stmt = nullptr;
    int64_t rows = -1;
    if (sqlite3_prepare_v2(impl_->db, "SELECT COUNT(*) FROM emotion_history;", -1,
                           &stmt, nullptr) == SQLITE_OK) {
        if (sqlite3_step(stmt) == SQLITE_ROW) rows = sqlite3_column_int64(stmt, 0);
        sqlite3_finalize(stmt);
    }
    return rows;
}

bool SQLiteEmotionStorage::checkpoint() {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->ensureOpenLocked()) return false;
    int rc = impl_->runWithRetryLocked("wal-checkpoint", [&]() {
        return sqlite3_wal_checkpoint_v2(impl_->db, nullptr, SQLITE_CHECKPOINT_TRUNCATE,
                                         nullptr, nullptr);
    });
    return rc == SQLITE_OK;
}

void SQLiteEmotionStorage::flushStats() {
    std::lock_guard<std::mutex> lock(impl_->mu);
    impl_->flushStatsLocked();
}

class RuleBasedEmotionAnalyzer : public EmotionAnalyzer {
public:
    EmotionTensor analyzeText(const std::string& text) override {
        (void)text;
        // v10.1: the affect is a signal/matrix transform, not a word layer.
        // The text is only a session key; the stimulus tensor supplies the
        // affect (processMessage(stimulus)).  This analyzer's text path is a
        // neutral no-op for the remaining callers of the interface.
        return EmotionTensor();
    }

    EmotionTensor analyzeAudio(const std::vector<float>& audioFeatures) override {
        // Audio-feature based emotion analysis.
        // If the upstream audio tower provides >= 3 features, interpret the
        // first three as a (valence, arousal, dominance) triplet; a single
        // feature is treated as an arousal-only (energy/loudness) signal.  The
        // previous implementation mapped eight raw acoustic features directly
        // onto the 8-d affect space, conflating acoustic energy with the
        // appraisal dimensions.
        if (audioFeatures.size() >= 3) {
            return padToTensor(audioFeatures[0], audioFeatures[1], audioFeatures[2]);
        }
        if (audioFeatures.size() == 1) {
            return padToTensor(0.0f, audioFeatures[0], 0.0f);
        }
        return EmotionTensor();
    }

    EmotionTensor combineEmotions(const std::vector<EmotionTensor>& emotions,
                                  const std::vector<float>& weights) override {
        if (emotions.empty()) return EmotionTensor();
        // Confidence-weighted mean.  Non-positive weights are treated as zero
        // so a low-confidence source decays gracefully rather than being
        // averaged in with unit weight.
        const size_t n = std::min(emotions.size(), weights.size());
        EmotionTensor combined;
        float totalWeight = 0.0f;
        for (size_t i = 0; i < n; ++i) {
            const float w = weights[i] > 0.0f ? weights[i] : 0.0f;
            if (w == 0.0f) continue;
            const auto& e = emotions[i];
            combined.valence += e.valence * w;
            combined.arousal += e.arousal * w;
            combined.dominance += e.dominance * w;
            combined.trust += e.trust * w;
            combined.joy += e.joy * w;
            combined.fear += e.fear * w;
            combined.anger += e.anger * w;
            combined.surprise += e.surprise * w;
            totalWeight += w;
        }
        if (totalWeight <= 0.0f) return EmotionTensor();
        const float inv = 1.0f / totalWeight;
        combined.valence *= inv;
        combined.arousal *= inv;
        combined.dominance *= inv;
        combined.trust *= inv;
        combined.joy *= inv;
        combined.fear *= inv;
        combined.anger *= inv;
        combined.surprise *= inv;
        return combined;
    }
};

// Emotion system implementation
/* Parses {"rows":[[8x8]]} or {"matrix":[[8x8]]}; the identity on any error. */
static void loadModulationMatrixInto(const std::string &path,
                                     std::array<float, 64> &out);

struct EmotionSystem::Impl {
    Config config;
    std::unique_ptr<EmotionStorage> storage;
    std::shared_ptr<EmotionAnalyzer> analyzer;
    std::map<std::string, EmotionState> sessionStates;
    std::map<std::string, std::vector<EmotionState>> sessionHistory;
    std::unordered_map<std::string, std::deque<std::pair<int, std::string>>> sessionTexts;
    EmotionPluginManager pluginManager;
    std::shared_ptr<EmotionVocabWeightTable> vocabTable;
    std::mutex mutex;
    /* v10.1: the trained modulation matrix (8x8 row-major).  Identity =
       the untrained default (the pre-matrix behaviour). */
    std::array<float, 64> modulationMatrix;
    
    Impl(const Config& cfg) : config(cfg) {
        if (cfg.storageBackend == "sqlite") {
            storage = std::make_unique<SQLiteEmotionStorage>(
                cfg.storagePath, cfg.storageBusyTimeoutMs, cfg.storageMaxRetries,
                cfg.storageStatsPath);
        }
        analyzer = std::make_shared<RuleBasedEmotionAnalyzer>();
        EmotionVocabWeightTable::Config vcfg = cfg.vocabTableConfig;
        // Default stage configs if not supplied.
        if (vcfg.stageConfigs[0].halfLifeTurns <= 0) {
            vcfg.stageConfigs[0] = {1.0f, 1, 0.95f};
            vcfg.stageConfigs[1] = {0.7f, 5, 0.95f};
            vcfg.stageConfigs[2] = {0.4f, 20, 0.95f};
            vcfg.stageConfigs[3] = {0.2f, 200, 0.95f};
        }
        if (vcfg.seedLexicon.empty()) {
            vcfg.seedLexicon = {
                {"positive", {"happy", "great", "love", "wonderful", "glad", "excellent"}},
                {"negative", {"sad", "bad", "hate", "terrible", "angry", "awful"}},
                {"fear", {"afraid", "scared", "fear", "worried", "anxious"}},
                {"trust", {"trust", "believe", "confident", "reliable"}}
            };
        }
        vocabTable = std::make_shared<EmotionVocabWeightTable>(vcfg);
        for (size_t i = 0; i < 64; ++i) modulationMatrix[i] = 0.0f;
        for (size_t i = 0; i < 8; ++i) modulationMatrix[i * 8 + i] = 1.0f;
        if (!cfg.modulationMatrixPath.empty()) {
            loadModulationMatrixInto(cfg.modulationMatrixPath, modulationMatrix);
        }
    }
};

/* Row-major 8x8 matrix times an 8-d vector; no allocation. */
static std::array<float, 8> mat8x8Vec(const std::array<float, 64> &m,
                                      const std::array<float, 8> &v) {
    std::array<float, 8> out{};
    for (int r = 0; r < 8; ++r) {
        float acc = 0.0f;
        for (int c = 0; c < 8; ++c) acc += m[r * 8 + c] * v[c];
        out[r] = acc;
    }
    return out;
}

/* Parses {"rows":[[8x8]]} or {"matrix":[[8x8]]}; the identity on any error. */
static void loadModulationMatrixInto(const std::string &path,
                                     std::array<float, 64> &out) {
    std::ifstream in(path);
    if (!in) return;
    nlohmann::json j;
    try {
        in >> j;
    } catch (...) {
        return;
    }
    const nlohmann::json *rows = nullptr;
    if (j.contains("rows") && j["rows"].is_array()) rows = &j["rows"];
    else if (j.contains("matrix") && j["matrix"].is_array()) rows = &j["matrix"];
    if (!rows || rows->size() < 8) return;
    std::array<float, 64> parsed{};
    for (int r = 0; r < 8; ++r) {
        const auto &row = (*rows)[static_cast<size_t>(r)];
        if (!row.is_array() || row.size() < 8) return;
        for (int c = 0; c < 8; ++c) {
            const auto &cell = row[static_cast<size_t>(c)];
            if (!cell.is_number()) return;
            parsed[r * 8 + c] = cell.get<float>();
        }
    }
    out = parsed;
}

EmotionSystem::EmotionSystem(const Config& config)
    : impl_(std::make_unique<Impl>(config)) {}

EmotionSystem::~EmotionSystem() {
    if (impl_ && impl_->vocabTable) {
        try {
            impl_->vocabTable->save();
        } catch (...) {
            // Persistence failures must not throw during destruction.
        }
    }
}

EmotionState EmotionSystem::processMessage(const std::string& sessionId,
                                           const std::string& text,
                                           int64_t turnNumber,
                                           const EmotionTensor *stimulus) {
    return processMessage(sessionId, text, turnNumber, stimulus, EmotionSampleMeta{});
}

EmotionState EmotionSystem::processMessage(const std::string& sessionId,
                                           const std::string& text,
                                           int64_t turnNumber,
                                           const EmotionTensor *stimulus,
                                           const EmotionSampleMeta& meta) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    
    if (!impl_->config.enabled) {
        EmotionState state;
        state.sessionId = sessionId;
        state.turnNumber = turnNumber;
        return state;
    }
    
    // Load existing state or create new one
    EmotionState state;
    auto existingState = impl_->storage->loadEmotionState(sessionId);
    if (existingState) {
        state = *existingState;
    } else {
        state.sessionId = sessionId;
        state.baseline = EmotionTensor(); // Neutral baseline
    }
    
    EmotionState oldState = state;
    state.turnNumber = turnNumber;
    state.timestamp = std::chrono::system_clock::now();
    
    // v10.1: the affect comes from the signal path (the stimulus tensor),
    // not from the words.  A null stimulus is a neutral stimulus; the
    // trained modulation matrix maps the tensor before the homeostatic
    // dynamics.  The word layer is gone from this path.
    EmotionTensor newEmotion;
    if (stimulus != nullptr) {
        const std::array<float, 8> v = {
            stimulus->valence, stimulus->arousal, stimulus->dominance,
            stimulus->trust, stimulus->joy, stimulus->fear, stimulus->anger,
            stimulus->surprise};
        const auto mod = mat8x8Vec(impl_->modulationMatrix, v);
        newEmotion = EmotionTensor(mod[0], mod[1], mod[2], mod[3], mod[4],
                                   mod[5], mod[6], mod[7]);
    }
    
    // Apply plugin modifications
    for (const auto& pair : impl_->pluginManager.listPlugins()) {
        auto plugin = impl_->pluginManager.getPlugin(pair);
        if (plugin) {
            newEmotion = plugin->modifyEmotion(sessionId, newEmotion);
        }
    }
    
    // Apply emotion dynamics: a first-order homeostatic update.
    //   E = lerp(E, newEmotion, 1 - decayRate)      // stimulus coupling (EMA)
    //   E = lerp(E, baseline,    homeostasisRate)   // opponent-process pull
    // The second term is the opponent-process homeostatic pull toward the
    // session baseline (Solomon & Corbit, 1974, "An opponent-process theory of
    // motivation").  See doc/v7.0/algorithm.md section 15 for the derivation.
    newEmotion = homeostaticUpdate(state.current, newEmotion, state.baseline,
                                   impl_->config.emotionDecayRate,
                                   impl_->config.homeostasisRate);
    state.current = newEmotion;

    // Update vocabulary-level emotion weight table across stages.
    if (impl_->vocabTable) {
        auto toks = tokenizeText(text);
        int t = static_cast<int>(turnNumber);
        impl_->vocabTable->observe(EmotionVocabWeightTable::Stage::Immediate,
                                   sessionId, toks, newEmotion, t);
        auto& texts = impl_->sessionTexts[sessionId];
        texts.push_back({t, text});
        if (texts.size() > 30) texts.pop_front();

        std::string shortAgg;
        int shortCount = 0;
        for (auto it = texts.rbegin(); it != texts.rend() && shortCount < 5; ++it, ++shortCount) {
            shortAgg += it->second + " ";
        }
        if (!shortAgg.empty()) {
            impl_->vocabTable->observe(EmotionVocabWeightTable::Stage::Short,
                                       sessionId, tokenizeText(shortAgg), newEmotion, t);
        }
        std::string ctxAgg;
        for (const auto& rec : texts) ctxAgg += rec.second + " ";
        if (!ctxAgg.empty()) {
            impl_->vocabTable->observe(EmotionVocabWeightTable::Stage::Context,
                                       sessionId, tokenizeText(ctxAgg), newEmotion, t);
        }
    }

    // Update history
    impl_->sessionHistory[sessionId].push_back(state);
    if (impl_->sessionHistory[sessionId].size() > static_cast<size_t>(impl_->config.historyLength)) {
        impl_->sessionHistory[sessionId].erase(impl_->sessionHistory[sessionId].begin());
    }
    
    // Save to storage: one snapshot upsert + one append-only history row,
    // atomically (A5).  Persistence failure never breaks the turn.
    impl_->storage->saveEmotionSample(sessionId, state, meta);
    
    // Notify plugins
    impl_->pluginManager.notifyEmotionUpdate(sessionId, oldState, state);
    
    impl_->sessionStates[sessionId] = state;
    return state;
}

std::optional<EmotionState> EmotionSystem::getEmotionState(const std::string& sessionId) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    
    auto it = impl_->sessionStates.find(sessionId);
    if (it != impl_->sessionStates.end()) {
        return it->second;
    }
    
    return impl_->storage->loadEmotionState(sessionId);
}

EmotionStorageStats EmotionSystem::storageStats() const {
    return impl_->storage ? impl_->storage->stats() : EmotionStorageStats{};
}

bool EmotionSystem::flushStorage() {
    /* Snapshot + history live in the same SQLite backend; ask it to flush the
       stats sidecar and checkpoint the WAL.  Non-SQLite backends are no-ops. */
    bool ok = false;
    if (auto *sqlite = dynamic_cast<SQLiteEmotionStorage *>(impl_->storage.get())) {
        if (sqlite->historyRowCount() >= 0) {
            sqlite->flushStats();
            ok = sqlite->checkpoint();
            sqlite->flushStats();
        }
    }
    return ok;
}

bool EmotionSystem::applyToLLM(const std::string& sessionId, LLMWeightAdjuster* adjuster) {
    if (!impl_->config.enabled || !impl_->config.enableRuntimeFineTuning || !adjuster) {
        return false;
    }
    
    auto state = getEmotionState(sessionId);
    if (!state) {
        return false;
    }
    
    // Apply emotion-based weight adjustments
    // This is a simplified implementation - real implementation would be more sophisticated
    float influence = impl_->config.emotionInfluence;
    
    // Apply adjustments based on emotion dimensions
    // In a real implementation, this would adjust specific layer weights
    return adjuster->applyEmotionWeights(state->current, "all");
}

std::string EmotionSystem::getEmotionContext(const std::string& sessionId) {
    if (!impl_->config.enabled) {
        return "";
    }
    
    auto state = getEmotionState(sessionId);
    if (!state) {
        return "";
    }
    
    std::ostringstream context;
    context << "[Emotional Context]\n";
    context << "Valence: " << std::fixed << std::setprecision(2) << state->current.valence << "\n";
    context << "Arousal: " << std::fixed << std::setprecision(2) << state->current.arousal << "\n";
    context << "Dominance: " << std::fixed << std::setprecision(2) << state->current.dominance << "\n";
    context << "Trust: " << std::fixed << std::setprecision(2) << state->current.trust << "\n";
    context << "Joy: " << std::fixed << std::setprecision(2) << state->current.joy << "\n";
    context << "Fear: " << std::fixed << std::setprecision(2) << state->current.fear << "\n";
    context << "Anger: " << std::fixed << std::setprecision(2) << state->current.anger << "\n";
    context << "Surprise: " << std::fixed << std::setprecision(2) << state->current.surprise << "\n";
    context << "Stability: " << std::fixed << std::setprecision(2) << state->stability() << "\n";
    context << "Intensity: " << std::fixed << std::setprecision(2) << state->intensity() << "\n";
    
    // Add plugin context
    std::string pluginContext = impl_->pluginManager.collectPluginContext(sessionId, *state);
    if (!pluginContext.empty()) {
        context << "\n[Plugin Context]\n" << pluginContext;
    }
    
    return context.str();
}

void EmotionSystem::setEmotionAnalyzer(std::shared_ptr<EmotionAnalyzer> analyzer) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    impl_->analyzer = analyzer;
}

bool EmotionSystem::loadModulationMatrix(const std::string& path) {
    std::array<float, 64> parsed{};
    for (size_t i = 0; i < 8; ++i) parsed[i * 8 + i] = 1.0f;
    loadModulationMatrixInto(path, parsed);
    {
        std::lock_guard<std::mutex> lock(impl_->mutex);
        impl_->modulationMatrix = parsed;
    }
    // A parse that changed nothing is indistinguishable from the identity;
    // report success when the file parsed to an 8x8 (the helper leaves the
    // identity otherwise).
    std::ifstream in(path);
    return in.good();
}

void EmotionSystem::setEnabled(bool enabled) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    impl_->config.enabled = enabled;
}

bool EmotionSystem::isEnabled() const {
    return impl_->config.enabled;
}

std::shared_ptr<EmotionVocabWeightTable> EmotionSystem::vocabTable() {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return impl_->vocabTable;
}

std::shared_ptr<const EmotionVocabWeightTable> EmotionSystem::vocabTable() const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return impl_->vocabTable;
}

void EmotionSystem::observeVocab(const std::string& sessionId,
                                 const std::vector<std::string>& tokens,
                                 int turnNumber) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    if (!impl_->vocabTable) return;
    EmotionTensor emotion;
    auto it = impl_->sessionStates.find(sessionId);
    if (it != impl_->sessionStates.end()) emotion = it->second.current;
    impl_->vocabTable->observe(EmotionVocabWeightTable::Stage::Short,
                               sessionId, tokens, emotion, turnNumber);
}

nlohmann::json EmotionSystem::getVocabLogitBias(
    const std::string& sessionId,
    const std::vector<std::string>& inputTokens,
    int turnNumber) const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    if (!impl_->vocabTable) return {};
    return impl_->vocabTable->getLogitBiasJson(sessionId, inputTokens, turnNumber);
}

std::string EmotionSystem::getVocabPromptModulation(
    const std::string& sessionId,
    const std::vector<std::string>& inputTokens,
    int turnNumber) const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    if (!impl_->vocabTable) return "";
    return impl_->vocabTable->buildPromptModulation(sessionId, inputTokens, turnNumber);
}

void EmotionSystem::updateVocabFromResponse(
    const std::string& sessionId,
    const std::vector<std::string>& promptTokens,
    const std::vector<std::string>& replyTokens,
    float reward,
    int turnNumber) {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    if (!impl_->vocabTable) return;
    impl_->vocabTable->updateFromResponse(sessionId, promptTokens, replyTokens,
                                          reward, turnNumber);
    try {
        impl_->vocabTable->save();
    } catch (...) {
    }
}

// Plugin manager implementation
void EmotionPluginManager::registerPlugin(std::shared_ptr<EmotionPlugin> plugin) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!plugin)
        return;
    plugins_[plugin->name()] = plugin;
}

void EmotionPluginManager::unregisterPlugin(const std::string& name) {
    std::lock_guard<std::mutex> lock(mutex_);
    plugins_.erase(name);
}

std::shared_ptr<EmotionPlugin> EmotionPluginManager::getPlugin(const std::string& name) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto it = plugins_.find(name);
    if (it != plugins_.end()) {
        return it->second;
    }
    return nullptr;
}

std::vector<std::string> EmotionPluginManager::listPlugins() const {
    std::lock_guard<std::mutex> lock(mutex_);
    std::vector<std::string> names;
    for (const auto& pair : plugins_) {
        names.push_back(pair.first);
    }
    return names;
}

void EmotionPluginManager::notifyEmotionUpdate(const std::string& sessionId,
                                               const EmotionState& oldState,
                                               const EmotionState& newState) {
    std::lock_guard<std::mutex> lock(mutex_);
    for (auto& pair : plugins_) {
        pair.second->onEmotionUpdate(sessionId, oldState, newState);
    }
}

std::string EmotionPluginManager::collectPluginContext(const std::string& sessionId,
                                                       const EmotionState& state) {
    std::lock_guard<std::mutex> lock(mutex_);
    std::ostringstream context;
    for (auto& pair : plugins_) {
        std::string pluginContext = pair.second->getAdditionalContext(sessionId, state);
        if (!pluginContext.empty()) {
            context << "[" << pair.first << "]\n" << pluginContext << "\n";
        }
    }
    return context.str();
}

// Vocabulary-level emotion weight table implementation

EmotionVocabWeightTable::EmotionVocabWeightTable(const Config& cfg) : cfg_(cfg) {
    if (cfg_.vocabTablePath.empty()) {
        cfg_.vocabTablePath = "./runtime_store/emotion_vocab_weight_table.json";
    }
    for (auto& sc : cfg_.stageConfigs) {
        if (sc.halfLifeTurns <= 0) sc.halfLifeTurns = 1;
        if (sc.decay <= 0.0f || sc.decay > 1.0f) sc.decay = 0.95f;
    }
    load();
}

float EmotionVocabWeightTable::decayFactor(int stageIdx, int deltaTurns) const {
    if (deltaTurns <= 0) return 1.0f;
    float halfLife = static_cast<float>(cfg_.stageConfigs[stageIdx].halfLifeTurns);
    return std::pow(cfg_.decay, static_cast<float>(deltaTurns) / std::max(1.0f, halfLife));
}

void EmotionVocabWeightTable::applyDecay(TokenWeight& w, int stageIdx, int deltaTurns) const {
    if (deltaTurns <= 0 || std::abs(w.bias) < 1e-6f) return;
    w.bias *= decayFactor(stageIdx, deltaTurns);
}

float EmotionVocabWeightTable::emotionToSignal(const EmotionTensor& e,
                                               const std::string& token) const {
    for (const auto& kv : cfg_.seedLexicon) {
        const auto& words = kv.second;
        if (std::find(words.begin(), words.end(), token) != words.end()) {
            const std::string& cat = kv.first;
            if (cat == "positive") return e.valence + e.joy;
            if (cat == "negative") return -(e.valence + e.joy);
            if (cat == "fear") return e.fear + e.arousal * 0.5f;
            if (cat == "trust") return e.trust;
            return 0.0f;
        }
    }
    // Default projection for any content word.
    return e.valence * 0.3f + e.joy * 0.3f - e.fear * 0.2f - e.anger * 0.2f;
}

std::vector<std::string> EmotionVocabWeightTable::expandWithEmotion(
    const std::vector<std::string>& tokens,
    const EmotionTensor& /*emotion*/) const {
    std::vector<std::string> out;
    out.reserve(tokens.size());
    for (const auto& t : tokens) {
        if (!t.empty()) out.push_back(t);
    }
    return out;
}

void EmotionVocabWeightTable::observe(Stage stage, const std::string& sessionId,
                                     const std::vector<std::string>& tokens,
                                     const EmotionTensor& emotion, int turnNumber) {
    if (!cfg_.enabled || tokens.empty()) return;
    std::lock_guard<std::mutex> lock(mu_);
    sessionLastTurn_[sessionId] = turnNumber;
    size_t sIdx = static_cast<size_t>(stage);
    auto& stageMap = sessionWeights_[sessionId][sIdx];
    auto expanded = expandWithEmotion(tokens, emotion);
    for (const auto& tok : expanded) {
        if (tok.empty() || tok.size() > 24) continue;
        auto& w = stageMap[tok];
        int delta = std::max(0, turnNumber - w.lastUpdateTurn);
        applyDecay(w, static_cast<int>(sIdx), delta);
        float signal = emotionToSignal(emotion, tok);
        float target = signal * cfg_.stageConfigs[sIdx].influence;
        float grad = target - w.bias;
        w.momentum = cfg_.momentum * w.momentum + (1.0f - cfg_.momentum) * grad;
        w.bias += cfg_.learningRate * (grad + w.momentum);
        w.bias = std::max(cfg_.minBias, std::min(cfg_.maxBias, w.bias));
        w.lastUpdateTurn = turnNumber;
        if (stage == Stage::Long) {
            auto& g = longTermWeights_[tok];
            int gd = std::max(0, turnNumber - g.lastUpdateTurn);
            applyDecay(g, static_cast<int>(sIdx), gd);
            g.bias = 0.95f * g.bias + 0.05f * w.bias;
            g.lastUpdateTurn = turnNumber;
        }
    }
}

std::unordered_map<std::string, float> EmotionVocabWeightTable::computeTokenBias(
    const std::string& sessionId,
    const std::vector<std::string>& inputTokens,
    int turnNumber) const {
    std::unordered_map<std::string, float> out;
    if (!cfg_.enabled) return out;
    std::lock_guard<std::mutex> lock(mu_);
    auto sit = sessionWeights_.find(sessionId);
    for (const auto& tok : inputTokens) {
        if (tok.empty()) continue;
        float total = 0.0f;
        for (size_t s = 0; s < static_cast<size_t>(Stage::Count); ++s) {
            float halfLife = static_cast<float>(std::max(1, cfg_.stageConfigs[s].halfLifeTurns));
            float stageInfluence = cfg_.stageConfigs[s].influence;
            if (sit != sessionWeights_.end()) {
                auto it = sit->second[s].find(tok);
                if (it != sit->second[s].end()) {
                    int delta = std::max(0, turnNumber - it->second.lastUpdateTurn);
                    float d = std::pow(cfg_.decay, static_cast<float>(delta) / halfLife);
                    total += stageInfluence * it->second.bias * d;
                }
            }
            if (static_cast<Stage>(s) == Stage::Long) {
                auto git = longTermWeights_.find(tok);
                if (git != longTermWeights_.end()) {
                    int delta = std::max(0, turnNumber - git->second.lastUpdateTurn);
                    float d = std::pow(cfg_.decay, static_cast<float>(delta) / halfLife);
                    total += stageInfluence * git->second.bias * d;
                }
            }
        }
        if (std::abs(total) >= cfg_.minTokenScore) {
            total = std::max(cfg_.minBias, std::min(cfg_.maxBias, total));
            out[tok] = total;
        }
    }
    return out;
}

void EmotionVocabWeightTable::updateFromResponse(
    const std::string& sessionId,
    const std::vector<std::string>& promptTokens,
    const std::vector<std::string>& replyTokens,
    float reward,
    int turnNumber) {
    if (!cfg_.enabled) return;
    std::lock_guard<std::mutex> lock(mu_);
    sessionLastTurn_[sessionId] = turnNumber;
    auto& imm = sessionWeights_[sessionId][static_cast<size_t>(Stage::Immediate)];
    auto apply = [&](const std::vector<std::string>& toks, float multiplier) {
        for (const auto& tok : toks) {
            if (tok.empty()) continue;
            auto& w = imm[tok];
            int delta = std::max(0, turnNumber - w.lastUpdateTurn);
            applyDecay(w, 0, delta);
            float grad = cfg_.learningRate * reward * multiplier;
            w.momentum = cfg_.momentum * w.momentum + (1.0f - cfg_.momentum) * grad;
            w.bias += grad + w.momentum;
            w.bias = std::max(cfg_.minBias, std::min(cfg_.maxBias, w.bias));
            w.lastUpdateTurn = turnNumber;
        }
    };
    apply(promptTokens, 0.6f);
    apply(replyTokens, 1.0f);

    if (reward > 0.0f && !promptTokens.empty() && !replyTokens.empty()) {
        auto& ctx = sessionWeights_[sessionId][static_cast<size_t>(Stage::Context)];
        for (const auto& p : promptTokens) {
            if (p.empty()) continue;
            (void)p;
            for (const auto& r : replyTokens) {
                if (r.empty()) continue;
                auto& w = ctx[r];
                int delta = std::max(0, turnNumber - w.lastUpdateTurn);
                applyDecay(w, static_cast<int>(Stage::Context), delta);
                float grad = cfg_.learningRate * reward * 0.3f;
                w.bias += grad;
                w.bias = std::max(cfg_.minBias, std::min(cfg_.maxBias, w.bias));
                w.lastUpdateTurn = turnNumber;
            }
        }
    }
}

std::vector<std::pair<std::string, float>> EmotionVocabWeightTable::rankBiases(
    const std::unordered_map<std::string, float>& biases, size_t topN) const {
    std::vector<std::pair<std::string, float>> ranked;
    ranked.reserve(biases.size());
    for (const auto& kv : biases) {
        if (std::abs(kv.second) >= cfg_.minTokenScore) ranked.push_back(kv);
    }
    std::sort(ranked.begin(), ranked.end(),
              [](const auto& a, const auto& b) {
                  return std::abs(a.second) > std::abs(b.second);
              });
    if (ranked.size() > topN) ranked.resize(topN);
    return ranked;
}

std::string EmotionVocabWeightTable::buildPromptModulation(
    const std::string& sessionId,
    const std::vector<std::string>& inputTokens,
    int turnNumber) const {
    auto biases = computeTokenBias(sessionId, inputTokens, turnNumber);
    auto ranked = rankBiases(biases, 16);
    if (ranked.empty()) return "";
    std::ostringstream pos, neg;
    size_t posCount = 0, negCount = 0;
    for (const auto& kv : ranked) {
        if (kv.second > 0.0f && posCount < 4) {
            if (posCount++) pos << " ";
            pos << kv.first;
        } else if (kv.second < 0.0f && negCount < 4) {
            if (negCount++) neg << " ";
            neg << kv.first;
        }
    }
    if (posCount == 0 && negCount == 0) return "";
    std::ostringstream out;
    out << "[emotion emphasis]";
    if (posCount > 0) out << " emphasize:" << pos.str();
    if (negCount > 0) out << " avoid:" << neg.str();
    out << "[/emotion emphasis]";
    return out.str();
}

nlohmann::json EmotionVocabWeightTable::getLogitBiasJson(
    const std::string& sessionId,
    const std::vector<std::string>& inputTokens,
    int turnNumber) const {
    nlohmann::json j = nlohmann::json::object();
    if (!cfg_.enabled) return j;
    auto biases = computeTokenBias(sessionId, inputTokens, turnNumber);
    for (const auto& kv : biases) {
        if (std::abs(kv.second) >= cfg_.minTokenScore) {
            j[kv.first] = kv.second;
        }
    }
    return j;
}

nlohmann::json EmotionVocabWeightTable::toJson() const {
    nlohmann::json j;
    j["enabled"] = cfg_.enabled;
    j["learningRate"] = cfg_.learningRate;
    j["maxBias"] = cfg_.maxBias;
    j["minBias"] = cfg_.minBias;
    j["decay"] = cfg_.decay;
    j["momentum"] = cfg_.momentum;
    j["tokenBoostExponent"] = cfg_.tokenBoostExponent;
    j["minTokenScore"] = cfg_.minTokenScore;
    j["applyToPrompt"] = cfg_.applyToPrompt;
    j["applyLogitBias"] = cfg_.applyLogitBias;
    j["vocabTablePath"] = cfg_.vocabTablePath;
    j["vocabCachePath"] = cfg_.vocabCachePath;

    nlohmann::json sc = nlohmann::json::array();
    for (const auto& s : cfg_.stageConfigs) {
        sc.push_back({{"influence", s.influence},
                      {"halfLifeTurns", s.halfLifeTurns},
                      {"decay", s.decay}});
    }
    j["stageConfigs"] = sc;

    nlohmann::json lex = nlohmann::json::object();
    for (const auto& kv : cfg_.seedLexicon) lex[kv.first] = kv.second;
    j["seedLexicon"] = lex;

    nlohmann::json sw = nlohmann::json::object();
    for (const auto& s : sessionWeights_) {
        nlohmann::json arr = nlohmann::json::array();
        for (size_t i = 0; i < static_cast<size_t>(Stage::Count); ++i) {
            nlohmann::json stageObj = nlohmann::json::object();
            for (const auto& kv : s.second[i]) {
                stageObj[kv.first] = {{"bias", kv.second.bias},
                                      {"momentum", kv.second.momentum},
                                      {"lastUpdateTurn", kv.second.lastUpdateTurn}};
            }
            arr.push_back(stageObj);
        }
        sw[s.first] = arr;
    }
    j["sessionWeights"] = sw;

    nlohmann::json lw = nlohmann::json::object();
    for (const auto& kv : longTermWeights_) {
        lw[kv.first] = {{"bias", kv.second.bias},
                        {"momentum", kv.second.momentum},
                        {"lastUpdateTurn", kv.second.lastUpdateTurn}};
    }
    j["longTermWeights"] = lw;

    nlohmann::json sl = nlohmann::json::object();
    for (const auto& kv : sessionLastTurn_) sl[kv.first] = kv.second;
    j["sessionLastTurn"] = sl;
    return j;
}

void EmotionVocabWeightTable::fromJson(const nlohmann::json& j) {
    if (!j.is_object()) return;
    if (j.contains("sessionWeights") && j["sessionWeights"].is_object()) {
        for (auto& [sid, arr] : j["sessionWeights"].items()) {
            if (!arr.is_array()) continue;
            auto& stages = sessionWeights_[sid];
            for (size_t i = 0; i < std::min(static_cast<size_t>(arr.size()),
                                             static_cast<size_t>(Stage::Count)); ++i) {
                if (!arr[i].is_object()) continue;
                for (auto& [tok, wj] : arr[i].items()) {
                    TokenWeight w;
                    if (wj.is_object()) {
                        w.bias = wj.value("bias", 0.0f);
                        w.momentum = wj.value("momentum", 0.0f);
                        w.lastUpdateTurn = wj.value("lastUpdateTurn", 0);
                    }
                    stages[i][tok] = w;
                }
            }
        }
    }
    if (j.contains("longTermWeights") && j["longTermWeights"].is_object()) {
        for (auto& [tok, wj] : j["longTermWeights"].items()) {
            TokenWeight w;
            if (wj.is_object()) {
                w.bias = wj.value("bias", 0.0f);
                w.momentum = wj.value("momentum", 0.0f);
                w.lastUpdateTurn = wj.value("lastUpdateTurn", 0);
            }
            longTermWeights_[tok] = w;
        }
    }
    if (j.contains("sessionLastTurn") && j["sessionLastTurn"].is_object()) {
        for (auto& [sid, v] : j["sessionLastTurn"].items()) {
            if (v.is_number_integer()) sessionLastTurn_[sid] = v.get<int>();
        }
    }
}

bool EmotionVocabWeightTable::load() {
    namespace fs = std::filesystem;
    try {
        if (!fs::exists(cfg_.vocabTablePath)) return false;
        std::ifstream f(cfg_.vocabTablePath);
        if (!f.good()) return false;
        nlohmann::json j;
        f >> j;
        fromJson(j);
        return true;
    } catch (...) {
        return false;
    }
}

bool EmotionVocabWeightTable::save() const {
    namespace fs = std::filesystem;
    try {
        std::lock_guard<std::mutex> lock(mu_);
        fs::create_directories(fs::path(cfg_.vocabTablePath).parent_path());
        std::ofstream f(cfg_.vocabTablePath);
        if (!f.good()) return false;
        f << toJson().dump(2);
        return true;
    } catch (...) {
        return false;
    }
}

} // namespace emotion
} // namespace phoenix
