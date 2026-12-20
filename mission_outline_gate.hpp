/* mission_outline_gate.hpp - pure gate for mission outline prompt delivery.
 *
 * Upstreamed from the A5 delivery diagnosis (2026-12-20).  The historical
 * mission path appended an outline to the RAG stream only when it overlapped
 * the goal at all (`ccmOverlap > 0`), which silently suppressed the legacy
 * A5-OFF control outline in the delivered-outline A/B.
 *
 * `mission.outlineInPrompt` is an explicit operator opt-in to put the
 * generated outline into the model prompt.  When that opt-in is true the
 * relevance guard must not silently remove it; when it is false (the default)
 * the historical zero-overlap skip is preserved byte-for-byte.
 */
#pragma once

namespace phoenix {
namespace mission {

inline bool shouldAppendOutlineToPrompt(bool hasNumberedOutline,
                                        bool outlineInPrompt,
                                        bool hasGoalOverlap) {
  return hasNumberedOutline && (outlineInPrompt || hasGoalOverlap);
}

}  // namespace mission
}  // namespace phoenix
