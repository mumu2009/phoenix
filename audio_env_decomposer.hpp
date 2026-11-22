/* audio_env_decomposer.hpp - v10.1 environment-sound decomposer, C++ side.

   OUR decomposer (the ASR stays an external black box): audio 16 kHz mono ->
   one record per 40 ms hop = {state row (8 dims we chose)} + {meme_env_* hits},
   exactly the contract in doc/v10.1/audio_signal_matrix.md §A.2 and the
   prototype tools/audio_decomp_prototype.py (held-out MUSAN frame accuracy
   0.6248 vs 0.333 chance).

   Why C++ and not the Python bridge: the classifier is Cx36 multinomial
   logistic regression (C = 3 for the prototype, C = 4 for the command model)
   on 36 hand-computed frame features (32 log-mels +
   log-RMS/ZCR/centroid/flatness), i.e. ~1 kB of weights.  Porting it costs one
   small TU and makes the per-40 ms rows available synchronously on the same
   audio unit (the io.matrix python path is asynchronous and needs a later
   tick), which is also what word gating needs.  Decision record:
   doc/v10.1/audio_env_decomp_wiring.md §1.

   Contract compliance:
     * IExtractor (memetic_frame.hpp): id "env-audio/1", modality "audio";
       extract() turns raw PCM samples into ONE FrameMemeSet (the clip-level
       union), so the decomposer can live in ExtractorRegistry next to the
       meme producers.
     * per-40 ms: EnvFrame.frameIndex i covers [i*40, (i+1)*40) ms;
       signalRows() emits one 4096-wide row per frame ([F,4096] IO contract).
       The 8-d state occupies canonical channels 0..7; the rest is zero padding
       (no fabricated channel energy -- the meme evidence travels as hits, as
       the contract's 512-d meme projection says).
     * hits: meme_env_<class> with weight = p(class) renormalised to a
       partition of unity (sum <= 1) and confidence = p(class) (the calibrated
       softmax posterior).  The ids are the contract ids; they are NOT yet
       KVMStore-resolvable (honest limitation 5 of the prototype round).

   Flag: io.decomp.audioEnv.enabled (default false, AI_IO_DECOMP_AUDIOENV_*).
   With the flag off nothing here is ever constructed; with it on but a
   missing/unreadable model the path fails OPEN (ready() == false + a logged
   error) and the legacy 128-d concept path is untouched.
*/
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <span>
#include <string>
#include <utility>
#include <vector>

#include "io_decomp_config.hpp"
#include "memetic_frame.hpp"

namespace phoenix {
namespace io {
namespace decomp {
namespace audioenv {

inline constexpr std::size_t kEnvStateDim = 8;   /* state.dim from the contract */
/* A model may carry up to kMaxClasses classes.  The shipped v1 model has 3
   (speech/music/noise); the v2 model has 4 (speech, command_speech, music,
   noise) - the 4th class is what makes short-command word gating separable
   (doc/v10.1/audio_env_decomposer_4class.md).  The FRONT-END IS UNCHANGED:
   kFeatureDim / kNfft / kHopMs / kMelBins below are shared by every model. */
inline constexpr std::size_t kMaxClasses = 4;
inline constexpr std::size_t kFeatureDim = 36;   /* 32 log-mels + 4 stats */
inline constexpr int kSampleRate = 16000;
inline constexpr int kNfft = 640;                /* exactly 40 ms at 16 kHz */
inline constexpr int kHopMs = 40;
inline constexpr std::size_t kMelBins = 32;
inline constexpr std::size_t kSpecBins = kNfft / 2 + 1; /* 321 */

extern const char *const kExtractorId;   /* "env-audio/1" */
extern const char *const kMemePrefix;    /* "meme_env_" */

/* One meme claim from one frame. */
struct EnvHit {
  std::string memeId;      /* meme_env_<class> (contract id) */
  std::string className;   /* speech|command_speech|music|noise */
  double weight{0.0};      /* partition-of-unity mass within this extractor */
  double confidence{0.0};  /* calibrated posterior for the class */
};

/* One 40 ms record (phoenix.decomposer.v1). */
struct EnvFrame {
  std::uint64_t frameIndex{0};
  std::int64_t timeMs{0};
  std::array<float, kEnvStateDim> state{};  /* p_*, log_rms, zcr, centroid, flatness, max_prob */
  /* Softmax posteriors for the model's classes, in model class order; slots at
     or beyond the model's classCount() are 0 (never fabricated). */
  std::array<float, kMaxClasses> probs{};
  std::vector<EnvHit> hits;
  int topClass{0};
  double maxProb{0.0};
};

/* An ASR word with timestamps (phoenix.asr.v1 words[] / Vosk result[]). */
struct WordSpan {
  std::string text;
  std::int64_t startMs{0};
  std::int64_t endMs{0};
  double confidence{1.0};
};

/* Model provenance/contract metadata (read from the export JSON). */
struct ModelInfo {
  std::string format;            /* phoenix.audio_env_model.v1 */
  std::string modelPath;
  std::string weightFile;
  std::string weightSha256;      /* recorded by the exporter; audit only */
  std::string sourceNpz;
  std::string sourceNpzSha256;
  std::string memePrefix{"meme_env_"};
  std::vector<std::string> classes;
  double memeThreshold{0.35};
  int hopMs{kHopMs};
  int sampleRate{kSampleRate};
  int nFft{kNfft};
  std::size_t featureDim{kFeatureDim};
  std::size_t stateDim{kEnvStateDim};
  double referenceFrameAccuracy{0.0};
  std::size_t referenceHeldoutFrames{0};
};

/* The decomposer: weights + front-end + classifier + contract projection.
   Immutable after load(); analyze() is const and thread-safe. */
class AudioEnvDecomposer : public phoenix::memetic::IExtractor {
 public:
  /* Loads <modelPath> (JSON) and its weight file.  Never throws; on failure
     returns a non-null object with ready() == false and *error set (fail-open). */
  static std::shared_ptr<AudioEnvDecomposer> load(const AudioEnvConfig &config,
                                                  std::string *error);

