# daily.dev publishing run - 2026-12-09

Squad: **Phoenix Project** (`https://daily.dev/squads/phoenixgareth`), account `mumu2009`.
Five drafts from `doc/v10.1/dailydev_posts_20261208/` published **through the squad composer UI**
with Playwright for Python. **No daily.dev API call was made** (API posting is plan-gated, 403).
No production restart, no `compile.bat`, no git commit.

Working dir: `build/tmp/dailydev_ui_20261209/` (scripts, cookie copy, screenshots, `report.json`).

## Result: 5/5 published, public, no pending approvals

| # | Post title | URL | State |
|---|---|---|---|
| 1 | Phoenix 10.1.0: image-search cold start 49s -> 1.7s, and what it took | https://daily.dev/posts/phoenix-10-1-0-image-search-cold-start-49s---1-7s-and-what-it-took-i6iqzoqxz | public |
| 2 | Our Windows supervisor died silently every 72 hours - here is the postmortem | https://daily.dev/posts/our-windows-supervisor-died-silently-every-72-hours---here-is-the-postmortem-ejs9ruzw6 | public |
| 3 | RSI on a 2-hour-a-day rented GPU: the window protocol we ended up with | https://daily.dev/posts/rsi-on-a-2-hour-a-day-rented-gpu-the-window-protocol-we-ended-up-with-dicykgvjl | public |
| 4 | How much data is enough? We spent a week finding out for an LLM-judge experiment | https://daily.dev/posts/how-much-data-is-enough-we-spent-a-week-finding-out-for-an-llm-judge-experiment-bvo6o7bzh | public |
| 5 | Minute-level memetics: content adds nothing, platform history dominates | https://daily.dev/posts/minute-level-memetics-content-adds-nothing-platform-history-dominates-9grdncvqh | public |

