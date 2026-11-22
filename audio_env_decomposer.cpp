/* audio_env_decomposer.cpp - v10.1 environment-sound decomposer (see header).

   Front-end parity with tools/audio_decomp_prototype.py::frame_features():
     frame i     = pcm[i*640, (i+1)*640) * hann(640)          (symmetric Hann)
     spec[k]     = |rfft(frame)[k]| + 1e-8                    (321 bins)
     mel[j]      = log(sum_k spec[k]*fb[j][k] + 1e-6)         (32 bins)
     rms         = sqrt(mean(frame^2) + 1e-12)
     zcr         = mean(|diff(sign(frame))| > 0)
     centroid    = sum_k spec*freq_k / sum_k spec,  freq_k = 25 kHz*k/320
     flatness    = exp(mean(log(spec))) / mean(spec)
     features    = [32 log-mels, log(rms+1e-6), zcr, centroid/4000, flatness]

   The 640-point real DFT is evaluated from precomputed float tables
   (321 x 640 cos/sin, built once): ~0.4 MFLOP per 40 ms frame, i.e. ~10 MFLOP/s
   at real time -- deliberate simplicity over an FFT dependency for a 3-class
   logistic regression.  Accuracy is checked frame-by-frame against the Python
   reference in tools/audio_env_decomp_probe.cpp.
*/

#include "audio_env_decomposer.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <mutex>
#include <numeric>
#include <sstream>

#include <nlohmann/json.hpp>

namespace phoenix {
namespace io {
namespace decomp {
namespace audioenv {
namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kEps = 1e-9;

/* ------------------------------------------------------------------------- */
/* Static front-end tables (lazy, thread-safe, built once per process).       */
/* ------------------------------------------------------------------------- */
struct Tables {
  std::array<float, kNfft> hann{};
  std::array<float, kMelBins * kSpecBins> mel{};  /* [mel][bin] row-major */
  /* DFT twiddles stored SAMPLE-major (n, then k) so the per-frame transform
     walks the table sequentially: cosT[n*kSpecBins + k].  The bin-major layout
     costs a 1.6 MB strided read per 40 ms frame (~4.8 ms/frame measured);
     sample-major is the same FLOPs but bandwidth-friendly (~0.3 ms/frame). */
  std::array<float, kNfft * kSpecBins> cosT{};
  std::array<float, kNfft * kSpecBins> sinT{};
  std::array<float, kSpecBins> freqs{};

