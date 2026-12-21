/* phoenix_config.hpp
   Single source of truth for Phoenix runtime parameters that were previously
   hard-coded.  The authoritative values live in config/phoenix.json; this
   header only exposes them.  There are no fallbacks in production code.

   v10.2 hot reload (MVP, config/feature flags only):
     * readers load an immutable snapshot through an atomic shared_ptr, so a
       reload never mutates memory a reader is using;
     * reloadNow() is serialized, reads a stable file (size/mtime checked),
       parses, deep-merges overlays, validates the hot-reload feature keys and
       only then atomically swaps the snapshot; any failure keeps the previous
       last-good snapshot;
     * reloadIfChanged() is the file-watcher entry point (mtime + an explicit
       request flag used by the POSIX SIGHUP handler);
     * startConfigReloadWatcher() is the single watcher loop shared by the
       gateway and the hot-reload probe/tests.
   Code hot swap is deliberately out of scope for this MVP. */

#ifndef PHOENIX_CONFIG_HPP
#define PHOENIX_CONFIG_HPP

#include <nlohmann/json.hpp>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <mutex>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

namespace phoenix {

/* Result of one reload attempt.  `applied` means a fresh snapshot passed
   parsing + validation and is now live; `error` is non-empty only when the
   attempt was rejected and the last-good snapshot was kept. */
struct ReloadResult {
  bool applied{false};
  bool contentChanged{false};
  std::uint64_t generation{0};
  std::string error;
  std::vector<std::string> changedHotKeys;

  explicit operator bool() const { return applied; }
};

class PhoenixConfig {
 public:
  static PhoenixConfig& instance() {
    static PhoenixConfig inst;
    return inst;
  }

  void load(const std::filesystem::path& path) {
    std::lock_guard<std::mutex> lock(reloadMu_);
    if (!std::filesystem::exists(path)) {
      throw std::runtime_error("Phoenix config not found: " + path.string());
    }
    std::ifstream f(path);
    if (!f.good()) {
      throw std::runtime_error("Cannot open Phoenix config: " + path.string());
    }
    nlohmann::json base;
    f >> base;
    base_ = std::move(base);
    basePath_ = path;
    baseMtime_ = mtimeOf(path);
    lastSeenBaseState_ = fileState(path);
    loaded_ = true;
    rebuild();
  }

  /* Deep-merge one JSON object over the loaded config.  Research profiles
     (config/research/<name>.json) are the only caller: a parameter
     combination overlays config/phoenix.json without touching the base
     file or any production code path.  Object leaves merge recursively;
     everything else is replaced. */
  void loadOverlay(const std::filesystem::path& path) {
    std::lock_guard<std::mutex> lock(reloadMu_);
    std::ifstream f(path);
    if (!f.good()) {
      std::cerr << "[config] research profile missing: " << path.string()
                << " (base config unchanged)" << std::endl;
      return;
    }
    nlohmann::json ov;
    try {
      f >> ov;
    } catch (const std::exception& e) {
      std::cerr << "[config] research profile unreadable: " << path.string()
                << ": " << e.what() << " (base config unchanged)" << std::endl;
      return;
    }
    profile_ = std::move(ov);
    profilePath_ = path;
    profileMtime_ = mtimeOf(path);
    lastSeenProfileState_ = fileState(path);
    rebuild();
  }

  /* Deep-merge an inline JSON object over the loaded config.  The feature
     tab mechanism (featureTabs.active -> featureTabs.tabs.<name>) uses this:
     a named tab is a parameter combination held inside config/phoenix.json,
     selected by one key instead of a separate file + env var. */
  void applyOverlay(const nlohmann::json& ov) {
    std::lock_guard<std::mutex> lock(reloadMu_);
    if (!ov.is_object()) {
      std::cerr << "[config] feature tab overlay is not an object (ignored)"
                << std::endl;
      return;
    }
    tabOverlay_ = ov;
    rebuild();
  }

