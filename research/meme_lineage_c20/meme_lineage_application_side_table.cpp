// Research-only C20 merged application-side lineage side table + carrier-evidence
// binding audit (C17 side-table seam + C18 research-producer/evidence path).
// Default off; standalone research prototype; not wired into production and not
// added to compile.bat / compile_gtest.bat.
//
// Build from the full physical C20 copy:
//   g++ -std=c++20 -O2 -Wall -Wextra -Wno-unused-function -I .
//       -o build/tmp/c20/meme_lineage_application_side_table.exe
//       tools/meme_lineage_application_side_table.cpp
//       memetic_frame.cpp memetic_generator.cpp
//
// Commands:
//   build  --sidecar FILE [--input-format auto|json|jsonl]
//          [--side-table-out FILE] [--audit-out FILE] [--generator-out FILE]
//          [--app-artifacts-dir DIR] [--sample N]
//   join   --side-table FILE --carrier-evidence FILE
//          [--bundle-verification FILE] [--artifact-root DIR]
//          [--app-artifacts-dir DIR] [--audit-out FILE] [--details-out FILE]
//   verify alias of join, used by the C20 merged real-data integration test
//
// The merged path imports C13 recorded lineage identity through the C14 codec,
// persists it in a separate read-only side table keyed by event_id, and verifies
// C18 production-format artifacts whose lineage_identity is an explicit mirror
// of that table. It never adds lineage to MemeHit, never joins by frame_labels/
// memeId/extractor id, never uses replica_trace::lineageAdmitted as C13 identity,
// never promotes, and never accepts the C17 research fixtures or C19 synthetic
// data. Carrier-evidence records are a separate application-boundary record.

#define MEME_LINEAGE_SIDECAR_NO_MAIN
#if defined(__GNUC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#endif
#include "meme_lineage_sidecar.cpp"
#if defined(__GNUC__)
#pragma GCC diagnostic pop
#endif
#undef MEME_LINEAGE_SIDECAR_NO_MAIN

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <utility>
#include <vector>

#include "memetic_frame.hpp"
#include "memetic_generator.hpp"
#include "meme_lineage_application_side_table.hpp"

