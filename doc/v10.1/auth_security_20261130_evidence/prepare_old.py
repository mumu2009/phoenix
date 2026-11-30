"""Second isolated instance: the CURRENT production auth block (empty jwtSecret,
preferLocalToken=false) so the positive case of the finding can be reproduced
without ever touching the live gateway.  Ports 5296 (gw) / 5281 (fe)."""
import json, pathlib, os

SRC = pathlib.Path(r"E:\079\v6.0Alixander\phoenix")
FIXED = pathlib.Path(r"E:\079\v6.0Alixander\tmp\auth_iso")
OLD = pathlib.Path(r"E:\079\v6.0Alixander\tmp\auth_iso_old")
for sub in ("config", "auth", "logs", "web", "runtime_store", "config/research"):
    (OLD / sub).mkdir(parents=True, exist_ok=True)

cfg = json.loads((FIXED / "config" / "phoenix.json").read_text(encoding="utf-8"))
cfg["main"]["gateway"] = {"host": "127.0.0.1", "port": 5296}
cfg["frontend_server"]["port"] = 5281
cfg["chat"]["aiApiBase"] = "http://127.0.0.1:5296"
cfg["api"]["gatewayPort"] = "5296"
cfg["auth"]["jwtSecret"] = ""            # <-- the live production value
cfg["auth"]["preferLocalToken"] = False
(OLD / "config" / "phoenix.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
(OLD / "auth" / "users.json").write_text('{"users":[]}\n', encoding="utf-8")
(OLD / "web" / "index.html").write_text("<!doctype html><title>phoenix-auth-iso-old</title>\n", encoding="utf-8")
(OLD / "package.json").write_text('{"name":"phoenix-auth-iso-old","private":true}\n', encoding="utf-8")

def hardlink(src: pathlib.Path, dst: pathlib.Path):
    if dst.exists():
        return
    try:
        os.link(src, dst)
    except OSError:
        import shutil
        shutil.copy2(src, dst)

hardlink(SRC / "phoenix_main.exe", OLD / "phoenix_main.exe")
for dll in SRC.glob("*.dll"):
    hardlink(dll, OLD / dll.name)
print("old-config instance prepared at", OLD)
print("auth:", json.dumps(cfg["auth"], indent=1))
print("ports:", cfg["main"]["gateway"], cfg["frontend_server"]["port"])
