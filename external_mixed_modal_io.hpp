/* external_mixed_modal_io.hpp - Mixed-modal external I/O for Phoenix v7.0 "Arthur"
 */

#pragma once

#include "semantic_unit.hpp"
#include <cstdint>
#include <mutex>
#include <nlohmann/json.hpp>
#include <string>
#include <vector>

namespace phoenix {
namespace io {

/**
 * @brief Modalities supported by the external mixed-modal I/O layer.
 *
 * Mirrors phoenix::multimodal::Modality but adds an explicit Unknown value.
 */
enum class MixedModalModality {
    Unknown = 0,
    Text,
    Image,
    Audio,
    Video,
    Sensor,
    Structured
};

/**
 * @brief A single mixed-modal packet from or to an external channel.
 */
struct MixedModalPacket {
    std::string id;                         /*!< Correlation/trace id. */
    MixedModalModality modality = MixedModalModality::Unknown;
    std::vector<uint8_t> payload;           /*!< Raw payload bytes. */
    std::string mimeType;                   /*!< MIME hint (e.g. image/png). */
    std::string source;                     /*!< Channel/source name. */
    uint64_t timestampMs = 0;                /*!< UTC milliseconds. */
    nlohmann::json metadata;                /*!< Extra modality metadata. */

    nlohmann::json toJson() const;
    static MixedModalPacket fromJson(const nlohmann::json &j);

    static std::string modalityToString(MixedModalModality m);
    static MixedModalModality stringToModality(const std::string &s);

    /**
     * @brief Convert to a concept-space semantic unit for downstream fusion.
     *
     * Text uses the token-encoder adapter, visual media accepts world-model
     * concept vectors or visual features, and audio uses the persistent speech
     * concept model trained from audio-transcript pairs.
     */
    phoenix::multimodal::SemanticUnit toSemanticUnit(size_t targetDim = 0,
                                                     const std::string &contentHint = "") const;
};

class MixedModalConceptBridge {
public:
    static phoenix::multimodal::SemanticUnit encode(const MixedModalPacket &packet,
                                                     size_t targetDim = 0,
                                                     const std::string &contentHint = "");
    static bool pretrainSpeech(const MixedModalPacket &audio,
                               const std::string &transcript,
                               size_t targetDim = 0);
    static bool pretrainImage(const MixedModalPacket &image,
                              const std::string &caption,
                              size_t targetDim = 0);
    static MixedModalPacket decode(const phoenix::multimodal::SemanticUnit &unit,
                                   MixedModalModality target,
                                   const std::string &source = "");
    static nlohmann::json status();
    /** Reset all persistent concept state (speech alignment + concept matrix). */
    static void reset();
};

/**
 * @brief Signal-matrix bridge (v10.1 io_signal_matrix_design).
 *
 * Produces the per-patch unit-query matrix ([576,4096] for images,
 * [F,4096] @ 40 ms for audio) out of band through tools/matrix_runner.py,
 * because matrix extraction is ~2 s/frame and must never block a mission
 * tick.  The 128-d concept view stays the legacy path; the matrix path is
 * NOT forced through 128-d.
 *
 * Flag: io.matrix.enabled (default off, env AI_IO_MATRIX_ENABLED).
 * Matrix rows land in runtime_store/matrices/<key>.f32 (+ .json meta) and
 * can be loaded with matrixArtifactRows(); production is asynchronous with a
 * bounded queue and drop-with-log policy.
 */
bool matrixEnabled();

/** Deterministic content key for one media payload (16 hex chars). */
std::string matrixContentKey(MixedModalModality modality,
                             const std::vector<uint8_t> &payload);

/** Load produced matrix rows for a key.  Caps rows to io.matrix.maxRows
 *  (0 = all).  False when the artifact is absent/unreadable (fail-open). */
bool matrixArtifactRows(const std::string &key,
                        std::vector<std::vector<float>> &rows, int &dim);

/** Queue / worker statistics for status endpoints and debugging. */
nlohmann::json matrixProducerStatus();

/** Coherent persistent-service snapshot (mode/host/port/reachable/spawn state);
 *  all mutable fields are copied under the client's lock. */
nlohmann::json matrixServiceStatus();

/**
 * @brief Thread-safe inbound packet buffer.
 */
class MixedModalInputBuffer {
public:
    void push(MixedModalPacket packet);
    std::vector<MixedModalPacket> flush();
    bool empty() const;
    size_t size() const;
    nlohmann::json toJson() const;

private:
    mutable std::mutex mutex_;
    std::vector<MixedModalPacket> buffer_;
};

/**
 * @brief Thread-safe outbound packet queue.
 */
class MixedModalOutputQueue {
public:
    void push(MixedModalPacket packet);
    std::vector<MixedModalPacket> drain(size_t max = 0);
    bool empty() const;
    size_t size() const;
    nlohmann::json toJson() const;

private:
    mutable std::mutex mutex_;
    std::vector<MixedModalPacket> queue_;
};

/**
 * @brief Registry of named external mixed-modal channels.
 */
class MixedModalChannelRegistry {
public:
    void registerSource(const std::string &name, const std::string &mimeType);
    std::vector<std::string> sources() const;
    nlohmann::json toJson() const;

private:
    mutable std::mutex mutex_;
    std::unordered_map<std::string, std::string> sources_;
};

}  // namespace io
}  // namespace phoenix
