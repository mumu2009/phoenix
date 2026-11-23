/* DATABASE_079.hpp - Database and persistence layer */

#pragma once

#include <filesystem>
#include <mutex>
#include <memory>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

#include <nlohmann/json.hpp>

/* Abstract key-value store interface.
   Provides a common interface for different storage backends (SQLite, Redis, etc.). */
class KeyValueStore {
public:
    virtual ~KeyValueStore() = default;
    virtual std::optional<nlohmann::json> get(const std::string &key) = 0; /* Get value by key */
    virtual void put(const std::string &key, const nlohmann::json &value) = 0; /* Store key-value pair */
    virtual void del(const std::string &key) = 0; /* Delete key */
    virtual std::vector<std::pair<std::string, nlohmann::json>> entries(const std::string &prefix) = 0; /* List entries with prefix */
    virtual void flush() {} /* Flush pending writes */
};

class SqliteKeyValueStore;
class HotCache;
struct DbHandle;

/* Main database manager.
   Manages multiple key-value stores with hot/cold caching and Redis integration. */
class Database079 {
public:
    /* Collection of named stores for different data types */
    struct Stores {
        std::shared_ptr<KeyValueStore> kvm;      /* Key-value memory store */
        std::shared_ptr<KeyValueStore> meme;     /* Meme/graph store */
        std::shared_ptr<KeyValueStore> session;  /* Session store */
    };

    Database079(std::filesystem::path dbPath,
                std::filesystem::path legacyDir,
                std::string redisUrl,
                int redisDb,
                std::string redisPrefix);

    ~Database079(); /* Close database connection on destruction */

    bool open(); /* Open database connection */
    void close(); /* Close database connection */

    std::shared_ptr<KeyValueStore> createStore(const std::string &name); /* Create a new named store */

    bool getInferenceCache(const std::string &key, nlohmann::json &out); /* Get inference result from cache */
    void setInferenceCache(const std::string &key, const nlohmann::json &value, int ttlSeconds = 86400); /* Set inference cache */
    void configureInferenceSwap(std::size_t hotLimit, int promoteHits, int hotTtlSeconds, int rebalanceEvery); /* Configure hot/cold swap */
    nlohmann::json getSwapStats() const; /* Get cache swap statistics */

    bool isOpen() const { return opened_; } /* Check if database is open */

    static bool isSqliteStore(const std::shared_ptr<KeyValueStore> &store); /* Check if store is SQLite-backed */

    /* v10.2 WAL maintenance (warmup/wedge fix):
       sqlite's default auto-checkpoint runs inside the WRITER's sqlite3_step()
       and copies the entire outstanding WAL backlog back into the database,
       fsyncing as it goes.  With a large WAL that parked a gateway boot inside
       FlushFileBuffers for minutes while it held the runtime state lock.
       The writer path now keeps sqlite's hook disabled and a low-priority
       thread checkpoints PASSIVELY, so no request or boot path ever waits for
       a checkpoint.  main.db.walAutoCheckpointPages > 0 restores sqlite's own
       behaviour.  (The thread state lives in DATABASE_079.cpp behind a static
       registry, so this class keeps its ABI for every other TU.) */
    void checkpointNow(bool logProgress = true); /* One PASSIVE WAL checkpoint */

private:
    std::filesystem::path dbPath_;        /* Database file path */
    std::filesystem::path legacyDir_;     /* Legacy data directory */
    std::string redisUrl_;                /* Redis connection URL */
    int redisDb_{1};                      /* Redis database index */
    std::string redisPrefix_;             /* Redis key prefix */
    std::shared_ptr<DbHandle> handle_;    /* Database handle */
    std::shared_ptr<HotCache> hot_;       /* Hot cache instance */
    bool opened_{false};                  /* Database open state */
    mutable std::mutex swapMu_;           /* Swap mutex */
    std::unordered_map<std::string, int> recentInferenceTouches_; /* Recent access counts */
    std::size_t inferenceHotLimit_{512};  /* Hot cache entry limit */
    int inferencePromoteHits_{2};         /* Hits needed to promote to hot */
    int inferenceHotTtlSeconds_{3600};    /* Hot cache TTL in seconds */
    int inferenceRebalanceEvery_{64};    /* Rebalance every N accesses */
    std::uint64_t inferenceAccesses_{0};  /* Total cache accesses */
    std::uint64_t inferenceHotHits_{0};  /* Hot cache hits */
    std::uint64_t inferenceColdLoads_{0}; /* Cold cache loads */
    std::uint64_t inferenceWrites_{0};   /* Cache writes */
    std::uint64_t inferencePromotions_{0}; /* Promotions to hot */
    std::uint64_t inferenceDemotions_{0};  /* Demotions to cold */
};