  const ModelInfo &info() const { return info_; }
  bool ready() const { return ready_; }
  const std::string &error() const { return error_; }
  /* Number of classes actually in the loaded model (3 or 4). */
  std::size_t classCount() const { return classCount_; }
  /* Index of a class by name, or -1. */
  int classIndex(const std::string &name) const;
  /* True when the model has this class. */
  bool hasClass(const std::string &name) const { return classIndex(name) >= 0; }
  /* Index of the class used as "speech-ness" for the gate: "command_speech"
     when the model has it (the 4-class model), else "speech", else -1.
     NOTE the gate thresholds state[0], which is p(speech)+p(command_speech). */
  int speechGateIndex() const;

  /* 36 frame features exactly as tools/audio_decomp_prototype.py computes
     them (public for the parity test). frame640 = one raw 640-sample frame. */
  std::vector<float> frameFeatures(const float *frame640) const;
  /* Softmax of the multinomial logistic regression (scaled inputs). */
  std::array<float, kMaxClasses> classProbs(const std::vector<float> &features) const;

  /* Per-40 ms records.  `pcm` is 16 kHz mono in [-1, 1]. */
  std::vector<EnvFrame> analyzeSamples(const std::vector<float> &pcm) const;
  std::vector<EnvFrame> analyzePcm16(const std::int16_t *pcm, std::size_t samples) const;

  /* [F, 4096] signal rows (state in channels 0..7, zero padding).
     `dim` is the requested row width (contract: 4096); min 8. */
  std::vector<std::vector<float>> signalRows(const std::vector<EnvFrame> &frames,
                                             std::size_t dim) const;

  /* One frame's meme set (span = that frame; PoU-normalised weights). */
  phoenix::memetic::FrameMemeSet frameSet(const EnvFrame &frame) const;
  /* Clip-level union: one hit per class, weight = max p over the clip,
     confidence = mean p over the frames where the class was hit. */
  phoenix::memetic::FrameMemeSet unitSet(const std::vector<EnvFrame> &frames) const;

  /* IExtractor adapter: raw PCM span -> clip-level FrameMemeSet. */
  std::string id() const override { return std::string(kExtractorId); }
  std::string modality() const override { return "audio"; }
  phoenix::memetic::FrameMemeSet extract(std::span<const float> signal,
                                         std::size_t frames) override;

 private:
  AudioEnvDecomposer() = default;