  /* ---- v10.2 hot reload ------------------------------------------------
     cfgOr() reads a snapshot taken at startup in the old implementation.
     The live config is now a copy-on-write shared_ptr: readers take the
     atomic pointer (no lock on the hot path), and reloadNow() swaps in a
     freshly merged object.  A failed parse/validation keeps the previous
     snapshot, so a half-written or mistyped file cannot break a running
     system. */
  ReloadResult reloadNow() {
    std::lock_guard<std::mutex> lock(reloadMu_);
    return reloadLocked();
  }

  /* File-watcher entry point: reload only when a watched file's content
     fingerprint (exists/size/hash) moved since the last attempt or someone
     called requestReload().  A hash is used instead of mtime alone because
     filesystem file times can be coarse: two edits inside one tick must not
     be silently missed.  Failed attempts do not re-fire every polling
     interval; the next write or an explicit reload/SIGHUP retries. */
  ReloadResult reloadIfChanged() {
    std::lock_guard<std::mutex> lock(reloadMu_);
    const FileState bs = fileState(basePath_);
    const FileState ps = fileState(profilePath_);
    const bool signalled = takeReloadRequest();
    const bool changed =
        (bs != lastSeenBaseState_) || (ps != lastSeenProfileState_);
    if (!signalled && !changed) return ReloadResult{};
    lastSeenBaseState_ = bs;
    lastSeenProfileState_ = ps;
    return reloadLocked();
  }

  /* Signal-safe request: the watcher thread performs the actual reload. */
  static void requestReload() {
    reloadRequestFlag().store(true, std::memory_order_release);
  }

  static void sighupHandler(int) { requestReload(); }

  static void installSignalHandler() {
#ifndef _WIN32
    std::signal(SIGHUP, &PhoenixConfig::sighupHandler);
#endif
  }

  void setReloadHook(std::function<void()> hook) {
    std::lock_guard<std::mutex> lock(reloadHookMu_);
    reloadHook_ = std::move(hook);
  }

  /* Called by the watcher after a successful swap so startup-cached
     subsystems can re-read their parameters.  Exceptions are contained: a
     failed subsystem apply must not take down the gateway. */
  void fireReloadHook() {
    std::function<void()> hook;
    {
      std::lock_guard<std::mutex> lock(reloadHookMu_);
      hook = reloadHook_;
    }
    if (!hook) return;
    try {
      hook();
    } catch (const std::exception& e) {
      std::cerr << "[config] reload hook failed: " << e.what() << std::endl;
    } catch (...) {
      std::cerr << "[config] reload hook failed" << std::endl;
    }
  }

  bool loaded() const { return loaded_; }

  /* Snapshot access.  The returned copy is safe to use for as long as the
     caller keeps it; no pointer into the mutable snapshot escapes. */
  nlohmann::json raw() const { return *snap_.load(); }

  template <typename T>
  T get(const std::string& dotPath) const {
    const auto snap = snap_.load();
    const nlohmann::json* p = getPathIn(*snap, dotPath);
    if (!p) {
      throw std::runtime_error("Missing config key: " + dotPath);
    }
    try {
      return p->get<T>();
    } catch (...) {
      throw std::runtime_error("Invalid type for config key: " + dotPath);
    }
  }

  template <typename T>
  T getOr(const std::string& dotPath, const T& fallback) const {
    const auto snap = snap_.load();
    const nlohmann::json* p = getPathIn(*snap, dotPath);
    if (!p) {
      return fallback;
    }
    try {
      return p->get<T>();
    } catch (...) {
      return fallback;
    }
  }

  /* Copy a value out while holding the snapshot alive.  Prefer this over a
     raw pointer when the caller needs the value after the call. */
  std::optional<nlohmann::json> findJson(const std::string& dotPath) const {
    const auto snap = snap_.load();
    const nlohmann::json* p = getPathIn(*snap, dotPath);
    if (!p) return std::nullopt;
    return *p;
  }

  /* Monotonic generation: bumped after every successful snapshot swap
     (load/overlay/reload).  Subsystem caches keyed by this value become hot
     without polling the JSON tree. */
  std::uint64_t generation() const {
    return generation_.load(std::memory_order_acquire);
  }

