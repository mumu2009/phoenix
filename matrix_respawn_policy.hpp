/* matrix_respawn_policy.hpp - pure, testable decision logic for the persistent
   matrix-service auto-respawn (io.matrix.autoRespawn).

   Context: MatrixServiceClient historically latched after ONE spawn attempt
   (`spawnAttempted_`) and never retried a service that died later, so every
   subsequent request paid the ~25 s one-shot python fallback.  The bounded
   retry policy lives here (pure function + an injected-clock tracker) so the
   state machine is unit-testable without spawning any python:

     - max 3 spawn attempts per 10 minute window,
     - backoff 5 s / 20 s / 60 s after the 1st/2nd/3rd prior attempt,
     - a successful spawn resets the attempt window,
     - fail-open: no decision ever blocks; the caller falls back to one-shot.

   Env/config (resolved by the client, not here):
     io.matrix.autoRespawn         bool  default true   AI_IO_MATRIX_AUTO_RESPAWN
     io.matrix.respawnMaxAttempts  int   default 3      AI_IO_MATRIX_RESPAWN_MAX_ATTEMPTS
     io.matrix.respawnWindowSec    int   default 600    AI_IO_MATRIX_RESPAWN_WINDOW_SEC
*/
#pragma once

#include <chrono>
#include <cstdint>
#include <functional>
#include <utility>

namespace phoenix {
namespace io {

struct MatrixRespawnConfig {
  int maxAttempts{3};
  std::int64_t windowMs{10 * 60 * 1000};
  /* Backoff applied AFTER the Nth prior attempt: 5 s, 20 s, 60 s. */
  std::int64_t backoffMs[3]{5000, 20000, 60000};
};

struct MatrixRespawnDecision {
  bool attempt{false};
  int attemptNumber{0};      /* 1-based; only meaningful when attempt==true */
  std::int64_t requiredWaitMs{0};
  const char *reason{"not-attempted"};
};

/* Backoff required after `priorAttempts` failed attempts (1 -> 5 s, 2 -> 20 s,
   3+ -> 60 s).  Exposed for tests and for the client log line. */
inline std::int64_t matrixRespawnBackoffMs(int priorAttempts,
                                           const MatrixRespawnConfig &cfg = MatrixRespawnConfig{}) {
  if (priorAttempts <= 0) return 0;
  int idx = priorAttempts - 1;
  if (idx > 2) idx = 2;
  return cfg.backoffMs[idx];
}

/* Pure decision.  `attemptsInWindow` is the number of spawn attempts already
   made inside the current window, `sinceLastAttemptMs` the time since the last
   one.  Never sleeps and never spawns. */
inline MatrixRespawnDecision decideMatrixRespawn(
    bool spawnAttempted, bool reachable, int attemptsInWindow,
    std::int64_t sinceLastAttemptMs,
    const MatrixRespawnConfig &cfg = MatrixRespawnConfig{}) {
  MatrixRespawnDecision d;
  if (!spawnAttempted) {
    d.reason = "never-spawned";
    return d;
  }
  if (reachable) {
    d.reason = "reachable";
    return d;
  }
  const int maxAttempts = cfg.maxAttempts > 0 ? cfg.maxAttempts : 1;
  if (attemptsInWindow >= maxAttempts) {
    d.reason = "attempt-cap";
    return d;
  }
  const std::int64_t required =
      matrixRespawnBackoffMs(attemptsInWindow, cfg);
  if (attemptsInWindow > 0 && sinceLastAttemptMs < required) {
    d.attempt = false;
    d.requiredWaitMs = required;
    d.reason = "backoff-wait";
    return d;
  }
  d.attempt = true;
  d.attemptNumber = attemptsInWindow + 1;
  d.requiredWaitMs = required;
  d.reason = "ok";
  return d;
}

/* Stateful wrapper with an injected clock (steady milliseconds).  Not
   thread-safe by itself; MatrixServiceClient calls it under spawnMu_. */
class MatrixRespawnTracker {
 public:
  using Clock = std::function<std::int64_t()>;

  explicit MatrixRespawnTracker(Clock clock = defaultClock(),
                                MatrixRespawnConfig cfg = MatrixRespawnConfig{})
      : clock_(std::move(clock)), cfg_(cfg) {}

  static Clock defaultClock() {
    return []() -> std::int64_t {
      using namespace std::chrono;
      return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
    };
  }

  MatrixRespawnDecision evaluate(bool spawnAttempted, bool reachable) {
    rollWindow();
    return decideMatrixRespawn(spawnAttempted, reachable, attemptsInWindow_,
                               nowMs() - lastAttemptMs_, cfg_);
  }

  /* Call when the caller actually starts a spawn for an allowed decision. */
  void onAttemptStarted() {
    rollWindow();
    if (attemptsInWindow_ == 0) windowStartMs_ = nowMs();
    ++attemptsInWindow_;
    lastAttemptMs_ = nowMs();
  }

  /* A successful spawn resets the retry window ("reset the latch"). */
  void onSpawnSucceeded() {
    attemptsInWindow_ = 0;
    lastAttemptMs_ = nowMs();
    windowStartMs_ = nowMs();
  }

  int attemptsInWindow() {
    rollWindow();
    return attemptsInWindow_;
  }
  std::int64_t lastAttemptMs() const { return lastAttemptMs_; }
  const MatrixRespawnConfig &config() const { return cfg_; }

 private:
  void rollWindow() {
    const std::int64_t now = nowMs();
    if (attemptsInWindow_ > 0 && now - windowStartMs_ >= cfg_.windowMs) {
      attemptsInWindow_ = 0;
      lastAttemptMs_ = now;
      windowStartMs_ = now;
    }
  }
  std::int64_t nowMs() const { return clock_ ? clock_() : 0; }

  Clock clock_;
  MatrixRespawnConfig cfg_;
  int attemptsInWindow_{0};
  std::int64_t windowStartMs_{0};
  std::int64_t lastAttemptMs_{0};
};

}  // namespace io
}  // namespace phoenix
