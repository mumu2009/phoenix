/* Concurrency tests for the v10.1 io-matrix subsystem fixes
 * (doc/v10.1/race_review_io_matrix.md R1/R2/R3).
 *
 *   R1: attachments.json read-modify-write under the process-wide lock keeps
 *       every entry under concurrent writers (no lost updates, no torn JSON).
 *   R2: artifact publication is atomic: a concurrent reader never observes a
 *       mixed meta/f32 pair (same-size replacement with different content).
 *   R3: producer/service status snapshots are coherent and safe to call from
 *       many threads while the subsystem is live.
 */
#include "external_mixed_modal_io.hpp"
#include "io_matrix_artifact_store.hpp"
#include "mission_attachments.hpp"

#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace {

namespace fs = std::filesystem;

std::string uniqueStamp(const char *tag) {
  const auto now = std::chrono::steady_clock::now().time_since_epoch().count();
  return std::string(tag) + "_" + std::to_string(now);
}

}  // namespace

TEST(IoMatrixConcurrencyTest, AttachmentsRmwKeepsAllEntriesUnderConcurrentWriters) {
  const fs::path dir = fs::temp_directory_path() / uniqueStamp("phx_att");
  const std::string root = dir.string();
  const std::string mission = "m1";
  fs::remove_all(dir);
  fs::create_directories(dir);

  constexpr int kThreads = 8;
  constexpr int kPerThread = 15;
  std::vector<std::thread> writers;
  writers.reserve(kThreads);
  for (int t = 0; t < kThreads; ++t) {
    writers.emplace_back([&root, &mission, t]() {
      for (int j = 0; j < kPerThread; ++j) {
        phoenix::mission::attachmentsUpdate(
            root, mission, [t, j](nlohmann::json &doc) {
              if (!doc.contains("images") || !doc["images"].is_array())
                doc["images"] = nlohmann::json::array();
              doc["images"].push_back(nlohmann::json{
                  {"file", "t" + std::to_string(t) + "_" + std::to_string(j) + ".jpg"},
                  {"concept", "x"}});
            });
      }
    });
  }
  for (auto &th : writers) th.join();

  const auto snap = phoenix::mission::attachmentsSnapshot(root, mission);
  ASSERT_TRUE(snap.is_object());
  ASSERT_TRUE(snap.contains("images"));
  ASSERT_TRUE(snap["images"].is_array());
  EXPECT_EQ(snap["images"].size(), static_cast<size_t>(kThreads * kPerThread));
  std::set<std::string> files;
  for (const auto &entry : snap["images"]) {
    ASSERT_TRUE(entry.is_object());
    files.insert(entry.value("file", std::string()));
  }
  EXPECT_EQ(files.size(), static_cast<size_t>(kThreads * kPerThread));
  fs::remove_all(dir);
}

TEST(IoMatrixConcurrencyTest, AtomicPublishNeverExposesMismatchedMetaAndF32) {
  const fs::path dir = fs::temp_directory_path() / uniqueStamp("phx_art");
  const std::string d = dir.string();
  const std::string key = "k1";
  fs::remove_all(dir);
  fs::create_directories(dir);

  const int rows = 2;
  const int dim = 16;
  auto writeVariant = [&](int variant) {
    const float sign = variant == 0 ? 1.0f : -1.0f;
    const std::string tmpF =
        (dir / ("tmp_" + std::to_string(variant) + ".f32")).string();
    const std::string tmpM =
        (dir / ("tmp_" + std::to_string(variant) + ".json")).string();
    const std::vector<float> flat(static_cast<size_t>(rows * dim), sign);
    {
      std::ofstream out(tmpF, std::ios::binary | std::ios::trunc);
      out.write(reinterpret_cast<const char *>(flat.data()),
                static_cast<std::streamsize>(flat.size() * sizeof(float)));
    }
    nlohmann::json meta{{"ok", true},
                        {"rows", rows},
                        {"dim", dim},
                        {"sourceRows", rows},
                        {"error", ""}};
    {
      std::ofstream out(tmpM, std::ios::trunc);
      out << meta.dump();
    }
    return std::make_pair(tmpF, tmpM);
  };

  auto init = writeVariant(0);
  ASSERT_TRUE(phoenix::io::matrixstore::publishArtifact(d, key, init.first, init.second));

  std::atomic<bool> stop{false};
  std::atomic<int> reads{0};
  std::atomic<int> bad{0};
  std::thread reader([&]() {
    while (!stop.load(std::memory_order_relaxed)) {
      std::vector<std::vector<float>> published;
      int publishedDim = 0;
      if (!phoenix::io::matrixstore::readArtifact(d, key, published,
                                                  publishedDim, 0)) {
        ++bad; /* the artifact must always exist once published */
        continue;
      }
      if (publishedDim != dim || published.size() != static_cast<size_t>(rows)) {
        ++bad;
        continue;
      }
      const float first = published[0][0];
      for (const auto &row : published) {
        for (float value : row) {
          if (value != first) {
            ++bad; /* mixed meta/f32 pair */
            break;
          }
        }
      }
      ++reads;
    }
  });

  for (int i = 0; i < 200; ++i) {
    auto pair = writeVariant(i % 2);
    phoenix::io::matrixstore::publishArtifact(d, key, pair.first, pair.second);
  }
  stop.store(true, std::memory_order_relaxed);
  reader.join();

  EXPECT_GT(reads.load(), 0);
  EXPECT_EQ(bad.load(), 0) << "reader observed a mixed meta/f32 artifact pair";
  fs::remove_all(dir);
}

TEST(IoMatrixConcurrencyTest, StatusSnapshotsAreCoherent) {
  std::atomic<int> bad{0};
  std::vector<std::thread> callers;
  for (int t = 0; t < 8; ++t) {
    callers.emplace_back([&bad]() {
      for (int i = 0; i < 60; ++i) {
        const auto producer = phoenix::io::matrixProducerStatus();
        if (!producer.is_object() || !producer.contains("queueDepth") ||
            !producer.contains("dropped") || !producer.contains("maxQueue")) {
          ++bad;
        }
        const auto service = phoenix::io::matrixServiceStatus();
        if (!service.is_object() || !service.contains("mode") ||
            !service.contains("host") || !service.contains("port") ||
            !service.contains("reachable")) {
          ++bad;
        }
      }
    });
  }
  for (auto &th : callers) th.join();
  EXPECT_EQ(bad.load(), 0);
}
