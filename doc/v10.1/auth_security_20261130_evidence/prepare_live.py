"""Third isolated instance: takes the auth block from the LIVE production files
(config/phoenix.json + config/research/w5_production_armed.json, merged exactly
like loadSharedRuntimeConfig does) and runs it on isolated ports 5396/5381.
Nothing but ports/paths/subsystems is overridden; the auth block is untouched."""
import json, pathlib, os

PHX = pathlib.Path(r"E:\079\v6.0Alixander\phoenix")
ISO = pathlib.Path(r"E:\079\v6.0Alixander\tmp\auth_iso")
LIVE = pathlib.Path(r"E:\079\v6.0Alixander\tmp\auth_iso_live")
for sub in ("config", "auth", "logs", "web", "runtime_store"):
    (LIVE / sub).mkdir(parents=True, exist_ok=True)

def merge(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        r = dict(a)
        for k, v in b.items():
            r[k] = merge(a[k], v) if k in a else v
        return r
    return b

live_base = json.loads((PHX / "config" / "phoenix.json").read_text(encoding="utf-8"))
live_ov = json.loads((PHX / "config" / "research" / "w5_production_armed.json").read_text(encoding="utf-8"))
live_eff = merge(live_base, live_ov)

cfg = json.loads((ISO / "config" / "phoenix.json").read_text(encoding="utf-8"))
cfg["auth"] = dict(live_eff["auth"])          # <-- the real live auth block
cfg["main"]["gateway"] = {"host": "127.0.0.1", "port": 5396}
cfg["frontend_server"]["port"] = 5381
cfg["chat"]["aiApiBase"] = "http://127.0.0.1:5396"
cfg["api"]["gatewayPort"] = "5396"
assert cfg["auth"]["jwtSecret"] == live_eff["auth"]["jwtSecret"]
(LIVE / "config" / "phoenix.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
(LIVE / "auth" / "users.json").write_text('{"users":[]}\n', encoding="utf-8")
(LIVE / "web" / "index.html").write_text("<!doctype html><title>phoenix-auth-iso-live</title>\n", encoding="utf-8")
(LIVE / "package.json").write_text('{"name":"phoenix-auth-iso-live","private":true}\n', encoding="utf-8")

def hardlink(src, dst):
    if dst.exists():
        return
    try:
        os.link(src, dst)
    except OSError:
        import shutil
        shutil.copy2(src, dst)

hardlink(PHX / "phoenix_main.exe", LIVE / "phoenix_main.exe")
for dll in PHX.glob("*.dll"):
    hardlink(dll, LIVE / dll.name)
print("live-config instance prepared:", LIVE)
print("auth (from live files):", json.dumps(cfg["auth"], separators=(",", ":")))