  ModelInfo info_;
  bool ready_{false};
  std::string error_;
  std::size_t classCount_{0};
  /* mean[36] / scale[36] / coef[classCount][36] / intercept[classCount] */
  std::vector<float> mean_, scale_, coef_, intercept_;
};

/* Gate options.  minSpeech is the env p_speech threshold. */
struct GateOptions {
  double minSpeech{0.50};
  bool enabled{true};
};

/* Word gating result (doc §A.7 limitation 3: the ASR hallucinates words on
   music, so words are only accepted where OUR env stream says speech). */
struct GateResult {
  std::string mode;   /* "disabled" | "no-env" | "spans" | "utterance" */
  std::vector<WordSpan> kept;
  std::vector<WordSpan> suppressed;
  std::size_t wordsIn{0};
  std::size_t wordsSuppressed{0};
  double gatingRate{0.0};        /* wordsSuppressed / wordsIn */
  double utteranceSpeechShare{0.0}; /* mean env p_speech over the clip */
};

/* Per-word gate when spans are usable, utterance-level gate otherwise.
   A word is kept iff the overlap-weighted mean env p_speech over its span is
   >= options.minSpeech.  Frames are 40 ms; a word with no overlap falls back
   to the nearest frame (index = startMs/hopMs). */
GateResult gateWords(const std::vector<WordSpan> &words,
                     const std::vector<EnvFrame> &frames,
                     const GateOptions &options);

/* Parse ASR words from JSON: phoenix.asr.v1 {"words":[{"text","start_ms",
   "end_ms","conf"}]} (as emitted by asr_words_spans.hpp), Vosk
   {"result":[{"word","start","end","conf"}]} (those timings are seconds), or a
   bare array of either shape.  The shorthand aliases `word`/`startMs`/`endMs`
   are accepted; the unit is chosen by KEY NAME (`*_ms`/`*Ms` = ms, bare
   `start`/`end` = s), never by the presence of a `word` key.  Empty vector +
   *error on failure. */
std::vector<WordSpan> parseAsrWordsJson(const std::string &json,
                                        std::string *error);

/* Compact JSON: [{"text","start_ms","end_ms","conf"}]. */
std::string wordsToJson(const std::vector<WordSpan> &words);

/* Coverage/dominance stats for one clip, as JSON (no rounding).  `classes` is
   the model's class list, in model order (so a 3- or 4-class model reports its
   own class names); `meanSpeechMerged` is mean(state[0]) = the gate signal. */
std::string envStatsJson(const std::vector<EnvFrame> &frames, int hopMs,
                         const std::vector<std::string> &classes);

/* What one audio unit gets from the decomposer: the [F,rowDim] signal rows,
   the clip-level meme union, the stats JSON and the word-gate decision.
   This is the single seam the product (external_mixed_modal_io.cpp) and the
   isolated probe both call, so the verified path is the wired path. */
struct AudioEnvUnitResult {
  bool ok{false};
  std::string error;
  std::size_t frames{0};
  std::size_t rowDim{0};
  std::vector<std::vector<float>> rows;    /* [frames][rowDim] */
  phoenix::memetic::FrameMemeSet memeSet;  /* clip-level union of hits */
  std::string statsJson;                   /* envStatsJson() */
  GateResult gate;                         /* word gating decision */
  std::vector<WordSpan> words;             /* parsed ASR words (may be empty) */
  std::string wordParseError;
};

/* Decode (WAV PCM16, or raw PCM16 when mimeType says pcm/raw) -> per-40 ms
   frames -> rows + meme union + gate.  `injected` bypasses the process-wide
   singleton (tests/probe); pass nullptr in product code.  Never throws;
   ok == false with `error` on any decode/model failure (fail-open). */
AudioEnvUnitResult decomposeAudioUnit(const std::vector<std::uint8_t> &payload,
                                      const std::string &mimeType,
                                      const AudioEnvConfig &config,
                                      const std::string &asrWordsJson = std::string(),
                                      const AudioEnvDecomposer *injected = nullptr);

/* Minimal WAV reader: PCM 16-bit, mono only (contract: 16 kHz mono).  Returns
   false with *error for other formats; no resampling, no silent downmix. */
bool decodeWavPcm16(const std::vector<std::uint8_t> &bytes,
                    std::vector<std::int16_t> &pcm, int *sampleRate,
                    std::string *error);

/* Flag check (io.decomp.audioEnv.enabled). */
bool audioEnvEnabled();

/* Cached config snapshot (resolved once per process; the flag is not
   hot-reloaded mid-call, matching io.decomp.*). */
const AudioEnvConfig &audioEnvConfig();

/* Process-wide, lazily loaded decomposer.  Returns nullptr when the flag is
   off or the model cannot load (fail-open, error logged once). */
std::shared_ptr<AudioEnvDecomposer> audioEnvDecomposer();

}  // namespace audioenv
}  // namespace decomp
}  // namespace io
}  // namespace phoenix
