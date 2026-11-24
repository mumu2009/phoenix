/* system_status_metrics.hpp - pure helpers for the bounded
   /api/system/status response (v10.1 sysstatus hang fix, 2026-11-24).

   The production defect: the status handler called RuntimeState::metrics()
   and RuntimeState::cloneParams(), both of which acquired the coarse
   research-state mutex (stateMu_).  That mutex is held for minutes by chat
   mapping (KVMStore::OrderedSet copies) and by RotationManager::runCycle()
   -> RuntimeState::fromSnapshot() (SQLite WAL writes).  With 4 drogon HTTP
   workers, four queued status requests blocked every worker and even
   /api/health stopped answering.

   The fix snapshots the two tiny values instead of taking the research lock,
   and wraps the response in a per-request budget: if the budget is exceeded
   the handler returns the same shape with degraded=true / degradedReason.

   Everything in this header is pure (no locks, no IO, no global state), so it
   is unit-tested in tests/gtest/unit/frontend/test_system_status_metrics.cpp. */
#pragma once

#include <chrono>
#include <cstdint>
#include <string>

#include <nlohmann/json.hpp>

namespace phoenix {
namespace sysstatus {

using StatusClock = std::chrono::steady_clock;

/* True when an elapsed duration is over the budget.  A non-positive budget
   disables the deadline (never degraded by time).  Strictly greater so a
   response that lands exactly on the boundary is still considered healthy. */
inline bool budgetExceeded(std::int64_t elapsedMs, int budgetMs) {
  return budgetMs > 0 && elapsedMs > static_cast<std::int64_t>(budgetMs);
}

/* Mark an existing status body degraded without removing or renaming any
   field, so existing clients keep working (additive change only). */
inline nlohmann::json markDegraded(nlohmann::json body,
                                   const std::string &reason) {
  if (!body.is_object())
    body = nlohmann::json::object();
  body["degraded"] = true;
  body["degradedReason"] = reason;
  return body;
}

/* Mark a status body healthy.  A stale degradedReason from a partial
   assembly is removed so the healthy shape stays clean. */
inline nlohmann::json markHealthy(nlohmann::json body) {
  if (!body.is_object())
    body = nlohmann::json::object();
  body["degraded"] = false;
  body.erase("degradedReason");
  return body;
}

/* Per-request deadline anchored at construction time.  Kept as a class so a
   handler cannot accidentally reset the clock between stages. */
class StatusBudget {
public:
  explicit StatusBudget(int budgetMs = 1000)
      : start_(StatusClock::now()), budgetMs_(budgetMs) {}

  std::int64_t elapsedMs() const {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               StatusClock::now() - start_)
        .count();
  }
  bool exceeded() const { return budgetExceeded(elapsedMs(), budgetMs_); }
  int budgetMs() const { return budgetMs_; }

private:
  StatusClock::time_point start_;
  int budgetMs_;
};

} // namespace sysstatus
} // namespace phoenix