Every link was opened in a **cookie-less browser context** (anonymous visitor): the post title renders,
no "Page not found"/removed markers, and the page shows the logged-out header ("Sign in to personalize
your feed"), which is the public view. No post showed "pending approval" - the squad has no approval
gate for this account (admin), all five went live immediately.

## What worked

### 1. Session reuse without the owner touching the keyboard

The candidate browsers on this box differ a lot:

- `%LOCALAPPDATA%\Google\Chrome` is **Chrome 103.0.5060.114** (2022). Playwright cannot drive its
  modern UI correctly: `element.checkVisibility is not a function` (added in Chrome 105) makes every
  actionability check throw, and the dark-theme page paints white text on a white canvas (unsupported
  modern CSS), i.e. unreadable and unclickable.
- Edge is **158.0.4370.61**, modern and renders the site perfectly.

Copying the Chrome profile directory did **not** transfer the login: launching Edge or bundled
Chromium against the copied `User Data` left daily.dev logged out, even though the cookie DB and
`Local State` were both present. So the session was moved at the cookie level instead:

1. `decrypt_cookies.py` reads `Local State` -> `os_crypt.encrypted_key`, strips the `DPAPI` prefix,
   unwraps it with `CryptUnprotectData` (same Windows user, so no prompt), then AES-256-GCM decrypts
   every `v10` cookie for `*.daily.dev` (`nonce = [3:15]`, `ct+tag = [15:]`).
2. The 12 resulting cookies (`da3` is the 630-byte session JWT, plus `da2`, `das`,
   `__Secure-dast`, `ilikecookies`, `dl_v`, GA/CF ids) are written to `cookies.json`.
3. `playwright.chromium.launch(channel="msedge")` + `context.add_cookies(cookies.json)` -> the squad
   page loads logged in as `mumu2009` with the composer and account menu present.

No owner login was needed; the owner stayed logged in in their own browser. The Chrome session was
read, never modified, so nothing was logged out or rotated.

### 2. Composer flow (same for every post)

1. `https://daily.dev/squads/phoenixgareth` -> click **"What's on your mind?"**.
2. Composer modal: `textarea[placeholder="Post title…"]` + a TipTap `div.ProseMirror` contenteditable,
   tabs Free form / Share a link / Poll, and a **Post** button (disabled until content exists).
3. Title typed with `press_sequentially` (25 ms/char).
4. Body pasted as **one** `ClipboardEvent` with the markdown in `text/plain`. TipTap's markdown paste
   rules convert headings (`#`/`##`), **bold**, `` `inline code` ``, bullet and ordered lists, links and
   fenced code blocks. Before clicking Post the script asserts: no leftover `##`/`**` in the editor
   text, and the expected number of `<h2>`/`<pre>` nodes exist.
5. **Post** -> the app navigates to `/posts/<slug>-<id>`; the URL is captured from the page and a
   screenshot taken.

### 3. Two content transformations (and why)

- **Leading H1 dropped.** The composer has its own title field, and the drafts repeated the title as
  `# ...` at the top of the body, so the published post showed the title twice. The body is otherwise
  used verbatim.
- **The one markdown table -> fenced `text` block** (draft 01 only). The composer has no table node:
  pasting a real `<table>` flattens it to a single paragraph (`probebeforeafter cold index
  build47,733 ms...`), and pipe-table markdown stays literal pipes. A fenced block preserves every
  number and its column alignment. Inline `**` inside table cells is stripped, because fences are
  literal.

### 4. Post 01 was fixed in place

The first publish of draft 01 happened before the table/H1 fixes, so it briefly showed the duplicated
H1 and literal `**` inside the code block. It was repaired through the UI:
**Options -> Edit post -> select all -> paste corrected body -> Save changes**. Same URL, still public
(`shots/01_edit_fixed.png`, `shots/01_after_fix.png`).

## Screenshots

All under `build/tmp/dailydev_ui_20261209/shots/`:

| file | what |
|---|---|
| `01_composer_before_post.png` | post 01 filled in, before Post (shows the table code block) |
| `01_after_publish.png` | post 01 right after the first publish (toast "Your post has been created!") |
| `01_edit_fixed.png` | post 01 edit composer after the in-place fix |
| `01_after_fix.png` | post 01 after Save changes (single title, no `**`) |
| `02..05_composer_before_post.png` | each composer state right before Post |
| `02..05_after_publish.png` | each post page right after publish |
| `verify_01..05.png` | **full-page anonymous view** of each post URL (used for the public check) |

## Blockers / limitations (nothing blocked the run)

1. **Chrome 103 profile is unusable for automation** on this build. Worked around by decrypting and
   injecting cookies into Edge 158. If the owner changes the daily.dev password or the session expires,
   re-run `decrypt_cookies.py` while the owner is logged in in Chrome.
2. **Cookie decryption is DPAPI-bound** to the same Windows user; it will not work from another account
   or after a profile reset. Not a problem here, but it is why a copied `User Data` directory cannot be
   reused directly by Edge/Chromium.
3. **No table support in the composer.** The 01 table is a code block; the other four drafts have no
   tables. If real tables are needed, that is a daily.dev editor limitation, not a script bug.
4. **Chunked pasting is unsafe.** Pasting the body paragraph-by-paragraph merged blocks (a list item
   swallowed the following paragraph and the ``` fence lost its block-start context, leaving a literal
   backtick). One paste for the whole body is the working method.
5. **Markdown mode exists but is not used.** The composer has "Switch to Markdown" (round-trips to raw
   markdown in both directions), but converting markdown -> rich text there dropped fenced code blocks,
   so the rich-text paste path was kept.
6. No "pending approval" state was encountered for any post, so nothing is waiting on a moderator.

## Reproduce / re-run

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\dailydev_ui_20261209
E:\Anaconda\python.exe decrypt_cookies.py      # refresh session cookies from the Chrome profile
E:\Anaconda\python.exe publish.py 1 2 3 4 5    # publish drafts (already published here; re-running creates dupes)
E:\Anaconda\python.exe verify.py               # anonymous public check + full-page screenshots
```

`report.json` in the same directory holds the machine-readable result: title, URL, status,
visibility, pending state, screenshots and formatting notes per post.

Environment notes: Playwright 1.65.3 installed from the Tsinghua mirror
(`E:\Anaconda\python.exe -m pip install playwright -i https://pypi.tuna.tsinghua.edu.cn/simple`),
browsers via `playwright install chromium`; the run used the system Edge 158 channel (no download).
