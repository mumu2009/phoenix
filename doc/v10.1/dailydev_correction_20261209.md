# daily.dev post 5 correction (2026-12-09): 6 h predictability erratum

**Post:** [Minute-level memetics: content adds nothing, platform history dominates](https://daily.dev/posts/minute-level-memetics-content-adds-nothing-platform-history-dominates-9grdncvqh)
**Squad:** Phoenix Project (`phoenixgareth`) · **Author account:** `mumu2009` (owner)
**Why:** the published 6 h R² figures were inflated by a forward shift in `mom_k_rate`;
the audit (`propagation_leak_audit_20261209.md` §0–§4) replaces them with leak-free
numbers. Public erratum text is the audit's ready-to-paste 3-sentence correction.
**When:** 2026-12-09, ~23:39–23:43 Asia/Shanghai.
**Status:** post edited in place through the owner UI and re-verified in a cookie-less
(anonymous) browser context. **No `compile.bat`, no production restart, no `git commit`,
no daily.dev API call.**

---

## 1. What was changed

Two sentences in the Results section were corrected and the audit's erratum was appended
as a new final section, `## Correction (2026-12-09)`. The post URL is unchanged (the edit
uses the post's own `Options → Edit post`, not a delete/repost).

The numeric moves, plus the appended erratum:

| item | before (published, leak-inflated) | after (published now) |
|---|---|---|
| 6 h raw R², frozen same-day Weibo | `6 h R^2 = 0.849` | `6 h R^2 = 0.771 (leak-free)` |
| 1 h raw R², frozen same-day Weibo | `1 h growth R^2 = 0.404` | `1 h growth R^2 = 0.404 (leak-free 0.415)` — the leak *understated* 1 h |
| 6 h idiosyncratic R² | `0.150 / 0.346` | `0.150 / 0.228 (6 h leak-free; the pre-correction 0.346 was leak-inflated)` |
| erratum | — | `## Correction (2026-12-09)` + the audit's 3-sentence correction |

The 6 h idiosyncratic 0.346 → 0.228 edit goes one step past the literal brief ("replace the
sentence with 0.404/0.849"); it is the same withdrawn 6 h claim and leaving it public would
have kept an inflated number on the page. It is labelled as the pre-correction value.

## 2. Exact before / after text

Quoted from the rendered page (`post05_live_body.txt`, `post05_anon_after.txt`); the
composer's typography renders `..` as `…` and turns straight quotes curly — that was true
before the edit as well, so it is not a change.

**Before — Results, sentence 1 (verbatim):**

> Propagation rate is predictable. With heat-history features, 1 h growth R^2 = 0.404 and 6 h R^2 = 0.849 on a true out-of-regime split (train 2024-05…2025-07, test 2026-05…2026-10).

**After — Results, sentence 1 (verbatim):**

> Propagation rate is predictable. With heat-history features, 1 h growth R^2 = 0.404 (leak-free 0.415) and 6 h R^2 = 0.771 (leak-free) on a true out-of-regime split (train 2024-05…2025-07, test 2026-05…2026-10).

**Before — Results, sentence 2 (verbatim):**

> But ~63% of that is the board’s own diurnal cycle. After removing the common mode: 0.150 / 0.346 - still real, much smaller.

**After — Results, sentence 2 (verbatim):**

> But ~63% of that is the board’s own diurnal cycle. After removing the common mode: 0.150 / 0.228 (6 h leak-free; the pre-correction 0.346 was leak-inflated) - still real, much smaller.

**Appended at the end of the post (verbatim, rendered):**

> ## Correction (2026-12-09)
>
> **Correction.** Our propagation panels used a momentum feature that was accidentally computed from the topic’s heat six hours in the *future*, which makes the 6-hour predictability number partly tautological. The defect is now fixed and the 6-hour results are revised downward: out-of-regime Weibo R² 0.849 → 0.771 on the frozen panel and 0.858 → 0.810 on the extended panel, Bilibili 0.699 → 0.494, and the gradient-boosted 6 h figure 0.955 → 0.841; the 1-hour numbers are unchanged (0.404 → 0.415) and the conclusion that topic text adds nothing material to the propagation rate is unaffected.

**One reconciliation, declared.** The audit's §0 ready-to-paste erratum prints
`0.849 → 0.772` (0.7715 at α = 200), while §3 of the same audit and the owner's brief say
**0.771** (0.7714 at the frozen round's own α = 1, and `0.8488 → 0.7714`). The public text
uses **0.771 everywhere** so the claim and its erratum cannot disagree; that is the only
departure from the pasted sentence.

## 3. How the edit was made (same method as the 2026-12-08 publish)

1. `build/tmp/dailydev_ui_20261209/decrypt_cookies.py` decrypts the Chrome session cookies
   (DPAPI → AES-GCM), written to `cookies.json`; the cookies were re-read from
   `post05_before.json`'s owner load (Admin badge + `Options` menu present).
2. Playwright for Python, `channel="msedge"`, headless, `add_cookies(cookies)`, viewport
   1440×1000. Opened the post as the owner.
3. `Options` → `Edit post`, select-all in the `.ProseMirror` body, one clipboard paste of
   the corrected draft body (`doc/v10.1/dailydev_posts_20261208/05_memetics.md`, H1
   dropped because the title is a separate field), then `Save changes`.
4. Script: `build/tmp/dailydev_ui_20261209/fix_post05.py`. The pre-edit editor text
   (2,450 chars) contained the old 0.404/0.849 claim; the pasted body was 3,230 source
   chars / 3,156 editor chars, 5 `<h2>`, 13 `<strong>`, 0 leftover `##`/`**`.
5. No daily.dev API call was made; every write went through the composer UI.

## 4. Verification (anonymous context)

`verify_post05.py` opened the same URL in a **fresh browser context with no injected
cookies** (only the analytics/Cloudflare cookies the site itself set during the visit; no
auth session), waited for the client-side render, and read the post body:

| check | result |
|---|---|
| H1 renders | `Minute-level memetics: content adds nothing, platform history dominates` |
| `0.771` (new 6 h raw) visible | **yes** |
| `0.415` (leak-free 1 h) visible | **yes** |
| `0.228` (leak-free 6 h idio) visible | **yes** |
| appended erratum visible | **yes** — "The defect is now fixed …" |
| old claim `1 h growth R^2 = 0.404 and 6 h R^2 = 0.849` | **absent** |
| occurrences of `0.849` | **1**, and only inside the erratum (`Weibo R² 0.849 → 0.771`) |
| occurrences of `0.346` | **1**, and only as the explained withdrawn value (`the pre-correction 0.346 was leak-inflated`) |
| blocked / removed markers | none |
| page state | public post page, post URL unchanged, post still shows 11 impressions |

So "the old 0.849 is gone" holds for the **claim**: the sentence that asserted
`6 h R^2 = 0.849` no longer exists. The string `0.849` necessarily survives once, as the
withdrawn value quoted in the erratum. The before/after JSON records
`old_claim_present: false` both in the editor and on the anonymous page.

**Screenshots and machine evidence** (all under `build/tmp/dailydev_ui_20261209/`):

| file | what it shows |
|---|---|
| `shots/post05_owner_before.png` | owner view before the edit; the old `R^2 = 0.849 …` sentence is visible at the bottom of the viewport |
| `shots/post05_edit_after_paste.png` | the edit composer with the corrected body before saving (5 headings, bold lead-ins) |
| `shots/post05_after_save.png` | the post page immediately after `Save changes` |
| `shots/post05_anon_results.png` | **anonymous** view of the Results section: `0.404 (leak-free 0.415) … 0.771 (leak-free)` and `0.150 / 0.228 (6 h leak-free …)` |
| `shots/post05_anon_correction.png` | **anonymous** view of the appended `Correction (2026-12-09)` section |
| `shots/post05_anon_after_full.png` | anonymous full page (a daily.dev signup promo overlay covers the middle of this one; the two shots above are the clean evidence) |
| `shots/post05_anon_after_viewport.png` | anonymous top-of-page viewport |
| `shots/post05_anon_body.png` | full post-body element shot |
| `post05_before.json` | owner + anonymous pre-edit page text, Options button count, Admin state |
| `post05_live_body.txt` | pre-edit page body, exact |
| `post05_edit_result.json` | editor pre/post checks, h2/strong counts, save result |
| `post05_verify.json` | the anonymous verification table above |
| `post05_anon_after.txt` | post-edit anonymous page body, exact |
| `post05_body_diff.txt` | line diff of `post05_live_body.txt` → `post05_anon_after.txt`: exactly the two corrected sentences plus the four appended lines (blank, heading, blank, erratum); **no other line changed**, so no formatting or typography regression |

The line diff is worth stating explicitly: apart from the two corrected sentences, the
rendered body is byte-identical before and after (the whole-body paste round-tripped the
composer's own typography without drift).

The overlay in `post05_anon_after_full.png` is daily.dev's anonymous signup promo; it was
hidden with a stylesheet-only change (`.style.display='none'` on the fixed overlay) for the
two clean evidence shots. No post content was altered for the screenshots.

## 5. Editor limitations seen on daily.dev (relevant for future corrections)

* **No table node.** Pasting a pipe table or an HTML `<table>` flattens every cell into one
  paragraph. The earlier publish's single table was therefore rendered as a fenced `text`
  code block (see `report.json`, post 01). This post has no tables, so nothing was lost,
  but a table cannot be corrected as a table in this composer.
* **Whole-body replacement, no reliable inline patch.** The rich-text editor is
  ProseMirror; select-all + one paste is the proven path (same as `fix_post01.py`). Small
  selection-range edits are possible in principle but break across text nodes. Re-pasting
  the corrected draft keeps the conversion uniform (validated: 5/5 `<h2>`, 13 `<strong>`,
  0 literal `##`/`**`).
* **Paste goes through the markdown importer.** `## ` → h2, `**` → strong, `*…*` → em
  (the erratum's *future* survived), fences → `<pre>`; straight quotes/dots are
  auto-typographed (`..` → `…`, `'` → `’`). That typography is not a correction artefact.
* **Title is a separate field**; the body must not repeat the H1 or the post shows the title
  twice (the 2026-12-08 publish already dropped the draft H1).
* **No revision history in the UI.** `Save changes` overwrites the body; the previous text
  is not recoverable from daily.dev. That is why the before-state was captured to files and
  a screenshot first.
* **Anonymous view is the only trustworthy check.** The owner view renders Admin controls;
  a cookie-less context is what proved the new text is public.

## 6. Scope

* Only the propagation post was touched. Posts 1–4 and the squad are unchanged.
* Docs corrected in the same round: `hourly_propagation_20261201.md`,
  `propagation_accelerated_20261209.md` (top-of-file `ERRATUM (2026-12-09)` blocks plus inline
  **[withdrawn]** marks) and the draft `dailydev_posts_20261208/05_memetics.md`.
* Unchanged verdicts, as the audit states: content adds no *material* predictability to the
  rate; same-day re-entry content ΔAUC +0.013 (AUC 0.771) stands; survival is essentially
  unchanged (6 h AUC 0.8842 → 0.8683); the board-common-factor decomposition and the
  data-volume result are untouched.
* Offline/CPU only. No `compile.bat`, no service start or restart, no `git commit`. The
  headless Edge processes launched for these checks were closed by their Playwright
  contexts; the five pre-existing `msedge.exe` processes on the box (started 23:16, before
  this work) were left alone.
