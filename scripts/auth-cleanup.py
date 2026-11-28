"""Run the Auth cleanup in its own service; preview counts unless --apply is supplied."""

import argparse, json, subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--keep-days", type=int, default=1)
    args = parser.parse_args()
    if args.keep_days < 1:
        parser.error("keep-days must be at least 1")
    command = [
        "docker",
        "compose",
        "exec",
        "-T",
        "auth-service",
        "python",
        "-m",
        "app.cleanup",
        "--keep-days",
        str(args.keep_days),
    ]
    if args.apply:
        command.append("--apply")
    result = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode:
        raise SystemExit(
            "Auth cleanup did not complete. Check auth-service health; no account or audit data is removed by this command."
        )
    try:
        print(json.dumps(json.loads(result.stdout)))
    except ValueError:
        raise SystemExit("Auth cleanup returned an unexpected response")


if __name__ == "__main__":
    main()
