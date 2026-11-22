import re
from pathlib import Path

files = [
    Path(r"E:\079\v6.0Alixander\phoenix\tests\gtest\subsystem\test_full_system_integration.cpp"),
    Path(r"E:\079\v6.0Alixander\phoenix\tests\gtest\integration\test_end_to_end.cpp"),
    Path(r"E:\079\v6.0Alixander\phoenix\tests\gtest\subsystem\test_emotion_plugin_integration.cpp"),
]
for p in files:
    t = p.read_text(encoding="utf-8")
    t2 = re.sub(
        r'testDbPath_ = "([^"]+)";',
        lambda m: 'testDbPath_ = testDir_.file("%s");' % m.group(1),
        t,
    )
    t2 = re.sub(
        r'testPlatformDir_ = "([^"]+)";',
        lambda m: 'testPlatformDir_ = testDir_.file("platform");',
        t2,
    )
    p.write_text(t2, encoding="utf-8")
    print(p.name, "changed" if t != t2 else "unchanged")
