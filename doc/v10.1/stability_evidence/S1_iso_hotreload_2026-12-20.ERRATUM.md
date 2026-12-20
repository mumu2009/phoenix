# Erratum — S1 iso-hotreload 2026-12-20 llama-server role label

The generated run summary line

`llama-server RSS (last) | 1276 MB over 3 procs | 8B + coder + granite`

used the stability script's stale hardcoded role label. At the end of the run
the 3 actual `llama-server.exe` processes were:

- `qwen2.5-coder-1.5b-instruct-q4_k_m` on 8093
- `granite-3.1-1b-a400m-instruct-Q4_K_M` on 8100 (two processes)

There was **no 8B server**; the `llamaProcCount` and RSS values were correct.
The S1 verdict, crash count, exposure, and other criteria are unaffected.
The script label was changed to `all llama-server procs (models in process
list)` so future summaries do not repeat the false 8B claim.
