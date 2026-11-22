"""Mechanically convert test_emotion_system.cpp fixed db names to unique temp dirs.

Run from the phoenix root. Keeps a backup in build/tmp/crashfix_dm/.
"""
import re
import shutil
import sys
from pathlib import Path

root = Path(r"E:\079\v6.0Alixander\phoenix")
src = root / "tests/gtest/unit/emotion_system/test_emotion_system.cpp"
backup = root / "build/tmp/crashfix_dm/test_emotion_system.cpp.orig"
backup.parent.mkdir(parents=True, exist_ok=True)
if not backup.exists():
    shutil.copy2(src, backup)
text = src.read_text(encoding="utf-8")

# 1) include the shared helper right after the gtest include.
if 'test_tmp_dir.hpp' not in text:
    text = text.replace(
        '#include <gtest/gtest.h>\n',
        '#include <gtest/gtest.h>\n#include "test_tmp_dir.hpp"\n',
        1,
    )

# 2) generic pattern: fixed db name + eager remove -> per-test directory.
def repl(match):
    indent, name = match.group(1), match.group(2)
    return (
        f'{indent}phoenix_test::ScopedTempDir testDir("emotion");\n'
        f'{indent}std::string testDb = testDir.file("{name}");\n'
    )

pattern = re.compile(
    r'([ \t]*)std::string testDb = "([A-Za-z0-9_]+)"\.db";\n'
    r'[ \t]*std::filesystem::remove\(testDb\);\n'
)
text, n = pattern.subn(repl, text)
print(f"generic test blocks converted: {n}")

# 3) drop the end-of-test remove(): the ScopedTempDir destructor (which runs
#    AFTER the EmotionSystem on the stack) removes the whole directory.
text, removed = re.subn(r'[ \t]*std::filesystem::remove\(testDb\);\n', '', text)
print(f"end-of-test remove(testDb) lines dropped: {removed}")

# 4) fixture (EmotionSystemTest): unique dir member.
text = text.replace(
    "    std::unique_ptr<EmotionSystem> system_;\n    std::string testDbPath_;\n",
    "    std::unique_ptr<EmotionSystem> system_;\n"
    "    std::string testDbPath_;\n"
    "    // Declared before system_ so the directory outlives the SQLite handle.\n"
    "    phoenix_test::ScopedTempDir testDir_;\n",
    1,
)
text = text.replace(
    '        testDbPath_ = "test_emotion_system.db";\n'
    "        std::filesystem::remove(testDbPath_);\n",
    '        testDbPath_ = testDir_.file("emotion_system.db");\n',
    1,
)
text = text.replace(
    "        system_.reset();\n        std::filesystem::remove(testDbPath_);\n",
    "        system_.reset();\n",
    1,
)

# 5) explicit-literal tests: Lifecycle Sample1 / Sample9 / Sample10.
text = text.replace(
    '''TEST(EmotionSystemLifecycle, Sample1_Configuration) {
    EmotionSystem::Config config;''',
    '''TEST(EmotionSystemLifecycle, Sample1_Configuration) {
    phoenix_test::ScopedTempDir testDir("emotion");
    EmotionSystem::Config config;''',
    1,
)
text = text.replace(
    '    config.storagePath = "test_lifecycle.db";\n',
    '    config.storagePath = testDir.file("lifecycle.db");\n',
    1,
)
text = text.replace(
    '    std::filesystem::remove("test_lifecycle.db");\n    EmotionSystem system(config);',
    '    EmotionSystem system(config);',
    1,
)
text = text.replace(
    '    std::filesystem::remove("test_lifecycle.db");\n}\n',
    '}\n',
    1,
)

# Sample9: invalid backend still gets an isolated path.
text = text.replace(
    '''    config.storagePath = "test_lifecycle_invalid.db";

    std::filesystem::remove("test_lifecycle_invalid.db");''',
    '''    phoenix_test::ScopedTempDir testDir("emotion");
    config.storagePath = testDir.file("lifecycle_invalid.db");''',
    1,
)
text = text.replace(
    '    std::filesystem::remove("test_lifecycle_invalid.db");\n}\n',
    '}\n',
    1,
)

# Sample10: exercises the *default* storage path, so run it from a unique cwd.
text = text.replace(
    '''TEST(EmotionSystemLifecycle, Sample10_Hacktest_EmptyConfig) {
    EmotionSystem::Config config;

    std::filesystem::remove("emotion_states.db");
    EXPECT_NO_THROW({
        EmotionSystem system(config);
    });

    std::filesystem::remove("emotion_states.db");
}''',
    '''TEST(EmotionSystemLifecycle, Sample10_Hacktest_EmptyConfig) {
    // The empty config falls back to the default relative "emotion_states.db".
    // Give the test its own working directory so that default cannot collide
    // with another shard process.
    phoenix_test::ScopedTempDir testDir("emotion_cwd");
    phoenix_test::ScopedCwd cwd(testDir.path());
    ASSERT_TRUE(cwd.ok());

    EmotionSystem::Config config;
    EXPECT_NO_THROW({
        EmotionSystem system(config);
    });
}''',
    1,
)

left = re.findall(r'std::filesystem::remove\(', text)
print(f"remaining filesystem::remove calls: {len(left)}")
src.write_text(text, encoding="utf-8")
print(f"wrote {src}")
