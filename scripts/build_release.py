"""Build the source and wheel distributions with a SHA-256 manifest."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
ARTIFACTS = ("dataris-0.1.0.tar.gz", "dataris-0.1.0-py3-none-any.whl")


def main() -> int:
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is required to build the release distributions")
    result = subprocess.run([uv, "build", "--clear"], cwd=ROOT, check=False)  # noqa: S603
    if result.returncode:
        return result.returncode

    lines = []
    for name in ARTIFACTS:
        path = DIST / name
        if not path.is_file():
            raise SystemExit(f"Expected release artifact was not built: {name}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}")
    (DIST / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="ascii")
    return 0


if __name__ == "__main__":
    sys.exit(main())
