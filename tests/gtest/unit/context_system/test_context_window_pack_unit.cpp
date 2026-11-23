/* test_context_window_pack_unit.cpp - unit tests for context_window_pack.hpp.

   Pins the v10.1 "slot-derived prompt budget" fix (commit 095dd59, doc
   three_fixes_20261122.md): the live 8B server runs `--ctx-size 2048
   --parallel 3`, i.e. 682 tokens per slot, while the old planner promised
   `mission.ctxSize (4096) x ngram (2) = 8192` causal tokens (938 % of the
   slot) and the server silently truncated.  The tests below assert the
   arithmetic invariants of the replacement, plus the packer contract:

     * slotPromptBudget never plans more positions than the slot holds;
     * generation is reserved first, template overhead shrinks instead;
     * the n-gram multiplier applies to *text* tokens, not positions;
     * causalTokenOverride replaces the ctx x ngram estimate;
     * pinned summaries/GNN text are RAG and never consume causal budget;
     * optionsFromJson clamps hostile values into the supported range.

   Header-only: no server, no model. */
#include <gtest/gtest.h>

#include <string>

#include "context_window_pack.hpp"

namespace cp = phoenix::context;

TEST(ContextWindowPack, EstimateTokensIsRoughlyTwoWordsPerToken) {
  EXPECT_EQ(cp::estimateTokens(""), 0u);
  EXPECT_EQ(cp::estimateTokens("hello"), 1u);
  EXPECT_EQ(cp::estimateTokens("hello world"), 1u);
  EXPECT_EQ(cp::estimateTokens("one two three four"), 2u);
  EXPECT_EQ(cp::estimateTokens("one two three four five"), 3u);
  /* CJK: ~2 characters per packed token. */
  EXPECT_EQ(cp::estimateTokens("\xE4\xBD\xA0\xE5\xA5\xBD"), 1u);             /* 2 han */
  EXPECT_EQ(cp::estimateTokens("\xE4\xBD\xA0\xE5\xA5\xBD\xE4\xB8\x96\xE7\x95\x8C"), 2u); /* 4 han */
  EXPECT_EQ(cp::charsPerPackedToken(), 6u);
}

TEST(ContextWindowPack, SlotBudgetNeverExceedsTheRealSlot) {
  /* The live configuration: 682-token slot, 128 output tokens, 384 template
     tokens, pack_prompt ngram=2. */
  const auto b = cp::slotPromptBudget(682, 128, 384, 2);
  EXPECT_EQ(b.slotTokens, 682);
  EXPECT_EQ(b.genReserveTokens, 128);
  /* Overhead is clamped down so generation + overhead + prompt fit exactly. */
  EXPECT_LE(b.promptPositions + b.genReserveTokens + b.overheadTokens, 682);
  EXPECT_EQ(b.promptPositions + b.genReserveTokens + b.overheadTokens, 682);
  /* ngram=2 doubles the *text* tokens the same positions can carry. */
  EXPECT_EQ(b.ngramFactor, 2);
  EXPECT_EQ(b.promptTokens, b.promptPositions * 2);
  EXPECT_EQ(b.promptChars, static_cast<size_t>(b.promptTokens) * 6u);
  EXPECT_TRUE(b.fits);
  /* Regression: the old planner returned 8192 here (= 1201 % of the slot). */
  EXPECT_LT(b.promptTokens, 8192);
}

TEST(ContextWindowPack, GenerationIsReservedBeforeOverhead) {
  const auto b = cp::slotPromptBudget(682, 300, 384, 1);
  EXPECT_EQ(b.genReserveTokens, 300);
  /* Prompt keeps at least half the slot while generation leaves room. */
  EXPECT_GE(b.promptPositions, 682 / 2);
  EXPECT_LE(b.promptPositions + 300 + b.overheadTokens, 682);
}

