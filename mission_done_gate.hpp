/* mission_done_gate.hpp - decide whether a mission task may act on its own
   {"done":true} self-verdict.

   v10.0 added a blanket gate that swallowed the self-verdict for both
   ALGO-OPT and SELF-MOD tasks.  ALGO-OPT keeps that gate (its benchmark result
   is the completion signal), but a long SELF-MOD task has no other completion
   path: its done verdict must reach the normal auto-verify + report path, or
   the mission stays Running forever and the lineage sees zero completions.
   SELF-MOD is therefore explicitly allowed here; SELF-MOD definitions take
   precedence over ALGO-OPT exactly as in the gateway. */
#pragma once

namespace phoenix {
namespace mission {

inline bool selfVerdictBlockedByMissionKind(bool codeMission, bool selfModGoal) {
  return codeMission && !selfModGoal;
}

}  // namespace mission
}  // namespace phoenix
