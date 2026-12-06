"""Build deterministic deployment zip for the Timinem Launcher AWS Lambda."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
LAUNCHER_DIR = ROOT_DIR / "launcher"
DIST_DIR = ROOT_DIR / "dist"
ZIP_PATH = DIST_DIR / "timinem-launcher.zip"
FILES_TO_PACKAGE = ("discord_ed25519.py", "handler.py")


def package_lambda() -> tuple[Path, str]:
    """Create dist/timinem-launcher.zip and return (zip_path, sha8)."""
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename in FILES_TO_PACKAGE:
            src = LAUNCHER_DIR / filename
            info = zipfile.ZipInfo(filename=filename, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, src.read_bytes())

    sha8 = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()[:8]
    return ZIP_PATH, sha8


def main() -> None:
    """Package Lambda zip and print its path, SHA-256 prefix, and S3 key."""
    zip_path, sha8 = package_lambda()
    print(f"ZIP_PATH={zip_path}")
    print(f"SHA8={sha8}")
    print(f"S3_KEY=timinem-launcher-{sha8}.zip")


if __name__ == "__main__":
    main()
