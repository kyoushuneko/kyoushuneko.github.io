"""Refuse to publish a checkout that approaches the GitHub Pages size limit."""
import os
from pathlib import Path
import subprocess

MAX_SITE_BYTES = 900_000_000


def main():
    output = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    paths = {Path(os.fsdecode(entry)) for entry in output.split(b"\0") if entry}
    total = sum(path.stat().st_size for path in paths if path.is_file())
    print(f"Checkout size: {total / 1_000_000:.2f} MB (publish limit {MAX_SITE_BYTES / 1_000_000:.0f} MB)")
    if total >= MAX_SITE_BYTES:
        raise SystemExit("Publishing stopped because the checkout exceeds the size budget.")


if __name__ == "__main__":
    main()
