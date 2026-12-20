/* Production blocker regression tests:
   1) runtime_store paths (selfMind corpus, study corpus, expert weights) are
      resolved against the project root even when cwd is outside the project;
   2) SELF-MOD missions may use the self-verdict completion path (ALGO-OPT
      keeps the prior gate), and the expert training worker persists weights;
   3) Granite llama-server ownership adopts an existing listener and removes
      only our own stale non-listening duplicate before spawning. */

#include <gtest/gtest.h>

#include "autonomy_stack.hpp"
#include "llama_ownership.hpp"
#include "mission_done_gate.hpp"
#include "runtime_paths.hpp"
#include "self_mind.hpp"
#include "tiny_expert.hpp"

#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>
#include <vector>

namespace fs = std::filesystem;

namespace {

void writeFile(const fs::path &p, const std::string &body) {
  fs::create_directories(p.parent_path());
  std::ofstream out(p, std::ios::binary | std::ios::trunc);
  out << body;
}

class TempDir {
 public:
  explicit TempDir(const std::string &tag) {
    static unsigned counter = 0;
    const auto stamp =
        std::chrono::steady_clock::now().time_since_epoch().count();
    path_ = fs::temp_directory_path() /
            ("phx_blockers_" + tag + "_" + std::to_string(stamp) + "_" +
             std::to_string(++counter));
    fs::create_directories(path_);
  }
  ~TempDir() {
    std::error_code ec;
    fs::remove_all(path_, ec);
  }
  const fs::path &path() const { return path_; }

 private:
  fs::path path_;
};

class ScopedEnv {
 public:
  ScopedEnv(const char *name, const std::string &value) : name_(name) {
    if (const char *old = std::getenv(name)) {
      had_ = true;
      old_ = old;
    }
#ifdef _WIN32
    _putenv_s(name, value.c_str());
#else
    setenv(name, value.c_str(), 1);
#endif
  }
  ~ScopedEnv() {
#ifdef _WIN32
    _putenv_s(name_.c_str(), had_ ? old_.c_str() : "");
#else
    if (had_)
      setenv(name_.c_str(), old_.c_str(), 1);
    else
      unsetenv(name_.c_str());
#endif
  }

 private:
  std::string name_;
  std::string old_;
  bool had_{false};
};

class ScopedCwd {
 public:
  explicit ScopedCwd(const fs::path &next) : old_(fs::current_path()) {
    fs::current_path(next);
  }
  ~ScopedCwd() {
    std::error_code ec;
    fs::current_path(old_, ec);
  }

 private:
  fs::path old_;
};

struct Fixture {
  TempDir root{"root"};
  TempDir cwd{"cwd"};

  void build() {
    writeFile(root.path() / "compile.bat", "@echo off\n");
    writeFile(root.path() / "main.cpp", "int main(){return 0;}\n");
    const char *fixed[] = {"emotion_system.cpp", "instinct.cpp",
                           "autonomy_stack.cpp", "self_mind.cpp",
                           "active_inference.cpp", "mission_lifecycle.cpp",
                           "memetic_existence.hpp", "tiny_expert.cpp"};
    for (const char *name : fixed)
      writeFile(root.path() / name, "// fixture\n");
    writeFile(root.path() / "main_hub_parts" / "001_fixture.inc", "// fixture\n");
  }

  void writeSelfMindCorpus() {
    writeFile(root.path() / "runtime_store" / "datasets" / "self_mind" /
                  "sharegpt_zh_turns.jsonl",
              "{\"turns\":["
              "{\"role\":\"human\",\"text\":\"I remember the tide table.\"},"
              "{\"role\":\"human\",\"text\":\"I like the quiet pier.\"},"
              "{\"role\":\"chatbot\",\"text\":\"How can I help you today?\"},"
              "{\"role\":\"other\",\"text\":\"The invoice was approved.\"}]}\n");
  }

