/* Unit tests for the v10.2 latency refactor of MissionLifecycle stats:
 *
 * The status routes now take a cheap value snapshot under the lifecycle mutex
 * and serialise the JSON afterwards.  The refactor must not change the JSON
 * shape or values.  These tests pin:
 *   1. stats()/statsSnapshotToJson(statsSnapshot()) produce the same object
 *      (exact key set + value round-trip from a deterministic mission record).
 *   2. The serialised stats object has exactly the legacy key set
 *      {generations, spawns, completions, mission, pressure, completionTimeMs,
 *       maxReplicas, genome, children} - no new/removed fields.
 */
#include "mission_lifecycle.hpp"

#include <gtest/gtest.h>

namespace {

nlohmann::json makeRecord() {
  return nlohmann::json{
      {"generations", 3},
      {"spawns", 2},
      {"completions", 1},
      {"mission",
       nlohmann::json{{"id", "mission-unit-test"},
                      {"goal", "explain backoff"},
                      {"deadlineSec", 300.0},
                      {"painGainPerSec", 0.01f},
                      {"maxPain", 1.0f},
                      {"pressureFloor", 0.05f},
                      {"pressureMode", "linear"},
                      {"pressureHorizonSec", 3600.0},
                      {"pressureTauSec", 1800.0},
                      {"pressureExpr", "Pmax*tanh(t/tau)"},
                      {"deliverable", "abc def"},
                      {"state", 1},
                      {"startMs", 1000ull},
                      {"endMs", 0ull},
                      {"workMs", 0ull}}},
      {"pressure", 0.5},
      {"completionTimeMs", -1},
      {"maxReplicas", 4},
      {"genome", nlohmann::json{{"learningRate", 0.05f},
                                {"tokensPerTick", 256.0f},
                                {"profile", nlohmann::json{{"baselineValence", 0.0},
                                                            {"baselineArousal", 0.0},
                                                            {"baselineDominance", 0.0},
                                                            {"temperamentStrength", 0.0},
                                                            {"riskAversion", 1.0},
                                                            {"anticipatoryGain", 1.0},
                                                            {"instincts", nlohmann::json::array()},
                                                            {"sensationTuning", nlohmann::json::object()}}}}},
      {"children", nlohmann::json::array()}};
}

}  // namespace

TEST(MissionStatsSnapshotTest, SnapshotSerialiserMatchesStatsPath) {
  phoenix::mission::MissionLifecycle m;
  m.fromJson(makeRecord());
  const nlohmann::json stats = m.stats();
  const nlohmann::json viaSnapshot =
      phoenix::mission::MissionLifecycle::statsSnapshotToJson(m.statsSnapshot());
  EXPECT_EQ(stats.dump(), viaSnapshot.dump());
}

TEST(MissionStatsSnapshotTest, KeepsLegacyKeySet) {
  phoenix::mission::MissionLifecycle m;
  m.fromJson(makeRecord());
  const nlohmann::json stats = m.stats();
  ASSERT_TRUE(stats.is_object());
  const std::vector<std::string> expected = {
      "children", "completionTimeMs", "completions", "generations",
      "genome", "maxReplicas", "mission", "pressure", "spawns"};
  std::vector<std::string> keys;
  for (auto it = stats.begin(); it != stats.end(); ++it) keys.push_back(it.key());
  EXPECT_EQ(keys, expected);
  EXPECT_EQ(stats["generations"], 3);
  EXPECT_EQ(stats["spawns"], 2);
  EXPECT_EQ(stats["completions"], 1);
  EXPECT_EQ(stats["maxReplicas"], 4);
  EXPECT_EQ(stats["mission"]["id"], "mission-unit-test");
  EXPECT_EQ(stats["mission"]["goal"], "explain backoff");
  EXPECT_EQ(stats["mission"]["deliverable"], "abc def");
  EXPECT_TRUE(stats["children"].is_array());
}

TEST(MissionStatsSnapshotTest, SnapshotIsDetachedFromLaterMutation) {
  phoenix::mission::MissionLifecycle m;
  m.fromJson(makeRecord());
  const auto snap = m.statsSnapshot();
  m.amendGoal("changed goal");
  const nlohmann::json fromSnap =
      phoenix::mission::MissionLifecycle::statsSnapshotToJson(snap);
  const nlohmann::json now = m.stats();
  EXPECT_EQ(fromSnap["mission"]["goal"], "explain backoff");
  EXPECT_NE(now["mission"]["goal"], "explain backoff");
}
