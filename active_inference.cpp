/* active_inference.cpp - Active inference / MPC implementation */

#include "active_inference.hpp"

#include <algorithm>
#include <cmath>

namespace phoenix {
namespace agi {

nlohmann::json ExpectedFreeEnergy::toJson() const {
  return {{"pragmatic", pragmatic}, {"intrinsic", intrinsic},
          {"epistemic", epistemic}, {"total", total()}};
}

LatentTransitionModel::LatentTransitionModel(size_t dim, size_t actionDim)
    : dim_(dim), actionDim_(actionDim),
      A_(dim * dim, 0.0f), B_(actionDim ? dim * actionDim : 0, 0.0f),
      b_(dim, 0.0f) {
  // Identity dynamics as a safe default: z_{t+1} = z_t (no-op predictor).
  for (size_t i = 0; i < dim; ++i) A_[i * dim + i] = 1.0f;
}

void LatentTransitionModel::reset(size_t dim, size_t actionDim) {
  dim_ = dim;
  actionDim_ = actionDim;
  A_.assign(dim * dim, 0.0f);
  B_.assign(actionDim ? dim * actionDim : 0, 0.0f);
  b_.assign(dim, 0.0f);
  for (size_t i = 0; i < dim; ++i) A_[i * dim + i] = 1.0f;
}

std::vector<float> LatentTransitionModel::predict(
    const std::vector<float> &z, const std::vector<float> &a) const {
  std::vector<float> out(dim_, 0.0f);
  for (size_t i = 0; i < dim_; ++i) {
    float acc = b_[i];
    const size_t row = i * dim_;
    for (size_t j = 0; j < dim_ && j < z.size(); ++j) {
      acc += A_[row + j] * z[j];
    }
    if (!a.empty()) {
      const size_t brow = i * actionDim_;
      for (size_t j = 0; j < actionDim_ && j < a.size(); ++j) {
        acc += B_[brow + j] * a[j];
      }
    }
    out[i] = acc;
  }
  return out;
}

double LatentTransitionModel::surprise(const std::vector<float> &observed,
                                       const std::vector<float> &predicted) const {
  double s = 0.0;
  const size_t n = std::min(observed.size(), predicted.size());
  for (size_t i = 0; i < n; ++i) {
    const double e = static_cast<double>(observed[i]) - static_cast<double>(predicted[i]);
    s += e * e;
  }
  return 0.5 * s;  // -ln N(e; 0, I) up to constants.
}

void LatentTransitionModel::update(const std::vector<float> &z,
                                   const std::vector<float> &a,
                                   const std::vector<float> &zNext, float lr) {
  const std::vector<float> pred = predict(z, a);
  std::vector<float> err(dim_, 0.0f);
  for (size_t i = 0; i < dim_; ++i) {
    err[i] = (i < zNext.size() ? zNext[i] : 0.0f) - pred[i];
  }
  for (size_t i = 0; i < dim_; ++i) {
    const size_t row = i * dim_;
    for (size_t j = 0; j < dim_ && j < z.size(); ++j) {
      A_[row + j] += lr * err[i] * z[j];
    }
    b_[i] += lr * err[i];
  }
  if (!a.empty()) {
    for (size_t i = 0; i < dim_; ++i) {
      const size_t brow = i * actionDim_;
      for (size_t j = 0; j < actionDim_ && j < a.size(); ++j) {
        B_[brow + j] += lr * err[i] * a[j];
      }
    }
  }
}

nlohmann::json LatentTransitionModel::status() const {
  return {{"dim", dim_}, {"actionDim", actionDim_},
          {"model", "linear-latent-transition"}};
}

nlohmann::json LatentTransitionModel::toJson() const {
  return {{"dim", dim_}, {"actionDim", actionDim_}, {"A", A_}, {"B", B_}, {"b", b_}};
}

LatentTransitionModel LatentTransitionModel::fromJson(const nlohmann::json &jIn,
                                                      size_t dim, size_t actionDim) {
  LatentTransitionModel m(dim, actionDim);
  if (!jIn.is_object()) return m;
  const size_t storedDim = jIn.value("dim", dim);
  const size_t storedActionDim = jIn.value("actionDim", actionDim);
  if (storedDim == dim && storedActionDim == actionDim) {
    auto loadVec = [](const nlohmann::json &j, const char *key,
                      std::vector<float> &out, size_t expect) {
      if (j.contains(key) && j[key].is_array() && j[key].size() == expect) {
        for (const auto &v : j[key]) out.push_back(v.get<float>());
      }
    };
    loadVec(jIn, "A", m.A_, dim * dim);
    loadVec(jIn, "B", m.B_, dim * actionDim);
    loadVec(jIn, "b", m.b_, dim);
  }
  return m;
}

ActiveInferenceController::ActiveInferenceController(size_t dim, size_t actionDim,
                                                     size_t horizon)
    : model_(dim, actionDim), horizon_(horizon), w_(dim, 0.0f) {}

void ActiveInferenceController::configure(size_t dim, size_t actionDim, size_t horizon) {
  model_.reset(dim, actionDim);
  horizon_ = horizon ? horizon : 1;
  w_.assign(dim, 0.0f);
  prefsBootstrapped_ = false;
  // 0.0 is the "not seeded yet" sentinel for the surprise EMA, so resetting it
  // here makes the next observe()/observeRewarded() seed the EMA directly with
  // that step's surprise instead of blending it with the previous average.
  surpriseEma_ = 0.0;
  lastSurprise_ = 0.0;
}

void ActiveInferenceController::setPreferences(const std::vector<float> &w) { w_ = w; }

void ActiveInferenceController::bootstrapPreferences(const std::vector<float> &w) {
  if (!prefsBootstrapped_) {
    w_ = w;
    prefsBootstrapped_ = true;
  }
}

void ActiveInferenceController::setActions(std::vector<Action> actions) {
  actions_ = std::move(actions);
}

void ActiveInferenceController::setHorizon(size_t h) { horizon_ = h ? h : 1; }

double ActiveInferenceController::utility(const std::vector<float> &z) const {
  double u = 0.0;
  const size_t n = std::min(z.size(), w_.size());
  for (size_t i = 0; i < n; ++i) u += static_cast<double>(w_[i]) * z[i];
  // Risk aversion: prospect-theory curvature u' = sign(u)·|u|^gamma.
  if (riskAversion_ != 1.0f) {
    u = (u >= 0.0 ? 1.0 : -1.0) *
        std::pow(std::abs(u), static_cast<double>(riskAversion_));
  }
  return u;
}

ExpectedFreeEnergy ActiveInferenceController::evaluate(
    const std::vector<float> &z, const Action &action, double driveCost,
    double pragW, double intrinW, double epistW) const {
  ExpectedFreeEnergy efe;
  std::vector<float> zt = z;
  for (size_t t = 0; t < horizon_; ++t) {
    std::vector<float> zNext = model_.predict(zt, action.embedding);
    const double u = utility(zNext);
    // Epistemic proxy during imagination: the expected latent-state change
    // magnitude biases exploration toward novel territory.  The true prediction
    // error (surprise) is computed against real transitions in observe().
    const double surpr = model_.surprise(zNext, zt);
    efe.pragmatic -= pragW * u;
    efe.epistemic -= epistW * surpr;
    zt = std::move(zNext);
  }
  efe.intrinsic = intrinW * driveCost * static_cast<double>(horizon_);
  return efe;
}

ActiveInferenceController::Plan ActiveInferenceController::plan(
    const std::vector<float> &z, double driveCost,
    double pragW, double intrinW, double epistW) const {
  Plan p;
  for (size_t i = 0; i < actions_.size(); ++i) {
    const ExpectedFreeEnergy efe =
        evaluate(z, actions_[i], driveCost, pragW, intrinW, epistW);
    const double c = efe.total();
    if (c < p.bestCost) {
      p.bestCost = c;
      p.bestAction = static_cast<int>(i);
      p.efe = efe;
    }
  }
  return p;
}

double ActiveInferenceController::observe(const std::vector<float> &z,
                                          const std::vector<float> &a,
                                          const std::vector<float> &zNext, float lr) {
  const std::vector<float> pred = model_.predict(z, a);
  const double surpr = model_.surprise(zNext, pred);
  model_.update(z, a, zNext, lr);
  lastSurprise_ = surpr;
  // surpriseEma_ is a 0.9/0.1 exponential moving average of per-step surprise.
  // Expected first-step behaviour: 0.0 is the "not seeded yet" sentinel (fresh
  // controller, after configure(), or a loaded state whose saved surpriseEma
  // was 0), so the first observation seeds the EMA with its own surprise
  // verbatim rather than decaying toward zero (0.9*0 + 0.1*surpr would report
  // a tenth of the first surprise). The test is "<= 0.0" rather than "== 0.0"
  // because surprise() is non-negative, so any non-positive value can only mean
  // "no expectation yet". Deliberate consequence: a perfectly predicted step
  // (surpr == 0.0) leaves the EMA at 0.0, so the next step re-seeds instead of
  // averaging a run of zeros.
  surpriseEma_ = surpriseEma_ <= 0.0 ? surpr : 0.9 * surpriseEma_ + 0.1 * surpr;
  Episodes_.push_back({z, a, zNext, static_cast<float>(utility(zNext)),
                       static_cast<float>(surpr), 0.0f});
  if (Episodes_.size() > kMaxEpisodes_) Episodes_.erase(Episodes_.begin());
  return surpr;
}

double ActiveInferenceController::observeRewarded(
    const std::vector<float> &z, const std::vector<float> &a,
    const std::vector<float> &zNext, double reward,
    float lr, double alpha, double gamma) {
  const std::vector<float> pred = model_.predict(z, a);
  const double surpr = model_.surprise(zNext, pred);
  model_.update(z, a, zNext, lr);
  // Self-evolution: the realised benefit-harm netUtility is the reward that
  // trains the value head via TD(0).
  learnValue(z, zNext, reward, alpha, gamma);
  lastSurprise_ = surpr;
  // Same seeding rule as observe(): a non-positive surpriseEma_ sentinel (fresh
  // controller, after configure(), or a loaded state whose saved surpriseEma was
  // 0) is replaced by this step's surprise, otherwise blend 0.9/0.1. The test is
  // "<= 0.0" because surprise() is non-negative, so any non-positive value can
  // only mean "no expectation yet"; a perfectly predicted step (surpr == 0.0)
  // leaves the EMA at 0.0, so the next step re-seeds instead of averaging zeros.
  surpriseEma_ = surpriseEma_ <= 0.0 ? surpr : 0.9 * surpriseEma_ + 0.1 * surpr;
  Episodes_.push_back({z, a, zNext, static_cast<float>(utility(zNext)),
                       static_cast<float>(surpr), static_cast<float>(reward)});
  if (Episodes_.size() > kMaxEpisodes_) Episodes_.erase(Episodes_.begin());
  return surpr;
}

double ActiveInferenceController::learnValue(const std::vector<float> &z,
                                             const std::vector<float> &zNext,
                                             double reward, double alpha,
                                             double gamma) {
  if (z.empty() || w_.empty()) return 0.0;
  const double v = utility(z);
  const double vNext = utility(zNext);
  const double delta = reward + gamma * vNext - v;  // TD(0) error.
  const size_t n = std::min(z.size(), w_.size());
  for (size_t i = 0; i < n; ++i) {
    w_[i] = static_cast<float>(
        std::clamp(static_cast<double>(w_[i]) + alpha * delta * z[i],
                   -valueClamp_, valueClamp_));
  }
  return delta;
}

double ActiveInferenceController::consolidate(size_t maxReplays, double alpha,
                                              double gamma) {
  if (Episodes_.empty()) return 0.0;
  const size_t n = std::min(maxReplays, Episodes_.size());
  const size_t start = Episodes_.size() - n;
  double totalSurprise = 0.0;
  for (size_t i = start; i < Episodes_.size(); ++i) {
    const auto &ep = Episodes_[i];
    model_.update(ep.z, ep.a, ep.zNext, 0.005f);
    totalSurprise += model_.surprise(ep.zNext, model_.predict(ep.z, ep.a));
    learnValue(ep.z, ep.zNext, static_cast<double>(ep.reward), alpha, gamma);
  }
  return totalSurprise / static_cast<double>(n);
}

double ActiveInferenceController::explorationMultiplier() const {
  // Expected behaviour of surpriseEma_:
  //  * it is a 0.9/0.1 exponential moving average of per-step surprise; the
  //    blend weights are hard-coded at both update sites (observe() and
  //    observeRewarded()) as `0.9 * surpriseEma_ + 0.1 * surpr`, so the EMA
  //    reacts to ~10 steps of surprise history;
  //  * it is seeded verbatim by the first observe()/observeRewarded() after
  //    construction or configure(): those sites re-seed whenever
  //    `surpriseEma_ <= 0.0`, not only when it is exactly 0.0, so the first step
  //    does not decay toward zero as 0.9*0.0 + 0.1*surpr (which would report a
  //    tenth of the first surprise);
  //  * the sentinel is therefore "no expectation yet", and a step whose surprise
  //    is exactly 0.0 leaves the EMA at 0.0, so the next step re-seeds again
  //    instead of averaging a run of perfectly predicted steps;
  //  * toJson()/fromJson() round-trip surpriseEma_ verbatim (default 0.0 when
  //    absent), so a reloaded controller whose saved EMA was 0 behaves exactly
  //    like a fresh one: it re-seeds on the next observe()/observeRewarded();
  //  * here, 0.0 (never observed / just configured) or numerically
  //    indistinguishable from 0.0 (<= 1e-6) means "no expectation yet" -> the
  //    neutral multiplier 1.0 (the 1e-6 guard also covers an EMA that collapsed
  //    onto a near-zero surprise, where the relative gap below would divide by
  //    ~0). Note the deliberate asymmetry with the two writer sites: they
  //    re-seed on `surpriseEma_ <= 0.0` (exact zero / non-positive), while this
  //    reader is more conservative and also treats tiny positive EMAs as
  //    "no expectation yet". So an EMA in (0.0, 1e-6] still blends normally at
  //    the writers (0.9*ema + 0.1*surpr) and is not re-seeded, yet here it
  //    returns exactly neutral 1.0 until enough steps lift it above 1e-6; that
  //    only happens in the degenerate run of near-zero surprises the guard
  //    exists to protect, and it never throws, divides by ~0 or disables the
  //    epistemic term;
  //  * otherwise the relative gap `ratio = (surpriseEma_ - lastSurprise_) /
  //    surpriseEma_` is used, i.e. the returned value is
  //    `1.0 + ratio == 2.0 - lastSurprise_ / surpriseEma_`: a surprise below the
  //    EMA (ratio > 0) amplifies exploration, reaching the 2.0 ceiling when the
  //    step's surprise is 0; a surprise equal to the EMA (ratio == 0) returns
  //    the neutral 1.0; a surprise above the EMA (ratio < 0) damps exploration
  //    until the 0.5 floor is hit as soon as the step's surprise reaches 1.5
  //    times the EMA (ratio == -0.5);
  //  * the blended result is always clamped to [0.5, 2.0], so a stale EMA can
  //    never disable or explode the epistemic term; the early 1.0 return above
  //    already lies inside that range, so "no expectation yet" means exactly
  //    neutral amplification;
  //  * worked example (surprise sequence 4.0, 1.0, ...): step 1 seeds, so
  //    surpriseEma_ = lastSurprise_ = 4.0 and ratio == 0 -> multiplier 1.0;
  //    step 2 sets lastSurprise_ = 1.0 and surpriseEma_ = 0.9*4.0 + 0.1*1.0 =
  //    3.7, so ratio = (3.7 - 1.0)/3.7 ~= 0.73 -> multiplier ~= 1.73 (a
  //    surprise well below its EMA amplifies exploration). A loaded state with
  //    a negative "surpriseEma" is handled like 0.0 at the writer sites
  //    (`<= 0.0` re-seeds on the next step) and also yields 1.0 here because
  //    the `<= 1e-6` guard holds for any non-positive value;
  //  This (const) function is the only place that *interprets* surpriseEma_ and
  //  never mutates it; the only writers are the seed/blend lines in observe()/
  //  observeRewarded(), configure() (reset to the 0.0 sentinel) and fromJson()
  //  (loaded verbatim, default 0.0), while toJson()/status() merely report the
  //  raw value. lastSurprise_ is the raw surprise of the most recent observe()/
  //  observeRewarded() call -- not the EMA -- and is written at those same two
  //  sites right before the EMA update, so the ratio below always compares one
  //  step's surprise against an EMA that already includes that same step.
  if (surpriseEma_ <= 1e-6) return 1.0;
  // Recent surprise below its EMA -> environment getting predictable -> the
  // epistemic term should be amplified to explore; above -> exploit.
  const double ratio = (surpriseEma_ - lastSurprise_) / surpriseEma_;
  return std::clamp(1.0 + ratio, 0.5, 2.0);
}

nlohmann::json ActiveInferenceController::toJson() const {
  nlohmann::json episodes = nlohmann::json::array();
  const size_t cap = std::min<size_t>(Episodes_.size(), 1024);
  for (size_t i = Episodes_.size() - cap; i < Episodes_.size(); ++i) {
    const auto &ep = Episodes_[i];
    episodes.push_back({{"z", ep.z}, {"a", ep.a}, {"zNext", ep.zNext},
                        {"utility", ep.utility}, {"surprise", ep.surprise},
                        {"reward", ep.reward}});
  }
  nlohmann::json actions = nlohmann::json::array();
  for (const auto &a : actions_) actions.push_back({{"name", a.name}, {"embedding", a.embedding}});
  return {{"model", model_.toJson()},
          {"horizon", horizon_},
          {"preferences", w_},
          {"riskAversion", riskAversion_},
          {"surpriseEma", surpriseEma_},
          {"lastSurprise", lastSurprise_},
          {"valueClamp", valueClamp_},
          {"prefsBootstrapped", prefsBootstrapped_},
          {"actions", actions},
          {"episodes", episodes}};
}

ActiveInferenceController ActiveInferenceController::fromJson(const nlohmann::json &j) {
  ActiveInferenceController ctl;
  if (!j.is_object()) return ctl;
  const size_t dim = j.contains("model") && j["model"].is_object() &&
                             j["model"].contains("dim")
                         ? j["model"]["dim"].get<size_t>() : 128;
  const size_t actionDim = j.contains("model") && j["model"].is_object() &&
                                   j["model"].contains("actionDim")
                               ? j["model"]["actionDim"].get<size_t>() : 1;
  const size_t horizon = j.value("horizon", size_t{3});
  ctl.configure(dim, actionDim, horizon);
  ctl.model() = LatentTransitionModel::fromJson(j.value("model", nlohmann::json::object()),
                                                dim, actionDim);
  if (j.contains("preferences") && j["preferences"].is_array()) {
    std::vector<float> w;
    for (const auto &v : j["preferences"]) w.push_back(v.get<float>());
    ctl.setPreferences(w);
  }
  ctl.setRiskAversion(j.value("riskAversion", 1.0f));
  ctl.setValueClamp(j.value("valueClamp", 10.0));
  ctl.surpriseEma_ = j.value("surpriseEma", 0.0);
  ctl.lastSurprise_ = j.value("lastSurprise", 0.0);
  ctl.prefsBootstrapped_ = j.value("prefsBootstrapped", false);
  if (j.contains("actions") && j["actions"].is_array()) {
    std::vector<Action> acts;
    for (const auto &a : j["actions"]) {
      Action act;
      act.name = a.value("name", std::string());
      if (a.contains("embedding") && a["embedding"].is_array())
        for (const auto &v : a["embedding"]) act.embedding.push_back(v.get<float>());
      if (!act.name.empty()) acts.push_back(std::move(act));
    }
    ctl.setActions(std::move(acts));
  }
  if (j.contains("episodes") && j["episodes"].is_array()) {
    for (const auto &e : j["episodes"]) {
      Episode ep;
      auto loadV = [](const nlohmann::json &x, const char *k, std::vector<float> &out) {
        if (x.contains(k) && x[k].is_array())
          for (const auto &v : x[k]) out.push_back(v.get<float>());
      };
      loadV(e, "z", ep.z);
      loadV(e, "a", ep.a);
      loadV(e, "zNext", ep.zNext);
      ep.utility = e.value("utility", 0.0f);
      ep.surprise = e.value("surprise", 0.0f);
      ep.reward = e.value("reward", 0.0f);
      ctl.Episodes_.push_back(std::move(ep));
    }
  }
  return ctl;
}

nlohmann::json ActiveInferenceController::status() const {
  return {{"horizon", horizon_}, {"actions", actions_.size()},
          {"episodes", Episodes_.size()},
          {"surpriseEma", surpriseEma_},
          {"lastSurprise", lastSurprise_},
          {"explorationMultiplier", explorationMultiplier()},
          {"prefsBootstrapped", prefsBootstrapped_},
          {"valueClamp", valueClamp_},
          {"model", model_.status()}};
}

}  // namespace agi
}  // namespace phoenix