 private:
  PhoenixConfig() = default;

  struct HotKeySpec {
    const char* path;
    enum class Kind { Bool, String, Int, Number } kind;
  };

  /* Cheap content fingerprint used by the watcher trigger.  The config is
     small (tens of KiB), so hashing it every poll is cheaper than a missed
     edit caused by coarse filesystem timestamps. */
  struct FileState {
    bool exists{false};
    std::uintmax_t size{0};
    std::uint64_t hash{0};
    bool operator==(const FileState& o) const {
      return exists == o.exists && size == o.size && hash == o.hash;
    }
    bool operator!=(const FileState& o) const { return !(*this == o); }
  };

  static std::uint64_t hashBytes(const std::string& data) {
    std::uint64_t h = 1469598103934665603ull;
    for (unsigned char c : data) {
      h ^= c;
      h *= 1099511628211ull;
    }
    return h;
  }

  static FileState fileState(const std::filesystem::path& p) {
    FileState s;
    if (p.empty()) return s;
    std::error_code ec;
    if (!std::filesystem::exists(p, ec) || ec) return s;
    s.exists = true;
    const auto sz = std::filesystem::file_size(p, ec);
    if (!ec) s.size = sz;
    std::ifstream f(p, std::ios::binary);
    if (!f.good()) return s;
    std::stringstream ss;
    ss << f.rdbuf();
    s.hash = hashBytes(ss.str());
    return s;
  }

  /* Keys whose JSON type is validated on reload.  A wrong type rejects the
     whole reload and keeps last-good; unknown keys stay forward-compatible.
     This is the MVP set of feature flags + their immediate knobs. */
  static const std::vector<HotKeySpec>& hotKeySchema() {
    static const std::vector<HotKeySpec> schema = {
        {"main.configHotReload", HotKeySpec::Kind::Bool},
        {"main.configHotReloadOptIn", HotKeySpec::Kind::Bool},
        {"io.matrix.enabled", HotKeySpec::Kind::Bool},
        {"io.matrix.direct", HotKeySpec::Kind::Bool},
        {"io.matrix.requireDelivery", HotKeySpec::Kind::Bool},
        {"io.decomp.enabled", HotKeySpec::Kind::Bool},
        {"io.decomp.graphWindow", HotKeySpec::Kind::Bool},
        {"io.decomp.send128", HotKeySpec::Kind::Bool},
        {"io.decomp.unitQueryDim", HotKeySpec::Kind::Int},
        {"io.decomp.maxHitsPerFrame", HotKeySpec::Kind::Int},
        {"io.decomp.minWeight", HotKeySpec::Kind::Number},
        {"io.decomp.graphRadius", HotKeySpec::Kind::Int},
        {"io.decomp.aliasTable", HotKeySpec::Kind::String},
        {"io.decomp.audioEnv.enabled", HotKeySpec::Kind::Bool},
        {"io.decomp.audioEnv.model", HotKeySpec::Kind::String},
        {"io.lineageHostHook.enabled", HotKeySpec::Kind::Bool},
        {"io.lineageHostHook.sideTablePath", HotKeySpec::Kind::String},
        {"io.lineageHostHook.outputDir", HotKeySpec::Kind::String},
        {"io.lineageHostHook.observedInApplication", HotKeySpec::Kind::Bool},
        {"io.lineageHostHook.allowRuntimeStoreWrites", HotKeySpec::Kind::Bool},
        /* A5 outline opt-in is read live by the mission prompt path. */
        {"mission.outlineInPrompt", HotKeySpec::Kind::Bool},
        /* selfMind is cached in CognitionAutonomyManager; the gateway reload
           hook re-applies these keys through configureSelfMind(). */
        {"selfMind.enabled", HotKeySpec::Kind::Bool},
        {"selfMind.name", HotKeySpec::Kind::String},
        {"selfMind.learningRate", HotKeySpec::Kind::Number},
        {"selfMind.corpusPath", HotKeySpec::Kind::String},
        {"selfMind.learnFromLiveTurns", HotKeySpec::Kind::Bool},
        {"selfMind.holdoutEvery", HotKeySpec::Kind::Int},
    };
    return schema;
  }

