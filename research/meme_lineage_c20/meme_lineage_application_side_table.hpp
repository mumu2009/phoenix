// Research-only C20 merged application-side lineage seam.
//
// This header merges the C17 read-only side-table join with the C18 research
// producer/evidence binding. It is deliberately standalone and is NOT included
// by any production translation unit and is NOT added to compile.bat /
// compile_gtest.bat. It is a research seam:
//
//   * a read-only application-side side table keyed by event_id, separate from
//     FrameMemeSet / MemeHit / ExtractorRegistry / fuseMemeSets / generator /
//     EntropyLedger / replica_trace / memetic_existence;
//   * explicit carrier-evidence records that join back to that table only by
//     event_id + carrier id + artifact/record digests, never by a frame label,
//     memeId, extractor id, selection verdict, fidelity gate or similarity;
//   * C18 carrier-evidence/2 records carrying a bound research-producer
//     artifact whose lineage_identity is an explicit mirror of the side table.
//
// The C20 merged path accepts only real research-producer artifacts and the
// future application-observed kind. It deliberately does not accept
// research_fixture_artifact records; fixtures and C19 synthetic data are not
// mixed with the real C13/C18 data path.
//
// Naming separation is part of the API:
//   * c13_recorded_lineage_identity  - C13 lineage_identity (sole identity source)
//   * replica_trace_copy_evidence_lineage - judgeCopy/LineageState copy-threshold
//     instrument, never used here as C13 identity.
//
// Nothing in this header creates, merges, amends or promotes lineage identity.
#pragma once

#include <cstddef>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

namespace phoenix {
namespace memetic {
namespace lineage_app {

inline constexpr const char* kSideTableSchemaVersion =
    "application-lineage-side-table/1";
inline constexpr const char* kSideTableEntrySchemaVersion =
    "application-lineage-side-table-entry/1";
inline constexpr const char* kCarrierEvidenceSchemaVersion =
    "carrier-evidence/1";
inline constexpr const char* kCarrierEvidenceSchemaVersionV2 =
    "carrier-evidence/2";
inline constexpr const char* kRecordedLineageIdentityConstruct =
    "c13_recorded_lineage_identity";
inline constexpr const char* kReplicaTraceCopyEvidenceConstruct =
    "replica_trace_copy_evidence_lineage";
inline constexpr const char* kFixtureEvidenceKind = "research_fixture_artifact";
inline constexpr const char* kProducerEvidenceKind =
    "research_producer_artifact";
inline constexpr const char* kObservedEvidenceKind =
    "application_artifact_observed";
inline constexpr const char* kDigestSubject =
    "artifact_record_bytes_without_line_terminator";
inline constexpr const char* kBundleDigestSubject =
    "c13_recorded_carrier_bundle_text_lf";
inline constexpr const char* kLineageBindingConstruct =
    "c18_research_producer_lineage_binding";

/* The C13 fields the application side needs for read-only lookup. The persisted
   side-table entry additionally preserves the whole C13 event (including
   variant_evidence and provenance); this struct is the join/audit projection. */
struct LineageSideTableEntry {
  std::string event_id;
  std::string parent_event_id;
  std::string lineage_id;
  std::string replicator_id;
  std::string variant_id;
  std::string carrier_id;
  long long generation{0};

  /* Name: recorded lineage identity, the sole identity source. */
  std::string lineage_basis;
  bool lineage_admitted{false};
  std::vector<std::string> chain_event_ids;

  /* Selection history is not identity. */
  std::string selection_verdict;
  std::string selection_operator;
  std::vector<std::string> changed_paths;
  bool selection_separate_from_identity{false};

  /* Copy-fidelity evidence is not identity and is not the replica_trace
     copy-evidence lineage gate. */
  std::string fidelity_method;
  bool fidelity_known{false};
  bool fidelity_replicator{false};

  std::vector<std::string> frame_labels;
  bool human_verified{false};

  /* C13 provenance carrier bundle hash. This is recorded lineage provenance,
     not application-artifact carrier evidence. */
  std::string recorded_carrier_bundle_hash;
  std::size_t variant_evidence_count{0};
};

/* Read-only map keyed by event_id. After seal() no write is accepted and the
   only accessors are const lookup/iteration. */
class LineageSideTable {
 public:
  bool addEntry(const LineageSideTableEntry& entry) {
    if (sealed_ || entry.event_id.empty()) return false;
    if (entries_.find(entry.event_id) != entries_.end()) return false;
    entries_.emplace(entry.event_id, entry);
    return true;
  }
  void seal() { sealed_ = true; }
  bool sealed() const { return sealed_; }
  const LineageSideTableEntry* find(const std::string& event_id) const {
    const auto it = entries_.find(event_id);
    return it == entries_.end() ? nullptr : &it->second;
  }
  const std::map<std::string, LineageSideTableEntry>& entries() const {
    return entries_;
  }
  std::size_t size() const { return entries_.size(); }
  bool empty() const { return entries_.empty(); }

