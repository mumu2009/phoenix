"""Build an isolated Phoenix instance that mirrors the production EFFECTIVE config
(base config/phoenix.json + research overlay w5_production_armed.json) but with
(a) the candidate new auth.jwtSecret, (b) isolated ports/paths/stores, and
(c) every heavy/remote subsystem disabled so the instance cannot touch
production state (llama, redis, missions, summon, addons, robots, GNN).

This is TEST-ONLY scaffolding; it never touches the production config.
"""
import json, os, shutil, pathlib, hashlib, sys

SRC = pathlib.Path(r"E:\079\v6.0Alixander\phoenix")
ISO = pathlib.Path(r"E:\079\v6.0Alixander\tmp\auth_iso")
SECRET = json.loads((SRC / "config" / "phoenix.json").read_text(encoding="utf-8"))["auth"]["jwtSecret"]
assert len(SECRET) >= 32, "production auth.jwtSecret is not set; apply the fix first"


def merge(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(a[k], v) if k in a else v
        return out
    return b


base = json.loads((SRC / "config" / "phoenix.json").read_text(encoding="utf-8"))
overlay = json.loads((SRC / "config" / "research" / "w5_production_armed.json").read_text(encoding="utf-8"))
eff = merge(base, overlay)  # exactly what the live gateway/frontend load

ISOLATION = {
    "research": {"profile": ""},
    "main": {
        "gateway": {"host": "127.0.0.1", "port": 5196},
        "frontendEnabled": False,
        "frontendSubprocess": False,
        "configHotReload": False,
        "cognitionAutonomyEnabled": False,
        "baseDir": "runtime_store",
        "dbPath": "runtime_store/ai_store.sqlite",
        "exportDir": "runtime_store",
        "pidFile": "runtime_store/phoenix_main.pid",
        "snapshotDir": "snapshots",
        "lmdbRoot": "",
        "lmdb": {"root": "lmdb", "mapMb": 64},
        "redis": {"url": "redis://127.0.0.1:16379", "channel": "AI-iso", "cacheDb": 9,
                  "cachePrefix": "ISO079", "connectTimeoutMs": 500},
        "robots": {"autoload": False},
        "inference": {
            "transformerMode": "off",
            "enabled": False,
            "usingOllama": False,
            "gnnBootstrap": False,
            "transformerBootstrap": False,
            "llamaCppBaseUrl": "http://127.0.0.1:18082",
            "tinyllamaBaseUrl": "http://127.0.0.1:18086",
            "ollamaBaseUrl": "http://127.0.0.1:18084",
            "bitnetBaseUrl": "http://127.0.0.1:18090",
        },
        "disable": {"memebarrier": True},
        "supervisor": {"enabled": False, "manageChildren": False},
        "services": {"llama": {"restartIfDead": False}},
    },
    "frontend_server": {"host": "127.0.0.1", "port": 5181, "webRoot": "./web"},
    "chat": {"aiApiBase": "http://127.0.0.1:5196"},
    "api": {"gatewayHost": "127.0.0.1", "gatewayPort": "5196"},
    "auth": {
        "enabled": True,
        "jwtSecret": SECRET,
        "preferLocalToken": False,
        "allowLocalTokenFallback": True,
        "acceptLocalToken": True,
        "allowRegister": True,
        "requireEmailVerify": False,
        "smtpEnabled": False,
        "devReturnToken": False,
        "userDb": "./auth/users.json",
        "outboxDir": "./auth/outbox",
    },
    "smtp": {"host": "", "port": 465, "user": "", "pass": "", "from": ""},
    "agi": {"enabled": False},
    "mission": {"enabled": False},
    "autonomyLoop": {"enabled": False},
    "study": {"unitLearn": {"enabled": False}, "population": {"enabled": False},
              "expert": {"enabled": False}},
    "subconscious": {"enabled": False},
    "selfMind": {"enabled": False, "learnFromLiveTurns": False},
    "summon": {"enabled": False, "models": []},
    "spark": {"scopes": ["none"], "gnnScheduler": {"enabled": False}},
    "world_model": {"storage": {
        "db": "./runtime_store/frontend_world_model.sqlite",
        "legacyDir": "./lmdb/frontend_world_model",
        "redisUrl": "redis://127.0.0.1:16379", "redisDb": 9,
        "redisPrefix": "phoenix:iso:world"}},
    "plugin": {"autoLoad": False},
    "addons": {"libraries": [], "autoloadDir": "./runtime_store/addons"},
    "cliTools": [],
    "edge_platform": {"enabled": False, "npu": {"enabled": False, "vmEnabled": False}},
    "mcp": {"enabled": False},
    "db": {"backupDir": "runtime_store/db_backups"},
    "logger": {"memoryIntervalSec": 0},
}
iso_cfg = merge(eff, ISOLATION)
assert iso_cfg["auth"]["jwtSecret"] == SECRET
(ISO / "config" / "phoenix.json").write_text(
    json.dumps(iso_cfg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

# empty isolated user store (register will populate it)
(ISO / "auth" / "users.json").write_text('{"users":[]}\n', encoding="utf-8")

# binary + runtime DLLs next to it
if not (ISO / "phoenix_main.exe").exists():
    shutil.copy2(SRC / "phoenix_main.exe", ISO / "phoenix_main.exe")
for dll in SRC.glob("*.dll"):
    dst = ISO / dll.name
    if not dst.exists():
        shutil.copy2(dll, dst)

fp = hashlib.sha256(SECRET.encode()).hexdigest()[:16]
print("iso config:", ISO / "config" / "phoenix.json")
print("auth.jwtSecret len:", len(iso_cfg["auth"]["jwtSecret"]), "sha256[:16]:", fp)
print("effective auth:", json.dumps(iso_cfg["auth"], indent=1))
print("gateway:", iso_cfg["main"]["gateway"], "frontend:", iso_cfg["frontend_server"]["host"],
      iso_cfg["frontend_server"]["port"])
print("exe copy ok:", (ISO / "phoenix_main.exe").stat().st_size)
