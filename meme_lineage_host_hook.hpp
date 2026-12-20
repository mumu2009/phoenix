/* meme_lineage_host_hook.hpp - C21 feature-guarded, default-off, read-only
   application hook for new-artifact carrier evidence.

   This is the first host-side seam after C20.  It is deliberately narrow:

     * it is enabled only by io.lineageHostHook.enabled (default false) or
       AI_LINEAGE_HOST_HOOK_ENABLED=1;
     * when disabled it does not load the side table and writes nothing;
     * when enabled it reads the C17/C20 side table read-only and observes only
       newly written artifact records that already carry an explicit C18
       lineage binding (event_id + carrier_id + lineage_identity mirror);
     * it emits a separate carrier-evidence/2 record for that new artifact.  It
       never edits the artifact, never adds a field to MemeHit / FrameMemeSet,
       never scans or rewrites existing artifacts, and never promotes anything;
     * evidence output is a new file under outputDir.  outputDir defaults empty
       and is fail-closed; a path under runtime_store is refused unless
       allowRuntimeStoreWrites is explicitly true (default false).

   The human-verification promotion gate is untouched.  Re-framing a label or
   an already-existing runtime artifact as lineage is not possible through
   this API. */
#pragma once

#include <cstddef>
#include <memory>
#include <string>

namespace phoenix {
namespace memetic {
namespace lineage_host {

struct HostHookSettings {
  bool enabled{false};
  std::string sideTablePath;
  std::string outputDir;
  /* Only an artifact that itself declares
     lineage_binding.artifact_kind=application_artifact_observed may be emitted
     as observed.  This is a second explicit switch, default false. */
  bool observedInApplication{false};
  /* runtime_store output is refused by default, even when the hook is on. */
  bool allowRuntimeStoreWrites{false};
};

/* io.lineageHostHook.* / AI_LINEAGE_HOST_HOOK_* loader; defaults are OFF. */
HostHookSettings loadHostHookSettings();

class LineageHostHook {
 public:
  LineageHostHook();
  ~LineageHostHook();
  LineageHostHook(const LineageHostHook&) = delete;
  LineageHostHook& operator=(const LineageHostHook&) = delete;

  /* Explicit configure is optional.  The host path configures itself lazily
     from loadHostHookSettings() on first observation, so host startup needs no
     change.  When the config generation changes, observe()/enabled()/status()
     refresh lazily, so a hot reload of io.lineageHostHook.enabled takes effect
     without a process restart. */
  void configure(const HostHookSettings& settings);

  /* Hot reload: re-read io.lineageHostHook.* and reconfigure only when the
     effective settings changed.  Returns true when it reconfigured. */
  bool refreshFromConfig();

  bool enabled() const;
  bool inert() const;
  std::string status() const;

  /* Observe one just-written artifact record line.  The capture is read-only:
     the artifact file and the side table are never modified.  Returns true
     only when a new evidence record was appended.  No-op when disabled. */
  bool observeNewArtifactLine(const std::string& artifactFile,
                              const std::string& recordLine,
                              std::string* detail = nullptr);

  /* Same contract for an explicit 0-based line index. */
  bool observeNewArtifact(const std::string& artifactFile, std::size_t lineIndex,
                          std::string* detail = nullptr);

  std::size_t evidenceEmissions() const;
  std::size_t sideTableEntries() const;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

LineageHostHook& lineageHostHook();

}  // namespace lineage_host
}  // namespace memetic
}  // namespace phoenix
