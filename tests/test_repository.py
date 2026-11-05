import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_tracked_text_files_use_lf():
    # CI agents are Linux: a CRLF Makefile or shell script breaks there.
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    offenders = []
    for name in filter(None, files.decode().split("\0")):
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data and b"\r\n" in data:
            offenders.append(name)
    assert offenders == []
