/* module_mount.hpp - Module factory registry for pluggable components */

#pragma once

#include <filesystem>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "phoenix_self_call.hpp"

class ControllerPoolBase;
class RuntimeBase;
class ShardManager;
class RotationManager;
class Database079;
struct Config;

/* Redis synchronizer interface for distributed state sync */
class IRedisSynchronizer {
public:
    virtual ~IRedisSynchronizer() = default;
    virtual void start() = 0;                                    /* Start synchronizer */
    virtual void publish(const nlohmann::json &snapshot) = 0;   /* Publish snapshot */
    virtual const std::string &channel() const = 0;             /* Get channel name */
};

/* Study engine interface for document ingestion */
class IStudyEngine {
public:
    virtual ~IStudyEngine() = default;
    virtual void start() = 0;                                    /* Start study engine */
    virtual void enqueueDocument(const nlohmann::json &doc) = 0; /* Enqueue document */
    virtual nlohmann::json status() const = 0;                  /* Get status */
    virtual bool running() const = 0;                            /* Check if running */
};

/* Snapshot manager interface for state persistence */
class ISnapshotManager {
public:
    virtual ~ISnapshotManager() = default;
    virtual std::vector<std::string> list() const = 0;          /* List snapshots */
    virtual std::filesystem::path create(const std::string &name = "auto") = 0; /* Create snapshot */
    virtual nlohmann::json restore(const std::string &id) = 0;   /* Restore snapshot */
    virtual void remove(const std::string &id) = 0;             /* Remove snapshot */
};

/* Persona forest averager interface for persona selection */
class IPersonaForestAverager {
public:
    virtual ~IPersonaForestAverager() = default;
    virtual int maxHistory() const = 0;                          /* Get max history */
    virtual std::optional<nlohmann::json> pick(const nlohmann::json &payload,
                                               const nlohmann::json &layerResults,
                                               const std::vector<float> &requestEmbedding,
                                               const std::vector<nlohmann::json> &history) = 0; /* Pick persona */
};

/* Spark array interface for layer dispatch */
class ISparkArray {
public:
    virtual ~ISparkArray() = default;
    virtual nlohmann::json getLayers() const = 0;              /* Get layers */
    virtual void updateLayers(const nlohmann::json &layers) = 0; /* Update layers */
    virtual nlohmann::json dispatch(const nlohmann::json &payload, const nlohmann::json &options = nlohmann::json::object()) = 0; /* Dispatch */
    virtual nlohmann::json dispatchBig(const nlohmann::json &payload, const nlohmann::json &options) = 0; /* Dispatch big */
    virtual const std::vector<nlohmann::json> &history() const = 0; /* Get history */
};

/* Reinforcement learner interface */
class IReinforcementLearner {
public:
    virtual ~IReinforcementLearner() = default;
    virtual nlohmann::json learn(int cycles) = 0;               /* Learn for cycles */
    virtual nlohmann::json latest() const = 0;                  /* Get latest results */
    virtual nlohmann::json refreshTests(const std::filesystem::path &testsDir) = 0; /* Refresh tests */
    virtual nlohmann::json setTestsDir(const std::filesystem::path &testsDir) = 0; /* Set tests dir */
};

/* Adversarial learner interface */
class IAdversarialLearner {
public:
    virtual ~IAdversarialLearner() = default;
    virtual nlohmann::json attackAndDefend(const nlohmann::json &samples) = 0; /* Attack and defend */
    virtual nlohmann::json latest() const = 0;                  /* Get latest results */
};

/* GNN genetic algorithm learner interface */
class IGnnGaLearner {
public:
    virtual ~IGnnGaLearner() = default;
    virtual nlohmann::json evolve(int generations,
                                  int population,
                                  const std::vector<std::string> &samples,
                                  double residualWeight,
                                  double mutationRate,
                                  double mutationScale) = 0; /* Evolve */
    virtual nlohmann::json latest() const = 0;                  /* Get latest results */
    virtual int population() const { return 6; }                 /* Default population */
    virtual int generations() const { return 1; }                /* Default generations */
};

/* Gateway server interface */
class IGatewayServer {
public:
    virtual ~IGatewayServer() = default;
    virtual void listen() = 0;                                   /* Start listening */
    virtual void warmupLearning() = 0;                          /* Warmup learning */
    virtual void bootstrapTransformerFromCorpus(int maxDocs = 48) = 0; /* Bootstrap transformer */
};