 private:
  std::map<std::string, LineageSideTableEntry> entries_;
  bool sealed_{false};
};

/* Explicit carrier evidence. It references one application artifact record and
   joins to the side table only by event_id + carrier_id + digests. */
struct CarrierEvidenceRecord {
  std::string schema_version;
  std::string evidence_id;
  std::string event_id;
  std::string carrier_id;
  std::string carrier_digest;  /* SHA-256 of the exact artifact record bytes */
  std::string digest_algorithm{"sha256"};
  std::string carrier_digest_subject{kDigestSubject};

  std::string artifact_ref;
  std::string artifact_ref_resolution{"relative_to_evidence_file"};
  std::string artifact_file_sha256;
  std::uint64_t artifact_bytes{0};
  std::uint64_t line_index{0};
  std::int64_t span_begin{0};
  std::int64_t span_end{0};

  /* research_producer_artifact: real C18 research-producer artifact (not a
     fixture, not observed in production). application_artifact_observed: a
     real production application artifact with evidence. research_fixture_artifact
     is retained as a parsed name but is rejected by the C20 merged path. */
  std::string evidence_kind;
  bool observed_in_application{false};
  bool fixture_only{false};

  std::string producer;
  std::string notes;

  bool lineage_identity_derived_from_this_evidence{false};
  bool carrier_evidence_is_not_lineage_identity{true};
  bool research_only{true};
  bool read_only{true};

  bool isObservedApplicationEvidence() const {
    return observed_in_application && !fixture_only;
  }
};

/* Read-only collection of carrier-evidence records, keyed by evidence_id. */
class CarrierEvidenceTable {
 public:
  bool add(const CarrierEvidenceRecord& record) {
    if (sealed_ || record.evidence_id.empty()) return false;
    if (records_.find(record.evidence_id) != records_.end()) return false;
    records_.emplace(record.evidence_id, record);
    by_event_[record.event_id].push_back(record.evidence_id);
    return true;
  }
  void seal() { sealed_ = true; }
  bool sealed() const { return sealed_; }
  const CarrierEvidenceRecord* find(const std::string& evidence_id) const {
    const auto it = records_.find(evidence_id);
    return it == records_.end() ? nullptr : &it->second;
  }
  const std::vector<std::string>& evidenceIdsForEvent(
      const std::string& event_id) const {
    static const std::vector<std::string> kEmpty;
    const auto it = by_event_.find(event_id);
    return it == by_event_.end() ? kEmpty : it->second;
  }
  const std::map<std::string, CarrierEvidenceRecord>& entries() const {
    return records_;
  }
  std::size_t size() const { return records_.size(); }