TEST(ContextWindowPack, GenerationLargerThanSlotNeverProducesNegativePrompt) {
  const auto b = cp::slotPromptBudget(256, 999, 384, 3);
  EXPECT_EQ(b.slotTokens, 256);
  EXPECT_EQ(b.genReserveTokens, 256);
  EXPECT_EQ(b.promptPositions, 0);
  EXPECT_EQ(b.promptTokens, 0);
  EXPECT_FALSE(b.fits);
  /* No negative/underflowed sizes. */
  EXPECT_EQ(b.promptChars, 0u);
}

TEST(ContextWindowPack, DegenerateInputsAreClamped) {
  const auto b = cp::slotPromptBudget(0, -5, -7, 1);
  EXPECT_EQ(b.slotTokens, 1);
  EXPECT_EQ(b.genReserveTokens, 0);
  EXPECT_EQ(b.overheadTokens, 0);
  EXPECT_GE(b.promptPositions, 0);
  EXPECT_TRUE(b.fits);

  const auto n = cp::slotPromptBudget(682, 0, 0, 99);
  EXPECT_EQ(n.ngramFactor, 3); /* ngram factor capped at 3 */
}

TEST(ContextWindowPack, CausalOverrideReplacesCtxTimesNgram) {
  cp::PackOptions opt;
  opt.ctxTokens = 4096;
  opt.ngramMerge = 2;
  opt.causalTokenOverride = 341; /* 682 - 128 gen - 213 overhead */
  const std::string text(100000, 'x');
  const auto r = cp::packContext(text, "", opt);
  EXPECT_EQ(r.causalTokenBudget, 341u);
  /* Last-window rule: at most override x 6 chars, taken from the tail. */
  EXPECT_LE(r.recentFull.size(), 341u * 6u);
  ASSERT_FALSE(r.recentFull.empty());
  EXPECT_EQ(r.recentFull, text.substr(text.size() - r.recentFull.size()));
  EXPECT_GT(r.droppedChars, 0u);
  EXPECT_TRUE(r.usedSummary);
  EXPECT_FALSE(r.pinnedSummary.empty());
}

TEST(ContextWindowPack, PinnedStreamsDoNotConsumeCausalBudget) {
  cp::PackOptions opt;
  opt.causalTokenOverride = 100;
  opt.includeGnnSummary = true;
  opt.gnnBudgetTokens = 32;
  const std::string text(5000, 'a');
  const std::string gnn(2000, 'g');
  const auto r = cp::packContext(text, gnn, opt);
  EXPECT_TRUE(r.usedGnn);
  /* GNN text is truncated to its own pinned budget, independently of the
     causal window. */
  EXPECT_LE(r.gnnPinned.size(), 32u * 6u);
  EXPECT_EQ(r.recentFull.size(), 100u * 6u);
  EXPECT_LE(r.estimatedTokens, 100u);
  /* The packed legacy blob carries both stream headers. */
  EXPECT_NE(r.packed.find("=== Recent full text"), std::string::npos);
  EXPECT_NE(r.packed.find("=== GNN summary (pinned)"), std::string::npos);
}

TEST(ContextWindowPack, SummaryModeShrinksRecentWindow) {
  cp::PackOptions full;
  full.causalTokenOverride = 300;
  full.mode = "full_and_summary";
  cp::PackOptions summ = full;
  summ.mode = "summary";
  const std::string text(20000, 'z');
  const auto a = cp::packContext(text, "", full);
  const auto b = cp::packContext(text, "", summ);
  EXPECT_GT(a.recentFull.size(), b.recentFull.size());
  EXPECT_TRUE(a.usedSummary);
  EXPECT_TRUE(b.usedSummary);
}

TEST(ContextWindowPack, ShortTextIsKeptWholeAndNotSummarized) {
  cp::PackOptions opt;
  opt.causalTokenOverride = 500;
  const std::string text = "A short conversation that fits in one window.";
  const auto r = cp::packContext(text, "", opt);
  EXPECT_EQ(r.recentFull, text);
  EXPECT_EQ(r.droppedChars, 0u);
  EXPECT_FALSE(r.usedSummary);
}