  void writeStudyCorpus() {
    std::string text;
    for (int i = 0; i < 40; ++i)
      text += "the river stone is cold and the violet willow grew by the path\n";
    writeFile(root.path() / "runtime_store" / "datasets" / "study_expert" /
                  "corpus.txt",
              text);
  }
};

std::string readText(const fs::path &p) {
  std::ifstream in(p, std::ios::binary);
  return std::string((std::istreambuf_iterator<char>(in)),
                     std::istreambuf_iterator<char>());
}

}  // namespace

TEST(ProductionBlockers, RuntimeStorePathsResolveFromNonProjectCwd) {
  Fixture fx;
  fx.build();
  fx.writeSelfMindCorpus();
  fx.writeStudyCorpus();
  ScopedEnv env("PHOENIX_PROJECT_ROOT", fx.root.path().string());
  ScopedCwd cwd(fx.cwd.path());

  ASSERT_NE(fs::weakly_canonical(fs::current_path()),
            fs::weakly_canonical(fx.root.path()));
  EXPECT_EQ(phoenix::runtime_paths::resolveString(
                "./runtime_store/datasets/self_mind/sharegpt_zh_turns.jsonl"),
            (fx.root.path() / "runtime_store" / "datasets" / "self_mind" /
             "sharegpt_zh_turns.jsonl")
                .lexically_normal()
                .string());

  phoenix::selfmind::SelfMind mind;
  const auto cfg = mind.configure(
      nlohmann::json{{"enabled", true},
                     {"corpusPath",
                      "./runtime_store/datasets/self_mind/sharegpt_zh_turns.jsonl"}});
  ASSERT_TRUE(cfg.value("ok", false)) << cfg.dump();
  const auto status = mind.status();
  EXPECT_EQ(status.value("lastError", std::string()), "");
  EXPECT_GE(status.value("humanCount", 0), 2);
  const auto file = mind.toJson();
  EXPECT_EQ(file.value("loadedCorpusPath", std::string()),
            (fx.root.path() / "runtime_store" / "datasets" / "self_mind" /
             "sharegpt_zh_turns.jsonl")
                .lexically_normal()
                .string());

  phoenix::study::TinyExpert expert;
  const auto ecfg = expert.configure(
      nlohmann::json{{"enabled", true},
                     {"vocab", 32},
                     {"hidden", 16},
                     {"classes", 32},
                     {"epochs", 2},
                     {"goal", "the"},
                     {"corpusPath", "./runtime_store/datasets/study_expert/corpus.txt"},
                     {"weightsPath",
                      "./runtime_store/experts/study_tiny/weights.json"}});
  ASSERT_TRUE(ecfg.value("ok", false)) << ecfg.dump();
  const auto trained = expert.trainForGoal(
      nlohmann::json{{"goal", "the"}, {"epochs", 2}});
  ASSERT_TRUE(trained.value("ok", false)) << trained.dump();
  EXPECT_GE(trained.value("finalLoss", -1.0), 0.0);
  EXPECT_LT(trained.value("finalLoss", 999.0),
            trained.value("initialLoss", 0.0));
  const fs::path weightsPath = fx.root.path() / "runtime_store" / "experts" /
                               "study_tiny" / "weights.json";
  ASSERT_TRUE(fs::is_regular_file(weightsPath));
  EXPECT_NE(expert.status().value("lastLoss", -1.0), -1.0);

  /* trainProjectTree(".") from a non-project cwd must still scan the project
     root (the training worker passes the resolved root explicitly). */
  phoenix::study::TinyExpert tree;
  tree.configure(nlohmann::json{{"enabled", true},
                                {"vocab", 32},
                                {"hidden", 16},
                                {"classes", 32},
                                {"epochs", 2},
                                {"weightsPath",
                                 "./runtime_store/experts/study_tiny/tree.json"}});
  const auto treeResult = tree.trainProjectTree(".");
  ASSERT_TRUE(treeResult.value("ok", false)) << treeResult.dump();
  EXPECT_EQ(treeResult.value("mode", std::string()), "project-paths");
  EXPECT_TRUE(fs::is_regular_file(fx.root.path() / "runtime_store" / "experts" /
                                  "study_tiny" / "tree.json"));
}

