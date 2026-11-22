"""Line-based conversion of fixed db names to per-test unique directories.

Second pass: the previous regex pass removed the eager/end-of-test remove()
calls but did not insert the ScopedTempDir declarations.  This pass inserts
them line-by-line (robust against regex/quote issues).
"""
from pathlib import Path

root = Path(r"E:\079\v6.0Alixander\phoenix")
src = root / "tests/gtest/unit/emotion_system/test_emotion_system.cpp"
lines = src.read_text(encoding="utf-8").splitlines()

out = []
inserted = 0
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()
    if stripped.startswith('std::string testDb = "') and stripped.endswith('.db";'):
        name = stripped[len('std::string testDb = "') : -len('";')]
        indent = line[: len(line) - len(line.lstrip())]
        out.append(f'{indent}phoenix_test::ScopedTempDir testDir("emotion");')
        out.append(f'{indent}std::string testDb = testDir.file("{name}");')
        inserted += 1
        i += 1
        continue
    out.append(line)
    i += 1

src.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"declarations converted: {inserted}")