TEST(ContextWindowPack, NgramDoublesCausalTextBudgetWhenNoOverride) {
  cp::PackOptions one;
  one.ctxTokens = 1000;
  one.ngramMerge = 1;
  cp::PackOptions two = one;
  two.ngramMerge = 2;
  EXPECT_EQ(cp::packContext("", "", one).causalTokenBudget, 1000u);
  EXPECT_EQ(cp::packContext("", "", two).causalTokenBudget, 2000u);
  /* ctxTokens is floored at 256 so a tiny/missing config cannot starve. */
  cp::PackOptions tiny;
  tiny.ctxTokens = 1;
  EXPECT_EQ(cp::packContext("", "", tiny).causalTokenBudget, 256u);
}

TEST(ContextWindowPack, FitHelpersRespectBudgets) {
  const std::string s = "abcdefghij";
  EXPECT_EQ(cp::fitTokensTail(s, 0), "");
  EXPECT_EQ(cp::fitTokensHead(s, 0), "");
  EXPECT_EQ(cp::fitTokensTail(s, 100), s);
  EXPECT_EQ(cp::takeTailChars(s, 3), "hij");
  EXPECT_EQ(cp::takeHeadChars(s, 3), "abc");
  /* 1 packed token = 6 chars. */
  EXPECT_EQ(cp::fitTokensTail(s, 1), "efghij");
  EXPECT_EQ(cp::fitTokensHead(s, 1), "abcdef");
}

TEST(ContextWindowPack, ExtractiveSummaryNeedsABudgetAndPreservesEnds) {
  const std::string s = "HEAD-" + std::string(4000, 'm') + "-TAIL";
  EXPECT_EQ(cp::extractiveSummary(s, 0), "");
  EXPECT_EQ(cp::extractiveSummary(s, 31), "");
  EXPECT_EQ(cp::extractiveSummary("short", 64), "short");
  const auto summ = cp::extractiveSummary(s, 64); /* 384 chars */
  EXPECT_FALSE(summ.empty());
  EXPECT_NE(summ.find("HEAD-"), std::string::npos);
  EXPECT_NE(summ.find("-TAIL"), std::string::npos);
  EXPECT_NE(summ.find("omitted"), std::string::npos);
  /* The summary itself must not explode past its character budget by much. */
  EXPECT_LT(summ.size(), 64u * 6u + 160u);
}

TEST(ContextWindowPack, OptionsFromJsonClampsIntoSupportedRange) {
  const cp::PackOptions defaults;
  {
    nlohmann::json j = {{"contextPack", "summary"},
                        {"includeGnnSummary", true},
                        {"ctxTokens", 100},   /* below floor */
                        {"ngramMerge", 99}};  /* above cap */
    const auto o = cp::optionsFromJson(j, defaults);
    EXPECT_EQ(o.mode, "summary");
    EXPECT_TRUE(o.includeGnnSummary);
    EXPECT_EQ(o.ctxTokens, 2048);
    EXPECT_EQ(o.ngramMerge, 3);
  }
  {
    nlohmann::json j = {{"contextPack", "bogus"}, {"ctxSize", 999999},
                        {"ngram_merge", -4}};
    const auto o = cp::optionsFromJson(j, defaults);
    EXPECT_EQ(o.mode, defaults.mode);   /* invalid mode ignored */
    EXPECT_EQ(o.ctxTokens, 32768);      /* clamped high */
    EXPECT_EQ(o.ngramMerge, 0);         /* clamped low */
  }
  {
    /* Not an object: defaults returned unchanged. */
    const auto o = cp::optionsFromJson(nlohmann::json::array(), defaults);
    EXPECT_EQ(o.ctxTokens, defaults.ctxTokens);
    EXPECT_EQ(o.mode, defaults.mode);
  }
  {
    /* 16k context scales the pinned budgets up. */
    nlohmann::json j = {{"ctxTokens", 16384}};
    const auto o = cp::optionsFromJson(j, defaults);
    EXPECT_GE(o.summaryBudgetTokens, 1536);
    EXPECT_GE(o.gnnBudgetTokens, 384);
  }
}