namespace module_mount {

/* Factory function types */
using RedisSynchronizerFactory = std::function<std::shared_ptr<IRedisSynchronizer>(std::shared_ptr<ControllerPoolBase>, const std::string &, const std::string &)>;
using StudyEngineFactory = std::function<std::shared_ptr<IStudyEngine>(std::shared_ptr<ControllerPoolBase>, std::shared_ptr<IRedisSynchronizer>)>;
using SnapshotManagerFactory = std::function<std::shared_ptr<ISnapshotManager>(std::shared_ptr<RuntimeBase>, const std::filesystem::path &)>;
using PersonaForestAveragerFactory = std::function<std::shared_ptr<IPersonaForestAverager>(const nlohmann::json &)>;
using SparkArrayFactory = std::function<std::shared_ptr<ISparkArray>(std::shared_ptr<ControllerPoolBase>, std::shared_ptr<ShardManager>, const nlohmann::json &)>;
using ReinforcementLearnerFactory = std::function<std::shared_ptr<IReinforcementLearner>(std::shared_ptr<ControllerPoolBase>, const std::filesystem::path &)>;
using AdversarialLearnerFactory = std::function<std::shared_ptr<IAdversarialLearner>(std::shared_ptr<ControllerPoolBase>)>;
using GnnGaLearnerFactory = std::function<std::shared_ptr<IGnnGaLearner>(std::shared_ptr<ControllerPoolBase>, const std::filesystem::path &)>;
using GatewayServerFactory = std::function<std::shared_ptr<IGatewayServer>(std::shared_ptr<ControllerPoolBase>,
                                                                           std::shared_ptr<ISnapshotManager>,
                                                                           std::shared_ptr<IRedisSynchronizer>,
                                                                           std::shared_ptr<RotationManager>,
                                                                           std::shared_ptr<IStudyEngine>,
                                                                           std::shared_ptr<Database079>,
                                                                           const Config &)>;
using PhoenixSelfCallFactory = std::function<std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall>()>;

/* Module registry for factory functions */
class ModuleRegistry {
public:
    static ModuleRegistry &instance() {
        static ModuleRegistry inst;
        return inst;
    }