  static const char* kindName(HotKeySpec::Kind k) {
    switch (k) {
      case HotKeySpec::Kind::Bool:
        return "bool";
      case HotKeySpec::Kind::String:
        return "string";
      case HotKeySpec::Kind::Int:
        return "integer";
      case HotKeySpec::Kind::Number:
        return "number";
    }
    return "?";
  }

  static bool typeMatches(const nlohmann::json& v, HotKeySpec::Kind k) {
    switch (k) {
      case HotKeySpec::Kind::Bool:
        return v.is_boolean();
      case HotKeySpec::Kind::String:
        return v.is_string();
      case HotKeySpec::Kind::Int:
        return v.is_number_integer();
      case HotKeySpec::Kind::Number:
        return v.is_number();
    }
    return false;
  }

  static bool validateHotKeys(const nlohmann::json& candidate,
                              std::string* error) {
    if (!candidate.is_object()) {
      if (error) *error = "config root must be a JSON object";
      return false;
    }
    for (const auto& spec : hotKeySchema()) {
      const nlohmann::json* p = getPathIn(candidate, spec.path);
      if (!p) continue;
      if (!typeMatches(*p, spec.kind)) {
        if (error) {
          *error = std::string("invalid type for ") + spec.path +
                   " (expected " + kindName(spec.kind) + ")";
        }
        return false;
      }
    }
    return true;
  }

  static std::string shortValue(const nlohmann::json* v) {
    if (!v) return "<missing>";
    std::string s = v->dump();
    if (s.size() > 64) s = s.substr(0, 61) + "...";
    return s;
  }

  static std::vector<std::string> diffHotKeys(const nlohmann::json& before,
                                              const nlohmann::json& after) {
    std::vector<std::string> out;
    for (const auto& spec : hotKeySchema()) {
      const nlohmann::json* b = getPathIn(before, spec.path);
      const nlohmann::json* a = getPathIn(after, spec.path);
      if (!b && !a) continue;
      if (b && a && *b == *a) continue;
      out.push_back(std::string(spec.path) + ":" + shortValue(b) + "->" +
                    shortValue(a));
    }
    return out;
  }

  /* Read a file only when its size and mtime did not move around the read;
     retry briefly on a half-written / invalid document.  This is the
     validation gate for the watcher and SIGHUP paths. */
  static bool readJsonStable(const std::filesystem::path& path, int attempts,
                             nlohmann::json* out, std::string* error,
                             FileState* readState = nullptr) {
    std::string lastError;
    for (int attempt = 0; attempt < attempts; ++attempt) {
      std::error_code ec;
      const auto sizeBefore = std::filesystem::file_size(path, ec);
      if (ec) {
        if (error) *error = "cannot stat file: " + ec.message();
        return false;
      }
      const auto mtimeBefore = std::filesystem::last_write_time(path, ec);
      if (ec) {
        if (error) *error = "cannot stat file: " + ec.message();
        return false;
      }
      std::ifstream f(path, std::ios::binary);
      if (!f.good()) {
        if (error) *error = "cannot open file";
        return false;
      }
      std::stringstream ss;
      ss << f.rdbuf();
      if (f.bad()) {
        if (error) *error = "read error";
        return false;
      }
      const auto sizeAfter = std::filesystem::file_size(path, ec);
      if (ec || sizeBefore != sizeAfter) {
        lastError = "file changed while being read";
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        continue;
      }
      const auto mtimeAfter = std::filesystem::last_write_time(path, ec);
      if (ec || mtimeBefore != mtimeAfter) {
        lastError = "file changed while being read";
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        continue;
      }
      const std::string data = ss.str();
      try {
        *out = nlohmann::json::parse(data);
        if (readState) {
          readState->exists = true;
          readState->size = data.size();
          readState->hash = hashBytes(data);
        }
        return true;
      } catch (const std::exception& e) {
        lastError = std::string("invalid JSON: ") + e.what();
        if (attempt + 1 < attempts) {
          std::this_thread::sleep_for(std::chrono::milliseconds(20));
          continue;
        }
      }
    }
    if (error) *error = lastError.empty() ? "file did not stabilize" : lastError;
    return false;
  }