TEST(ProductionBlockers, ProjectRootDetectedFromExecutableWithoutEnv) {
  /* Production does not set PHOENIX_PROJECT_ROOT: the exe lives in the
     project root, so a non-project cwd must still resolve to that root. */
  TempDir cwd{"detect"};
  ScopedEnv env("PHOENIX_PROJECT_ROOT", "");
  ScopedCwd c(cwd.path());
  const auto root = phoenix::runtime_paths::projectRoot();
  EXPECT_TRUE(fs::is_regular_file(root / "compile.bat")) << root;
  EXPECT_TRUE(fs::is_regular_file(root / "main.cpp")) << root;
}

TEST(ProductionBlockers, ExpertWorkerUpdatesWeightsFromNonProjectCwd) {
  Fixture fx;
  fx.build();
  fx.writeStudyCorpus();
  ScopedEnv env("PHOENIX_PROJECT_ROOT", fx.root.path().string());
  ScopedCwd cwd(fx.cwd.path());

  autonomy::CognitionAutonomyManager mgr;
  mgr.configureStudy(nlohmann::json{
      {"unitLearn", {{"enabled", false}}},
      {"population", {{"enabled", false}}},
      {"expert",
       {{"enabled", true},
        {"vocab", 32},
        {"hidden", 16},
        {"classes", 32},
        {"epochs", 2},
        {"corpusPath", "./runtime_store/datasets/study_expert/corpus.txt"},
        {"weightsPath", "./runtime_store/experts/study_tiny/weights.json"}}}});

  const auto noted =
      mgr.noteFieldOpportunity("SELF-MOD mission field slice: keep the long "
                               "context draft moving and persist weights.");
  EXPECT_EQ(noted.value("expert", std::string()), "queued");

  nlohmann::json expertStatus;
  nlohmann::json training;
  for (int i = 0; i < 400; ++i) {
    const auto st = mgr.status();
    const auto &study = st["result"]["study"];
    expertStatus = study.value("expert", nlohmann::json::object());
    training = study.value("expertTraining", nlohmann::json::object());
    if (training.value("jobsDone", 0ull) >= 1ull &&
        !training.value("busy", true))
      break;
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  EXPECT_GE(training.value("jobsDone", 0ull), 1ull) << training.dump();
  EXPECT_GE(expertStatus.value("lastLoss", -1.0), 0.0);
  EXPECT_FALSE(training.value("busy", true));
  const fs::path weightsPath = fx.root.path() / "runtime_store" / "experts" /
                               "study_tiny" / "weights.json";
  ASSERT_TRUE(fs::is_regular_file(weightsPath));
  EXPECT_NE(readText(weightsPath).find("\"W1\""), std::string::npos);
}

TEST(ProductionBlockers, SelfModMissionCanUseSelfVerdictGate) {
  using phoenix::mission::selfVerdictBlockedByMissionKind;
  /* SELF-MOD must be allowed to finish via {"done":true}. */
  EXPECT_FALSE(selfVerdictBlockedByMissionKind(false, true));
  EXPECT_FALSE(selfVerdictBlockedByMissionKind(true, true));
  /* Plain missions were never blocked; ALGO-OPT keeps its benchmark gate. */
  EXPECT_FALSE(selfVerdictBlockedByMissionKind(false, false));
  EXPECT_TRUE(selfVerdictBlockedByMissionKind(true, false));
}

TEST(ProductionBlockers, LlamaOwnershipIsDeterministic) {
  using namespace phoenix::llama_ownership;

  Inputs fresh;
  auto d = decide(fresh);
  EXPECT_TRUE(d.spawn);
  EXPECT_FALSE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::Spawn);

  Inputs staleOwned;
  staleOwned.ownedPidPresent = true;
  staleOwned.ownedPidAlive = true;
  staleOwned.ownedPid = 4242;
  d = decide(staleOwned);
  EXPECT_TRUE(d.spawn);
  EXPECT_TRUE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::TerminateOwnedThenSpawn);

  Inputs ownedListening;
  ownedListening.portListening = true;
  ownedListening.listenerPidKnown = true;
  ownedListening.listenerPid = 4242;
  ownedListening.ownedPidPresent = true;
  ownedListening.ownedPidAlive = true;
  ownedListening.ownedPid = 4242;
  d = decide(ownedListening);
  EXPECT_FALSE(d.spawn);
  EXPECT_FALSE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::AdoptListener);

  Inputs staleDuplicateWhileForeignListens;
  staleDuplicateWhileForeignListens.portListening = true;
  staleDuplicateWhileForeignListens.listenerPidKnown = true;
  staleDuplicateWhileForeignListens.listenerPid = 7777; /* old mergebuild */
  staleDuplicateWhileForeignListens.ownedPidPresent = true;
  staleDuplicateWhileForeignListens.ownedPidAlive = true;
  staleDuplicateWhileForeignListens.ownedPid = 4242;
  d = decide(staleDuplicateWhileForeignListens);
  EXPECT_FALSE(d.spawn);
  EXPECT_TRUE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::TerminateOwnedThenAdopt);

  Inputs foreignListener;
  foreignListener.portListening = true;
  foreignListener.listenerPidKnown = true;
  foreignListener.listenerPid = 7777;
  d = decide(foreignListener);
  EXPECT_FALSE(d.spawn);
  EXPECT_FALSE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::AdoptListener);

  Inputs unknownListenerPid;
  unknownListenerPid.portListening = true;
  unknownListenerPid.ownedPidPresent = true;
  unknownListenerPid.ownedPidAlive = true;
  unknownListenerPid.ownedPid = 4242;
  d = decide(unknownListenerPid);
  EXPECT_FALSE(d.spawn);
  EXPECT_FALSE(d.terminateOwned);
  EXPECT_EQ(d.action, Action::AdoptListener);

  /* OS wrappers: current process is alive, nonsense pid is not. */
  EXPECT_FALSE(processAlive(0));
  EXPECT_FALSE(processAlive(99999999));