    /* Set factory functions */
    void setRedisSynchronizerFactory(RedisSynchronizerFactory f) { std::lock_guard<std::mutex> lk(mu_); redisSyncFactory_ = std::move(f); }
    void setStudyEngineFactory(StudyEngineFactory f) { std::lock_guard<std::mutex> lk(mu_); studyFactory_ = std::move(f); }
    void setSnapshotManagerFactory(SnapshotManagerFactory f) { std::lock_guard<std::mutex> lk(mu_); snapshotFactory_ = std::move(f); }
    void setPersonaForestAveragerFactory(PersonaForestAveragerFactory f) { std::lock_guard<std::mutex> lk(mu_); personaFactory_ = std::move(f); }
    void setSparkArrayFactory(SparkArrayFactory f) { std::lock_guard<std::mutex> lk(mu_); sparkFactory_ = std::move(f); }
    void setReinforcementLearnerFactory(ReinforcementLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); rlFactory_ = std::move(f); }
    void setAdversarialLearnerFactory(AdversarialLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); advFactory_ = std::move(f); }
    void setGnnGaLearnerFactory(GnnGaLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); gnnGaFactory_ = std::move(f); }
    void setGatewayServerFactory(GatewayServerFactory f) { std::lock_guard<std::mutex> lk(mu_); gatewayFactory_ = std::move(f); }
    void setPhoenixSelfCallFactory(PhoenixSelfCallFactory f) { std::lock_guard<std::mutex> lk(mu_); selfCallFactory_ = std::move(f); }

    /* Install a default factory only when no factory (built-in or override) is
       registered yet.  main.cpp uses these at startup so the registry carries
       working defaults while module_overrides registrations still win. */
    void installDefaultRedisSynchronizerFactory(RedisSynchronizerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!redisSyncFactory_) redisSyncFactory_ = std::move(f); }
    void installDefaultStudyEngineFactory(StudyEngineFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!studyFactory_) studyFactory_ = std::move(f); }
    void installDefaultSnapshotManagerFactory(SnapshotManagerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!snapshotFactory_) snapshotFactory_ = std::move(f); }
    void installDefaultPersonaForestAveragerFactory(PersonaForestAveragerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!personaFactory_) personaFactory_ = std::move(f); }
    void installDefaultSparkArrayFactory(SparkArrayFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!sparkFactory_) sparkFactory_ = std::move(f); }
    void installDefaultReinforcementLearnerFactory(ReinforcementLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!rlFactory_) rlFactory_ = std::move(f); }
    void installDefaultAdversarialLearnerFactory(AdversarialLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!advFactory_) advFactory_ = std::move(f); }
    void installDefaultGnnGaLearnerFactory(GnnGaLearnerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!gnnGaFactory_) gnnGaFactory_ = std::move(f); }
    void installDefaultGatewayServerFactory(GatewayServerFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!gatewayFactory_) gatewayFactory_ = std::move(f); }
    void installDefaultPhoenixSelfCallFactory(PhoenixSelfCallFactory f) { std::lock_guard<std::mutex> lk(mu_); if (!selfCallFactory_) selfCallFactory_ = std::move(f); }

    /* Get factory functions */
    RedisSynchronizerFactory redisSynchronizerFactory() const { std::lock_guard<std::mutex> lk(mu_); return redisSyncFactory_; }
    StudyEngineFactory studyEngineFactory() const { std::lock_guard<std::mutex> lk(mu_); return studyFactory_; }
    SnapshotManagerFactory snapshotManagerFactory() const { std::lock_guard<std::mutex> lk(mu_); return snapshotFactory_; }
    PersonaForestAveragerFactory personaForestAveragerFactory() const { std::lock_guard<std::mutex> lk(mu_); return personaFactory_; }
    SparkArrayFactory sparkArrayFactory() const { std::lock_guard<std::mutex> lk(mu_); return sparkFactory_; }
    ReinforcementLearnerFactory reinforcementLearnerFactory() const { std::lock_guard<std::mutex> lk(mu_); return rlFactory_; }
    AdversarialLearnerFactory adversarialLearnerFactory() const { std::lock_guard<std::mutex> lk(mu_); return advFactory_; }
    GnnGaLearnerFactory gnnGaLearnerFactory() const { std::lock_guard<std::mutex> lk(mu_); return gnnGaFactory_; }
    GatewayServerFactory gatewayServerFactory() const { std::lock_guard<std::mutex> lk(mu_); return gatewayFactory_; }
    PhoenixSelfCallFactory phoenixSelfCallFactory() const { std::lock_guard<std::mutex> lk(mu_); return selfCallFactory_; }

    /* Presence flags only — no factory invocation, no inference state. */
    nlohmann::json factoryPresence() const {
        std::lock_guard<std::mutex> lk(mu_);
        return nlohmann::json{
            {"redisSynchronizer", (bool)redisSyncFactory_},
            {"studyEngine", (bool)studyFactory_},
            {"snapshotManager", (bool)snapshotFactory_},
            {"personaForestAverager", (bool)personaFactory_},
            {"sparkArray", (bool)sparkFactory_},
            {"reinforcementLearner", (bool)rlFactory_},
            {"adversarialLearner", (bool)advFactory_},
            {"gnnGaLearner", (bool)gnnGaFactory_},
            {"gatewayServer", (bool)gatewayFactory_},
            {"phoenixSelfCall", (bool)selfCallFactory_}};
    }

private:
    ModuleRegistry() = default;

    mutable std::mutex mu_;              /* Mutex for thread safety */
    RedisSynchronizerFactory redisSyncFactory_; /* Redis synchronizer factory */
    StudyEngineFactory studyFactory_;   /* Study engine factory */
    SnapshotManagerFactory snapshotFactory_; /* Snapshot manager factory */
    PersonaForestAveragerFactory personaFactory_; /* Persona forest averager factory */
    SparkArrayFactory sparkFactory_;     /* Spark array factory */
    ReinforcementLearnerFactory rlFactory_; /* Reinforcement learner factory */
    AdversarialLearnerFactory advFactory_; /* Adversarial learner factory */
    GnnGaLearnerFactory gnnGaFactory_;  /* GNN GA learner factory */
    GatewayServerFactory gatewayFactory_; /* Gateway server factory */
    PhoenixSelfCallFactory selfCallFactory_; /* Phoenix self-call module factory */
};