  /* Caller holds reloadMu_. */
  ReloadResult reloadLocked() {
    ReloadResult result;
    result.generation = generation_.load(std::memory_order_acquire);
    if (basePath_.empty()) {
      result.error = "no base config path loaded";
      return result;
    }

    nlohmann::json base;
    std::string err;
    FileState baseState;
    if (!readJsonStable(basePath_, 3, &base, &err, &baseState)) {
      result.error = "base: " + err;
      std::cerr << "[config] hot reload rejected: " << result.error
                << "; keeping generation=" << result.generation
                << " (last-good)" << std::endl;
      return result;
    }
    if (!base.is_object()) {
      result.error = "base: config root must be a JSON object";
      std::cerr << "[config] hot reload rejected: " << result.error
                << "; keeping generation=" << result.generation
                << " (last-good)" << std::endl;
      return result;
    }

    nlohmann::json prof = profile_;
    std::filesystem::file_time_type profMtime = profileMtime_;
    FileState profState;
    bool profileReadOk = true;
    if (!profilePath_.empty()) {
      nlohmann::json candidate;
      std::string perr;
      if (readJsonStable(profilePath_, 3, &candidate, &perr, &profState)) {
        prof = std::move(candidate);
        profMtime = mtimeOf(profilePath_);
      } else {
        profileReadOk = false;
        std::cerr << "[config] research profile hot reload rejected: " << perr
                  << "; keeping previous profile" << std::endl;
      }
    }

    nlohmann::json merged = base;
    mergeInto(merged, prof);
    mergeInto(merged, tabOverlay_);
    if (!merged.is_object()) merged = nlohmann::json::object();

    std::string verr;
    if (!validateHotKeys(merged, &verr)) {
      result.error = verr;
      std::cerr << "[config] hot reload rejected: " << result.error
                << "; keeping generation=" << result.generation
                << " (last-good)" << std::endl;
      return result;
    }

    const auto previous = snap_.load();
    const bool contentChanged = (*previous != merged);
    result.changedHotKeys = diffHotKeys(*previous, merged);

    base_ = std::move(base);
    profile_ = std::move(prof);
    baseMtime_ = mtimeOf(basePath_);
    profileMtime_ = profMtime;
    /* Remember the exact bytes we parsed, not a fresh post-swap stat: a
       write that lands after the read must be picked up by the next poll. */
    lastSeenBaseState_ = baseState;
    lastSeenProfileState_ =
        profileReadOk ? profState : fileState(profilePath_);
    rebuild();

    result.applied = true;
    result.contentChanged = contentChanged;
    result.generation = generation_.load(std::memory_order_acquire);

    std::cout << "[config] hot reload applied generation=" << result.generation
              << " contentChanged=" << (contentChanged ? "true" : "false")
              << " changed=[";
    for (std::size_t i = 0; i < result.changedHotKeys.size(); ++i) {
      if (i) std::cout << " ";
      std::cout << result.changedHotKeys[i];
    }
    std::cout << "] path=" << basePath_.string() << std::endl;
    return result;
  }

  static std::atomic<bool>& reloadRequestFlag() {
    static std::atomic<bool> flag{false};
    return flag;
  }

  static bool takeReloadRequest() {
    return reloadRequestFlag().exchange(false, std::memory_order_acq_rel);
  }

  static void mergeInto(nlohmann::json& base, const nlohmann::json& ov) {
    if (!ov.is_object() || !base.is_object()) {
      base = ov;
      return;
    }
    for (auto it = ov.begin(); it != ov.end(); ++it) {
      if (it.value().is_object() && base.contains(it.key()) &&
          base[it.key()].is_object()) {
        mergeInto(base[it.key()], it.value());
      } else {
        base[it.key()] = it.value();
      }
    }
  }