#ifdef _WIN32
  EXPECT_TRUE(processAlive(GetCurrentProcessId()));
  /* Real probe: a listening loopback socket is attributed to this process. */
  WSADATA wsa{};
  ASSERT_EQ(WSAStartup(MAKEWORD(2, 2), &wsa), 0);
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  ASSERT_NE(s, INVALID_SOCKET);
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = 0;
  ASSERT_EQ(bind(s, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)), 0);
  ASSERT_EQ(listen(s, SOMAXCONN), 0);
  int addrLen = static_cast<int>(sizeof(addr));
  ASSERT_EQ(getsockname(s, reinterpret_cast<sockaddr *>(&addr), &addrLen), 0);
  const int port = static_cast<int>(ntohs(addr.sin_port));
  const bool listening = tcpPortListening(port);
  const long long listenerPid = tcpListenerPid(port);
  EXPECT_TRUE(listening);
  EXPECT_EQ(listenerPid, static_cast<long long>(GetCurrentProcessId()));
  Inputs realListener;
  realListener.portListening = listening;
  realListener.listenerPidKnown = listenerPid > 0;
  realListener.listenerPid = listenerPid;
  const auto realDecision = decide(realListener);
  EXPECT_EQ(realDecision.action, Action::AdoptListener);
  EXPECT_FALSE(realDecision.spawn);
  closesocket(s);
  WSACleanup();
#endif
  TempDir pidDir{"pid"};
  const auto pidFile = pidDir.path() / "moe.pid";
  writeFile(pidFile, "12345\n");
  EXPECT_EQ(readPidFile(pidFile.string()), 12345);
  EXPECT_EQ(readPidFile((pidDir.path() / "missing.pid").string()), 0);
}
