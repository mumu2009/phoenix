/* meme_lineage_host_hook.cpp - C21 feature-guarded, default-off, read-only
   application hook for new-artifact carrier evidence. */

#include "meme_lineage_host_hook.hpp"

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "phoenix_config.hpp"

namespace phoenix {
namespace memetic {
namespace lineage_host {
namespace {

using Json = nlohmann::json;
namespace fs = std::filesystem;

constexpr const char* kSideTableSchema = "application-lineage-side-table/1";
constexpr const char* kEvidenceSchema = "carrier-evidence/2";
constexpr const char* kRecordedIdentityConstruct =
    "c13_recorded_lineage_identity";
constexpr const char* kCopyEvidenceConstruct =
    "replica_trace_copy_evidence_lineage";
constexpr const char* kBindingConstruct =
    "c18_research_producer_lineage_binding";
constexpr const char* kProducerKind = "research_producer_artifact";
constexpr const char* kObservedKind = "application_artifact_observed";
constexpr const char* kRecordDigestSubject =
    "artifact_record_bytes_without_line_terminator";
constexpr const char* kBundleDigestSubject =
    "c13_recorded_carrier_bundle_text_lf";

std::string lowerAscii(std::string s) {
  for (char& c : s)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

/* ------------------------------------------------------------------ SHA-256 */

std::uint32_t rotr32(std::uint32_t x, std::uint32_t n) {
  return (x >> n) | (x << (32u - n));
}

std::string sha256Hex(const std::string& data) {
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

/* --------------------------------------------------------------- file helpers */

std::string readBinaryFile(const fs::path& p) {
  std::ifstream in(p, std::ios::binary);
  if (!in) throw std::runtime_error("cannot open file: " + p.string());
  std::ostringstream ss;
  ss << in.rdbuf();
  return ss.str();
}

void appendLine(const fs::path& p, const std::string& line) {
  std::ofstream out(p, std::ios::app | std::ios::binary);
  if (!out) throw std::runtime_error("cannot append file: " + p.string());
  out << line << "\n";
  if (!out) throw std::runtime_error("append failed: " + p.string());
}

bool extractLine(const std::string& content, std::size_t line_index,
                 std::string& out) {
  std::size_t start = 0;
  std::size_t idx = 0;
  while (start <= content.size()) {
    std::size_t end = content.find('\n', start);
    if (end == std::string::npos) end = content.size();
    std::size_t len = end - start;
    if (len > 0 && content[start + len - 1] == '\r') --len;
    if (idx == line_index) {
      out = content.substr(start, len);
      return true;
    }
    if (end == content.size()) break;
    start = end + 1;
    ++idx;
  }
  return false;
}

bool isRuntimeStorePath(const fs::path& p) {
  std::error_code ec;
  fs::path abs = fs::absolute(p, ec);
  if (ec) abs = p;
  abs = abs.lexically_normal();
  for (const auto& part : abs) {
    if (lowerAscii(part.string()) == "runtime_store") return true;
  }
  return false;
}

bool stringField(const Json& obj, const char* key, std::string& out) {
  auto it = obj.find(key);
  if (it == obj.end() || !it->is_string()) return false;
  out = it->get<std::string>();
  return true;
}

bool boolField(const Json& obj, const char* key, bool expected) {
  auto it = obj.find(key);
  return it != obj.end() && it->is_boolean() && it->get<bool>() == expected;
}

std::string readOnlyString(const Json& obj, const char* key) {
  std::string s;
  stringField(obj, key, s);
  return s;
}

}  // namespace

/* ----------------------------------------------------------------- settings */

HostHookSettings loadHostHookSettings() {
  HostHookSettings s;
  s.enabled = phoenix::resolveConfig<bool>(
      "io.lineageHostHook.enabled", false, "AI_LINEAGE_HOST_HOOK_ENABLED");
  s.sideTablePath = phoenix::resolveConfig<std::string>(
      "io.lineageHostHook.sideTablePath", std::string(),
      "AI_LINEAGE_HOST_HOOK_SIDE_TABLE");
  s.outputDir = phoenix::resolveConfig<std::string>(
      "io.lineageHostHook.outputDir", std::string(),
      "AI_LINEAGE_HOST_HOOK_OUTPUT_DIR");
  s.observedInApplication = phoenix::resolveConfig<bool>(
      "io.lineageHostHook.observedInApplication", false,
      "AI_LINEAGE_HOST_HOOK_OBSERVED_IN_APPLICATION");
  s.allowRuntimeStoreWrites = phoenix::resolveConfig<bool>(
      "io.lineageHostHook.allowRuntimeStoreWrites", false,
      "AI_LINEAGE_HOST_HOOK_ALLOW_RUNTIME_STORE_WRITES");
  return s;
}

namespace {

std::uint64_t currentConfigGeneration() {
  return phoenix::PhoenixConfig::instance().generation();
}

bool hostHookSettingsEqual(const HostHookSettings& a,
                           const HostHookSettings& b) {
  return a.enabled == b.enabled && a.sideTablePath == b.sideTablePath &&
         a.outputDir == b.outputDir &&
         a.observedInApplication == b.observedInApplication &&
         a.allowRuntimeStoreWrites == b.allowRuntimeStoreWrites;
}

}  // namespace

struct LineageHostHook::Impl {
  struct Entry {
    std::string event_id;
    std::string parent_event_id;
    std::string carrier_id;
    Json lineage_identity;
    std::string carrier_bundle_hash;
  };

  mutable std::mutex mu;
  bool configured{false};
  std::uint64_t config_generation{0};
  HostHookSettings settings;
  bool side_table_loaded{false};
  std::map<std::string, Entry> entries;
  std::set<std::string> emitted_ids;
  std::size_t emissions{0};
  std::string last_error;
  std::string output_guard{"not_checked"};

  mutable std::string status_json{"{}"};

  void rebuildStatusLocked() {
    Json j;
    j["enabled"] = settings.enabled;
    j["inert"] = !settings.enabled;
    j["configured"] = configured;
    j["side_table_loaded"] = side_table_loaded;
    j["side_table_entries"] = entries.size();
    j["evidence_emissions"] = emissions;
    j["observed_in_application_allowed"] = settings.observedInApplication;
    j["allow_runtime_store_writes"] = settings.allowRuntimeStoreWrites;
    j["output_guard"] = output_guard;
    j["last_error"] = last_error;
    status_json = j.dump();
  }

  bool configureLocked(const HostHookSettings& s, std::string* detail) {
    settings = s;
    configured = true;
    config_generation = currentConfigGeneration();
    side_table_loaded = false;
    entries.clear();
    emitted_ids.clear();
    emissions = 0;
    last_error.clear();
    output_guard = "not_checked";
    rebuildStatusLocked();
    if (!settings.enabled) {
      if (detail) *detail = "disabled";
      return false;
    }
    if (settings.sideTablePath.empty()) {
      last_error = "sideTablePath empty";
      rebuildStatusLocked();
      if (detail) *detail = last_error;
      return false;
    }
    if (settings.outputDir.empty()) {
      last_error = "outputDir empty";
      rebuildStatusLocked();
      if (detail) *detail = last_error;
      return false;
    }
    if (isRuntimeStorePath(fs::path(settings.outputDir)) &&
        !settings.allowRuntimeStoreWrites) {
      output_guard = "refused_runtime_store";
      last_error = "outputDir under runtime_store refused (allowRuntimeStoreWrites=false)";
      rebuildStatusLocked();
      if (detail) *detail = last_error;
      return false;
    }
    output_guard = "ok";
    rebuildStatusLocked();
    return true;
  }

  /* Re-read io.lineageHostHook.* only when the config generation moved or the
     effective settings differ.  Reconfiguring clears the side-table mirror;
     an unrelated config reload therefore does not reset C21 counters. */
  bool refreshLocked() {
    const std::uint64_t gen = currentConfigGeneration();
    const HostHookSettings s = loadHostHookSettings();
    if (configured && hostHookSettingsEqual(settings, s)) {
      config_generation = gen;
      return false;
    }
    std::string detail;
    configureLocked(s, &detail);
    return true;
  }

  bool loadSideTableLocked() {
    if (side_table_loaded) return true;
    try {
      const std::string content = readBinaryFile(fs::path(settings.sideTablePath));
      std::istringstream in(content);
      std::string line;
      bool have_header = false;
      bool header_read_only = false;
      std::string header_schema;
      std::string header_key;
      std::size_t declared_entries = 0;
      while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty()) continue;
        const Json obj = Json::parse(line);
        if (!have_header) {
          have_header = true;
          header_schema = readOnlyString(obj, "schema_version");
          header_key = readOnlyString(obj, "key");
          header_read_only = obj.value("read_only", false);
          declared_entries = obj.value("entry_count", 0ull);
          continue;
        }
        if (readOnlyString(obj, "record_type") !=
            "application_lineage_side_table_entry")
          continue;
        Entry e;
        e.event_id = readOnlyString(obj, "event_id");
        e.parent_event_id = readOnlyString(obj, "parent_event_id");
        e.carrier_id = readOnlyString(obj, "carrier_id");
        if (e.event_id.empty() || e.carrier_id.empty()) continue;
        auto li = obj.find("lineage_identity");
        if (li == obj.end() || !li->is_object()) continue;
        e.lineage_identity = *li;
        auto prov = obj.find("provenance");
        if (prov != obj.end() && prov->is_object())
          e.carrier_bundle_hash =
              readOnlyString(*prov, "carrier_bundle_hash");
        if (e.carrier_bundle_hash.empty()) continue;
        entries.emplace(e.event_id, std::move(e));
      }
      if (!have_header || header_schema != kSideTableSchema ||
          header_key != "event_id" || !header_read_only) {
        last_error = "invalid read-only side table header";
        side_table_loaded = false;
        return false;
      }
      if (declared_entries != 0 && declared_entries != entries.size()) {
        last_error = "side table entry_count mismatch";
        side_table_loaded = false;
        return false;
      }
      side_table_loaded = true;
      rebuildStatusLocked();
      return true;
    } catch (const std::exception& e) {
      last_error = std::string("side table load failed: ") + e.what();
      side_table_loaded = false;
      rebuildStatusLocked();
      return false;
    }
  }

