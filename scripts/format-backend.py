"""Check backend application formatting, unused imports and undefined names."""

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="Format files and remove unused imports"
    )
    args = parser.parse_args()
    files = [str(path) for path in sorted((ROOT / "backend/services").glob("*/app/*.py"))]
    command = [sys.executable, "-m", "ruff"]
    lint = [*command, "check", "--no-cache", "--select", "F401,F811,F821"]
    if args.write:
        lint.append("--fix")
    subprocess.run([*lint, *files], cwd=ROOT, check=True)
    formatting = [*command, "format", "--no-cache", "--line-length", "100"]
    if not args.write:
        formatting.append("--check")
    subprocess.run([*formatting, *files], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
