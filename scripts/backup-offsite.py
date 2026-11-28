"""Create and verify a maintenance snapshot, then optionally copy it to S3."""
import argparse
from datetime import datetime, timezone
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {name+".dump" for name in ("auth", "product", "cart", "order", "payment", "review")} | {"manifest.json", "product-media.tar.gz"}


def destination(value):
    if not re.fullmatch(r"s3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9](?:/[A-Za-z0-9_./-]*)?", value or ""):
        raise ValueError("Set BACKUP_S3_URI or --destination to s3://bucket/private-prefix")
    if ".." in value.split("/"):
        raise ValueError("Parent traversal is not allowed")
    return value.rstrip("/")


def upload_arguments(directory, target):
    actual = {p.name for p in directory.iterdir()}
    if actual != EXPECTED or any(p.is_symlink() or not p.is_file() for p in directory.iterdir()):
        raise ValueError("Snapshot must contain only six dumps, media archive and manifest")
    return ["aws", "s3", "cp", str(directory), destination(target)+"/"+directory.name+"/",
            "--recursive", "--sse", "AES256", "--only-show-errors"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--destination", default=os.getenv("BACKUP_S3_URI"))
    args = parser.parse_args()
    if args.upload:
        destination(args.destination)
        if not shutil.which("aws"):
            parser.error("Install AWS CLI and configure an instance role before --upload")
        subprocess.run(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"], stdout=subprocess.DEVNULL, check=True)
    spec = importlib.util.spec_from_file_location("commerce_backups", ROOT/"scripts/backups.py")
    backups = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backups)
    directory = ROOT/"backups"/("offsite-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    lock_spec = importlib.util.spec_from_file_location("commerce_release", ROOT/"scripts/release.py")
    release = importlib.util.module_from_spec(lock_spec)
    lock_spec.loader.exec_module(release)
    with release.locked(ROOT/".deploy"):
        backups.backup(directory, maintenance=True)
        backups.verify(directory)
        if args.upload:
            subprocess.run(upload_arguments(directory, args.destination), check=True)
            print("Verified snapshot uploaded with server-side encryption. Retain and test the remote copy separately.")
        else:
            print("Verified local snapshot retained. Add --upload after configuring S3.")


if __name__ == "__main__":
    main()