namespace c20 {

using meme_lineage_sidecar::Json;
using meme_lineage_sidecar::Parser;
using meme_lineage_sidecar::Sidecar;
using meme_lineage_sidecar::Validation;
using meme_lineage_sidecar::dumpJson;
using meme_lineage_sidecar::loadSidecar;
using meme_lineage_sidecar::readFile;
using meme_lineage_sidecar::validateSidecar;
using meme_lineage_sidecar::writeFile;
using phoenix::memetic::EntropyLedger;
using phoenix::memetic::FrameMemeSet;
using phoenix::memetic::GeneratorOptions;
using phoenix::memetic::MemeHit;
using phoenix::memetic::fuseMemeSets;
using phoenix::memetic::generateMemeSetVariants;
using phoenix::memetic::lineage_app::CarrierEvidenceRecord;
using phoenix::memetic::lineage_app::CarrierJoinResult;
using phoenix::memetic::lineage_app::CarrierJoinStatus;
using phoenix::memetic::lineage_app::LineageSideTable;
using phoenix::memetic::lineage_app::LineageSideTableEntry;
using phoenix::memetic::lineage_app::carrierJoinFailure;
using phoenix::memetic::lineage_app::carrierJoinStatusName;
using phoenix::memetic::lineage_app::joinCarrierEvidence;

/* ------------------------------------------------------------------ SHA-256 */

static inline std::uint32_t rotr32(std::uint32_t x, std::uint32_t n) {
  return (x >> n) | (x << (32u - n));
}

static std::string sha256Hex(const std::string& data) {
  static const std::uint32_t k[64] = {
      0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu,
      0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u, 0xd807aa98u, 0x12835b01u,
      0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u,
      0xc19bf174u, 0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
      0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau, 0x983e5152u,
      0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u,
      0x06ca6351u, 0x14292967u, 0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu,
      0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
      0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u,
      0xd6990624u, 0xf40e3585u, 0x106aa070u, 0x19a4c116u, 0x1e376c08u,
      0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu,
      0x682e6ff3u, 0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
      0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u};
  std::uint32_t h[8] = {0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
                        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u};
  const std::uint64_t bitlen = static_cast<std::uint64_t>(data.size()) * 8u;
  std::string msg = data;
  msg.push_back(static_cast<char>(0x80));
  while ((msg.size() % 64u) != 56u) msg.push_back('\0');
  for (int i = 7; i >= 0; --i)
    msg.push_back(static_cast<char>((bitlen >> (i * 8)) & 0xffu));
  for (std::size_t off = 0; off < msg.size(); off += 64u) {
    std::uint32_t w[64];
    for (int i = 0; i < 16; ++i) {
      const std::size_t p = off + static_cast<std::size_t>(i) * 4u;
      w[i] = (static_cast<std::uint32_t>(
                  static_cast<unsigned char>(msg[p])) << 24) |
             (static_cast<std::uint32_t>(
                  static_cast<unsigned char>(msg[p + 1])) << 16) |
             (static_cast<std::uint32_t>(
                  static_cast<unsigned char>(msg[p + 2])) << 8) |
             static_cast<std::uint32_t>(
                 static_cast<unsigned char>(msg[p + 3]));
    }
    for (int i = 16; i < 64; ++i) {
      const std::uint32_t s0 =
          rotr32(w[i - 15], 7) ^ rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
      const std::uint32_t s1 =
          rotr32(w[i - 2], 17) ^ rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
      w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    std::uint32_t a = h[0], b = h[1], c = h[2], d = h[3];
    std::uint32_t e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; ++i) {
      const std::uint32_t S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
      const std::uint32_t ch = (e & f) ^ ((~e) & g);
      const std::uint32_t temp1 = hh + S1 + ch + k[i] + w[i];
      const std::uint32_t S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
      const std::uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
      const std::uint32_t temp2 = S0 + maj;
      hh = g;
      g = f;
      f = e;
      e = d + temp1;
      d = c;
      c = b;
      b = a;
      a = temp1 + temp2;
    }
    h[0] += a;
    h[1] += b;
    h[2] += c;
    h[3] += d;
    h[4] += e;
    h[5] += f;
    h[6] += g;
    h[7] += hh;
  }
  std::ostringstream out;
  out << std::hex << std::setfill('0');
  for (const std::uint32_t v : h) out << std::setw(8) << v;
  return out.str();
}

static bool sha256SelfTest() {
  return sha256Hex("abc") ==
         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
}

/* ------------------------------------------------------------- JSON helpers */

static std::string stringField(const Json* obj, const std::string& key,
                               const std::string& fallback = "") {
  if (!obj || !obj->isObject()) return fallback;
  const Json* v = obj->find(key);
  return (v && v->isString()) ? v->scalar : fallback;
}

static long long intField(const Json* obj, const std::string& key,
                          long long fallback = 0) {
  if (!obj || !obj->isObject()) return fallback;
  const Json* v = obj->find(key);
  if (!v || !v->isNumber()) return fallback;
  try {
    return v->asInt64();
  } catch (...) {
    return fallback;
  }
}

static bool boolField(const Json* obj, const std::string& key,
                      bool fallback = false) {
  if (!obj || !obj->isObject()) return fallback;
  const Json* v = obj->find(key);
  return (v && v->isBool()) ? v->boolean : fallback;
}

static std::vector<std::string> stringArrayField(const Json* obj,
                                                 const std::string& key) {
  std::vector<std::string> out;
  if (!obj || !obj->isObject()) return out;
  const Json* v = obj->find(key);
  if (!v || !v->isArray()) return out;
  for (const auto& item : v->array)
    if (item.isString()) out.push_back(item.scalar);
  return out;
}

static Json makeStringArray(const std::vector<std::string>& items) {
  Json a = Json::makeArray();
  for (const auto& s : items) a.array.push_back(Json::makeString(s));
  return a;
}

static std::string numberString(double value) {
  std::ostringstream out;
  out << std::setprecision(17) << value;
  return out.str();
}

static void ensureParentDir(const std::string& path) {
  const std::filesystem::path p(path);
  if (p.has_parent_path()) {
    std::error_code ec;
    std::filesystem::create_directories(p.parent_path(), ec);
  }
}

static void writeTextFile(const std::string& path, const std::string& text) {
  ensureParentDir(path);
  writeFile(path, text);
}

static std::vector<std::string> readLines(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw std::runtime_error("cannot open input: " + path);
  std::vector<std::string> lines;
  std::string line;
  while (std::getline(in, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    lines.push_back(std::move(line));
  }
  return lines;
}

/* --------------------------------------------------------- C13 event mapping */

static LineageSideTableEntry sideEntryFromEvent(const Json& ev) {
  LineageSideTableEntry e;
  e.event_id = stringField(&ev, "event_id");
  const Json* parent = ev.find("parent_event_id");
  if (parent && parent->isString()) e.parent_event_id = parent->scalar;
  e.lineage_id = stringField(&ev, "lineage_id");
  e.replicator_id = stringField(&ev, "replicator_id");
  e.variant_id = stringField(&ev, "variant_id");
  e.carrier_id = stringField(&ev, "carrier_id");
  e.generation = intField(&ev, "generation");

  const Json* li = ev.find("lineage_identity");
  e.lineage_basis = stringField(li, "basis");
  e.lineage_admitted = boolField(li, "admitted");
  e.chain_event_ids = stringArrayField(li, "chain_event_ids");

  const Json* sel = ev.find("selection");
  e.selection_verdict = stringField(sel, "verdict", "NONE");
  e.selection_operator = stringField(sel, "operator");
  e.changed_paths = stringArrayField(sel, "changed_paths");
  e.selection_separate_from_identity =
      boolField(sel, "separate_from_identity");

  const Json* fid = ev.find("fidelity_evidence");
  e.fidelity_method = stringField(fid, "method", "unmeasured");
  const Json* rep = fid ? fid->find("replicator") : nullptr;
  if (rep && rep->isBool()) {
    e.fidelity_known = true;
    e.fidelity_replicator = rep->boolean;
  }

  e.frame_labels = stringArrayField(&ev, "frame_labels");
  e.human_verified = boolField(&ev, "human_verified");

  const Json* prov = ev.find("provenance");
  e.recorded_carrier_bundle_hash = stringField(prov, "carrier_bundle_hash");
  const Json* ve = ev.find("variant_evidence");
  if (ve && ve->isArray()) e.variant_evidence_count = ve->array.size();
  return e;
}

static Json entryJsonFromC13Event(const Json& ev) {
  Json entry = ev;
  entry.set("record_type",
            Json::makeString("application_lineage_side_table_entry"));
  entry.set("schema_version",
            Json::makeString(phoenix::memetic::lineage_app::kSideTableEntrySchemaVersion));
  entry.set("research_only", Json::makeBool(true));
  entry.set("read_only", Json::makeBool(true));
  entry.set("identity_construct",
            Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  entry.set("identity_source", Json::makeString("lineage_identity"));
  entry.set("identity_derived_from_frame_label", Json::makeBool(false));
  entry.set("identity_derived_from_selection", Json::makeBool(false));
  entry.set("identity_derived_from_fidelity", Json::makeBool(false));
  entry.set("identity_derived_from_replica_trace_copy_evidence",
            Json::makeBool(false));
  entry.set("replica_trace_copy_evidence_construct",
            Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  entry.set("replica_trace_copy_evidence_used_as_identity",
            Json::makeBool(false));
  entry.set("selection_used_as_identity", Json::makeBool(false));
  entry.set("frame_labels_are_annotation_only", Json::makeBool(true));
  entry.set("variant_evidence_is_identity", Json::makeBool(false));
  entry.set("fidelity_evidence_is_identity", Json::makeBool(false));
  entry.set("carrier_evidence_embedded", Json::makeBool(false));
  entry.set("carrier_evidence_location",
            Json::makeString("separate carrier-evidence records"));
  entry.set("entry_mode", Json::makeString("read_only"));
  return entry;
}

static Json entrySummaryJson(const LineageSideTableEntry& e) {
  Json j = Json::makeObject();
  j.set("event_id", Json::makeString(e.event_id));
  if (e.parent_event_id.empty())
    j.set("parent_event_id", Json::null());
  else
    j.set("parent_event_id", Json::makeString(e.parent_event_id));
  j.set("lineage_id", Json::makeString(e.lineage_id));
  j.set("replicator_id", Json::makeString(e.replicator_id));
  j.set("variant_id", Json::makeString(e.variant_id));
  j.set("carrier_id", Json::makeString(e.carrier_id));
  j.set("generation", Json::makeNumber(std::to_string(e.generation)));
  j.set("lineage_basis", Json::makeString(e.lineage_basis));
  j.set("lineage_admitted", Json::makeBool(e.lineage_admitted));
  j.set("chain_event_ids", makeStringArray(e.chain_event_ids));
  j.set("selection_verdict", Json::makeString(e.selection_verdict));
  j.set("selection_operator", Json::makeString(e.selection_operator));
  j.set("changed_paths", makeStringArray(e.changed_paths));
  j.set("selection_separate_from_identity",
        Json::makeBool(e.selection_separate_from_identity));
  j.set("fidelity_method", Json::makeString(e.fidelity_method));
  if (e.fidelity_known)
    j.set("fidelity_replicator", Json::makeBool(e.fidelity_replicator));
  else
    j.set("fidelity_replicator", Json::null());
  j.set("frame_labels", makeStringArray(e.frame_labels));
  j.set("frame_labels_are_annotation_only", Json::makeBool(true));
  j.set("human_verified", Json::makeBool(e.human_verified));
  j.set("recorded_carrier_bundle_hash",
        Json::makeString(e.recorded_carrier_bundle_hash));
  j.set("recorded_carrier_bundle_hash_is_lineage_provenance_not_application_evidence",
        Json::makeBool(true));
  j.set("variant_evidence_count",
        Json::makeNumber(std::to_string(e.variant_evidence_count)));
  j.set("identity_construct",
        Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  j.set("identity_source", Json::makeString("lineage_identity"));
  j.set("replica_trace_copy_evidence_used_as_identity", Json::makeBool(false));
  j.set("application_carrier_evidence_embedded", Json::makeBool(false));
  j.set("read_only", Json::makeBool(true));
  return j;
}

/* --------------------------------------------------- carrier evidence schema */

static Json carrierEvidenceToJson(const CarrierEvidenceRecord& e) {
  Json j = Json::makeObject();
  j.set("schema_version",
        Json::makeString(phoenix::memetic::lineage_app::kCarrierEvidenceSchemaVersion));
  j.set("record_type", Json::makeString("carrier_evidence"));
  j.set("research_only", Json::makeBool(e.research_only));
  j.set("read_only", Json::makeBool(e.read_only));
  j.set("evidence_id", Json::makeString(e.evidence_id));
  j.set("event_id", Json::makeString(e.event_id));
  j.set("carrier_id", Json::makeString(e.carrier_id));
  j.set("carrier_digest", Json::makeString(e.carrier_digest));
  j.set("digest_algorithm", Json::makeString(e.digest_algorithm));
  j.set("carrier_digest_subject", Json::makeString(e.carrier_digest_subject));

  Json artifact = Json::makeObject();
  artifact.set("ref", Json::makeString(e.artifact_ref));
  artifact.set("ref_resolution", Json::makeString(e.artifact_ref_resolution));
  artifact.set("sha256", Json::makeString(e.artifact_file_sha256));
  artifact.set("bytes", Json::makeNumber(std::to_string(e.artifact_bytes)));
  artifact.set("line_index", Json::makeNumber(std::to_string(e.line_index)));
  artifact.set("span_begin", Json::makeNumber(std::to_string(e.span_begin)));
  artifact.set("span_end", Json::makeNumber(std::to_string(e.span_end)));
  j.set("artifact", std::move(artifact));

  j.set("evidence_kind", Json::makeString(e.evidence_kind));
  j.set("observed_in_application",
        Json::makeBool(e.observed_in_application));
  j.set("fixture_only", Json::makeBool(e.fixture_only));
  j.set("producer", Json::makeString(e.producer));
  j.set("notes", Json::makeString(e.notes));
  j.set("lineage_identity_derived_from_this_evidence",
        Json::makeBool(e.lineage_identity_derived_from_this_evidence));
  j.set("carrier_evidence_is_not_lineage_identity",
        Json::makeBool(e.carrier_evidence_is_not_lineage_identity));
  return j;
}

static CarrierEvidenceRecord carrierEvidenceFromJson(const Json& j) {
  CarrierEvidenceRecord e;
  e.schema_version = stringField(&j, "schema_version");
  e.research_only = boolField(&j, "research_only", false);
  e.read_only = boolField(&j, "read_only", false);
  e.evidence_id = stringField(&j, "evidence_id");
  e.event_id = stringField(&j, "event_id");
  e.carrier_id = stringField(&j, "carrier_id");
  e.carrier_digest = stringField(&j, "carrier_digest");
  e.digest_algorithm = stringField(&j, "digest_algorithm");
  e.carrier_digest_subject = stringField(&j, "carrier_digest_subject");

  const Json* artifact = j.find("artifact");
  e.artifact_ref = stringField(artifact, "ref");
  e.artifact_ref_resolution = stringField(artifact, "ref_resolution");
  e.artifact_file_sha256 = stringField(artifact, "sha256");
  e.artifact_bytes = static_cast<std::uint64_t>(intField(artifact, "bytes"));
  e.line_index = static_cast<std::uint64_t>(intField(artifact, "line_index"));
  e.span_begin = intField(artifact, "span_begin");
  e.span_end = intField(artifact, "span_end");

  e.evidence_kind = stringField(&j, "evidence_kind");
  e.observed_in_application = boolField(&j, "observed_in_application");
  e.fixture_only = boolField(&j, "fixture_only");
  e.producer = stringField(&j, "producer");
  e.notes = stringField(&j, "notes");
  e.lineage_identity_derived_from_this_evidence =
      boolField(&j, "lineage_identity_derived_from_this_evidence");
  e.carrier_evidence_is_not_lineage_identity =
      boolField(&j, "carrier_evidence_is_not_lineage_identity", true);
  return e;
}

struct LoadedSideTable {
  LineageSideTable table;
  Json header;
  long long header_entry_count{0};
};

static LoadedSideTable loadSideTable(const std::string& path) {
  const auto lines = readLines(path);
  LoadedSideTable out;
  bool have_header = false;
  long long duplicates = 0;
  for (const auto& line : lines) {
    if (line.empty()) continue;
    Json obj;
    try {
      obj = Parser(line).parse();
    } catch (const std::exception& ex) {
      throw std::runtime_error("side table parse error: " + std::string(ex.what()));
    }
    if (!obj.isObject()) throw std::runtime_error("side table line is not an object");
    const std::string record_type = stringField(&obj, "record_type");
    if (!have_header) {
      if (record_type != "application_lineage_side_table_header")
        throw std::runtime_error("side table missing header record");
      if (stringField(&obj, "schema_version") !=
          phoenix::memetic::lineage_app::kSideTableSchemaVersion)
        throw std::runtime_error("side table schema_version mismatch");
      if (!boolField(&obj, "research_only") || !boolField(&obj, "read_only"))
        throw std::runtime_error("side table must be research_only/read_only");
      if (stringField(&obj, "key") != "event_id")
        throw std::runtime_error("side table key must be event_id");
      if (stringField(&obj, "identity_construct") !=
          phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct)
        throw std::runtime_error("side table identity_construct mismatch");
      if (stringField(&obj, "identity_source") != "lineage_identity")
        throw std::runtime_error("side table identity_source must be lineage_identity");
      if (!obj.find("manifest") || !obj.find("manifest")->isObject())
        throw std::runtime_error("side table header missing manifest");
      out.header_entry_count = intField(&obj, "entry_count");
      out.header = obj;
      have_header = true;
      continue;
    }
    if (record_type != "application_lineage_side_table_entry")
      throw std::runtime_error("side table contains a non-entry record");
    if (stringField(&obj, "schema_version") !=
        phoenix::memetic::lineage_app::kSideTableEntrySchemaVersion)
      throw std::runtime_error("side table entry schema_version mismatch");
    if (!boolField(&obj, "research_only") || !boolField(&obj, "read_only"))
      throw std::runtime_error("side table entry must be research_only/read_only");
    if (stringField(&obj, "identity_source") != "lineage_identity")
      throw std::runtime_error("side table entry identity_source mismatch");
    if (boolField(&obj, "identity_derived_from_frame_label", true) ||
        boolField(&obj, "identity_derived_from_selection", true) ||
        boolField(&obj, "identity_derived_from_fidelity", true) ||
        boolField(&obj, "identity_derived_from_replica_trace_copy_evidence", true))
      throw std::runtime_error("side table entry violates identity separation");
    LineageSideTableEntry entry = sideEntryFromEvent(obj);
    if (!out.table.addEntry(entry)) ++duplicates;
  }
  if (!have_header) throw std::runtime_error("side table has no header");
  if (duplicates > 0)
    throw std::runtime_error("side table contains duplicate/empty event_id entries");
  out.table.seal();
  if (static_cast<long long>(out.table.size()) != out.header_entry_count)
    throw std::runtime_error("side table entry_count does not match header");
  return out;
}

struct EvidenceFile {
  std::vector<CarrierEvidenceRecord> records;
  long long parse_errors{0};
};

static EvidenceFile loadCarrierEvidence(const std::string& path) {
  EvidenceFile out;
  const auto lines = readLines(path);
  for (const auto& line : lines) {
    if (line.empty()) continue;
    Json obj;
    try {
      obj = Parser(line).parse();
    } catch (...) {
      ++out.parse_errors;
      continue;
    }
    if (!obj.isObject()) {
      ++out.parse_errors;
      continue;
    }
    const std::string record_type = stringField(&obj, "record_type");
    const std::string schema_version = stringField(&obj, "schema_version");
    const bool known_version =
        schema_version == phoenix::memetic::lineage_app::kCarrierEvidenceSchemaVersion ||
        schema_version == phoenix::memetic::lineage_app::kCarrierEvidenceSchemaVersionV2;
    if (record_type != "carrier_evidence" || !known_version) {
      ++out.parse_errors;
      continue;
    }
    out.records.push_back(carrierEvidenceFromJson(obj));
  }
  return out;
}

/* ----------------------------------------------------- application artifact scan */

struct ArtifactScanStats {
  bool available{false};
  std::string root;
  long long jsonl_files_scanned{0};
  long long files_with_frame_meme_set_artifacts{0};
  long long lines_scanned{0};
  long long artifact_lines{0};
  long long non_artifact_lines{0};
  long long parse_errors{0};
  long long hit_objects{0};
  long long lines_with_event_id{0};
  long long lines_with_parent_event_id{0};
  long long lines_with_carrier_id{0};
  long long lines_with_carrier_digest{0};
  long long lines_with_lineage_identity{0};
  long long lines_with_any_carrier_evidence_field{0};
  long long hits_with_event_id{0};
  long long hits_with_carrier_id{0};
  long long hits_with_lineage_or_carrier_fields{0};
  long long label_matches{0};
  std::vector<std::string> example_files;
};

static ArtifactScanStats scanApplicationArtifacts(
    const std::string& root, const std::unordered_set<std::string>& labels) {
  namespace fs = std::filesystem;
  ArtifactScanStats stats;
  stats.root = root;
  std::error_code ec;
  if (root.empty() || !fs::exists(root, ec)) {
    stats.available = false;
    return stats;
  }
  stats.available = true;
  for (const auto& ent :
       fs::recursive_directory_iterator(root, fs::directory_options::skip_permission_denied, ec)) {
    if (ec) break;
    std::error_code fec;
    if (!ent.is_regular_file(fec)) continue;
    if (ent.path().extension() != ".jsonl") continue;
    ++stats.jsonl_files_scanned;
    bool file_has_artifact = false;
    std::ifstream in(ent.path(), std::ios::binary);
    if (!in) continue;
    std::string line;
    while (std::getline(in, line)) {
      if (!line.empty() && line.back() == '\r') line.pop_back();
      if (line.empty()) continue;
      ++stats.lines_scanned;
      Json obj;
      try {
        obj = Parser(line).parse();
      } catch (...) {
        ++stats.parse_errors;
        continue;
      }
      if (!obj.isObject()) {
        ++stats.non_artifact_lines;
        continue;
      }
      const Json* hits = obj.find("hits");
      const Json* frameIndex = obj.find("frameIndex");
      if (!hits || !hits->isArray() || !frameIndex) {
        ++stats.non_artifact_lines;
        continue;
      }
      ++stats.artifact_lines;
      file_has_artifact = true;
      bool line_evidence = false;
      if (obj.find("event_id")) {
        ++stats.lines_with_event_id;
        line_evidence = true;
      }
      if (obj.find("parent_event_id")) {
        ++stats.lines_with_parent_event_id;
        line_evidence = true;
      }
      if (obj.find("carrier_id")) {
        ++stats.lines_with_carrier_id;
        line_evidence = true;
      }
      if (obj.find("carrier_digest")) {
        ++stats.lines_with_carrier_digest;
        line_evidence = true;
      }
      if (obj.find("lineage_identity")) {
        ++stats.lines_with_lineage_identity;
        line_evidence = true;
      }
      if (line_evidence) ++stats.lines_with_any_carrier_evidence_field;
      for (const auto& hit : hits->array) {
        if (!hit.isObject()) continue;
        ++stats.hit_objects;
        if (hit.find("event_id")) ++stats.hits_with_event_id;
        if (hit.find("carrier_id")) ++stats.hits_with_carrier_id;
        if (hit.find("lineage_identity") || hit.find("parent_event_id") ||
            hit.find("carrier_digest") ||
            hit.find("lineage_admitted"))
          ++stats.hits_with_lineage_or_carrier_fields;
        const Json* memeId = hit.find("memeId");
        if (memeId && memeId->isString() &&
            labels.find(memeId->scalar) != labels.end())
          ++stats.label_matches;
      }
    }
    if (file_has_artifact) {
      ++stats.files_with_frame_meme_set_artifacts;
      if (stats.example_files.size() < 3)
        stats.example_files.push_back(ent.path().string());
    }
  }
  return stats;
}

static Json artifactScanToJson(const ArtifactScanStats& s) {
  Json j = Json::makeObject();
  j.set("available", Json::makeBool(s.available));
  j.set("scan_root", Json::makeString(s.root));
  j.set("jsonl_files_scanned", Json::makeNumber(std::to_string(s.jsonl_files_scanned)));
  j.set("files_with_frame_meme_set_artifacts",
        Json::makeNumber(std::to_string(s.files_with_frame_meme_set_artifacts)));
  j.set("lines_scanned", Json::makeNumber(std::to_string(s.lines_scanned)));
  j.set("artifact_lines", Json::makeNumber(std::to_string(s.artifact_lines)));
  j.set("non_artifact_lines", Json::makeNumber(std::to_string(s.non_artifact_lines)));
  j.set("parse_errors", Json::makeNumber(std::to_string(s.parse_errors)));
  j.set("hit_objects", Json::makeNumber(std::to_string(s.hit_objects)));
  j.set("lines_with_event_id", Json::makeNumber(std::to_string(s.lines_with_event_id)));
  j.set("lines_with_parent_event_id",
        Json::makeNumber(std::to_string(s.lines_with_parent_event_id)));
  j.set("lines_with_carrier_id", Json::makeNumber(std::to_string(s.lines_with_carrier_id)));
  j.set("lines_with_carrier_digest",
        Json::makeNumber(std::to_string(s.lines_with_carrier_digest)));
  j.set("lines_with_lineage_identity",
        Json::makeNumber(std::to_string(s.lines_with_lineage_identity)));
  j.set("lines_with_any_carrier_evidence_field",
        Json::makeNumber(std::to_string(s.lines_with_any_carrier_evidence_field)));
  j.set("hits_with_event_id", Json::makeNumber(std::to_string(s.hits_with_event_id)));
  j.set("hits_with_carrier_id", Json::makeNumber(std::to_string(s.hits_with_carrier_id)));
  j.set("hits_with_lineage_or_carrier_fields",
        Json::makeNumber(std::to_string(s.hits_with_lineage_or_carrier_fields)));
  j.set("hits_whose_meme_id_equals_a_c13_frame_label",
        Json::makeNumber(std::to_string(s.label_matches)));
  j.set("example_files", makeStringArray(s.example_files));
  j.set("zero_application_carrier_evidence",
        Json::makeBool(s.lines_with_any_carrier_evidence_field == 0));
  return j;
}

/* --------------------------------------------------------- control runs */

static Json generatorControl() {
  FrameMemeSet parent;
  parent.frameIndex = 1601;
  parent.timeMs = 1601000;
  const std::vector<MemeHit> hits = {
      {"meme_p_c17_demo_a", 0.50, 0.90, "text", 0, 4, "c17-demo/1"},
      {"meme_p_c17_demo_b", 0.30, 0.80, "text", 4, 8, "c17-demo/1"},
      {"meme_p_c17_demo_c", 0.20, 0.70, "text", 8, 12, "c17-demo/1"},
  };
  parent.hits = hits;

  GeneratorOptions options;
  options.seed = 1601;
  options.mutationRate = 0.50;
  options.weightJitter = 0.25;
  options.confidenceJitter = 0.10;
  options.dropProbability = 0.10;
  options.maxHits = 0;
  const auto variants = generateMemeSetVariants(parent, 8, options);

  EntropyLedger ledger;
  ledger.addFrame(parent);
  for (const auto& variant : variants) ledger.addFrame(variant);
  const auto report = ledger.report();

  Json out = Json::makeObject();
  out.set("control_only", Json::makeBool(true));
  out.set("description", Json::makeString(
      "Pure app data-layer generator/entropy fixture; not a lineage event, not a "
      "behavior trace, not a production FrameMemeSet."));
  out.set("parent_frame_index", Json::makeNumber("1601"));
  out.set("parent_hit_count", Json::makeNumber("3"));
  out.set("variant_count", Json::makeNumber(std::to_string(variants.size())));
  out.set("seed", Json::makeNumber("1601"));
  out.set("drop_probability", Json::makeNumber("0.10"));
  out.set("mutation_rate", Json::makeNumber("0.50"));
  Json rows = Json::makeArray();
  for (std::size_t i = 0; i < variants.size(); ++i) {
    const auto& v = variants[i];
    Json row = Json::makeObject();
    row.set("variant_index", Json::makeNumber(std::to_string(i)));
    row.set("hit_count", Json::makeNumber(std::to_string(v.hits.size())));
    row.set("partition_of_unity",
            Json::makeNumber(numberString(v.partitionOfUnity())));
    row.set("inherits_frame_index",
            Json::makeBool(v.frameIndex == parent.frameIndex));
    row.set("inherits_time_ms", Json::makeBool(v.timeMs == parent.timeMs));
    row.set("lineage_event_id", Json::null());
    row.set("parent_event_id", Json::null());
    row.set("lineage_admitted", Json::makeBool(false));
    row.set("lineage_status",
            Json::makeString("generated_candidate_not_observed_copy"));
    row.set("selection_verdict", Json::makeString("NONE"));
    row.set("fidelity_replicator", Json::null());
    rows.array.push_back(std::move(row));
  }
  out.set("variants", std::move(rows));

  Json entropy = Json::makeObject();
  entropy.set("frame_count", Json::makeNumber(std::to_string(report.frameCount)));
  entropy.set("mean_meme_entropy_bits",
              Json::makeNumber(numberString(report.meanMemeEntropyBits)));
  entropy.set("mean_partition_of_unity",
              Json::makeNumber(numberString(report.meanPartitionOfUnity)));
  entropy.set("invalid_partition_frames",
              Json::makeNumber(std::to_string(report.invalidPartitionFrames)));
  entropy.set("h_meme_method", Json::makeString(report.hMemeMethod));
  out.set("entropy_ledger", std::move(entropy));

  Json findings = Json::makeObject();
  findings.set("lineage_fields_in_FrameMemeSet", Json::makeBool(false));
  findings.set("lineage_fields_in_GeneratorOptions", Json::makeBool(false));
  findings.set("generator_can_create_lineage_identity", Json::makeBool(false));
  findings.set("generator_can_create_selection_verdict", Json::makeBool(false));
  findings.set("entropy_is_not_selection_or_quality", Json::makeBool(true));
  findings.set("operation_is_lineage_blind", Json::makeBool(true));
  findings.set("generated_variants", Json::makeNumber(std::to_string(variants.size())));
  findings.set("generated_variants_with_lineage_event_id",
               Json::makeNumber("0"));
  findings.set("generated_variants_with_parent_event_id",
               Json::makeNumber("0"));
  findings.set("generated_variants_with_lineage_admitted_true",
               Json::makeNumber("0"));
  findings.set("generated_variants_joinable_to_side_table",
               Json::makeNumber("0"));
  out.set("findings", std::move(findings));
  return out;
}

static Json humanGateJson(const Json* manifest, long long human_verified_events) {
  const bool human_required =
      manifest ? boolField(manifest->find("human_verification"), "required") : false;
  const bool human_verified_manifest =
      manifest ? boolField(manifest->find("human_verification"), "verified") : false;
  Json gate = Json::makeObject();
  gate.set("manifest_human_verification_required", Json::makeBool(human_required));
  gate.set("manifest_human_verification_verified",
           Json::makeBool(human_verified_manifest));
  gate.set("human_verified_events",
           Json::makeNumber(std::to_string(human_verified_events)));
  gate.set("promotion_allowed_events", Json::makeNumber(std::to_string(
      (human_required && human_verified_manifest) ? human_verified_events : 0)));
  const bool any_eligible =
      human_required && human_verified_manifest && human_verified_events > 0;
  gate.set("note", Json::makeString(
      any_eligible
          ? (std::string("Promotion requires both manifest verification and "
                         "per-event human_verified; ") +
             std::to_string(human_verified_events) +
             " event(s) are eligible in this signed application side table. "
             "The side table/evidence seam still has no production promotion "
             "wiring, and production-observed joins remain 0.")
          : std::string("Promotion requires both manifest verification and "
                        "per-event human_verified; this research package has "
                        "neither, so no event is promotion-eligible. "
                        "The side table/evidence seam has no promotion wiring.")));
  return gate;
}

static Json appComponentsJson() {
  auto op = [](const std::string& name, bool lineage_aware,
               bool may_create_or_merge_identity, const std::string& finding) {
    Json j = Json::makeObject();
    j.set("component", Json::makeString(name));
    j.set("lineage_aware", Json::makeBool(lineage_aware));
    j.set("may_create_or_merge_lineage_identity",
          Json::makeBool(may_create_or_merge_identity));
    j.set("finding", Json::makeString(finding));
    return j;
  };
  Json ops = Json::makeArray();
  ops.array.push_back(op(
      "FrameMemeSet/MemeHit", false, false,
      "Unchanged. MemeHit carries memeId/weight/confidence/modality/span/extractorId; "
      "it has no event_id/parent_event_id/lineage_id/carrier evidence field and is "
      "not modified by C17."));
  ops.array.push_back(op(
      "ExtractorRegistry", false, false,
      "Unchanged. Registry identity is a versioned extractor id (producer "
      "provenance), not replicator lineage identity."));
  ops.array.push_back(op(
      "fuseMemeSets", false, false,
      "Unchanged. Union is keyed by canonical memeId+span; the label+generation "
      "control collapses distinct lineage events and it must never be a lineage join."));
  ops.array.push_back(op(
      "memetic_generator", false, false,
      "Unchanged. Generated sets inherit frameIndex/timeMs and mutation options; "
      "they emit no event/parent id and are not observed copies."));
  ops.array.push_back(op(
      "EntropyLedger", false, false,
      "Unchanged. Entropy accounts labels/masses; it is not selection, fidelity, "
      "identity, or quality."));
  ops.array.push_back(op(
      "replica_trace.hpp", false, false,
      "Copy-fidelity evidence: judgeCopy is a copy threshold and LineageState/"
      "lineageAdmitted is a local copy-evidence lineage instrument. It is a "
      "different construct from C13 recorded lineage identity and is not used as "
      "the C13 identity gate."));
  ops.array.push_back(op(
      "memetic_existence", false, false,
      "Unchanged. Presence/GNN/recall lab asks whether a meme is activated/present, "
      "not whether a recorded parent->carrier transmission event occurred."));
  ops.array.push_back(op(
      "application_lineage_side_table", true, false,
      "New research-only read-only side table keyed by event_id. It is a projection "
      "of C13 recorded lineage identity, separate from FrameMemeSet/MemeHit; it "
      "creates no identity and has no promotion or production wiring."));
  ops.array.push_back(op(
      "carrier_evidence_record", true, false,
      "New research-only explicit application-boundary evidence record. It joins "
      "only by event_id + carrier_id + artifact/record SHA-256 digests; labels, "
      "selection, fidelity and similarity are not join keys."));
  return ops;
}

static Json firstFuseGroupJson(
    const std::pair<long long, std::string>& key,
    const std::vector<const LineageSideTableEntry*>& members) {
  std::vector<FrameMemeSet> sets;
  std::vector<std::string> ids;
  std::vector<std::string> verdicts;
  std::vector<std::string> replicators;
  for (const LineageSideTableEntry* e : members) {
    MemeHit h;
    h.memeId = key.second;  // annotation label, opaque test id only
    h.weight = 1.0;
    h.confidence = 1.0;
    h.modality = "lineage_annotation";
    h.spanBegin = key.first;
    h.spanEnd = key.first;
    h.extractorId = "c13-lineage-annotation/1";
    FrameMemeSet s;
    s.frameIndex = static_cast<std::uint64_t>(key.first);
    s.hits.push_back(std::move(h));
    sets.push_back(std::move(s));
    ids.push_back(e->event_id);
    verdicts.push_back(e->selection_verdict);
    replicators.push_back(e->fidelity_known
                              ? (e->fidelity_replicator ? "true" : "false")
                              : "null");
  }
  const auto fused = fuseMemeSets(sets);
  Json out = Json::makeObject();
  out.set("control_only", Json::makeBool(true));
  out.set("annotation_id_not_kvm_resolvable", Json::makeBool(true));
  out.set("description", Json::makeString(
      "Demonstrates that fuseMemeSets merges the same annotation label+span and "
      "cannot represent distinct lineage events or their selection/fidelity."));
  out.set("generation", Json::makeNumber(std::to_string(key.first)));
  out.set("frame_label", Json::makeString(key.second));
  out.set("input_event_ids", makeStringArray(ids));
  out.set("input_selection_verdicts", makeStringArray(verdicts));
  out.set("input_fidelity_replicators", makeStringArray(replicators));
  out.set("input_frame_sets", Json::makeNumber(std::to_string(sets.size())));
  out.set("input_hits", Json::makeNumber(std::to_string(sets.size())));
  out.set("output_hits", Json::makeNumber(std::to_string(fused.hits.size())));
  out.set("output_identity_events", Json::makeNumber("0"));
  out.set("finding", Json::makeString(
      "label+span union collapsed distinct lineage events; identity must remain "
      "in the separate side table"));
  return out;
}

static Json fuseControlJson(const LineageSideTable& table) {
  std::map<std::pair<long long, std::string>,
           std::vector<const LineageSideTableEntry*>>
      groups;
  for (const auto& kv : table.entries()) {
    const auto& e = kv.second;
    for (const auto& label : e.frame_labels)
      groups[{e.generation, label}].push_back(&e);
  }
  long long multi_groups = 0;
  long long input_events = 0;
  long long output_hits = 0;
  Json first_group;
  bool have_first = false;
  for (const auto& kv : groups) {
    if (kv.second.size() < 2) continue;
    ++multi_groups;
    input_events += static_cast<long long>(kv.second.size());
    std::vector<FrameMemeSet> sets;
    for (std::size_t i = 0; i < kv.second.size(); ++i) {
      MemeHit h;
      h.memeId = kv.first.second;
      h.weight = 1.0;
      h.confidence = 1.0;
      h.modality = "lineage_annotation";
      h.spanBegin = kv.first.first;
      h.spanEnd = kv.first.first;
      h.extractorId = "c13-lineage-annotation/1";
      FrameMemeSet s;
      s.frameIndex = static_cast<std::uint64_t>(kv.first.first);
      s.hits.push_back(std::move(h));
      sets.push_back(std::move(s));
    }
    output_hits += static_cast<long long>(fuseMemeSets(sets).hits.size());
    if (!have_first) {
      first_group = firstFuseGroupJson(kv.first, kv.second);
      have_first = true;
    }
  }
  Json out = Json::makeObject();
  out.set("control_only", Json::makeBool(true));
  out.set("description", Json::makeString(
      "fuseMemeSets control over label+generation groups in the side table; "
      "fusion output is annotation only and is never a lineage identity."));
  Json aggregate = Json::makeObject();
  aggregate.set("label_generation_groups_with_multiple_events",
                Json::makeNumber(std::to_string(multi_groups)));
  aggregate.set("input_events_in_multi_event_groups",
                Json::makeNumber(std::to_string(input_events)));
  aggregate.set("fused_output_hits", Json::makeNumber(std::to_string(output_hits)));
  aggregate.set("events_collapsed_by_fusion",
                Json::makeNumber(std::to_string(input_events - output_hits)));
  aggregate.set("fused_output_identity_events", Json::makeNumber("0"));
  out.set("aggregate", std::move(aggregate));
  if (have_first) {
    out.set("first_multi_event_group", std::move(first_group));
  } else {
    Json none = Json::makeObject();
    none.set("finding", Json::makeString("no label+generation collision found"));
    out.set("first_multi_event_group", std::move(none));
  }
  return out;
}

/* ------------------------------------------------------------- build mode */

struct Config {
  std::string mode;
  std::string sidecar_path;
  std::string input_format{"auto"};
  std::string side_table_path;   // input for join/verify
  std::string side_table_out;    // output for build
  std::string evidence_path;
  std::string bundle_verification_path;
  std::string artifact_root;     // C20 merged artifact scan root
  std::string audit_path;
  std::string details_path;
  std::string generator_path;
  std::string app_artifacts_dir;
  std::string out_dir;
  std::size_t sample{5};
};

static Json buildHeaderJson(const Json& manifest,
                            const std::string& sidecar_path,
                            const std::string& sidecar_sha256,
                            std::uint64_t sidecar_bytes,
                            std::size_t entry_count,
                            long long human_verified_entries) {
  Json h = Json::makeObject();
  h.set("record_type",
        Json::makeString("application_lineage_side_table_header"));
  h.set("schema_version",
        Json::makeString(phoenix::memetic::lineage_app::kSideTableSchemaVersion));
  h.set("research_only", Json::makeBool(true));
  h.set("read_only", Json::makeBool(true));
  h.set("boundary", Json::makeString("application_data_layer_side_table"));
  h.set("key", Json::makeString("event_id"));
  h.set("entries_sorted_by", Json::makeString("event_id_asc"));
  h.set("identity_construct",
        Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  h.set("identity_source", Json::makeString("lineage_identity"));
  h.set("copy_evidence_construct",
        Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  h.set("replica_trace_copy_evidence_used_as_identity", Json::makeBool(false));
  h.set("application_carrier_evidence_location",
        Json::makeString("separate carrier-evidence records"));
  h.set("application_carrier_evidence_embedded", Json::makeBool(false));
  h.set("entry_count", Json::makeNumber(std::to_string(entry_count)));
  h.set("human_verified_entries",
        Json::makeNumber(std::to_string(human_verified_entries)));
  Json src = Json::makeObject();
  src.set("path", Json::makeString(sidecar_path));
  src.set("sha256", Json::makeString(sidecar_sha256));
  src.set("bytes", Json::makeNumber(std::to_string(sidecar_bytes)));
  h.set("source_sidecar", std::move(src));
  h.set("manifest", manifest);
  h.set("created_by", Json::makeString(
      "C17 research prototype tools/meme_lineage_application_side_table.cpp; "
      "not production wiring"));
  return h;
}

static int runBuild(const Config& cfg) {
  Sidecar sc = loadSidecar(cfg.sidecar_path, cfg.input_format);
  Validation val = validateSidecar(sc);
  if (!val.ok()) {
    Json out = Json::makeObject();
    out.set("ok", Json::makeBool(false));
    out.set("errors", makeStringArray(val.errors));
    std::string text;
    dumpJson(out, text);
    std::cout << text << "\n";
    return 2;
  }

  const Json* root = &sc.root;
  const Json* manifest = root->find("manifest");
  const Json* events = root->find("events");
  if (!manifest || !events || !events->isArray()) {
    std::cerr << "sidecar missing manifest/events\n";
    return 2;
  }

  std::vector<const Json*> sorted_events;
  sorted_events.reserve(events->array.size());
  LineageSideTable table;
  std::set<std::string> seen_ids;
  long long duplicate_event_ids = 0;
  for (const auto& ev : events->array) {
    const LineageSideTableEntry entry = sideEntryFromEvent(ev);
    const bool added = table.addEntry(entry);
    if (!seen_ids.insert(entry.event_id).second) ++duplicate_event_ids;
    else if (!added) ++duplicate_event_ids;
    sorted_events.push_back(&ev);
  }
  table.seal();
  std::sort(sorted_events.begin(), sorted_events.end(),
            [](const Json* a, const Json* b) {
              return stringField(a, "event_id") < stringField(b, "event_id");
            });

  long long total = 0, origin = 0, candidate = 0, continuation = 0;
  long long identity_copies = 0, fidelity_true = 0, fidelity_false = 0;
  long long fidelity_unknown = 0, keep_only_copies = 0;
  long long keep_candidate = 0, keep_continuation = 0;
  long long human_verified = 0, selection_separate_false = 0;
  long long entries_with_labels = 0, entries_with_variant_evidence = 0;
  long long entries_with_bundle_hash = 0;
  std::map<std::string, long long> verdicts;
  std::map<std::string, long long> low_fidelity_verdicts;
  std::map<std::string, long long> unknown_fidelity_verdicts;
  std::map<std::string, long long> labels;
  std::map<std::pair<long long, std::string>, long long> label_generation_groups;
  std::set<std::string> carrier_ids;
  std::set<std::string> bundle_hashes;
  std::unordered_set<std::string> label_set;

  for (const auto& kv : table.entries()) {
    const auto& e = kv.second;
    ++total;
    verdicts[e.selection_verdict]++;
    for (const auto& label : e.frame_labels) ++labels[label];
    for (const auto& label : e.frame_labels) {
      ++label_generation_groups[{e.generation, label}];
      label_set.insert(label);
    }
    if (!e.frame_labels.empty()) ++entries_with_labels;
    if (e.variant_evidence_count > 0) ++entries_with_variant_evidence;
    if (!e.recorded_carrier_bundle_hash.empty()) {
      ++entries_with_bundle_hash;
      bundle_hashes.insert(e.recorded_carrier_bundle_hash);
    }
    if (!e.carrier_id.empty()) carrier_ids.insert(e.carrier_id);
    if (e.human_verified) ++human_verified;
    if (!e.selection_separate_from_identity) ++selection_separate_false;
    if (e.lineage_basis == "origin") ++origin;
    if (e.lineage_basis == "recorded_candidate_edge") ++candidate;
    if (e.lineage_basis == "lineage_continuation") ++continuation;
    if (e.lineage_basis == "origin" || !e.lineage_admitted) continue;
    ++identity_copies;
    if (e.fidelity_known && e.fidelity_replicator) {
      ++fidelity_true;
    } else if (e.fidelity_known) {
      ++fidelity_false;
      low_fidelity_verdicts[e.selection_verdict]++;
    } else {
      ++fidelity_unknown;
      unknown_fidelity_verdicts[e.selection_verdict]++;
    }
    if (e.lineage_basis == "recorded_candidate_edge" &&
        e.selection_verdict == "KEEP")
      ++keep_candidate;
    if (e.lineage_basis == "lineage_continuation") ++keep_continuation;
  }
  keep_only_copies = keep_candidate + keep_continuation;

  std::size_t multi_groups = 0, multi_events = 0, max_group = 0;
  for (const auto& kv : label_generation_groups) {
    if (kv.second > 1) {
      ++multi_groups;
      multi_events += static_cast<std::size_t>(kv.second);
    }
    max_group = std::max(max_group, static_cast<std::size_t>(kv.second));
  }

  long long lookup_failures = 0;
  for (const auto& kv : table.entries()) {
    if (!table.find(kv.first)) ++lookup_failures;
  }

  const bool selection_used_as_identity =
      boolField(manifest, "selection_used_as_identity", true);

  const std::string sidecar_bytes_text = readFile(cfg.sidecar_path);
  const std::string sidecar_sha = sha256Hex(sidecar_bytes_text);

  const Json header = buildHeaderJson(
      *manifest, cfg.sidecar_path, sidecar_sha,
      static_cast<std::uint64_t>(sidecar_bytes_text.size()), table.size(),
      human_verified);

  // Persist the read-only side table first so the audit can record its hash.
  bool side_table_written = false;
  std::string side_table_sha;
  std::uint64_t side_table_bytes = 0;
  if (!cfg.side_table_out.empty()) {
    std::string text;
    dumpJson(header, text);
    text.push_back('\n');
    for (const Json* ev : sorted_events) {
      Json entry = entryJsonFromC13Event(*ev);
      dumpJson(entry, text);
      text.push_back('\n');
    }
    writeTextFile(cfg.side_table_out, text);
    side_table_sha = sha256Hex(text);
    side_table_bytes = static_cast<std::uint64_t>(text.size());
    side_table_written = true;
  }

  Json out = Json::makeObject();
  out.set("schema_version",
          Json::makeString("meme-lineage-application-merged-build-audit/c20"));
  out.set("research_only", Json::makeBool(true));
  out.set("read_only", Json::makeBool(true));

  Json source = Json::makeObject();
  source.set("sidecar", Json::makeString(cfg.sidecar_path));
  source.set("sidecar_sha256", Json::makeString(sidecar_sha));
  source.set("sidecar_bytes",
             Json::makeNumber(std::to_string(sidecar_bytes_text.size())));
  source.set("input_format", Json::makeString(val.ok() ? "validated" : "invalid"));
  source.set("admission_policy",
             Json::makeString(stringField(manifest, "admission_policy")));
  source.set("lineage_id", Json::makeString(stringField(manifest, "lineage_id")));
  source.set("replicator_id",
             Json::makeString(stringField(manifest, "replicator_id")));
  out.set("source", std::move(source));

  Json contract = Json::makeObject();
  contract.set("lineage_identity_primary", Json::makeBool(true));
  contract.set("identity_source", Json::makeString("lineage_identity"));
  contract.set("identity_construct",
               Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  contract.set("copy_evidence_construct",
               Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  contract.set("selection_separate_from_identity", Json::makeBool(true));
  contract.set("variant_evidence_separate", Json::makeBool(true));
  contract.set("fidelity_evidence_separate", Json::makeBool(true));
  contract.set("frame_labels_annotation_only", Json::makeBool(true));
  contract.set("identity_derived_from_frame_label", Json::makeBool(false));
  contract.set("identity_derived_from_selection", Json::makeBool(false));
  contract.set("identity_derived_from_fidelity", Json::makeBool(false));
  contract.set("identity_derived_from_replica_trace_copy_evidence",
               Json::makeBool(false));
  contract.set("replica_trace_copy_evidence_used_as_identity",
               Json::makeBool(false));
  contract.set("selection_used_as_identity",
               Json::makeBool(selection_used_as_identity));
  contract.set("human_verification_gate", Json::makeBool(true));
  contract.set("side_table_read_only", Json::makeBool(true));
  contract.set("lineage_fields_in_MemeHit", Json::makeBool(false));
  contract.set("production_wiring", Json::makeBool(false));
  contract.set("carrier_evidence_separate_from_lineage_identity",
               Json::makeBool(true));
  contract.set("events_with_selection_marked_separate",
               Json::makeNumber(std::to_string(total - selection_separate_false)));
  out.set("contract", std::move(contract));

  Json counts = Json::makeObject();
  counts.set("total_events", Json::makeNumber(std::to_string(total)));
  counts.set("origin_events", Json::makeNumber(std::to_string(origin)));
  counts.set("candidate_events", Json::makeNumber(std::to_string(candidate)));
  counts.set("continuation_events", Json::makeNumber(std::to_string(continuation)));
  counts.set("identity_admitted_copy_events",
             Json::makeNumber(std::to_string(identity_copies)));
  counts.set("identity_admitted_events_including_origin",
             Json::makeNumber(std::to_string(identity_copies + origin)));
  counts.set("human_verified_events", Json::makeNumber(std::to_string(human_verified)));
  out.set("event_counts", std::move(counts));

  Json vv = Json::makeObject();
  for (const auto& kv : verdicts)
    vv.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  out.set("selection_verdicts", std::move(vv));

  Json fid = Json::makeObject();
  fid.set("identity_copies_with_fidelity_replicator_true",
          Json::makeNumber(std::to_string(fidelity_true)));
  fid.set("identity_copies_with_fidelity_replicator_false",
          Json::makeNumber(std::to_string(fidelity_false)));
  fid.set("identity_copies_with_fidelity_unknown",
          Json::makeNumber(std::to_string(fidelity_unknown)));
  fid.set("fidelity_gate_would_exclude_identity_copies",
          Json::makeNumber(std::to_string(fidelity_false + fidelity_unknown)));
  Json lowv = Json::makeObject();
  for (const auto& kv : low_fidelity_verdicts)
    lowv.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  fid.set("excluded_identity_copies_by_selection_verdict", std::move(lowv));
  Json unkv = Json::makeObject();
  for (const auto& kv : unknown_fidelity_verdicts)
    unkv.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  fid.set("unknown_fidelity_identity_copies_by_selection_verdict", std::move(unkv));
  fid.set("comparison_note", Json::makeString(
      "replica_trace.hpp lineageAdmitted/lineageObserve increments only on "
      "judgeCopy.replicator; C13 identity admission uses recorded lineage ancestry. "
      "These are different gates, so judgeCopy must not be used as identity."));
  out.set("fidelity_gate_comparison", std::move(fid));

  Json keep = Json::makeObject();
  keep.set("identity_copies", Json::makeNumber(std::to_string(identity_copies)));
  keep.set("keep_only_copies", Json::makeNumber(std::to_string(keep_only_copies)));
  keep.set("selection_gate_would_exclude_identity_copies",
           Json::makeNumber(std::to_string(identity_copies - keep_only_copies)));
  keep.set("keep_candidate_copies", Json::makeNumber(std::to_string(keep_candidate)));
  keep.set("keep_continuation_events",
           Json::makeNumber(std::to_string(keep_continuation)));
  keep.set("comparison_note", Json::makeString(
      "KEEP-only is a selection comparison (KEEP candidate edges + continuation "
      "edges), not the primary identity view."));
  out.set("selection_gate_comparison", std::move(keep));

  Json label_counts = Json::makeObject();
  label_counts.set("unique_frame_labels",
                   Json::makeNumber(std::to_string(labels.size())));
  label_counts.set("label_generation_groups",
                   Json::makeNumber(std::to_string(label_generation_groups.size())));
  label_counts.set("label_generation_groups_with_multiple_events",
                   Json::makeNumber(std::to_string(multi_groups)));
  label_counts.set("events_in_multiple_event_groups",
                   Json::makeNumber(std::to_string(multi_events)));
  label_counts.set("max_events_in_label_generation_group",
                   Json::makeNumber(std::to_string(max_group)));
  label_counts.set("frame_labels_used_as_identity", Json::makeBool(false));
  label_counts.set("frame_labels_are_annotation_only", Json::makeBool(true));
  Json top_labels = Json::makeArray();
  for (const auto& kv : labels) {
    Json row = Json::makeObject();
    row.set("frame_label", Json::makeString(kv.first));
    row.set("event_count", Json::makeNumber(std::to_string(kv.second)));
    top_labels.array.push_back(std::move(row));
  }
  label_counts.set("labels", std::move(top_labels));
  out.set("frame_label_accounting", std::move(label_counts));

  out.set("fuse_meme_sets_control", fuseControlJson(table));

  Json gen = generatorControl();
  out.set("memetic_generator_control", gen);
  if (!cfg.generator_path.empty()) {
    std::string text;
    dumpJson(gen, text);
    text.push_back('\n');
    writeTextFile(cfg.generator_path, text);
  }

  out.set("app_data_layer_components", appComponentsJson());

  Json st = Json::makeObject();
  st.set("schema_version",
         Json::makeString(phoenix::memetic::lineage_app::kSideTableSchemaVersion));
  st.set("boundary", Json::makeString("application_data_layer_side_table"));
  st.set("key", Json::makeString("event_id"));
  st.set("entries_sorted_by", Json::makeString("event_id_asc"));
  st.set("entry_count", Json::makeNumber(std::to_string(table.size())));
  st.set("identity_construct",
         Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  st.set("identity_source", Json::makeString("lineage_identity"));
  st.set("copy_evidence_construct",
         Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  st.set("replica_trace_copy_evidence_used_as_identity", Json::makeBool(false));
  st.set("read_only", Json::makeBool(true));
  st.set("production_wired", Json::makeBool(false));
  st.set("meme_hit_modified", Json::makeBool(false));
  st.set("duplicate_event_ids_rejected",
         Json::makeNumber(std::to_string(duplicate_event_ids)));
  st.set("lookup_self_check_failures",
         Json::makeNumber(std::to_string(lookup_failures)));
  st.set("entries_with_lineage_basis",
         Json::makeNumber(std::to_string(total)));
  st.set("entries_with_frame_labels",
         Json::makeNumber(std::to_string(entries_with_labels)));
  st.set("entries_with_variant_evidence",
         Json::makeNumber(std::to_string(entries_with_variant_evidence)));
  st.set("entries_with_recorded_carrier_bundle_hash",
         Json::makeNumber(std::to_string(entries_with_bundle_hash)));
  st.set("unique_recorded_carrier_bundle_hashes",
         Json::makeNumber(std::to_string(bundle_hashes.size())));
  st.set("unique_carrier_ids", Json::makeNumber(std::to_string(carrier_ids.size())));
  st.set("human_verified_entries",
         Json::makeNumber(std::to_string(human_verified)));
  st.set("application_carrier_evidence_embedded", Json::makeNumber("0"));
  st.set("carrier_evidence_separate_records_required", Json::makeBool(true));
  st.set("application_carrier_evidence_in_entries",
         Json::makeNumber("0"));
  st.set("recorded_carrier_bundle_hash_is_lineage_provenance_not_application_evidence",
         Json::makeBool(true));
  st.set("file_written", Json::makeBool(side_table_written));
  if (side_table_written) {
    st.set("path", Json::makeString(cfg.side_table_out));
    st.set("sha256", Json::makeString(side_table_sha));
    st.set("bytes", Json::makeNumber(std::to_string(side_table_bytes)));
  }
  out.set("side_table", std::move(st));

  ArtifactScanStats scan = scanApplicationArtifacts(cfg.app_artifacts_dir, label_set);
  out.set("real_application_artifacts", artifactScanToJson(scan));

  out.set("human_verification_gate", humanGateJson(manifest, human_verified));

  Json samples = Json::makeArray();
  std::size_t sample_count = 0;
  for (const auto& kv : table.entries()) {
    if (sample_count >= cfg.sample) break;
    samples.array.push_back(entrySummaryJson(kv.second));
    ++sample_count;
  }
  out.set("sample_entries", std::move(samples));
  out.set("ok", Json::makeBool(true));

  std::string text;
  dumpJson(out, text);
  text.push_back('\n');
  if (!cfg.audit_path.empty()) {
    writeTextFile(cfg.audit_path, text);
  } else {
    std::cout << text;
  }
  std::cout << "{\"ok\":true,\"mode\":\"build\",\"events\":" << total
            << ",\"identity_copies\":" << identity_copies
            << ",\"fidelity_gate_loss\":" << (fidelity_false + fidelity_unknown)
            << ",\"selection_gate_loss\":" << (identity_copies - keep_only_copies)
            << ",\"frame_labels\":" << labels.size()
            << ",\"artifacts_scanned\":" << scan.artifact_lines
            << ",\"artifact_evidence_fields\":"
            << scan.lines_with_any_carrier_evidence_field
            << ",\"side_table_entries\":" << table.size()
            << ",\"audit\":\"" << cfg.audit_path << "\"}\n";
  return 0;
}

/* -------------------------------------------------------------- join mode */

static bool extractArtifactLine(const std::string& content,
                                std::uint64_t line_index,
                                std::string& out_line) {
  std::size_t start = 0;
  std::uint64_t idx = 0;
  while (start <= content.size()) {
    std::size_t end = content.find('\n', start);
    if (end == std::string::npos) end = content.size();
    std::size_t len = end - start;
    if (len > 0 && content[start + len - 1] == '\r') --len;
    if (idx == line_index) {
      out_line = content.substr(start, len);
      return true;
    }
    if (end == content.size()) break;
    start = end + 1;
    ++idx;
  }
  return false;
}

static std::size_t countLines(const std::string& content) {
  if (content.empty()) return 0;
  std::size_t n = 1;
  for (const char c : content) {
    if (c == '\n') ++n;
  }
  if (!content.empty() && content.back() == '\n') --n;
  return n;
}

static std::string lineAt(const std::string& content, std::uint64_t line_index) {
  std::string line;
  if (!extractArtifactLine(content, line_index, line)) return std::string();
  return line;
}

/* --------------------------------------------------------- C18 binding */

static bool jsonEqualValue(const Json& a, const Json& b) {
  if (a.type != b.type) return false;
  switch (a.type) {
    case Json::Type::Null:
      return true;
    case Json::Type::Bool:
      return a.boolean == b.boolean;
    case Json::Type::Number:
      return a.scalar == b.scalar;
    case Json::Type::String:
      return a.scalar == b.scalar;
    case Json::Type::Array: {
      if (a.array.size() != b.array.size()) return false;
      for (std::size_t i = 0; i < a.array.size(); ++i)
        if (!jsonEqualValue(a.array[i], b.array[i])) return false;
      return true;
    }
    case Json::Type::Object: {
      if (a.object.size() != b.object.size()) return false;
      for (const auto& kv : a.object) {
        const Json* other = b.find(kv.first);
        if (!other || !jsonEqualValue(kv.second, *other)) return false;
      }
      return true;
    }
  }
  return false;
}

static bool strictTrue(const Json* obj, const std::string& key) {
  const Json* v = obj ? obj->find(key) : nullptr;
  return v && v->isBool() && v->boolean;
}

static bool strictFalse(const Json* obj, const std::string& key) {
  const Json* v = obj ? obj->find(key) : nullptr;
  return v && v->isBool() && !v->boolean;
}

struct ProducerBindingResult {
  std::vector<std::pair<std::string, bool>> checks;
  std::vector<std::string> failed;
  void add(const std::string& name, bool ok) {
    checks.emplace_back(name, ok);
    if (!ok) failed.push_back(name);
  }
  bool allPassed() const {
    if (checks.empty()) return false;
    for (const auto& c : checks)
      if (!c.second) return false;
    return true;
  }
  Json toJson() const {
    Json out = Json::makeObject();
    out.set("all_checks_passed", Json::makeBool(allPassed()));
    Json checks_json = Json::makeObject();
    for (const auto& c : checks)
      checks_json.set(c.first, Json::makeBool(c.second));
    out.set("checks", std::move(checks_json));
    out.set("failed_checks", makeStringArray(failed));
    return out;
  }
};

/* Verify the C18 research-producer artifact binding against the read-only
   side-table entry. Only an exact mirror plus the recorded C13 carrier-bundle
   hash can pass. The optional bundle_row is the producer's own git
   reconstruction report; if it is absent the binding is not "full verified". */
static ProducerBindingResult verifyProducerBinding(
    const Json& artifact, const LineageSideTableEntry& entry,
    const Json* bundle_row) {
  ProducerBindingResult out;
  out.add("artifact_event_id_matches",
          stringField(&artifact, "event_id") == entry.event_id);
  out.add("artifact_parent_event_id_matches",
          stringField(&artifact, "parent_event_id") == entry.parent_event_id);
  out.add("artifact_carrier_id_matches",
          stringField(&artifact, "carrier_id") == entry.carrier_id);

  const Json* li = artifact.find("lineage_identity");
  const bool mirror_ok =
      li && li->isObject() &&
      stringField(li, "basis") == entry.lineage_basis &&
      boolField(li, "admitted", !entry.lineage_admitted) ==
          entry.lineage_admitted &&
      stringArrayField(li, "chain_event_ids") == entry.chain_event_ids;
  out.add("artifact_lineage_identity_mirrors_side_table", mirror_ok);

  const std::string expected_bundle = entry.recorded_carrier_bundle_hash;
  out.add("artifact_carrier_digest_matches_recorded_bundle",
          stringField(&artifact, "carrier_digest") == expected_bundle);
  out.add("artifact_carrier_digest_algorithm_correct",
          stringField(&artifact, "carrier_digest_algorithm") == "sha256");
  out.add("artifact_carrier_digest_subject_correct",
          stringField(&artifact, "carrier_digest_subject") ==
              phoenix::memetic::lineage_app::kBundleDigestSubject);
  out.add("artifact_identity_construct_correct",
          stringField(&artifact, "lineage_identity_construct") ==
              phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct);
  out.add("artifact_identity_source_is_lineage_identity",
          stringField(&artifact, "lineage_identity_source") ==
              "lineage_identity");
  out.add("artifact_identity_is_mirror_only",
          strictTrue(&artifact, "lineage_identity_mirror_only") &&
              strictFalse(&artifact,
                          "lineage_identity_derived_from_this_artifact"));
  out.add("artifact_identity_not_from_label_selection_fidelity_replica",
          strictFalse(&artifact, "lineage_identity_derived_from_frame_label") &&
              strictFalse(&artifact, "lineage_identity_derived_from_selection") &&
              strictFalse(&artifact, "lineage_identity_derived_from_fidelity") &&
              strictFalse(
                  &artifact,
                  "lineage_identity_derived_from_replica_trace_copy_evidence") &&
              strictFalse(&artifact,
                          "replica_trace_copy_evidence_used_as_identity") &&
              stringField(&artifact,
                          "replica_trace_copy_evidence_construct") ==
                  phoenix::memetic::lineage_app::
                      kReplicaTraceCopyEvidenceConstruct);

  const Json* lb = artifact.find("lineage_binding");
  out.add("artifact_binding_construct_correct",
          stringField(&artifact, "lineage_binding_construct") ==
                  phoenix::memetic::lineage_app::kLineageBindingConstruct &&
              strictTrue(&artifact, "lineage_binding_research_only"));
  out.add("artifact_binding_mode_mirror_of_c17_side_table",
          stringField(&artifact, "lineage_binding_mode") ==
              "mirror_of_c17_side_table");
  out.add("artifact_binding_new_artifact_only",
          lb && lb->isObject() &&
              stringField(lb, "artifact_kind") ==
                  phoenix::memetic::lineage_app::kProducerEvidenceKind &&
              strictTrue(lb, "new_artifact_only") &&
              strictFalse(lb, "retroactive_injection"));
  out.add("artifact_lineage_blind_flags",
          strictTrue(&artifact, "frame_labels_are_annotation_only") &&
              strictTrue(&artifact, "hits_lineage_blind") &&
              strictTrue(&artifact, "carrier_evidence_is_not_lineage_identity") &&
              strictTrue(
                  &artifact,
                  "meme_ids_are_c13_annotation_labels_not_kvmstore_verified"));

  long long bad_hits = 0;
  const Json* hits = artifact.find("hits");
  if (!hits || !hits->isArray()) {
    bad_hits = 1;
  } else {
    for (const auto& hit : hits->array) {
      if (!hit.isObject()) {
        ++bad_hits;
        continue;
      }
      if (hit.find("event_id") || hit.find("parent_event_id") ||
          hit.find("carrier_id") || hit.find("carrier_digest") ||
          hit.find("lineage_identity") || hit.find("lineage_admitted")) {
        ++bad_hits;
      }
    }
  }
  out.add("artifact_hits_have_no_lineage_fields",
          hits && hits->isArray() && bad_hits == 0);

  const Json* cb = artifact.find("carrier_bundle");
  out.add("artifact_carrier_bundle_hash_matches_recorded",
          cb && cb->isObject() &&
              stringField(cb, "sha256") == expected_bundle);
  out.add("artifact_carrier_bundle_claims_git_verification",
          cb && strictTrue(cb, "hash_verified_from_git"));

  bool reverified = false;
  if (bundle_row && cb) {
    const Json* row_files = bundle_row->find("files");
    const Json* cb_files = cb->find("files");
    reverified =
        stringField(bundle_row, "event_id") == entry.event_id &&
        stringField(bundle_row, "carrier_id") == entry.carrier_id &&
        stringField(bundle_row, "recorded_carrier_bundle_hash") ==
            expected_bundle &&
        stringField(bundle_row, "reconstructed_carrier_bundle_hash") ==
            expected_bundle &&
        strictTrue(bundle_row, "hash_verified") && row_files && cb_files &&
        jsonEqualValue(*row_files, *cb_files) &&
        intField(bundle_row, "bundle_bytes") == intField(cb, "bytes") &&
        stringField(cb, "sha256") == expected_bundle;
  }
  out.add("artifact_carrier_bundle_reverified_from_git", reverified);
  return out;
}

struct BundleVerificationFile {
  bool available{false};
  bool all_hashes_verified{false};
  long long records{0};
  std::string path;
  std::string sha256;
  std::map<std::string, Json> rows;
};

static BundleVerificationFile loadBundleVerificationFile(
    const std::string& path) {
  BundleVerificationFile out;
  out.path = path;
  const std::string content = readFile(path);
  out.available = true;
  out.sha256 = sha256Hex(content);
  const Json root = Parser(content).parse();
  out.all_hashes_verified = strictTrue(&root, "all_hashes_verified");
  const Json* rows = root.find("verifications");
  if (rows && rows->isArray()) {
    for (const auto& row : rows->array) {
      if (!row.isObject()) continue;
      const std::string event_id = stringField(&row, "event_id");
      if (!event_id.empty()) out.rows[event_id] = row;
      ++out.records;
    }
  }
  return out;
}

static int runJoin(const Config& cfg) {
  if (cfg.side_table_path.empty() || cfg.evidence_path.empty()) {
    std::cerr << "join requires --side-table and --carrier-evidence\n";
    return 1;
  }
  LoadedSideTable loaded = loadSideTable(cfg.side_table_path);
  const LineageSideTable& table = loaded.table;
  const EvidenceFile evidence_file = loadCarrierEvidence(cfg.evidence_path);
  const std::string side_table_sha = sha256Hex(readFile(cfg.side_table_path));

  BundleVerificationFile bundle_verification;
  if (!cfg.bundle_verification_path.empty()) {
    bundle_verification = loadBundleVerificationFile(cfg.bundle_verification_path);
  }

  namespace fs = std::filesystem;
  const fs::path evidence_fs_path(cfg.evidence_path);
  std::map<std::string, long long> status_counts;
  std::map<std::string, long long> schema_counts;
  long long joined = 0, joined_producer = 0, joined_fixture = 0;
  long long joined_observed = 0;
  long long supplied_producer = 0, supplied_fixture = 0, supplied_observed = 0;
  long long binding_verified = 0, full_verified = 0;
  long long full_verified_producer = 0, full_verified_observed = 0;
  long long joined_but_binding_failed = 0;
  long long producer_binding_parse_errors = 0;
  long long artifact_read_errors = 0;
  std::map<std::string, std::string> file_cache;
  std::set<std::pair<std::string, std::uint64_t>> referenced_pairs;
  Json details = Json::makeArray();

  for (const auto& ev : evidence_file.records) {
    schema_counts[ev.schema_version]++;
    if (ev.evidence_kind == phoenix::memetic::lineage_app::kProducerEvidenceKind)
      ++supplied_producer;
    if (ev.fixture_only) ++supplied_fixture;
    if (ev.isObservedApplicationEvidence()) ++supplied_observed;

    std::string artifact_path;
    if (ev.artifact_ref_resolution == "absolute")
      artifact_path = ev.artifact_ref;
    else
      artifact_path = (evidence_fs_path.parent_path() / ev.artifact_ref).string();

    CarrierJoinResult result;
    std::string actual_carrier_digest;
    std::string actual_file_digest;
    std::string record_line;
    Json artifact_json = Json::null();
    bool artifact_parsed = false;
    const bool producer_kind =
        ev.evidence_kind == phoenix::memetic::lineage_app::kProducerEvidenceKind;
    auto cache_it = file_cache.find(artifact_path);
    if (cache_it == file_cache.end()) {
      try {
        const std::string content = readFile(artifact_path);
        file_cache.emplace(artifact_path, content);
        cache_it = file_cache.find(artifact_path);
      } catch (...) {
        ++artifact_read_errors;
        result = carrierJoinFailure(
            CarrierJoinStatus::ArtifactReadError,
            "cannot read artifact file: " + artifact_path, ev.fixture_only,
            ev.isObservedApplicationEvidence(), producer_kind);
      }
    }
    if (!result.detail.empty()) {
      // Artifact read failed above.
    } else if (cache_it == file_cache.end()) {
      ++artifact_read_errors;
      result = carrierJoinFailure(
          CarrierJoinStatus::ArtifactReadError, "artifact file cache miss",
          ev.fixture_only, ev.isObservedApplicationEvidence(), producer_kind);
    } else {
      const std::string& content = cache_it->second;
      actual_file_digest = sha256Hex(content);
      if (!extractArtifactLine(content, ev.line_index, record_line)) {
        result = carrierJoinFailure(
            CarrierJoinStatus::ArtifactRecordMissing,
            "artifact line_index does not exist", ev.fixture_only,
            ev.isObservedApplicationEvidence(), producer_kind);
      } else {
        actual_carrier_digest = sha256Hex(record_line);
        result = joinCarrierEvidence(table, ev, actual_carrier_digest,
                                     actual_file_digest);
        if (result.status == CarrierJoinStatus::Joined && producer_kind) {
          try {
            artifact_json = Parser(record_line).parse();
            artifact_parsed = artifact_json.isObject();
          } catch (...) {
            artifact_parsed = false;
          }
          if (!artifact_parsed) ++producer_binding_parse_errors;
        }
      }
    }

    status_counts[result.status_name]++;
    bool binding_verified_this = false;
    bool full_verified_this = false;
    ProducerBindingResult binding;
    if (result.status == CarrierJoinStatus::Joined) {
      ++joined;
      if (result.fixture_only) ++joined_fixture;
      if (result.observed_in_application) ++joined_observed;
      if (result.research_producer_artifact) ++joined_producer;
      if (result.research_producer_artifact) {
        const LineageSideTableEntry* entry = table.find(ev.event_id);
        if (entry && artifact_parsed) {
          const Json* row = nullptr;
          auto it = bundle_verification.rows.find(ev.event_id);
          if (bundle_verification.available &&
              it != bundle_verification.rows.end())
            row = &it->second;
          binding = verifyProducerBinding(artifact_json, *entry, row);
          binding_verified_this = binding.allPassed();
          if (binding_verified_this) {
            ++binding_verified;
            ++full_verified;
            ++full_verified_producer;
            full_verified_this = true;
          } else {
            ++joined_but_binding_failed;
          }
        } else {
          ++joined_but_binding_failed;
        }
      } else if (result.observed_in_application) {
        ++full_verified;
        ++full_verified_observed;
        full_verified_this = true;
      }
    }

    Json detail = Json::makeObject();
    detail.set("evidence_id", Json::makeString(ev.evidence_id));
    detail.set("schema_version", Json::makeString(ev.schema_version));
    detail.set("event_id", Json::makeString(ev.event_id));
    detail.set("carrier_id", Json::makeString(ev.carrier_id));
    detail.set("evidence_kind", Json::makeString(ev.evidence_kind));
    detail.set("observed_in_application",
               Json::makeBool(ev.observed_in_application));
    detail.set("fixture_only", Json::makeBool(ev.fixture_only));
    detail.set("research_producer_artifact", Json::makeBool(producer_kind));
    detail.set("artifact_ref", Json::makeString(ev.artifact_ref));
    detail.set("line_index", Json::makeNumber(std::to_string(ev.line_index)));
    detail.set("status", Json::makeString(result.status_name));
    detail.set("verified", Json::makeBool(result.verified));
    detail.set("binding_verified", Json::makeBool(binding_verified_this));
    detail.set("full_verified", Json::makeBool(full_verified_this));
    detail.set("detail", Json::makeString(result.detail));
    if (result.status == CarrierJoinStatus::Joined)
      detail.set("lineage_identity_joined_by",
                 Json::makeString("event_id + carrier_id + record/file sha256"));
    else
      detail.set("lineage_identity_joined_by", Json::null());
    detail.set("label_used_for_join", Json::makeBool(false));
    detail.set("selection_used_for_join", Json::makeBool(false));
    if (producer_kind) {
      detail.set("binding",
                 artifact_parsed ? binding.toJson() : Json::null());
    } else {
      detail.set("binding", Json::null());
    }
    details.array.push_back(std::move(detail));

    if (result.status == CarrierJoinStatus::Joined ||
        result.status == CarrierJoinStatus::CarrierDigestMismatch ||
        result.status == CarrierJoinStatus::ArtifactFileDigestMismatch ||
        result.status == CarrierJoinStatus::CarrierIdMismatch ||
        result.status == CarrierJoinStatus::EventNotFound) {
      // Only records that reached the digest stage reference a readable line.
      if (!actual_file_digest.empty() && !actual_carrier_digest.empty()) {
        referenced_pairs.emplace(artifact_path, ev.line_index);
      }
    }
  }

  // Artifact coverage: readable lines referenced by evidence vs label-only lines.
  Json coverage = Json::makeObject();
  long long total_lines = 0, referenced_total = 0;
  long long unreferenced_label_only = 0;
  std::unordered_set<std::string> labels;
  for (const auto& kv : table.entries())
    for (const auto& label : kv.second.frame_labels) labels.insert(label);
  for (const auto& kv : file_cache) {
    const std::string& path = kv.first;
    const std::string& content = kv.second;
    const std::size_t lines = countLines(content);
    total_lines += static_cast<long long>(lines);
    std::size_t ref_in_file = 0;
    for (const auto& rp : referenced_pairs) {
      if (rp.first == path && rp.second < lines) ++ref_in_file;
    }
    referenced_total += static_cast<long long>(ref_in_file);
    for (std::size_t li = 0; li < lines; ++li) {
      if (referenced_pairs.count({path, li})) continue;
      const std::string line = lineAt(content, static_cast<std::uint64_t>(li));
      if (line.empty()) continue;
      try {
        const Json obj = Parser(line).parse();
        const Json* hits = obj.find("hits");
        if (!hits || !hits->isArray()) continue;
        for (const auto& hit : hits->array) {
          const Json* memeId = hit.find("memeId");
          if (memeId && memeId->isString() &&
              labels.find(memeId->scalar) != labels.end()) {
            ++unreferenced_label_only;
            break;
          }
        }
      } catch (...) {
      }
    }
  }
  coverage.set("artifact_files_read",
               Json::makeNumber(std::to_string(file_cache.size())));
  coverage.set("artifact_lines_total", Json::makeNumber(std::to_string(total_lines)));
  coverage.set("artifact_lines_referenced_by_evidence",
               Json::makeNumber(std::to_string(referenced_total)));
  coverage.set("unreferenced_artifact_lines",
               Json::makeNumber(std::to_string(total_lines - referenced_total)));
  coverage.set("unreferenced_label_matching_artifact_lines",
               Json::makeNumber(std::to_string(unreferenced_label_only)));
  coverage.set("label_based_joins_accepted", Json::makeNumber("0"));
  coverage.set("label_join_note", Json::makeString(
      "Unreferenced lines whose hits match known C13 frame labels remain "
      "unjoined; a label match is not evidence and is never accepted."));
  coverage.set("referenced_line_pairs",
               Json::makeNumber(std::to_string(referenced_pairs.size())));

  ArtifactScanStats scan = scanApplicationArtifacts(cfg.app_artifacts_dir, labels);
  ArtifactScanStats merged_scan =
      scanApplicationArtifacts(cfg.artifact_root, labels);

  const Json* manifest = loaded.header.find("manifest");
  long long human_verified_entries = 0;
  for (const auto& kv : table.entries())
    if (kv.second.human_verified) ++human_verified_entries;

  Json out = Json::makeObject();
  out.set("schema_version",
          Json::makeString("meme-lineage-application-merged-audit/c20"));
  out.set("mode", Json::makeString(cfg.mode));
  out.set("research_only", Json::makeBool(true));
  out.set("read_only", Json::makeBool(true));

  Json side = Json::makeObject();
  side.set("path", Json::makeString(cfg.side_table_path));
  side.set("sha256", Json::makeString(side_table_sha));
  side.set("schema_version",
           Json::makeString(phoenix::memetic::lineage_app::kSideTableSchemaVersion));
  side.set("entry_count", Json::makeNumber(std::to_string(table.size())));
  side.set("read_only", Json::makeBool(true));
  side.set("identity_construct",
           Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  side.set("identity_source", Json::makeString("lineage_identity"));
  side.set("copy_evidence_construct",
           Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  side.set("replica_trace_copy_evidence_used_as_identity", Json::makeBool(false));
  out.set("side_table", std::move(side));

  Json ev = Json::makeObject();
  ev.set("file", Json::makeString(cfg.evidence_path));
  ev.set("sha256", Json::makeString(sha256Hex(readFile(cfg.evidence_path))));
  ev.set("records", Json::makeNumber(std::to_string(evidence_file.records.size())));
  ev.set("parse_errors", Json::makeNumber(std::to_string(evidence_file.parse_errors)));
  Json by_schema = Json::makeObject();
  for (const auto& kv : schema_counts)
    by_schema.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  ev.set("by_schema_version", std::move(by_schema));
  ev.set("supplied_research_producer_records",
         Json::makeNumber(std::to_string(supplied_producer)));
  ev.set("supplied_fixture_only_records",
         Json::makeNumber(std::to_string(supplied_fixture)));
  ev.set("supplied_observed_application_records",
         Json::makeNumber(std::to_string(supplied_observed)));
  out.set("carrier_evidence", std::move(ev));

  Json bv = Json::makeObject();
  bv.set("configured", Json::makeBool(!cfg.bundle_verification_path.empty()));
  bv.set("available", Json::makeBool(bundle_verification.available));
  bv.set("path", Json::makeString(cfg.bundle_verification_path));
  bv.set("sha256", Json::makeString(bundle_verification.sha256));
  bv.set("records", Json::makeNumber(std::to_string(bundle_verification.records)));
  bv.set("all_hashes_verified",
         Json::makeBool(bundle_verification.all_hashes_verified));
  out.set("bundle_verification", std::move(bv));

  Json jr = Json::makeObject();
  Json by_status = Json::makeObject();
  for (const auto& kv : status_counts)
    by_status.set(kv.first, Json::makeNumber(std::to_string(kv.second)));
  jr.set("by_status", std::move(by_status));
  jr.set("records", Json::makeNumber(std::to_string(evidence_file.records.size())));
  jr.set("joined", Json::makeNumber(std::to_string(joined)));
  jr.set("joined_research_producer_artifacts",
         Json::makeNumber(std::to_string(joined_producer)));
  jr.set("joined_fixture_only", Json::makeNumber(std::to_string(joined_fixture)));
  jr.set("joined_observed_application",
         Json::makeNumber(std::to_string(joined_observed)));
  jr.set("binding_verified", Json::makeNumber(std::to_string(binding_verified)));
  jr.set("full_verified", Json::makeNumber(std::to_string(full_verified)));
  jr.set("full_verified_research_producer_artifacts",
         Json::makeNumber(std::to_string(full_verified_producer)));
  jr.set("full_verified_observed_application",
         Json::makeNumber(std::to_string(full_verified_observed)));
  jr.set("joined_but_binding_failed",
         Json::makeNumber(std::to_string(joined_but_binding_failed)));
  jr.set("producer_binding_parse_errors",
         Json::makeNumber(std::to_string(producer_binding_parse_errors)));
  jr.set("artifact_read_errors",
         Json::makeNumber(std::to_string(artifact_read_errors)));
  out.set("join_results", std::move(jr));
  out.set("artifact_coverage", std::move(coverage));

  Json gap = Json::makeObject();
  gap.set("research_producer_evidence_records_supplied",
          Json::makeNumber(std::to_string(supplied_producer)));
  gap.set("research_producer_verified_joins",
          Json::makeNumber(std::to_string(full_verified_producer)));
  gap.set("fixture_carrier_evidence_records_supplied",
          Json::makeNumber(std::to_string(supplied_fixture)));
  gap.set("fixture_carrier_evidence_verified_joins",
          Json::makeNumber(std::to_string(joined_fixture)));
  gap.set("observed_application_reference_records_supplied",
          Json::makeNumber(std::to_string(supplied_observed)));
  gap.set("observed_application_verified_joins",
          Json::makeNumber(std::to_string(full_verified_observed)));
  gap.set("research_producer_boundary_closed",
          Json::makeBool(full_verified_producer > 0));
  gap.set("production_observed_boundary_closed",
          Json::makeBool(full_verified_observed > 0));
  gap.set("real_application_carrier_evidence_gap_closed",
          Json::makeBool(full_verified_observed > 0));
  gap.set("note", Json::makeString(
      "C20 merged path verifies real non-fixture research-producer artifacts "
      "against the unchanged C17 side table. Those joins have "
      "observed_in_application=false; production-observed verified joins remain "
      "0 until a future guarded host path emits application_artifact_observed "
      "evidence. Fixtures and C19 synthetic data are not part of this path."));
  out.set("carrier_evidence_gap", std::move(gap));

  Json sep = Json::makeObject();
  sep.set("recorded_lineage_identity_construct",
          Json::makeString(phoenix::memetic::lineage_app::kRecordedLineageIdentityConstruct));
  sep.set("copy_evidence_lineage_construct",
          Json::makeString(phoenix::memetic::lineage_app::kReplicaTraceCopyEvidenceConstruct));
  sep.set("copy_evidence_lineage_used_as_identity", Json::makeBool(false));
  sep.set("fidelity_gate_used_as_identity", Json::makeBool(false));
  sep.set("selection_used_as_identity", Json::makeBool(false));
  sep.set("frame_labels_used_as_identity", Json::makeBool(false));
  sep.set("label_used_for_join", Json::makeBool(false));
  sep.set("evidence_can_create_lineage_identity", Json::makeBool(false));
  sep.set("fixture_or_synthetic_mixed", Json::makeBool(false));
  out.set("naming_separation", std::move(sep));

  out.set("real_application_artifacts", artifactScanToJson(scan));
  out.set("merged_artifact_scan", artifactScanToJson(merged_scan));
  out.set("human_verification_gate",
          humanGateJson(manifest, human_verified_entries));
  out.set("ok", Json::makeBool(true));

  std::string text;
  dumpJson(out, text);
  text.push_back('\n');
  if (!cfg.audit_path.empty())
    writeTextFile(cfg.audit_path, text);
  else
    std::cout << text;

  if (!cfg.details_path.empty()) {
    std::string dt;
    for (const auto& d : details.array) {
      dumpJson(d, dt);
      dt.push_back('\n');
    }
    writeTextFile(cfg.details_path, dt);
  }

  std::cout << "{\"ok\":true,\"mode\":\"join\",\"evidence_records\":"
            << evidence_file.records.size() << ",\"joined\":" << joined
            << ",\"joined_research_producer_artifacts\":" << joined_producer
            << ",\"joined_fixture_only\":" << joined_fixture
            << ",\"joined_observed_application\":" << joined_observed
            << ",\"binding_verified\":" << binding_verified
            << ",\"full_verified_research_producer_artifacts\":"
            << full_verified_producer
            << ",\"real_gap_closed\":"
            << (full_verified_observed > 0 ? "true" : "false")
            << ",\"audit\":\"" << cfg.audit_path << "\"}\n";
  return 0;
}

/* ------------------------------------------------------------------ CLI */

static void printUsage() {
  std::cout
      << "meme_lineage_application_side_table (research-only C20 merged path)\n"
      << "  build    --sidecar FILE [--input-format auto|json|jsonl]\n"
      << "           [--side-table-out FILE] [--audit-out FILE]\n"
      << "           [--generator-out FILE] [--app-artifacts-dir DIR] [--sample N]\n"
      << "  join     --side-table FILE --carrier-evidence FILE\n"
      << "           [--bundle-verification FILE] [--artifact-root DIR]\n"
      << "           [--app-artifacts-dir DIR] [--audit-out FILE] [--details-out FILE]\n"
      << "  verify   alias of join (C20 merged real-data integration test)\n";
}

}  // namespace c20

int main(int argc, char** argv) {
  using namespace c20;
  if (!sha256SelfTest()) {
    std::cerr << "sha256 self-test failed\n";
    return 1;
  }
  if (argc < 2) {
    printUsage();
    return 1;
  }
  Config cfg;
  cfg.mode = argv[1];
  if (cfg.mode == "--help" || cfg.mode == "-h" || cfg.mode == "help") {
    printUsage();
    return 0;
  }
  for (int i = 2; i < argc; ++i) {
    const std::string a = argv[i];
    auto need = [&](const std::string& name) -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("missing value for " + name);
      return argv[++i];
    };
    try {
      if (a == "--sidecar") cfg.sidecar_path = need(a);
      else if (a == "--input-format") cfg.input_format = need(a);
      else if (a == "--side-table") cfg.side_table_path = need(a);
      else if (a == "--side-table-out") cfg.side_table_out = need(a);
      else if (a == "--carrier-evidence") cfg.evidence_path = need(a);
      else if (a == "--bundle-verification") cfg.bundle_verification_path = need(a);
      else if (a == "--artifact-root") cfg.artifact_root = need(a);
      else if (a == "--audit-out") cfg.audit_path = need(a);
      else if (a == "--details-out") cfg.details_path = need(a);
      else if (a == "--generator-out") cfg.generator_path = need(a);
      else if (a == "--app-artifacts-dir") cfg.app_artifacts_dir = need(a);
      else if (a == "--out-dir") cfg.out_dir = need(a);
      else if (a == "--sample") cfg.sample = std::stoull(need(a));
      else if (a == "--help" || a == "-h") {
        printUsage();
        return 0;
      } else {
        std::cerr << "unknown argument: " << a << "\n";
        printUsage();
        return 1;
      }
    } catch (const std::exception& ex) {
      std::cerr << ex.what() << "\n";
      return 1;
    }
  }
  try {
    if (cfg.mode == "build") {
      if (cfg.sidecar_path.empty()) {
        std::cerr << "build requires --sidecar\n";
        return 1;
      }
      return runBuild(cfg);
    }
    if (cfg.mode == "join" || cfg.mode == "verify") return runJoin(cfg);
    std::cerr << "unknown mode: " << cfg.mode << "\n";
    printUsage();
    return 1;
  } catch (const std::exception& ex) {
    std::cerr << "error: " << ex.what() << "\n";
    return 1;
  }
}
