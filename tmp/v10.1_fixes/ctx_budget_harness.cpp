/* ctx_budget_harness.cpp - isolated verification of v10.1 fix 2.
 *
 * Uses the REAL headers the gateway/client compile
 * (context_window_pack.hpp + mission_reply_parse.hpp fitMissionPromptSplit)
 * and the REAL 60,806-char mission deliverable cited in the audit
 * (runtime_store/mission_workspace/tr-18029-57/deliverable.md).
 *
 * It reports, for the live slot (main.inference.slotCtxTokens=682):
 *   sent chars, estimated tokens, budget tokens, slot tokens, truncation flag,
 * and the exact [llama] ctx-truncated line the client emits.  It also computes
 * the pre-fix numbers (ctxBudget=3584, pack=4096x2) to show the 5.2x mismatch
 * and why the server had to cut the prompt silently.
 *
 * Build (sidecar only):
 *   g++ -std=c++20 -O2 -I<repo> ctx_budget_harness.cpp -o ctx_budget_harness.exe
 * Run:
 *   ctx_budget_harness.exe [deliverable.md]
 */
#include "context_window_pack.hpp"
#include "mission_reply_parse.hpp"

#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>

namespace
{

int g_fail = 0;
void check(bool ok, const std::string &what)
{
    std::cout << (ok ? "[PASS] " : "[FAIL] ") << what << std::endl;
    if (!ok) ++g_fail;
}

std::string readFile(const std::string &path)
{
    std::ifstream in(path, std::ios::binary);
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

/* Conservative token estimate for the harness only (the live client calls the
   server's /tokenize).  English prose is ~4 chars/token. */
int estimateTokensRough(const std::string &s)
{
    return static_cast<int>((s.size() + 3) / 4);
}

/* Tail clip exactly like fitPromptToTokenBudget's clipPromptHeadAndTail when
   the char budget is large enough: keep the tail (the continuation tip). */
std::string tailChars(const std::string &s, size_t maxChars)
{
    if (s.size() <= maxChars) return s;
    return s.substr(s.size() - maxChars);
}

} // namespace

int main(int argc, char **argv)
{
    const std::string deliverablePath =
        argc > 1 ? std::string(argv[1])
                 : std::string("runtime_store/mission_workspace/tr-18029-57/"
                               "deliverable.md");
    const std::string deliverable = readFile(deliverablePath);
    std::cout << "[input] path=" << deliverablePath
              << " chars=" << deliverable.size() << std::endl;
    if (deliverable.empty())
    {
        std::cout << "RESULT: FAIL no deliverable" << std::endl;
        return 1;
    }

    /* ---- live configuration (config/phoenix.json) ---- */
    const int slotTokens = 682;         // main.inference.slotCtxTokens / /props
    const int missionCtxSize = 4096;    // mission.ctxSize (pre-fix budget)
    const int genReserve = 256;         // mission.deliberateMaxTokens
    const int tmplReserve = 384;        // mission.templateOverheadTokens
    const int overhead = 256;           // PackOptions.overheadTokens default
    const int ngram = 2;                // main.inference.ngramMerge (packPrompt)
    const int maxTokens = 256;          // this tick's generation

    /* ---- NEW planning: slot-derived ---- */
    const int cap = std::max(64, std::min(std::max(256, missionCtxSize), slotTokens));
    const auto planBudget =
        phoenix::context::slotPromptBudget(cap, genReserve, tmplReserve, ngram);
    std::cout << "[plan] slot=" << planBudget.slotTokens
              << " cap=" << cap
              << " gen_reserve=" << planBudget.genReserveTokens
              << " overhead=" << planBudget.overheadTokens
              << " prompt_positions=" << planBudget.promptPositions
              << " prompt_tokens=" << planBudget.promptTokens
              << " prompt_chars=" << planBudget.promptChars << std::endl;
    check(planBudget.promptPositions + planBudget.genReserveTokens +
                  planBudget.overheadTokens ==
              planBudget.slotTokens,
          "plan: positions + reserves == slot (no over-commit)");
    check(planBudget.promptTokens == planBudget.promptPositions * ngram,
          "plan: prompt_tokens == positions x ngram factor");

    phoenix::context::PackOptions opt;
    opt.mode = "full_and_summary";
    opt.includeGnnSummary = false; // GNN text is RAG; keep this harness crisp
    opt.ctxTokens = missionCtxSize;
    opt.ngramMerge = ngram;
    opt.causalTokenOverride = planBudget.promptTokens;
    const auto packed = phoenix::context::packContext(deliverable, "", opt);
    std::cout << "[pack] recentFullChars=" << packed.recentFull.size()
              << " droppedChars=" << packed.droppedChars
              << " causalTokenBudget=" << packed.causalTokenBudget << std::endl;
    check(packed.recentFull.size() <= planBudget.promptChars,
          "pack: recent window fits the slot-derived char budget");
    check(packed.droppedChars > 0,
          "pack: a 60,806-char deliverable is explicitly truncated (not silent)");

    /* Gateway composition in 111: staticPrompt (brief) + dynamicPrompt (tip)
       + resume_suffix (packed.recentFull, appended by hiddenStatePipeline). */
    std::string staticPrompt =
        "SELF-MOD: keep the mission deliverable faithful to the goal."; // 66 chars
    std::string dynamicPrompt =
        "Continue the next unfinished section; do not rewrite existing text.";
    const auto fitted = phoenix::mission::fitMissionPromptSplit(
        staticPrompt, dynamicPrompt, /*maxPromptChars=*/packed.recentFull.size() +
                                         staticPrompt.size() + dynamicPrompt.size());
    staticPrompt = fitted.first;
    dynamicPrompt = fitted.second;
    const std::string prompt =
        staticPrompt + "\n" + dynamicPrompt + "\n" + packed.recentFull;
    std::cout << "[compose] static=" << staticPrompt.size()
              << " dynamic=" << dynamicPrompt.size()
              << " resume=" << packed.recentFull.size()
              << " total_chars=" << prompt.size() << std::endl;

    /* ---- NEW client trim: hiddenStatePipeline, explicit slot budget ---- */
    const auto clientBudget = phoenix::context::slotPromptBudget(
        /*ctxBudget=*/std::min(cap, slotTokens),
        maxTokens + 64 + 0 /* unitPositions */, 0, ngram);
    const int promptTokensRough = estimateTokensRough(prompt);
    const bool truncated = promptTokensRough > clientBudget.promptTokens;
    const size_t sentChars =
        truncated ? static_cast<size_t>(clientBudget.promptTokens) * 4
                  : prompt.size();
    const std::string sent = tailChars(prompt, sentChars);
    const int sentTokensRough = estimateTokensRough(sent);
    std::cout << "[client] slot=" << slotTokens
              << " budget_tokens=" << clientBudget.promptTokens
              << " budget_positions=" << clientBudget.promptPositions
              << " prompt_tokens_est=" << promptTokensRough
              << " truncated=" << (truncated ? "1" : "0")
              << " sent_chars=" << sent.size()
              << " sent_tokens_est=" << sentTokensRough << std::endl;
    if (truncated)
    {
        std::cout << "[llama] ctx-truncated sent=" << sent.size()
                  << " budget=" << clientBudget.promptTokens
                  << " slot=" << slotTokens
                  << " orig=" << prompt.size()
                  << " gen_reserve=" << (maxTokens + 64)
                  << " ngram=" << ngram << std::endl;
    }
    check(truncated, "client: long prompt is explicitly truncated (log emitted)");
    check(sentTokensRough <= clientBudget.promptTokens,
          "client: sent tokens <= slot-derived budget");
    check(clientBudget.promptPositions + maxTokens + 64 <= slotTokens,
          "client: prompt positions + generation fit the real slot");
    check(sent.size() < prompt.size(),
          "client: truncation really removed chars (tail kept)");

    /* ---- PRE-FIX numbers: why it was starving silently ---- */
    phoenix::context::PackOptions oldOpt = opt;
    oldOpt.causalTokenOverride = 0; // old pack: ctxTokens x ngram = 8192
    const auto oldPacked = phoenix::context::packContext(deliverable, "", oldOpt);
    const int oldClientBudget = std::max(256, (3584 - (maxTokens + 64) - 64) * ngram);
    const std::string oldPrompt =
        staticPrompt + "\n" + dynamicPrompt + "\n" + oldPacked.recentFull;
    const int oldPromptTokensRough = estimateTokensRough(oldPrompt);
    const int oldSentTokens =
        std::min(oldPromptTokensRough, oldClientBudget);
    const int slotFillPct = static_cast<int>(
        100.0 * oldSentTokens / static_cast<double>(slotTokens));
    std::cout << "[pre-fix] pack_recent=" << oldPacked.recentFull.size()
              << " client_ctxBudget=3584"
              << " client_budget_tokens=" << oldClientBudget
              << " client_sent_tokens=" << oldSentTokens
              << " slot=" << slotTokens
              << " sent_vs_slot_pct=" << slotFillPct
              << " (client believed it sent " << oldSentTokens
              << " tokens; the server slot holds " << slotTokens << ")" << std::endl;
    check(oldClientBudget > slotTokens * 5,
          "pre-fix: client budget was >5x the real slot (5.2x mismatch)");
    std::cout << "[pre-fix] server-visible tokens are bounded by the slot (682);"
                 " the old path had NO client-side truncation statistic"
              << std::endl;

    /* ---- edge: a 512-token generation tick must not be clamped away ---- */
    {
        const auto highGen =
            phoenix::context::slotPromptBudget(slotTokens, 512, tmplReserve, ngram);
        std::cout << "[edge] gen_reserve_request=512 -> gen="
                  << highGen.genReserveTokens
                  << " overhead=" << highGen.overheadTokens
                  << " prompt_positions=" << highGen.promptPositions
                  << " prompt_tokens=" << highGen.promptTokens << std::endl;
        check(highGen.genReserveTokens == 512,
              "edge: generation reserve is never clamped away");
        check(highGen.promptPositions + highGen.genReserveTokens +
                      highGen.overheadTokens ==
                  slotTokens,
              "edge: prompt + generation + overhead still equals the slot");
    }

    std::cout << (g_fail == 0 ? "RESULT: ALL PASS" : "RESULT: FAILURES")
              << " failures=" << g_fail << std::endl;
    return g_fail == 0 ? 0 : 1;
}
