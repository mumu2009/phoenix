# _tmp_sanitize_paths.py -- byte-literal path sanitization (avoids shell
# quoting layers). Idempotent.
from pathlib import Path

RULES = [
    # markdown data dirs
    ("doc/remote_training_package.md", [
        (rb"D:\datasets", rb"<datasets-dir>"),
        (rb"D:\checkpoints", rb"<checkpoints-dir>"),
    ]),
    # test logs: JSON-escaped path variants (longest first)
    ("test/apis/logs/backend_matrix_manual_report.json", [
        (rb"D:\\\\_phoenix\\\\_079\\\\v6.0Alixander\\\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v6.0Alixander\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v5.0Odin", rb"<repo-v5>"),
    ]),
    ("test/apis/logs/backend_matrix_report.json", [
        (rb"D:\\\\_phoenix\\\\_079\\\\v6.0Alixander\\\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v6.0Alixander\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v5.0Odin", rb"<repo-v5>"),
    ]),
    ("test/apis/logs/apitest_report.json", [
        (rb"D:\\\\_phoenix\\\\_079\\\\v6.0Alixander\\\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v6.0Alixander\\phoenix", rb"<repo>"),
        (rb"D:\\_phoenix\\_079\\v5.0Odin", rb"<repo-v5>"),
    ]),
]

def main():
    for rel, rules in RULES:
        p = Path(rel)
        data = p.read_bytes()
        for old, new in rules:
            data = data.replace(old, new)
        p.write_bytes(data)
        print("done:", rel)
    # find D:\\models\\model.gguf location
    import subprocess
    out = subprocess.run(["git", "grep", "-l", "-F", r"D:\models\model.gguf"],
                         capture_output=True, text=True, encoding="utf-8")
    for ln in out.stdout.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        p = Path(ln)
        d = p.read_bytes()
        d = d.replace(rb"D:\models\model.gguf", rb"<models-dir>/model.gguf")
        d = d.replace(rb"D:\\models\\model.gguf", rb"<models-dir>/model.gguf")
        p.write_bytes(d)
        print("models sanitized:", ln)

if __name__ == "__main__":
    main()