  static const nlohmann::json* getPathIn(const nlohmann::json& root,
                                         const std::string& dotPath) {
    const nlohmann::json* cur = &root;
    std::size_t start = 0;
    while (start <= dotPath.size()) {
      std::size_t dot = dotPath.find('.', start);
      std::string key = dotPath.substr(start, dot - start);
      if (!cur->is_object() || !cur->contains(key)) {
        return nullptr;
      }
      cur = &(*cur)[key];
      if (dot == std::string::npos) {
        break;
      }
      start = dot + 1;
    }
    return cur;
  }

  static std::filesystem::file_time_type mtimeOf(const std::filesystem::path& p) {
    std::error_code ec;
    if (p.empty()) return std::filesystem::file_time_type{};
    auto t = std::filesystem::last_write_time(p, ec);
    return ec ? std::filesystem::file_time_type{} : t;
  }

  /* Caller holds reloadMu_. */
  void rebuild() {
    nlohmann::json merged = base_;
    mergeInto(merged, profile_);
    mergeInto(merged, tabOverlay_);
    if (!merged.is_object()) merged = nlohmann::json::object();
    snap_.store(std::make_shared<const nlohmann::json>(std::move(merged)),
                std::memory_order_release);
    generation_.fetch_add(1, std::memory_order_release);
  }