/* Inline registration functions */
inline void registerRedisSynchronizerFactory(const RedisSynchronizerFactory &f) { ModuleRegistry::instance().setRedisSynchronizerFactory(f); }
inline void registerStudyEngineFactory(const StudyEngineFactory &f) { ModuleRegistry::instance().setStudyEngineFactory(f); }
inline void registerSnapshotManagerFactory(const SnapshotManagerFactory &f) { ModuleRegistry::instance().setSnapshotManagerFactory(f); }
inline void registerPersonaForestAveragerFactory(const PersonaForestAveragerFactory &f) { ModuleRegistry::instance().setPersonaForestAveragerFactory(f); }
inline void registerSparkArrayFactory(const SparkArrayFactory &f) { ModuleRegistry::instance().setSparkArrayFactory(f); }
inline void registerReinforcementLearnerFactory(const ReinforcementLearnerFactory &f) { ModuleRegistry::instance().setReinforcementLearnerFactory(f); }
inline void registerAdversarialLearnerFactory(const AdversarialLearnerFactory &f) { ModuleRegistry::instance().setAdversarialLearnerFactory(f); }
inline void registerGnnGaLearnerFactory(const GnnGaLearnerFactory &f) { ModuleRegistry::instance().setGnnGaLearnerFactory(f); }
inline void registerGatewayServerFactory(const GatewayServerFactory &f) { ModuleRegistry::instance().setGatewayServerFactory(f); }
inline void registerPhoenixSelfCallFactory(const PhoenixSelfCallFactory &f) { ModuleRegistry::instance().setPhoenixSelfCallFactory(f); }

/* Convenience create* helpers used by unit tests.
   Returns nullptr if the factory has not been registered (e.g. in pure unit test
   environments where the implementation TU is not linked). */
inline std::shared_ptr<IReinforcementLearner>
createReinforcementLearner(std::shared_ptr<ControllerPoolBase> pool,
                           const std::filesystem::path &testsDir = {}) {
    auto f = ModuleRegistry::instance().reinforcementLearnerFactory();
    return f ? f(std::move(pool), testsDir) : nullptr;
}

inline std::shared_ptr<IAdversarialLearner>
createAdversarialLearner(std::shared_ptr<ControllerPoolBase> pool) {
    auto f = ModuleRegistry::instance().adversarialLearnerFactory();
    return f ? f(std::move(pool)) : nullptr;
}

inline std::shared_ptr<IGnnGaLearner>
createGnnGaLearner(std::shared_ptr<ControllerPoolBase> pool,
                   const std::filesystem::path &testsDir = {}) {
    auto f = ModuleRegistry::instance().gnnGaLearnerFactory();
    return f ? f(std::move(pool), testsDir) : nullptr;
}

/* Backward-compat alias: test files used IGnnGALearner (uppercase GA).
   The canonical name is IGnnGaLearner. */
using IGnnGALearner = IGnnGaLearner;
inline std::shared_ptr<IGnnGALearner>
createGnnGALearner(std::shared_ptr<ControllerPoolBase> pool,
                   const std::filesystem::path &testsDir = {}) {
    return createGnnGaLearner(std::move(pool), testsDir);
}

/* Returns the registered self-call module, or nullptr when no factory is
   installed (fail closed at the caller). */
inline std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall>
createPhoenixSelfCall() {
    auto f = ModuleRegistry::instance().phoenixSelfCallFactory();
    return f ? f() : nullptr;
}

/* Default self-call factory registration (header-only, like the module
   itself): install-if-absent, so a module_overrides static registration wins
   regardless of static-initialization order.  Because this is an inline
   variable in a header every TU that includes module_mount.hpp shares the one
   instance, and the self-call module needs no entry in the shared
   compile.bat / compile_gtest.bat source list. */
namespace detail {
inline bool registerDefaultPhoenixSelfCallFactory() {
    ModuleRegistry::instance().installDefaultPhoenixSelfCallFactory(
        []() -> std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall> {
            return phoenix::selfcall::sharedPhoenixSelfCall();
        });
    return true;
}
inline const bool g_defaultPhoenixSelfCallFactoryRegistered =
    registerDefaultPhoenixSelfCallFactory();
} // namespace detail

} // namespace module_mount

/* json convenience alias for test files that use bare 'json' */
using json = nlohmann::json;