  /* Validate that the new artifact is explicitly C18-bound and mirrors the
     read-only side table.  This is a strict subset of the C20 binding audit;
     it is only an admission check for emitting evidence. */
  bool validateArtifactLocked(const Json& artifact, const Entry& entry,
                              std::string* kind_out, std::string* err) const {
    auto fail = [&](const std::string& msg) {
      if (err) *err = msg;
      return false;
    };
    if (!artifact.is_object()) return fail("artifact is not an object");
    if (readOnlyString(artifact, "event_id") != entry.event_id)
      return fail("event_id does not match side table");
    if (readOnlyString(artifact, "parent_event_id") != entry.parent_event_id)
      return fail("parent_event_id does not match side table");
    if (readOnlyString(artifact, "carrier_id") != entry.carrier_id)
      return fail("carrier_id does not match side table");
    auto li = artifact.find("lineage_identity");
    if (li == artifact.end() || *li != entry.lineage_identity)
      return fail("lineage_identity is not an exact side-table mirror");
    if (readOnlyString(artifact, "carrier_digest") !=
        entry.carrier_bundle_hash)
      return fail("artifact carrier_digest is not the recorded bundle hash");
    if (readOnlyString(artifact, "carrier_digest_algorithm") != "sha256")
      return fail("carrier_digest_algorithm must be sha256");
    if (readOnlyString(artifact, "carrier_digest_subject") !=
        kBundleDigestSubject)
      return fail("unexpected carrier_digest_subject");
    if (readOnlyString(artifact, "lineage_identity_construct") !=
            kRecordedIdentityConstruct ||
        readOnlyString(artifact, "lineage_identity_source") !=
            "lineage_identity")
      return fail("identity construct/source is not C13 lineage_identity");
    if (!boolField(artifact, "lineage_identity_mirror_only", true) ||
        !boolField(artifact, "lineage_identity_derived_from_this_artifact", false) ||
        !boolField(artifact, "lineage_identity_derived_from_frame_label", false) ||
        !boolField(artifact, "lineage_identity_derived_from_selection", false) ||
        !boolField(artifact, "lineage_identity_derived_from_fidelity", false) ||
        !boolField(artifact,
                   "lineage_identity_derived_from_replica_trace_copy_evidence",
                   false) ||
        !boolField(artifact, "replica_trace_copy_evidence_used_as_identity",
                   false) ||
        readOnlyString(artifact, "replica_trace_copy_evidence_construct") !=
            kCopyEvidenceConstruct)
      return fail("identity separation flags are not set");
    if (readOnlyString(artifact, "lineage_binding_construct") !=
            kBindingConstruct ||
        !boolField(artifact, "lineage_binding_research_only", true) ||
        readOnlyString(artifact, "lineage_binding_mode") !=
            "mirror_of_c17_side_table")
      return fail("lineage binding construct/mode is not C18 read-only mirror");
    if (!boolField(artifact, "carrier_evidence_is_not_lineage_identity", true) ||
        !boolField(artifact, "frame_labels_are_annotation_only", true) ||
        !boolField(artifact, "hits_lineage_blind", true) ||
        !boolField(artifact,
                   "meme_ids_are_c13_annotation_labels_not_kvmstore_verified",
                   true))
      return fail("artifact lineage-blind/annotation flags are not set");
    auto lb = artifact.find("lineage_binding");
    if (lb == artifact.end() || !lb->is_object())
      return fail("lineage_binding must be an object");
    if (!boolField(*lb, "new_artifact_only", true) ||
        !boolField(*lb, "retroactive_injection", false))
      return fail("artifact is not marked new_artifact_only");
    const std::string kind = readOnlyString(*lb, "artifact_kind");
    if (kind != kProducerKind && kind != kObservedKind)
      return fail("unsupported lineage_binding.artifact_kind");
    if (kind == kObservedKind && !settings.observedInApplication)
      return fail("observed artifact refused: observedInApplication=false");
    auto hits = artifact.find("hits");
    if (hits == artifact.end() || !hits->is_array())
      return fail("hits array missing");
    for (const auto& hit : *hits) {
      if (!hit.is_object() || hit.contains("event_id") ||
          hit.contains("parent_event_id") || hit.contains("carrier_id") ||
          hit.contains("carrier_digest") || hit.contains("lineage_identity") ||
          hit.contains("lineage_admitted"))
        return fail("hit contains lineage/carrier fields");
    }
    if (kind == kProducerKind) {
      /* C20's producer binding audit requires this block; do not emit evidence
         that would knowingly fail it. */
      auto cb = artifact.find("carrier_bundle");
      if (cb == artifact.end() || !cb->is_object() ||
          readOnlyString(*cb, "sha256") != entry.carrier_bundle_hash ||
          !boolField(*cb, "hash_verified_from_git", true))
        return fail("producer artifact carrier_bundle is not git-verified");
    }
    if (kind_out) *kind_out = kind;
    return true;
  }

