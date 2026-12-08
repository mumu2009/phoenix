/* phoenix_ui_status.hpp - v10.2 UI status counters (unit-row channel).

   Header-only, inline state.  The gateway TU that pools unit rows for the
   split backend (module_overrides/llama_split_backend_client.cpp) records
   every dispatch decision here, and /api/system/status exposes the counters
   as `window5`.  A UI status panel can then show the live row-channel state
   ("what the model is doing") without parsing logs.

   Recording is O(1) atomics on a path that already builds a JSON array and
   logs, so behaviour is unchanged: with no rows dispatched the counters stay
   at zero.  The counters are process-global (the gateway is one process); a
   --frontend-only child never increments them.

   Values are cumulative since process start.  `lastMs` is wall-clock epoch
   (ms) so a client can show how stale the last dispatch is.
*/
#pragma once

#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>

#include <nlohmann/json.hpp>

namespace phoenix {
namespace ui_status {

struct UnitPipeline {
  std::atomic<std::uint64_t> calls{0};
  std::atomic<std::uint64_t> packets{0};
  std::atomic<std::uint64_t> rows{0};
  std::atomic<std::uint64_t> softPositions{0};
  std::atomic<std::uint64_t> widthDropped{0};
  std::atomic<std::uint64_t> emptyCalls{0};
  /* v10.1 row-loss counters (rows_producer_and_path.md §4.1).  One counter
     per way a produced row set can fail to reach the model. */
  std::atomic<std::uint64_t> diversityDropped{0};   /* rowsDiversityShortfall  */
  std::atomic<std::uint64_t> rowsNotRouted{0};      /* split off, rows present */
  std::atomic<std::uint64_t> fallbackDropped{0};    /* rows lost on failure    */
  std::atomic<std::uint64_t> budgetDropped{0};      /* rowsBudgetDropped       */
  std::atomic<std::int64_t> lastMs{0};
  std::atomic<int> lastDim{0};
};

inline UnitPipeline &unitPipeline() {
  static UnitPipeline p;
  return p;
}

inline std::int64_t wallClockMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::system_clock::now().time_since_epoch())
      .count();
}

/* One unit-row dispatch decision.
     packets       - how many row-bearing UnitQueryIO packets were offered
     rows          - total input rows across them (before pooling)
     softPositions - positions actually placed (payload unit_soft_positions)
     widthDropped  - rows dropped for width (no projector / send128=false)
     dim           - input row width observed (0 = packet without rows)
     diversityDropped - rows dropped by the producer diversity gate (reserved;
                        the gate counter itself is recordRowsDiversityShortfall)
     budgetDropped - rows that did not fit the slot budget (rowsBudgetDropped) */
inline void recordUnitPipeline(std::size_t packets, std::size_t rows,
                               std::size_t softPositions,
                               std::size_t widthDropped, std::size_t dim = 0,
                               std::size_t diversityDropped = 0,
                               std::size_t budgetDropped = 0) {
  auto &p = unitPipeline();
  p.calls.fetch_add(1, std::memory_order_relaxed);
  p.packets.fetch_add(static_cast<std::uint64_t>(packets),
                      std::memory_order_relaxed);
  p.rows.fetch_add(static_cast<std::uint64_t>(rows),
                   std::memory_order_relaxed);
  p.softPositions.fetch_add(static_cast<std::uint64_t>(softPositions),
                            std::memory_order_relaxed);
  p.widthDropped.fetch_add(static_cast<std::uint64_t>(widthDropped),
                           std::memory_order_relaxed);
  p.diversityDropped.fetch_add(static_cast<std::uint64_t>(diversityDropped),
                               std::memory_order_relaxed);
  p.budgetDropped.fetch_add(static_cast<std::uint64_t>(budgetDropped),
                            std::memory_order_relaxed);
  if (rows == 0)
    p.emptyCalls.fetch_add(1, std::memory_order_relaxed);
  p.lastMs.store(wallClockMs(), std::memory_order_relaxed);
  p.lastDim.store(static_cast<int>(dim), std::memory_order_relaxed);
}

/* Producer gate rejected a packet (or reduced it): one per fired packet.
   The request still runs; only the packet's K shrinks. */
inline void recordRowsDiversityShortfall(std::size_t n = 1) {
  unitPipeline().diversityDropped.fetch_add(
      static_cast<std::uint64_t>(n), std::memory_order_relaxed);
}

/* Split backend off (or not routed) with row-bearing units present. */
inline void recordRowsNotRouted(std::size_t n = 1) {
  unitPipeline().rowsNotRouted.fetch_add(static_cast<std::uint64_t>(n),
                                         std::memory_order_relaxed);
}

/* Rows lost because the unit path failed and no rows-bearing text answer is
   allowed to stand in for it (fail closed). */
inline void recordRowsFallbackDropped(std::size_t n = 1) {
  unitPipeline().fallbackDropped.fetch_add(static_cast<std::uint64_t>(n),
                                           std::memory_order_relaxed);
}

/* Rows that did not fit the slot budget (rowsBudgetDropped). */
inline void recordRowsBudgetDropped(std::size_t n = 1) {
  unitPipeline().budgetDropped.fetch_add(static_cast<std::uint64_t>(n),
                                         std::memory_order_relaxed);
}

inline nlohmann::json unitPipelineJson() {
  auto &p = unitPipeline();
  const std::int64_t last = p.lastMs.load(std::memory_order_relaxed);
  const std::int64_t now = wallClockMs();
  return nlohmann::json{
      {"calls", p.calls.load(std::memory_order_relaxed)},
      {"packets", p.packets.load(std::memory_order_relaxed)},
      {"rows", p.rows.load(std::memory_order_relaxed)},
      {"softPositions", p.softPositions.load(std::memory_order_relaxed)},
      {"widthDropped", p.widthDropped.load(std::memory_order_relaxed)},
      {"rowsDiversityShortfall",
       p.diversityDropped.load(std::memory_order_relaxed)},
      {"rowsNotRouted", p.rowsNotRouted.load(std::memory_order_relaxed)},
      {"rowsDroppedOnFallback",
       p.fallbackDropped.load(std::memory_order_relaxed)},
      /* Both names are exposed: the §4.1 patch used budgetDropped, the
         producer patch calls the same counter rowsBudgetDropped. */
      {"budgetDropped", p.budgetDropped.load(std::memory_order_relaxed)},
      {"rowsBudgetDropped", p.budgetDropped.load(std::memory_order_relaxed)},
      {"emptyCalls", p.emptyCalls.load(std::memory_order_relaxed)},
      {"lastMs", last},
      {"lastAgeMs", last > 0 ? (now - last) : -1},
      {"lastDim", p.lastDim.load(std::memory_order_relaxed)}};
}

}  // namespace ui_status
}  // namespace phoenix
