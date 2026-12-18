"""Build the isolated Phoenix instances used to verify v10.1 SECURITY FINDING B.

Two throw-away roots under E:\\079\\v6.0Alixander\\tmp:
  proxyfix_iso         gateway 5596 / frontend 5581, acceptLocalToken=true
  proxyfix_iso_strict  gateway 5696 / frontend 5681, acceptLocalToken=false

Each root has its own config/phoenix.json, auth/users.json and runtime stores.
The config is base config/phoenix.json + the live research overlay merged exactly
like loadSharedRuntimeConfig(), then heavy/remote subsystems are disabled so the
instance cannot touch production state.  The production processes are never
contacted.  Binary = build/tmp/proxyfix_build/phoenix_proxyfix.exe (built by
build_isolated_exe.ps1, never compile.bat).

TEST-ONLY scaffolding.
"""
import json, pathlib, shutil
import sys

SRC = pathlib.Path(r"E:\079\v6.0Alixander\phoenix")
TMP = pathlib.Path(r"E:\079\v6.0Alixander\tmp")
EXE = SRC / "build" / "tmp" / "proxyfix_build" / "phoenix_proxyfix.exe"


def merge(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(a[k], v) if k in a else v
        return out
    return b


def isolation(gw_port: int, fe_port: int, accept_local: bool) -> dict:
    return {
        "research": {"profile": ""},
        "main": {
            "gateway": {"host": "127.0.0.1", "port": gw_port},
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
            "redis": {"url": "redis://127.0.0.1:16379", "channel": "AI-proxyfix",
                      "cacheDb": 9, "cachePrefix": "PFX", "connectTimeoutMs": 500},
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
        "frontend_server": {"host": "127.0.0.1", "port": fe_port, "webRoot": "./web"},
        "chat": {"aiApiBase": f"http://127.0.0.1:{gw_port}"},
        "api": {"gatewayHost": "127.0.0.1", "gatewayPort": str(gw_port)},
        "auth": {
            "enabled": True,
            "proxyRequireAuth": True,
            "internalTokenTtlSec": 120,
            "preferLocalToken": False,
            "allowLocalTokenFallback": True,
            "acceptLocalToken": accept_local,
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
            "redisPrefix": "phoenix:proxyfix:world"}},
        "plugin": {"autoLoad": False},
        "addons": {"libraries": [], "autoloadDir": "./runtime_store/addons"},
        "cliTools": [],
        "edge_platform": {"enabled": False, "npu": {"enabled": False, "vmEnabled": False}},
        "mcp": {"enabled": False},
        "db": {"backupDir": "runtime_store/db_backups"},
        "logger": {"memoryIntervalSec": 0},
    }


def prepare(name: str, gw_port: int, fe_port: int, accept_local: bool):
    root = TMP / name
    if root.exists():
        shutil.rmtree(root)
    (root / "config").mkdir(parents=True)
    (root / "auth").mkdir(parents=True)

    base = json.loads((SRC / "config" / "phoenix.json").read_text(encoding="utf-8"))
    overlay = json.loads((SRC / "config" / "research" / "w5_production_armed.json")
                         .read_text(encoding="utf-8"))
    eff = merge(base, overlay)
    eff = merge(eff, isolation(gw_port, fe_port, accept_local))
    secret = eff["auth"]["jwtSecret"]
    assert isinstance(secret, str) and len(secret) == 64, "auth.jwtSecret not configured"
    (root / "config" / "phoenix.json").write_text(
        json.dumps(eff, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    # two users so login and /auth/me can be exercised; register also tested
    (root / "auth" / "users.json").write_text('{"users":[]}\n', encoding="utf-8")
    # getProjectRoot() walks UP from the exe dir and stops at the first dir that
    # contains one of its markers.  E:\079 has a package.json (unrelated to
    # Phoenix), so without a marker here an instance under tmp/ would resolve
    # its config to E:\079\config\phoenix.json and fail to start.  Give the
    # isolated root its own marker: root = this directory, config = this dir.
    (root / "package.json").write_text('{}\n', encoding="utf-8")
    # setupFrontendServer() returns early (before registering ANY handler and
    # before addListener) when webRoot does not exist.  Give the isolated root a
    # minimal web root so /auth/* and the /api/* proxy are actually served.
    (root / "web").mkdir()
    (root / "web" / "index.html").write_text(
        "<!doctype html><title>isolated phoenix frontend</title>"
        "<p>isolated test instance</p>\n", encoding="utf-8")

    for dll in SRC.glob("*.dll"):
        shutil.copy2(dll, root / dll.name)
    shutil.copy2(EXE, root / "phoenix_main.exe")

    print(f"[{name}] root={root}")
    print(f"  gateway 127.0.0.1:{gw_port}  frontend 127.0.0.1:{fe_port}")
    print(f"  auth: acceptLocalToken={accept_local} proxyRequireAuth=True "
          f"preferLocalToken=False secretLen={len(secret)}")
    print(f"  exe={EXE} ({EXE.stat().st_size} bytes)")


if __name__ == "__main__":
    if not EXE.exists():
        sys.exit(f"missing isolated build: {EXE} (run build_isolated_exe.ps1 first)")
    prepare("proxyfix_iso", 5596, 5581, accept_local=True)
    prepare("proxyfix_iso_strict", 5696, 5681, accept_local=False)
