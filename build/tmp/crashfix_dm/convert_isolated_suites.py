"""Apply the per-test unique temp directory pattern to the three remaining
fixed-path integration suites (same defect as EmotionSystemLifecycle)."""
import re
from pathlib import Path

root = Path(r"E:\079\v6.0Alixander\phoenix")
files = [
    root / "tests/gtest/subsystem/test_full_system_integration.cpp",
    root / "tests/gtest/integration/test_end_to_end.cpp",
    root / "tests/gtest/subsystem/test_emotion_plugin_integration.cpp",
]

for path in files:
    text = path.read_text(encoding="utf-8")
    orig = text
    if "test_tmp_dir.hpp" not in text:
        text = text.replace('#include <gtest/gtest.h>\n',
                            '#include <gtest/gtest.h>\n#include "test_tmp_dir.hpp"\n', 1)

    lines = text.splitlines()
    out = []
    i = 0
    inserted_dirs = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        indent = line[: len(line) - len(line.lstrip())]

        # Fixture member: first member after `protected:`.
        if s == "protected:":
            out.append(line)
            out.append(f"{indent}    // Unique directory for this test instance; destroyed after the")
            out.append(f"{indent}    // systems (declared below) close their SQLite handles.")
            out.append(f"{indent}    phoenix_test::ScopedTempDir testDir_;")
            i += 1
            continue

        m = re.match(r'std::string testDbPath_ = "([^"]+)";', s)
        if m:
            out.append(f'{indent}std::string testDbPath_ = testDir_.file("{m.group(1)}");')
            i += 1
            continue
        m = re.match(r'std::string testPlatformDir_ = "([^"]+)";', s)
        if m:
            out.append(f'{indent}std::string testPlatformDir_ = testDir_.file("platform");')
            i += 1
            continue
        if s in ("std::filesystem::remove(testDbPath_);",
                 "std::filesystem::remove_all(testPlatformDir_);"):
            i += 1
            continue

        m = re.match(r'std::string testDb = "([^"]+)";', s)
        if m:
            out.append(f'{indent}phoenix_test::ScopedTempDir testDir("isolated");')
            out.append(f'{indent}std::string testDb = testDir.file("{m.group(1)}");')
            inserted_dirs += 1
            i += 1
            continue
        m = re.match(r'std::string testPlatform = "([^"]+)";', s)
        if m:
            out.append(f'{indent}std::string testPlatform = testDir.file("platform");')
            i += 1
            continue
        if s in ("std::filesystem::remove(testDb);",
                 "std::filesystem::remove_all(testPlatform);"):
            i += 1
            continue

        out.append(line)
        i += 1

    text = "\n".join(out) + "\n"
    path.write_text(text, encoding="utf-8")
    print(f"{path.name}: dirs={inserted_dirs} changed={orig != text}")
