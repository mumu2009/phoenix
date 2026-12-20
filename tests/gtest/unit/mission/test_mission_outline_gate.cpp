/* test_mission_outline_gate.cpp - pure gate for upstreamed A5 outline prompt delivery.
 *
 * The historical mission path dropped a generated outline when it had zero
 * goal vocabulary overlap.  The delivered-outline A/B needs an explicit
 * mission.outlineInPrompt opt-in to override that RAG relevance guard, while
 * the default (flag off) must preserve the old skip. */

#include <gtest/gtest.h>

#include "mission_outline_gate.hpp"

using phoenix::mission::shouldAppendOutlineToPrompt;

TEST(MissionOutlineGate, FlagOffStillRequiresGoalOverlap) {
  EXPECT_FALSE(shouldAppendOutlineToPrompt(true, false, false));
  EXPECT_TRUE(shouldAppendOutlineToPrompt(true, false, true));
}

TEST(MissionOutlineGate, ExplicitPromptOverridesMissingOverlap) {
  EXPECT_TRUE(shouldAppendOutlineToPrompt(true, true, false));
  EXPECT_TRUE(shouldAppendOutlineToPrompt(true, true, true));
}

TEST(MissionOutlineGate, NumberedOutlineIsRequired) {
  EXPECT_FALSE(shouldAppendOutlineToPrompt(false, true, true));
  EXPECT_FALSE(shouldAppendOutlineToPrompt(false, true, false));
  EXPECT_FALSE(shouldAppendOutlineToPrompt(false, false, true));
}

TEST(MissionOutlineGate, DefaultOffDoesNotBypass) {
  /* Regression guard: the A/B opt-in must not leak into the default path. */
  EXPECT_FALSE(shouldAppendOutlineToPrompt(true, false, false));
}

TEST(MissionOutlineGate, BothReasonsTrueIsStillOneEligibleOutline) {
  EXPECT_TRUE(shouldAppendOutlineToPrompt(true, true, true));
}