 private:
  std::map<std::string, CarrierEvidenceRecord> records_;
  std::map<std::string, std::vector<std::string>> by_event_;
  bool sealed_{false};
};

enum class CarrierJoinStatus {
  Joined,
  InvalidEvidence,
  EventNotFound,
  CarrierIdMismatch,
  CarrierDigestMismatch,
  ArtifactFileDigestMismatch,
  ArtifactRecordMissing,
  ArtifactReadError
};

inline const char* carrierJoinStatusName(CarrierJoinStatus status) {
  switch (status) {
    case CarrierJoinStatus::Joined: return "joined";
    case CarrierJoinStatus::InvalidEvidence: return "invalid_evidence";
    case CarrierJoinStatus::EventNotFound: return "event_not_found";
    case CarrierJoinStatus::CarrierIdMismatch: return "carrier_id_mismatch";
    case CarrierJoinStatus::CarrierDigestMismatch:
      return "carrier_digest_mismatch";
    case CarrierJoinStatus::ArtifactFileDigestMismatch:
      return "artifact_file_digest_mismatch";
    case CarrierJoinStatus::ArtifactRecordMissing:
      return "artifact_record_missing";
    case CarrierJoinStatus::ArtifactReadError: return "artifact_read_error";
  }
  return "unknown";
}

struct CarrierJoinResult {
  CarrierJoinStatus status{CarrierJoinStatus::InvalidEvidence};
  std::string status_name{"invalid_evidence"};
  bool verified{false};
  bool fixture_only{false};
  bool observed_in_application{false};
  bool research_producer_artifact{false};
  std::string detail;
};

inline CarrierJoinResult carrierJoinFailure(
    CarrierJoinStatus status, const std::string& detail,
    bool fixture_only = false, bool observed_in_application = false,
    bool research_producer_artifact = false) {
  CarrierJoinResult result;
  result.status = status;
  result.status_name = carrierJoinStatusName(status);
  result.verified = false;
  result.fixture_only = fixture_only;
  result.observed_in_application = observed_in_application;
  result.research_producer_artifact = research_producer_artifact;
  result.detail = detail;
  return result;
}

inline bool isLowerHex64(const std::string& value) {
  if (value.size() != 64) return false;
  for (const char c : value) {
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
  }
  return true;
}

/* Strict join. The caller supplies the SHA-256 of the exact artifact record
   bytes and of the whole artifact file. No label/selection/fidelity input is
   accepted by this function. */
inline CarrierJoinResult joinCarrierEvidence(
    const LineageSideTable& table,
    const CarrierEvidenceRecord& evidence,
    const std::string& actual_carrier_digest,
    const std::string& actual_artifact_file_digest) {
  const bool fixture = evidence.fixture_only;
  const bool observed = evidence.isObservedApplicationEvidence();
  const bool producer = evidence.evidence_kind == kProducerEvidenceKind;
  auto fail = [&](CarrierJoinStatus status, const std::string& detail) {
    return carrierJoinFailure(status, detail, fixture, observed, producer);
  };

  if (evidence.evidence_id.empty() || evidence.event_id.empty() ||
      evidence.carrier_id.empty() || evidence.carrier_digest.empty() ||
      evidence.artifact_ref.empty() ||
      evidence.artifact_file_sha256.empty()) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "carrier evidence is missing a required field");
  }
  if (!evidence.research_only || !evidence.read_only) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "carrier evidence must be research_only/read_only");
  }
  if (!evidence.carrier_evidence_is_not_lineage_identity ||
      evidence.lineage_identity_derived_from_this_evidence) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "carrier evidence must not create or derive lineage identity");
  }
  if (evidence.digest_algorithm != "sha256") {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "only sha256 carrier digests are accepted");
  }
  if (evidence.carrier_digest_subject != kDigestSubject) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "unexpected carrier digest subject");
  }
  if (!isLowerHex64(evidence.carrier_digest) ||
      !isLowerHex64(evidence.artifact_file_sha256)) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "carrier/artifact digest must be 64 lowercase hex chars");
  }
  if (evidence.artifact_ref_resolution != "relative_to_evidence_file" &&
      evidence.artifact_ref_resolution != "absolute") {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "artifact_ref_resolution must be relative_to_evidence_file or absolute");
  }
  if (evidence.fixture_only && evidence.observed_in_application) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "fixture_only and observed_in_application cannot both be true");
  }
  if (evidence.evidence_kind == kFixtureEvidenceKind) {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "research_fixture_artifact is not accepted in the C20 merged "
                "path; fixtures are not mixed with real producer evidence");
  } else if (evidence.evidence_kind == kProducerEvidenceKind) {
    if (evidence.fixture_only || evidence.observed_in_application) {
      return fail(CarrierJoinStatus::InvalidEvidence,
                  "research_producer_artifact must set fixture_only=false and observed_in_application=false");
    }
  } else if (evidence.evidence_kind == kObservedEvidenceKind) {
    if (evidence.fixture_only || !evidence.observed_in_application) {
      return fail(CarrierJoinStatus::InvalidEvidence,
                  "application_artifact_observed must set observed_in_application=true and fixture_only=false");
    }
  } else {
    return fail(CarrierJoinStatus::InvalidEvidence,
                "unknown carrier evidence_kind");
  }

  const LineageSideTableEntry* entry = table.find(evidence.event_id);
  if (!entry) {
    return fail(CarrierJoinStatus::EventNotFound,
                "event_id is not present in the read-only side table");
  }
  if (entry->carrier_id != evidence.carrier_id) {
    return fail(CarrierJoinStatus::CarrierIdMismatch,
                "carrier_id does not match the side-table entry");
  }
  if (actual_carrier_digest != evidence.carrier_digest) {
    return fail(CarrierJoinStatus::CarrierDigestMismatch,
                "artifact record digest does not match carrier_digest");
  }
  if (actual_artifact_file_digest != evidence.artifact_file_sha256) {
    return fail(CarrierJoinStatus::ArtifactFileDigestMismatch,
                "artifact file digest does not match artifact.sha256");
  }

  CarrierJoinResult result;
  result.status = CarrierJoinStatus::Joined;
  result.status_name = carrierJoinStatusName(result.status);
  result.verified = true;
  result.fixture_only = fixture;
  result.observed_in_application = observed;
  result.research_producer_artifact = producer;
  result.detail = producer
                      ? "research-producer artifact record verified and joined by event_id/carrier_id/digests"
                      : "application artifact record verified and joined by event_id/carrier_id/digests";
  return result;
}

}  // namespace lineage_app
}  // namespace memetic
}  // namespace phoenix