  Tables() {
    /* symmetric Hann, same as numpy.hanning(640) */
    for (int i = 0; i < kNfft; ++i) {
      const double w = 0.5 - 0.5 * std::cos(2.0 * kPi * i / (kNfft - 1));
      hann[static_cast<std::size_t>(i)] = static_cast<float>(w);
    }
    /* mel filterbank, identical to prototype mel_fb() */
    auto hz2mel = [](double f) { return 2595.0 * std::log10(1.0 + f / 700.0); };
    auto mel2hz = [](double m) { return 700.0 * (std::pow(10.0, m / 2595.0) - 1.0); };
    const double fmin = 60.0, fmax = 7800.0;
    const double lo = hz2mel(fmin), hi = hz2mel(fmax);
    std::array<double, kMelBins + 2> mels{};
    for (std::size_t i = 0; i < mels.size(); ++i) {
      /* numpy.linspace: start + i*(stop-start)/(num-1), endpoint exact */
      mels[i] = (i + 1 == mels.size())
                    ? hi
                    : lo + static_cast<double>(i) * (hi - lo) /
                               static_cast<double>(mels.size() - 1);
    }
    std::array<int, kMelBins + 2> bins{};
    for (std::size_t i = 0; i < mels.size(); ++i) {
      const double hz = mel2hz(mels[i]);
      bins[i] = static_cast<int>(std::floor((kNfft + 1) * hz / 16000.0));
    }
    for (std::size_t m = 1; m <= kMelBins; ++m) {
      const int l = bins[m - 1], c = bins[m], r = bins[m + 1];
      for (int k = l; k < c; ++k) {
        mel[(m - 1) * kSpecBins + static_cast<std::size_t>(k)] =
            static_cast<float>(static_cast<double>(k - l) /
                               static_cast<double>(std::max(1, c - l)));
      }
      for (int k = c; k < r; ++k) {
        mel[(m - 1) * kSpecBins + static_cast<std::size_t>(k)] =
            static_cast<float>(static_cast<double>(r - k) /
                               static_cast<double>(std::max(1, r - c)));
      }
    }
    for (std::size_t k = 0; k < kSpecBins; ++k)
      freqs[k] = static_cast<float>(25.0 * static_cast<double>(k));
    for (std::size_t n = 0; n < kNfft; ++n) {
      for (std::size_t k = 0; k < kSpecBins; ++k) {
        const double th = 2.0 * kPi * static_cast<double>(k) *
                          static_cast<double>(n) / static_cast<double>(kNfft);
        cosT[n * kSpecBins + k] = static_cast<float>(std::cos(th));
        sinT[n * kSpecBins + k] = static_cast<float>(std::sin(th));
      }
    }
  }
};

const Tables &tables() {
  static const Tables t;
  return t;
}

double clamp01(double v) {
  if (!std::isfinite(v)) return 0.0;
  return std::max(0.0, std::min(1.0, v));
}

std::string trimAscii(const std::string &s) {
  std::size_t b = 0, e = s.size();
  auto sp = [](char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; };
  while (b < e && sp(s[b])) ++b;
  while (e > b && sp(s[e - 1])) --e;
  return s.substr(b, e - b);
}

/* resolve a possibly-relative path against the process CWD (repo convention:
   the gateway runs from the phoenix root). */
bool readFileBinary(const std::string &path, std::vector<char> &out) {
  std::ifstream f(path, std::ios::binary);
  if (!f.good()) return false;
  f.seekg(0, std::ios::end);
  const std::streamoff n = f.tellg();
  if (n < 0) return false;
  f.seekg(0, std::ios::beg);
  out.resize(static_cast<std::size_t>(n));
  if (n > 0) f.read(out.data(), n);
  return f.good() || f.eof();
}

}  // namespace

const char *const kExtractorId = "env-audio/1";
const char *const kMemePrefix = "meme_env_";

/* ------------------------------------------------------------------------- */
/* load                                                                      */
/* ------------------------------------------------------------------------- */
std::shared_ptr<AudioEnvDecomposer> AudioEnvDecomposer::load(
    const AudioEnvConfig &config, std::string *error) {
  auto self = std::shared_ptr<AudioEnvDecomposer>(new AudioEnvDecomposer());
  auto fail = [&](const std::string &why) -> std::shared_ptr<AudioEnvDecomposer> {
    self->ready_ = false;
    self->error_ = why;
    if (error) *error = why;
    return self;
  };

  if (config.modelPath.empty())
    return fail("io.decomp.audioEnv.model is empty (no model contract JSON)");

  std::vector<char> raw;
  if (!readFileBinary(config.modelPath, raw))
    return fail("model contract unreadable: " + config.modelPath);

  nlohmann::json j;
  try {
    j = nlohmann::json::parse(raw.begin(), raw.end());
  } catch (const std::exception &e) {
    return fail(std::string("model contract is not JSON: ") + e.what());
  }

  ModelInfo info;
  info.modelPath = config.modelPath;
  info.format = j.value("format", std::string());
  if (info.format != "phoenix.audio_env_model.v1")
    return fail("unsupported model format '" + info.format +
                "' (need phoenix.audio_env_model.v1)");
  info.weightFile = j.value("weightFile", std::string());
  info.weightSha256 = j.value("weightSha256", std::string());
  info.sourceNpz = j.value("sourceNpz", std::string());
  info.sourceNpzSha256 = j.value("sourceNpzSha256", std::string());
  info.memePrefix = j.value("memePrefix", std::string("meme_env_"));
  info.memeThreshold = j.value("memeThreshold", 0.35);
  info.hopMs = j.value("hopMs", 40);
  info.sampleRate = j.value("sampleRate", 16000);
  info.nFft = j.value("nFft", 640);
  info.featureDim = j.value("featureDim", static_cast<std::size_t>(kFeatureDim));
  info.stateDim = j.value("stateDim", static_cast<std::size_t>(kEnvStateDim));
  if (j.contains("classes") && j["classes"].is_array()) {
    for (const auto &c : j["classes"]) info.classes.push_back(c.get<std::string>());
  }
  if (j.contains("referenceEval") && j["referenceEval"].is_object()) {
    const auto &r = j["referenceEval"];
    info.referenceFrameAccuracy = r.value("frameAccuracy", 0.0);
    info.referenceHeldoutFrames =
        r.value("heldoutFrames", static_cast<std::size_t>(0));
  }

  if (info.classes.empty() || info.classes.size() > kMaxClasses)
    return fail("model class count " + std::to_string(info.classes.size()) +
                " outside [1, kMaxClasses=" + std::to_string(kMaxClasses) + "]");
  /* The gate thresholds p_speech = sum of the "speech-ish" classes, so a model
     must name at least one of speech/command_speech.  Without it the gate would
     silently suppress every word; refuse to arm instead (fail-open). */
  bool haveSpeechish = false;
  for (const auto &c : info.classes)
    if (c == "speech" || c == "command_speech") haveSpeechish = true;
  if (!haveSpeechish)
    return fail("model has no 'speech'/'command_speech' class (gate cannot work)");
  if (info.featureDim != kFeatureDim || info.stateDim != kEnvStateDim ||
      info.nFft != static_cast<int>(kNfft) ||
      info.sampleRate != kSampleRate)
    return fail("model feature/state/fft contract mismatch "
                "(features=" + std::to_string(info.featureDim) +
                " state=" + std::to_string(info.stateDim) +
                " nfft=" + std::to_string(info.nFft) + ")");
  if (info.memeThreshold <= 0.0 || info.memeThreshold > 1.0)
    return fail("model memeThreshold out of (0,1]");

  /* weights next to the contract JSON unless an absolute path is given */
  std::string wpath = info.weightFile;
  if (wpath.empty()) return fail("model has no weightFile");
  const std::size_t slash = config.modelPath.find_last_of("/\\");
  if (wpath.find('/') == std::string::npos &&
      wpath.find('\\') == std::string::npos && slash != std::string::npos) {
    wpath = config.modelPath.substr(0, slash + 1) + wpath;
  }
  std::vector<char> wraw;
  if (!readFileBinary(wpath, wraw))
    return fail("weight file unreadable: " + wpath);

  const std::size_t nc = info.classes.size();
  const std::size_t expected = kFeatureDim * 2 + nc * kFeatureDim + nc;
  if (wraw.size() != expected * sizeof(float))
    return fail("weight file size " + std::to_string(wraw.size()) +
                " != " + std::to_string(expected * sizeof(float)) +
                " (mean[36]|scale[36]|coef[" + std::to_string(nc) +
                "][36]|intercept[" + std::to_string(nc) + "])");
  std::vector<float> w(expected);
  std::memcpy(w.data(), wraw.data(), wraw.size());

  self->mean_.assign(w.begin(), w.begin() + static_cast<std::ptrdiff_t>(kFeatureDim));
  self->scale_.assign(w.begin() + static_cast<std::ptrdiff_t>(kFeatureDim),
                      w.begin() + static_cast<std::ptrdiff_t>(2 * kFeatureDim));
  self->coef_.assign(w.begin() + static_cast<std::ptrdiff_t>(2 * kFeatureDim),
                     w.begin() + static_cast<std::ptrdiff_t>(2 * kFeatureDim +
                                                             nc * kFeatureDim));
  self->intercept_.assign(
      w.begin() + static_cast<std::ptrdiff_t>(2 * kFeatureDim + nc * kFeatureDim),
      w.end());
  for (std::size_t i = 0; i < kFeatureDim; ++i) {
    if (!(self->scale_[i] > 0.0f) || !std::isfinite(self->scale_[i]))
      return fail("model scaler scale[" + std::to_string(i) + "] invalid");
  }
  self->info_ = info;
  self->classCount_ = nc;
  self->ready_ = true;
  self->error_.clear();
  if (error) error->clear();
  return self;
}

int AudioEnvDecomposer::classIndex(const std::string &name) const {
  for (std::size_t i = 0; i < info_.classes.size(); ++i)
    if (info_.classes[i] == name) return static_cast<int>(i);
  return -1;
}

int AudioEnvDecomposer::speechGateIndex() const {
  const int cmd = classIndex("command_speech");
  if (cmd >= 0) return cmd;
  return classIndex("speech");
}

/* ------------------------------------------------------------------------- */
/* front-end                                                                 */
/* ------------------------------------------------------------------------- */
std::vector<float> AudioEnvDecomposer::frameFeatures(const float *frame640) const {
  const Tables &t = tables();
  std::array<double, kNfft> win{};
  double sumSq = 0.0;
  for (std::size_t i = 0; i < kNfft; ++i) {
    const double w = static_cast<double>(frame640[i]) *
                     static_cast<double>(t.hann[i]);
    win[i] = w;
    sumSq += w * w;
  }
  std::array<float, kSpecBins> spec{};
  std::array<double, kSpecBins> accRe{};
  std::array<double, kSpecBins> accIm{};
  /* n-major traversal: each step reads a contiguous 321-float cos/sin row. */
  for (std::size_t n = 0; n < kNfft; ++n) {
    const double xn = win[n];
    if (xn == 0.0) continue;
    const float *c = &t.cosT[n * kSpecBins];
    const float *s = &t.sinT[n * kSpecBins];
    for (std::size_t k = 0; k < kSpecBins; ++k) {
      accRe[k] += xn * static_cast<double>(c[k]);
      accIm[k] += xn * static_cast<double>(s[k]);
    }
  }
  double sumSpec = 0.0, sumCentroid = 0.0, sumLog = 0.0;
  for (std::size_t k = 0; k < kSpecBins; ++k) {
    const double re = accRe[k], im = accIm[k];
    const double mag = std::sqrt(re * re + im * im) + 1e-8;
    spec[k] = static_cast<float>(mag);
    sumSpec += mag;
    sumCentroid += mag * static_cast<double>(t.freqs[k]);
    sumLog += std::log(mag);
  }
  std::vector<float> f(kFeatureDim, 0.0f);
  for (std::size_t m = 0; m < kMelBins; ++m) {
    const float *fb = &t.mel[m * kSpecBins];
    double acc = 0.0;
    for (std::size_t k = 0; k < kSpecBins; ++k)
      acc += static_cast<double>(spec[k]) * static_cast<double>(fb[k]);
    f[m] = static_cast<float>(std::log(acc + 1e-6));
  }
  /* zcr over the *windowed* frame, matching np.sign(np.diff(windowed)) */
  std::size_t crossings = 0;
  auto sign = [](double v) { return (v > 0.0) ? 1 : ((v < 0.0) ? -1 : 0); };
  for (std::size_t i = 0; i + 1 < kNfft; ++i)
    if (sign(win[i]) != sign(win[i + 1])) ++crossings;
  const double zcr = static_cast<double>(crossings) / static_cast<double>(kNfft - 1);
  const double rms = std::sqrt(sumSq / static_cast<double>(kNfft) + 1e-12);
  const double centroid = (sumSpec > 0.0) ? sumCentroid / sumSpec : 0.0;
  const double flatness =
      (sumSpec > 0.0)
          ? std::exp(sumLog / static_cast<double>(kSpecBins)) /
                (sumSpec / static_cast<double>(kSpecBins))
          : 0.0;
  f[32] = static_cast<float>(std::log(rms + 1e-6));
  f[33] = static_cast<float>(zcr);
  f[34] = static_cast<float>(centroid / 4000.0);
  f[35] = static_cast<float>(flatness);
  return f;
}

std::array<float, kMaxClasses> AudioEnvDecomposer::classProbs(
    const std::vector<float> &features) const {
  std::array<float, kMaxClasses> out{};
  if (features.size() != kFeatureDim || classCount_ == 0) return out;
  std::array<double, kMaxClasses> logits{};
  double maxLogit = -std::numeric_limits<double>::infinity();
  for (std::size_t c = 0; c < classCount_; ++c) {
    double acc = static_cast<double>(intercept_[c]);
    const float *w = &coef_[c * kFeatureDim];
    for (std::size_t j = 0; j < kFeatureDim; ++j) {
      const double scaled =
          (static_cast<double>(features[j]) - static_cast<double>(mean_[j])) /
          static_cast<double>(scale_[j]);
      acc += static_cast<double>(w[j]) * scaled;
    }
    logits[c] = acc;
    maxLogit = std::max(maxLogit, acc);
  }
  double denom = 0.0;
  std::array<double, kMaxClasses> e{};
  for (std::size_t c = 0; c < classCount_; ++c) {
    e[c] = std::exp(logits[c] - maxLogit);
    denom += e[c];
  }
  if (!(denom > 0.0) || !std::isfinite(denom)) return out;
  for (std::size_t c = 0; c < classCount_; ++c)
    out[c] = static_cast<float>(e[c] / denom);
  return out;
}

std::vector<EnvFrame> AudioEnvDecomposer::analyzeSamples(
    const std::vector<float> &pcm) const {
  std::vector<EnvFrame> frames;
  if (!ready_ || pcm.empty()) return frames;
  std::size_t n = pcm.size() / kNfft;
  const bool padOne = (n == 0);
  if (padOne) n = 1;
  frames.reserve(n);
  std::vector<float> buf(kNfft, 0.0f);
  for (std::size_t i = 0; i < n; ++i) {
    const std::size_t off = i * kNfft;
    if (padOne) {
      std::copy(pcm.begin(), pcm.end(), buf.begin());
      std::fill(buf.begin() + static_cast<std::ptrdiff_t>(pcm.size()), buf.end(),
                0.0f);
    } else {
      std::copy(pcm.begin() + static_cast<std::ptrdiff_t>(off),
                pcm.begin() + static_cast<std::ptrdiff_t>(off + kNfft),
                buf.begin());
    }
    const std::vector<float> f = frameFeatures(buf.data());
    const std::array<float, kMaxClasses> p = classProbs(f);

    /* state[0] = p_speech = p(speech) + p(command_speech): the merged
       speech-ness the word gate thresholds (identical to p_speech for the
       3-class model).  state[1]/[2] are the named music/noise posteriors. */
    float pSpeech = 0.0f, pMusic = 0.0f, pNoise = 0.0f, pMax = 0.0f;
    for (std::size_t c = 0; c < classCount_; ++c) {
      const float pc = p[c];
      pMax = std::max(pMax, pc);
      const std::string &name = info_.classes[c];
      if (name == "speech" || name == "command_speech") pSpeech += pc;
      else if (name == "music") pMusic = pc;
      else if (name == "noise") pNoise = pc;
    }
    EnvFrame fr;
    fr.frameIndex = i;
    fr.timeMs = static_cast<std::int64_t>(i) * static_cast<std::int64_t>(kHopMs);
    fr.state = {pSpeech, pMusic, pNoise, f[32], f[33], f[34], f[35], pMax};
    fr.probs = p;
    fr.maxProb = pMax;
    fr.topClass = 0;
    for (std::size_t c = 1; c < classCount_; ++c)
      if (p[c] > p[static_cast<std::size_t>(fr.topClass)]) fr.topClass = static_cast<int>(c);

    /* hits above the contract threshold; weights renormalised to PoU */
    double sum = 0.0;
    for (std::size_t c = 0; c < classCount_; ++c)
      if (static_cast<double>(p[c]) >= info_.memeThreshold) sum += p[c];
    for (std::size_t c = 0; c < classCount_; ++c) {
      const double pc = static_cast<double>(p[c]);
      if (pc < info_.memeThreshold) continue;
      EnvHit h;
      h.className = (c < info_.classes.size()) ? info_.classes[c] : std::string();
      h.memeId = info_.memePrefix + h.className;
      h.weight = (sum > 1.0) ? pc / sum : pc; /* partition of unity */
      h.confidence = clamp01(pc);
      fr.hits.push_back(std::move(h));
    }
    std::sort(fr.hits.begin(), fr.hits.end(), [](const EnvHit &a, const EnvHit &b) {
      if (std::abs(a.weight - b.weight) > kEps) return a.weight > b.weight;
      return a.memeId < b.memeId;
    });
    frames.push_back(std::move(fr));
  }
  return frames;
}

std::vector<EnvFrame> AudioEnvDecomposer::analyzePcm16(const std::int16_t *pcm,
                                                       std::size_t samples) const {
  std::vector<float> x;
  if (pcm && samples) {
    x.resize(samples);
    for (std::size_t i = 0; i < samples; ++i)
      x[i] = static_cast<float>(pcm[i]) / 32768.0f;
  }
  return analyzeSamples(x);
}

std::vector<std::vector<float>> AudioEnvDecomposer::signalRows(
    const std::vector<EnvFrame> &frames, std::size_t dim) const {
  std::vector<std::vector<float>> rows;
  if (dim < kEnvStateDim) dim = kEnvStateDim;
  rows.reserve(frames.size());
  for (const auto &f : frames) {
    std::vector<float> row(dim, 0.0f);
    for (std::size_t i = 0; i < kEnvStateDim; ++i) row[i] = f.state[i];
    rows.push_back(std::move(row));
  }
  return rows;
}

phoenix::memetic::FrameMemeSet AudioEnvDecomposer::frameSet(
    const EnvFrame &frame) const {
  phoenix::memetic::FrameMemeSet set;
  set.frameIndex = frame.frameIndex;
  set.timeMs = frame.timeMs;
  for (const auto &h : frame.hits) {
    phoenix::memetic::MemeHit hit;
    hit.memeId = h.memeId;
    hit.weight = h.weight;
    hit.confidence = h.confidence;
    hit.modality = "audio";
    hit.spanBegin = static_cast<std::int64_t>(frame.frameIndex);
    hit.spanEnd = static_cast<std::int64_t>(frame.frameIndex) + 1;
    hit.extractorId = kExtractorId;
    set.hits.push_back(std::move(hit));
  }
  return set;
}

phoenix::memetic::FrameMemeSet AudioEnvDecomposer::unitSet(
    const std::vector<EnvFrame> &frames) const {
  struct Agg {
    double maxWeight{0.0};
    double confSum{0.0};
    std::size_t confCount{0};
    std::size_t first{0};
    std::size_t last{0};
    bool seen{false};
  };
  std::array<Agg, kMaxClasses> aggs{};
  for (const auto &f : frames) {
    for (const auto &h : f.hits) {
      std::size_t c = 0;
      bool found = false;
      for (std::size_t i = 0; i < info_.classes.size(); ++i)
        if (info_.classes[i] == h.className) {
          c = i;
          found = true;
          break;
        }
      if (!found || c >= classCount_) continue;
      auto &a = aggs[c];
      if (!a.seen) {
        a.first = static_cast<std::size_t>(f.frameIndex);
        a.last = a.first;
        a.seen = true;
      }
      a.last = static_cast<std::size_t>(f.frameIndex);
      a.maxWeight = std::max(a.maxWeight, h.weight);
      a.confSum += h.confidence;
      a.confCount += 1;
    }
  }
  phoenix::memetic::FrameMemeSet set;
  if (!frames.empty()) {
    set.frameIndex = frames.front().frameIndex;
    set.timeMs = frames.front().timeMs;
  }
  double total = 0.0;
  for (std::size_t c = 0; c < classCount_; ++c) {
    if (!aggs[c].seen || aggs[c].maxWeight <= 0.0) continue;
    total += aggs[c].maxWeight;
  }
  for (std::size_t c = 0; c < classCount_; ++c) {
    if (!aggs[c].seen || aggs[c].maxWeight <= 0.0) continue;
    phoenix::memetic::MemeHit hit;
    hit.memeId = info_.memePrefix +
                 (c < info_.classes.size() ? info_.classes[c] : std::string());
    hit.weight = (total > 1.0) ? aggs[c].maxWeight / total : aggs[c].maxWeight;
    hit.confidence = clamp01(aggs[c].confCount
                                 ? aggs[c].confSum /
                                       static_cast<double>(aggs[c].confCount)
                                 : 0.0);
    hit.modality = "audio";
    hit.spanBegin = static_cast<std::int64_t>(aggs[c].first);
    hit.spanEnd = static_cast<std::int64_t>(aggs[c].last) + 1;
    hit.extractorId = kExtractorId;
    set.hits.push_back(std::move(hit));
  }
  std::sort(set.hits.begin(), set.hits.end(),
            [](const phoenix::memetic::MemeHit &a,
               const phoenix::memetic::MemeHit &b) {
              if (std::abs(a.weight - b.weight) > kEps) return a.weight > b.weight;
              return a.memeId < b.memeId;
            });
  return set;
}

phoenix::memetic::FrameMemeSet AudioEnvDecomposer::extract(
    std::span<const float> signal, std::size_t frames) {
  (void)frames; /* the PCM span length defines the frame count (16 kHz @ 40 ms) */
  if (!ready_ || signal.empty()) return {};
  std::vector<float> pcm(signal.begin(), signal.end());
  return unitSet(analyzeSamples(pcm));
}

/* ------------------------------------------------------------------------- */
/* word gating                                                               */
/* ------------------------------------------------------------------------- */
GateResult gateWords(const std::vector<WordSpan> &words,
                     const std::vector<EnvFrame> &frames,
                     const GateOptions &options) {
  GateResult r;
  r.wordsIn = words.size();
  if (!options.enabled) {
    r.mode = "disabled";
    r.kept = words;
    return r;
  }
  if (frames.empty()) {
    r.mode = "no-env";
    r.kept = words;
    return r;
  }
  double speechSum = 0.0;
  for (const auto &f : frames) speechSum += static_cast<double>(f.state[0]);
  r.utteranceSpeechShare = speechSum / static_cast<double>(frames.size());

  const std::int64_t durationMs =
      static_cast<std::int64_t>(frames.size()) * kHopMs;
  bool spansUsable = false;
  for (const auto &w : words) {
    if (w.endMs > w.startMs && w.startMs >= 0 && w.startMs < durationMs &&
        w.endMs <= durationMs + 2 * kHopMs) {
      spansUsable = true;
      break;
    }
  }
  if (!spansUsable) {
    /* No per-word timestamps: the honest degradation is an utterance-level
       test -- keep the whole word stream only if the clip is speech-dominant. */
    r.mode = "utterance";
    if (r.utteranceSpeechShare >= options.minSpeech) {
      r.kept = words;
    } else {
      r.suppressed = words;
      r.wordsSuppressed = words.size();
    }
    r.gatingRate = r.wordsIn ? static_cast<double>(r.wordsSuppressed) /
                                   static_cast<double>(r.wordsIn)
                             : 0.0;
    return r;
  }

  r.mode = "spans";
  for (const auto &w : words) {
    std::int64_t a = w.startMs, b = w.endMs;
    if (b <= a) b = a + kHopMs;
    if (a < 0) a = 0;
    if (a >= durationMs) a = durationMs - kHopMs;
    if (b > durationMs) b = durationMs;
    const std::size_t i0 = static_cast<std::size_t>(a / kHopMs);
    const std::size_t i1 = std::min(frames.size(),
                                    static_cast<std::size_t>((b + kHopMs - 1) / kHopMs));
    double sum = 0.0;
    std::size_t cnt = 0;
    for (std::size_t i = i0; i < i1 && i < frames.size(); ++i) {
      sum += static_cast<double>(frames[i].state[0]);
      ++cnt;
    }
    const double meanSpeech =
        cnt ? sum / static_cast<double>(cnt)
            : static_cast<double>(frames[std::min(i0, frames.size() - 1)].state[0]);
    if (meanSpeech >= options.minSpeech) {
      r.kept.push_back(w);
    } else {
      r.suppressed.push_back(w);
    }
  }
  r.wordsSuppressed = r.suppressed.size();
  r.gatingRate = r.wordsIn ? static_cast<double>(r.wordsSuppressed) /
                                 static_cast<double>(r.wordsIn)
                           : 0.0;
  return r;
}

std::vector<WordSpan> parseAsrWordsJson(const std::string &json,
                                        std::string *error) {
  std::vector<WordSpan> out;
  if (json.empty()) return out;
  nlohmann::json j;
  try {
    j = nlohmann::json::parse(json);
  } catch (const std::exception &e) {
    if (error) *error = std::string("asr words JSON parse failed: ") + e.what();
    return out;
  }
  const nlohmann::json *arr = nullptr;
  if (j.is_array()) {
    arr = &j;
  } else if (j.is_object()) {
    if (j.contains("words") && j["words"].is_array()) arr = &j["words"];
    else if (j.contains("result") && j["result"].is_array()) arr = &j["result"];
  }
  if (!arr) {
    if (error) *error = "asr words JSON has no words[]/result[] array";
    return out;
  }
  for (const auto &w : *arr) {
    if (!w.is_object()) continue;
    WordSpan s;
    if (w.contains("text")) s.text = w["text"].get<std::string>();
    else if (w.contains("word")) s.text = w["word"].get<std::string>();
    /* The UNIT is decided by the key name, never by the presence of a `word`
       key: `start_ms`/`startMs` are milliseconds (phoenix.asr.v1, emitted by
       asr_words_spans.hpp), bare `start`/`end` are Vosk's native seconds.
       (Previously "has a word key => seconds" applied a 1000x scale to a v1
       object that also carried the shorthand `word` alias.) */
    double start = 0.0, end = 0.0;
    bool startPresent = false, endPresent = false;
    if (w.contains("start_ms")) {
      start = w["start_ms"].get<double>();
      startPresent = true;
    } else if (w.contains("startMs")) {
      start = w["startMs"].get<double>();
      startPresent = true;
    } else if (w.contains("start")) {
      start = w["start"].get<double>() * 1000.0; /* Vosk timestamps are seconds */
      startPresent = true;
    }
    if (w.contains("end_ms")) {
      end = w["end_ms"].get<double>();
      endPresent = true;
    } else if (w.contains("endMs")) {
      end = w["endMs"].get<double>();
      endPresent = true;
    } else if (w.contains("end")) {
      end = w["end"].get<double>() * 1000.0;
      endPresent = true;
    }
    s.startMs = startPresent ? static_cast<std::int64_t>(std::llround(start)) : 0;
    s.endMs = endPresent ? static_cast<std::int64_t>(std::llround(end)) : 0;
    s.confidence = w.value("conf", 1.0);
    s.text = trimAscii(s.text);
    if (!s.text.empty()) out.push_back(std::move(s));
  }
  return out;
}

std::string wordsToJson(const std::vector<WordSpan> &words) {
  nlohmann::json arr = nlohmann::json::array();
  for (const auto &w : words) {
    arr.push_back({{"text", w.text},
                   {"start_ms", w.startMs},
                   {"end_ms", w.endMs},
                   {"conf", w.confidence}});
  }
  return arr.dump();
}

std::string envStatsJson(const std::vector<EnvFrame> &frames, int hopMs,
                         const std::vector<std::string> &classes) {
  nlohmann::json j = nlohmann::json::object();
  const std::size_t n = frames.size();
  const std::size_t nc = std::min(classes.size(), kMaxClasses);
  std::size_t covered = 0, totalHits = 0, maxHits = 0;
  std::vector<double> probSum(nc, 0.0);
  std::vector<std::string> patternKeys;
  std::size_t dominant = 0, commandDominant = 0;
  std::vector<std::size_t> classCount(nc, 0);
  double speechMergedSum = 0.0;
  for (const auto &f : frames) {
    if (!f.hits.empty()) ++covered;
    totalHits += f.hits.size();
    maxHits = std::max(maxHits, f.hits.size());
    speechMergedSum += static_cast<double>(f.state[0]);
    for (std::size_t c = 0; c < nc; ++c)
      probSum[c] += static_cast<double>(f.probs[c]);
    if (f.topClass >= 0 && static_cast<std::size_t>(f.topClass) < nc)
      classCount[static_cast<std::size_t>(f.topClass)] += 1;
    std::string key;
    for (const auto &h : f.hits) {
      if (!key.empty()) key.push_back('|');
      key += h.memeId;
    }
    if (!key.empty()) {
      bool dup = false;
      for (const auto &k : patternKeys)
        if (k == key) {
          dup = true;
          break;
        }
      if (!dup) patternKeys.push_back(key);
    }
    if (!f.hits.empty() &&
        f.hits.front().memeId ==
            std::string(kMemePrefix) + std::string("speech"))
      ++dominant;
    if (!f.hits.empty() &&
        f.hits.front().memeId ==
            std::string(kMemePrefix) + std::string("command_speech"))
      ++commandDominant;
  }
  j["frames"] = n;
  j["hopMs"] = hopMs;
  j["durationMs"] = static_cast<std::int64_t>(n) * hopMs;
  j["hitCoverage"] = n ? static_cast<double>(covered) / static_cast<double>(n) : 0.0;
  j["meanHitsPerFrame"] =
      n ? static_cast<double>(totalHits) / static_cast<double>(n) : 0.0;
  j["maxHitsPerFrame"] = maxHits;
  j["distinctMemePatterns"] = patternKeys.size();
  j["nonDegenerate"] = (n > 0 && !patternKeys.empty() && patternKeys.size() > 1);
  j["speechFrameDominance"] =
      n ? static_cast<double>(dominant) / static_cast<double>(n) : 0.0;
  j["commandFrameDominance"] =
      n ? static_cast<double>(commandDominant) / static_cast<double>(n) : 0.0;
  /* state[0] = p(speech)+p(command_speech): the word-gate signal */
  j["meanSpeechMerged"] =
      n ? speechMergedSum / static_cast<double>(n) : 0.0;
  nlohmann::json counts = nlohmann::json::object();
  nlohmann::json shares = nlohmann::json::object();
  for (std::size_t c = 0; c < nc; ++c) {
    counts[classes[c]] = classCount[c];
    shares[classes[c]] = n ? probSum[c] / static_cast<double>(n) : 0.0;
  }
  j["topClassCounts"] = counts;
  j["meanClassProbs"] = shares;
  return j.dump();
}

/* ------------------------------------------------------------------------- */
/* WAV / PCM                                                                 */
/* ------------------------------------------------------------------------- */
bool decodeWavPcm16(const std::vector<std::uint8_t> &bytes,
                    std::vector<std::int16_t> &pcm, int *sampleRate,
                    std::string *error) {
  pcm.clear();
  auto fail = [&](const std::string &why) {
    if (error) *error = why;
    return false;
  };
  if (bytes.size() < 44) return fail("wav too short");
  const auto u32 = [&](std::size_t off) {
    return static_cast<std::uint32_t>(bytes[off]) |
           (static_cast<std::uint32_t>(bytes[off + 1]) << 8) |
           (static_cast<std::uint32_t>(bytes[off + 2]) << 16) |
           (static_cast<std::uint32_t>(bytes[off + 3]) << 24);
  };
  const auto u16 = [&](std::size_t off) {
    return static_cast<std::uint16_t>(bytes[off]) |
           static_cast<std::uint16_t>(bytes[off + 1] << 8);
  };
  if (std::memcmp(bytes.data(), "RIFF", 4) != 0 ||
      std::memcmp(bytes.data() + 8, "WAVE", 4) != 0)
    return fail("not a RIFF/WAVE payload");
  std::size_t pos = 12;
  std::uint16_t fmt = 0, channels = 0, bits = 0;
  std::uint32_t rate = 0;
  std::size_t dataOff = 0, dataLen = 0;
  while (pos + 8 <= bytes.size()) {
    const std::string id(reinterpret_cast<const char *>(bytes.data() + pos), 4);
    const std::uint32_t len = u32(pos + 4);
    const std::size_t body = pos + 8;
    if (id == "fmt " && body + 16 <= bytes.size()) {
      fmt = u16(body);
      channels = u16(body + 2);
      rate = u32(body + 4);
      bits = u16(body + 14);
    } else if (id == "data") {
      dataOff = body;
      dataLen = std::min<std::size_t>(len, bytes.size() - body);
    }
    pos = body + len + (len & 1u);
  }
  if (fmt != 1) return fail("wav is not integer PCM (format " + std::to_string(fmt) + ")");
  if (bits != 16) return fail("wav is not 16-bit (got " + std::to_string(bits) + ")");
  if (channels != 1) return fail("wav is not mono (got " + std::to_string(channels) + ")");
  if (rate != static_cast<std::uint32_t>(kSampleRate))
    return fail("wav is not 16 kHz (got " + std::to_string(rate) + ")");
  if (dataOff == 0 || dataLen < 2) return fail("wav has no data chunk");
  const std::size_t n = dataLen / 2;
  pcm.resize(n);
  std::memcpy(pcm.data(), bytes.data() + dataOff, n * 2);
  if (sampleRate) *sampleRate = static_cast<int>(rate);
  if (error) error->clear();
  return true;
}

/* ------------------------------------------------------------------------- */
/* product seam                                                              */
/* ------------------------------------------------------------------------- */
AudioEnvUnitResult decomposeAudioUnit(const std::vector<std::uint8_t> &payload,
                                      const std::string &mimeType,
                                      const AudioEnvConfig &config,
                                      const std::string &asrWordsJson,
                                      const AudioEnvDecomposer *injected) {
  AudioEnvUnitResult r;
  if (!config.enabled) {
    r.error = "io.decomp.audioEnv.enabled is false";
    return r;
  }
  const AudioEnvDecomposer *dec = injected;
  std::shared_ptr<AudioEnvDecomposer> owned;
  if (!dec) {
    owned = audioEnvDecomposer();
    dec = owned.get();
  }
  if (!dec || !dec->ready()) {
    r.error = "audio env decomposer not armed";
    return r;
  }
  std::vector<std::int16_t> pcm;
  int sampleRate = 0;
  std::string err;
  bool decoded = decodeWavPcm16(payload, pcm, &sampleRate, &err);
  if (!decoded &&
      (mimeType.find("pcm") != std::string::npos ||
       mimeType.find("raw") != std::string::npos) &&
      payload.size() >= 2 && (payload.size() % 2) == 0) {
    pcm.resize(payload.size() / 2);
    std::memcpy(pcm.data(), payload.data(), payload.size());
    decoded = true;
    err.clear();
  }
  if (!decoded) {
    r.error = err.empty() ? "unsupported audio payload (need 16 kHz mono PCM16 WAV)"
                          : err;
    return r;
  }
  const auto frames = dec->analyzePcm16(pcm.data(), pcm.size());
  if (frames.empty()) {
    r.error = "no 40 ms frames in payload";
    return r;
  }
  const std::size_t dim = static_cast<std::size_t>(
      std::max(8, config.rowDim));
  r.rows = dec->signalRows(frames, dim);
  if (config.maxRows > 0 &&
      r.rows.size() > static_cast<std::size_t>(config.maxRows))
    r.rows.resize(static_cast<std::size_t>(config.maxRows));
  r.frames = frames.size();
  r.rowDim = r.rows.empty() ? 0 : r.rows.front().size();
  r.memeSet = dec->unitSet(frames);
  r.statsJson = envStatsJson(frames, config.hopMs, dec->info().classes);
  if (!asrWordsJson.empty())
    r.words = parseAsrWordsJson(asrWordsJson, &r.wordParseError);
  GateOptions gate;
  gate.enabled = config.gateWords;
  gate.minSpeech = config.gateMinSpeech;
  r.gate = gateWords(r.words, frames, gate);
  r.ok = true;
  return r;
}

/* ------------------------------------------------------------------------- */
/* process-wide accessors                                                    */
/* ------------------------------------------------------------------------- */
bool audioEnvEnabled() { return audioEnvConfig().enabled; }

const AudioEnvConfig &audioEnvConfig() {
  static const AudioEnvConfig cfg = loadAudioEnv();
  return cfg;
}

std::shared_ptr<AudioEnvDecomposer> audioEnvDecomposer() {
  static std::mutex mu;
  static std::shared_ptr<AudioEnvDecomposer> inst;
  static bool loaded = false;
  std::lock_guard<std::mutex> lock(mu);
  if (loaded) return inst;
  loaded = true;
  const AudioEnvConfig &cfg = audioEnvConfig();
  if (!cfg.enabled) return inst;
  std::string err;
  inst = AudioEnvDecomposer::load(cfg, &err);
  if (!inst || !inst->ready()) {
    std::cerr << "[io-decomp] audio env decomposer NOT armed: "
              << (err.empty() ? std::string("unknown error") : err) << std::endl;
    inst.reset();
  } else {
    std::cout << "[io-decomp] audio env decomposer armed id=" << kExtractorId
              << " hopMs=" << inst->info().hopMs
              << " rowDim=" << cfg.rowDim
              << " threshold=" << inst->info().memeThreshold
              << " refFrameAcc=" << inst->info().referenceFrameAccuracy
              << " heldoutFrames=" << inst->info().referenceHeldoutFrames
              << std::endl;
  }
  return inst;
}

}  // namespace audioenv
}  // namespace decomp
}  // namespace io
}  // namespace phoenix