  std::atomic<std::shared_ptr<const nlohmann::json>> snap_{
      std::make_shared<const nlohmann::json>(nlohmann::json::object())};
  std::atomic<std::uint64_t> generation_{0};
  mutable std::mutex reloadMu_;
  mutable std::mutex reloadHookMu_;
  nlohmann::json base_ = nlohmann::json::object();
  nlohmann::json profile_ = nlohmann::json::object();
  nlohmann::json tabOverlay_ = nlohmann::json::object();
  std::filesystem::path basePath_;
  std::filesystem::path profilePath_;
  std::filesystem::file_time_type baseMtime_{};
  std::filesystem::file_time_type profileMtime_{};
  FileState lastSeenBaseState_;
  FileState lastSeenProfileState_;
  std::function<void()> reloadHook_;
  bool loaded_{false};
};

/* One watcher loop for the gateway and the hot-reload probe/tests.  It polls
   the base + research profile every intervalMs, and reloadIfChanged() also
   drains the SIGHUP request flag, so an explicit signal is handled by the
   same reload path.  On a successful swap the registered reload hook runs. */
inline void startConfigReloadWatcher(std::function<bool()> shouldStop,
                                     int intervalMs = 2000) {
  PhoenixConfig::instance().installSignalHandler();
  std::thread([shouldStop = std::move(shouldStop), intervalMs]() {
    for (;;) {
      std::this_thread::sleep_for(std::chrono::milliseconds(intervalMs));
      if (shouldStop && shouldStop()) return;
      try {
        const auto r = PhoenixConfig::instance().reloadIfChanged();
        if (r.applied) PhoenixConfig::instance().fireReloadHook();
      } catch (const std::exception& e) {
        std::cerr << "[config] watcher error: " << e.what() << std::endl;
      } catch (...) {
        std::cerr << "[config] watcher error" << std::endl;
      }
    }
  }).detach();
}

template <typename T>
inline T cfg(const std::string& dotPath) {
  return PhoenixConfig::instance().get<T>(dotPath);
}

template <typename T>
inline T cfgOr(const std::string& dotPath, const T& fallback) {
  return PhoenixConfig::instance().getOr<T>(dotPath, fallback);
}

/* Deployment opt-in for the config watcher.  The legacy switch
   main.configHotReload (default true) AND the explicit opt-in
   main.configHotReloadOptIn (default false) must both be true.  Production
   config has no opt-in key, so the watcher stays off after a merge/deploy
   until an operator adds main.configHotReloadOptIn=true (requires a restart;
   the opt-in is read at gateway startup). */
inline bool configHotReloadOptedIn() {
  return PhoenixConfig::instance().getOr<bool>("main.configHotReload", true) &&
         PhoenixConfig::instance().getOr<bool>("main.configHotReloadOptIn",
                                                false);
}

// Parse an environment-variable string into a typed value.
// Supports std::string, bool, integral and floating-point scalars, and
// comma/space/semicolon-separated float vectors.  Returns fallback on failure.
template <typename T>
inline T parseEnvString(const std::string& s, const T& fallback) {
  if constexpr (std::is_same_v<T, std::string>) {
    return s;
  } else if constexpr (std::is_same_v<T, bool>) {
    std::string v = s;
    std::transform(v.begin(), v.end(), v.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    if (v == "1" || v == "true" || v == "on" || v == "yes") return true;
    if (v == "0" || v == "false" || v == "off" || v == "no") return false;
    return fallback;
  } else if constexpr (std::is_same_v<T, std::vector<float>>) {
    std::string work = s;
    for (char& c : work) {
      if (c == ',' || c == ';' || c == '\n' || c == '\r' || c == '\t') c = ' ';
    }
    std::stringstream tokenizer(work);
    std::vector<std::string> tokens;
    std::string tok;
    while (tokenizer >> tok) {
      tokens.push_back(tok);
    }
    std::vector<float> out;
    out.reserve(tokens.size());
    for (const auto& t : tokens) {
      try {
        out.push_back(std::stof(t));
      } catch (...) {
        return fallback;
      }
    }
    return out;
  } else if constexpr (std::is_integral_v<T>) {
    try {
      return static_cast<T>(std::stoll(s));
    } catch (...) {
      return fallback;
    }
  } else if constexpr (std::is_floating_point_v<T>) {
    try {
      return static_cast<T>(std::stod(s));
    } catch (...) {
      return fallback;
    }
  } else {
    return fallback;
  }
}

// Resolve a typed config value: environment variables have highest priority,
// then the value at dotPath in config/phoenix.json, then the supplied fallback.
template <typename T>
inline T resolveConfig(const std::string& dotPath, const T& fallback) {
  return cfgOr<T>(dotPath, fallback);
}

template <typename T, typename... EnvNames>
inline T resolveConfig(const std::string& dotPath, const T& fallback,
                       const char* first, EnvNames... rest) {
  const char* raw = std::getenv(first);
  if (raw && *raw) {
    try {
      return parseEnvString<T>(std::string(raw), fallback);
    } catch (...) {
      return fallback;
    }
  }
  if constexpr (sizeof...(rest) > 0) {
    return resolveConfig<T>(dotPath, fallback, rest...);
  }
  return cfgOr<T>(dotPath, fallback);
}

// Resolve a config value as a string.  This overload is useful for callers
// (e.g. CLI arg/env parsers) that need a scalar represented as text and may
// encounter numeric or boolean JSON values at dotPath.
inline std::string resolveConfigAsString(const std::string& dotPath,
                                         const std::string& fallback) {
  const auto p = PhoenixConfig::instance().findJson(dotPath);
  if (!p || p->is_null()) return fallback;
  if (p->is_string()) return p->get<std::string>();
  if (p->is_boolean()) return p->get<bool>() ? "true" : "false";
  if (p->is_number()) return p->dump();
  // Arrays/objects are returned as compact JSON for advanced callers.
  return p->dump();
}

template <typename... EnvNames>
inline std::string resolveConfigAsString(const std::string& dotPath,
                                         const std::string& fallback,
                                         const char* first, EnvNames... rest) {
  const char* raw = std::getenv(first);
  if (raw && *raw) {
    try {
      return parseEnvString<std::string>(std::string(raw), fallback);
    } catch (...) {
      return fallback;
    }
  }
  if constexpr (sizeof...(rest) > 0) {
    return resolveConfigAsString(dotPath, fallback, rest...);
  }
  return resolveConfigAsString(dotPath, fallback);
}

}  // namespace phoenix

#endif