  bool emitLocked(const fs::path& artifactPath, std::size_t lineIndex,
                  const std::string& content, const std::string& recordLine,
                  std::string* detail) {
    if (!settings.enabled) {
      if (detail) *detail = "disabled";
      return false;
    }
    if (isRuntimeStorePath(fs::path(settings.outputDir)) &&
        !settings.allowRuntimeStoreWrites) {
      output_guard = "refused_runtime_store";
      last_error = "outputDir under runtime_store refused";
      rebuildStatusLocked();
      if (detail) *detail = last_error;
      return false;
    }
    if (output_guard != "ok") {
      if (detail) *detail = "configure failed: " + last_error;
      return false;
    }
    if (!loadSideTableLocked()) {
      if (detail) *detail = last_error;
      return false;
    }
    Json artifact;
    try {
      artifact = Json::parse(recordLine);
    } catch (const std::exception& e) {
      last_error = std::string("artifact parse failed: ") + e.what();
      if (detail) *detail = last_error;
      rebuildStatusLocked();
      return false;
    }
    const std::string event_id = readOnlyString(artifact, "event_id");
    if (event_id.empty()) {
      if (detail) *detail = "new artifact has no explicit event_id";
      return false;
    }
    auto it = entries.find(event_id);
    if (it == entries.end()) {
      if (detail) *detail = "event_id not in read-only side table";
      return false;
    }
    std::string kind;
    std::string err;
    if (!validateArtifactLocked(artifact, it->second, &kind, &err)) {
      if (detail) *detail = err;
      return false;
    }

    const std::string file_sha = sha256Hex(content);
    const std::string record_sha = sha256Hex(recordLine);
    const std::string evidence_id =
        "ev/c21/host-hook/" + sha256Hex(file_sha + ":" +
                                        std::to_string(lineIndex));
    if (!emitted_ids.insert(evidence_id).second) {
      if (detail) *detail = "evidence already emitted in this process";
      return false;
    }

    Json ev;
    ev["schema_version"] = kEvidenceSchema;
    ev["record_type"] = "carrier_evidence";
    ev["research_only"] = true;
    ev["read_only"] = true;
    ev["evidence_id"] = evidence_id;
    ev["event_id"] = event_id;
    ev["carrier_id"] = it->second.carrier_id;
    ev["carrier_digest"] = record_sha;
    ev["digest_algorithm"] = "sha256";
    ev["carrier_digest_subject"] = kRecordDigestSubject;
    std::error_code ec;
    fs::path abs_artifact = fs::absolute(artifactPath, ec);
    if (ec) abs_artifact = artifactPath;
    abs_artifact = abs_artifact.lexically_normal();
    ev["artifact"] = {
        {"ref", abs_artifact.string()},
        {"ref_resolution", "absolute"},
        {"sha256", file_sha},
        {"bytes", content.size()},
        {"line_index", lineIndex},
        {"span_begin", 0},
        {"span_end", 0},
    };
    const bool observed = kind == kObservedKind;
    ev["evidence_kind"] = kind;
    ev["observed_in_application"] = observed;
    ev["fixture_only"] = false;
    ev["producer"] =
        "C21 host hook (read-only evidence emitter for new bound artifacts; default-off)";
    ev["notes"] =
        "New artifact only. The artifact already carried an explicit C18 "
        "lineage binding that mirrors the read-only side table; this hook "
        "added no lineage field to the artifact or to MemeHit and did not "
        "modify any existing runtime artifact.";
    ev["lineage_identity_derived_from_this_evidence"] = false;
    ev["carrier_evidence_is_not_lineage_identity"] = true;

    try {
      const fs::path out_dir = fs::path(settings.outputDir) / "evidence";
      fs::create_directories(out_dir);
      appendLine(out_dir / "lineage_host_hook_carrier_evidence.jsonl",
                 ev.dump());
    } catch (const std::exception& e) {
      last_error = std::string("evidence write failed: ") + e.what();
      emitted_ids.erase(evidence_id);
      rebuildStatusLocked();
      if (detail) *detail = last_error;
      return false;
    }
    ++emissions;
    rebuildStatusLocked();
    if (detail) *detail = "emitted " + kind;
    return true;
  }
};

LineageHostHook::LineageHostHook() : impl_(new Impl()) {}
LineageHostHook::~LineageHostHook() = default;

void LineageHostHook::configure(const HostHookSettings& settings) {
  std::lock_guard<std::mutex> lock(impl_->mu);
  std::string detail;
  impl_->configureLocked(settings, &detail);
}

bool LineageHostHook::refreshFromConfig() {
  std::lock_guard<std::mutex> lock(impl_->mu);
  return impl_->refreshLocked();
}

bool LineageHostHook::enabled() const {
  std::lock_guard<std::mutex> lock(impl_->mu);
  if (!impl_->configured ||
      impl_->config_generation != currentConfigGeneration()) {
    impl_->refreshLocked();
  }
  return impl_->settings.enabled;
}

bool LineageHostHook::inert() const {
  return !enabled();
}

std::string LineageHostHook::status() const {
  std::lock_guard<std::mutex> lock(impl_->mu);
  if (!impl_->configured ||
      impl_->config_generation != currentConfigGeneration()) {
    impl_->refreshLocked();
  }
  if (!impl_->configured) impl_->rebuildStatusLocked();
  return impl_->status_json;
}

bool LineageHostHook::observeNewArtifactLine(
    const std::string& artifactFile, const std::string& recordLine,
    std::string* detail) {
  {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->configured ||
        impl_->config_generation != currentConfigGeneration()) {
      impl_->refreshLocked();
    }
    if (!impl_->settings.enabled) {
      if (detail) *detail = "disabled";
      return false;
    }
  }
  std::lock_guard<std::mutex> lock(impl_->mu);
  if (!impl_->settings.enabled) {
    if (detail) *detail = "disabled";
    return false;
  }
  if (!impl_->loadSideTableLocked()) {
    if (detail) *detail = impl_->last_error;
    return false;
  }
  std::string content;
  try {
    content = readBinaryFile(fs::path(artifactFile));
  } catch (const std::exception& e) {
    impl_->last_error = e.what();
    impl_->rebuildStatusLocked();
    if (detail) *detail = impl_->last_error;
    return false;
  }
  std::string want = recordLine;
  if (!want.empty() && want.back() == '\r') want.pop_back();
  std::size_t found = static_cast<std::size_t>(-1);
  std::size_t idx = 0;
  std::size_t start = 0;
  while (start <= content.size()) {
    std::size_t end = content.find('\n', start);
    if (end == std::string::npos) end = content.size();
    std::size_t len = end - start;
    if (len > 0 && content[start + len - 1] == '\r') --len;
    if (content.compare(start, len, want) == 0) found = idx;
    if (end == content.size()) break;
    start = end + 1;
    ++idx;
  }
  if (found == static_cast<std::size_t>(-1)) {
    if (detail) *detail = "record line not found in artifact file";
    return false;
  }
  return impl_->emitLocked(fs::path(artifactFile), found, content, want, detail);
}

bool LineageHostHook::observeNewArtifact(const std::string& artifactFile,
                                         std::size_t lineIndex,
                                         std::string* detail) {
  {
    std::lock_guard<std::mutex> lock(impl_->mu);
    if (!impl_->configured ||
        impl_->config_generation != currentConfigGeneration()) {
      impl_->refreshLocked();
    }
    if (!impl_->settings.enabled) {
      if (detail) *detail = "disabled";
      return false;
    }
  }
  std::lock_guard<std::mutex> lock(impl_->mu);
  if (!impl_->settings.enabled) {
    if (detail) *detail = "disabled";
    return false;
  }
  if (!impl_->loadSideTableLocked()) {
    if (detail) *detail = impl_->last_error;
    return false;
  }
  std::string content;
  try {
    content = readBinaryFile(fs::path(artifactFile));
  } catch (const std::exception& e) {
    impl_->last_error = e.what();
    impl_->rebuildStatusLocked();
    if (detail) *detail = impl_->last_error;
    return false;
  }
  std::string line;
  if (!extractLine(content, lineIndex, line)) {
    if (detail) *detail = "artifact line_index does not exist";
    return false;
  }
  return impl_->emitLocked(fs::path(artifactFile), lineIndex, content, line,
                           detail);
}

std::size_t LineageHostHook::evidenceEmissions() const {
  std::lock_guard<std::mutex> lock(impl_->mu);
  return impl_->emissions;
}

std::size_t LineageHostHook::sideTableEntries() const {
  std::lock_guard<std::mutex> lock(impl_->mu);
  return impl_->entries.size();
}

LineageHostHook& lineageHostHook() {
  static LineageHostHook hook;
  return hook;
}

}  // namespace lineage_host
}  // namespace memetic
}  // namespace phoenix
