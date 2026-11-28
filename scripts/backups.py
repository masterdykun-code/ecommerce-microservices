"""Backup six PostgreSQL databases + product images; verify restores only in new temporary databases."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("auth", "product", "cart", "order", "payment", "review")


def compose(args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, **kwargs)


def configuration():
    return json.loads(compose(["config", "--format", "json"], capture_output=True, text=True).stdout)["services"]


def db_command(name, env, args, **kwargs):
    return compose(["exec", "-T", name+"-db", *args], **kwargs)


def counts(name, env, database):
    base = ["psql", "-v", "ON_ERROR_STOP=1", "-U", env["POSTGRES_USER"], "-d", database, "-At"]
    tables = db_command(name, env, base+["-c", "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"], capture_output=True, text=True).stdout.splitlines()
    result = {}
    for table in tables:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
            raise RuntimeError("Unexpected table identifier")
        result[table] = int(db_command(name, env, base+["-c", f'SELECT count(*) FROM "{table}"'], capture_output=True, text=True).stdout.strip())
    return result


def backup(directory, maintenance, resume=True):
    if not maintenance:
        raise SystemExit("Use --maintenance: the gateway, worker and APIs must stop to take a consistent multi-service snapshot.")
    config = configuration()
    deadline = time.monotonic()+60
    for name in NAMES:
        env = config[name+"-db"]["environment"]
        while True:
            try:
                db_command(name, env, ["pg_isready", "-U", env["POSTGRES_USER"], "-d", env["POSTGRES_DB"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                break
            except subprocess.CalledProcessError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Databases are not ready for backup")
                time.sleep(1)
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "databases": {}}
    running = compose(["ps", "--status", "running", "--services"], capture_output=True, text=True).stdout.splitlines()
    writers = [name for name in running if name in config and not name.endswith("-db") and name != "mailpit"]
    if writers:
        compose(["stop", "--timeout", "30", *writers], stdout=subprocess.DEVNULL)
    succeeded = False
    try:
        for name in NAMES:
            env = config[name+"-db"]["environment"]
            dump = directory/(name+".dump")
            with dump.open("wb") as output:
                db_command(name, env, ["pg_dump", "-U", env["POSTGRES_USER"], "-d", env["POSTGRES_DB"], "--format=custom", "--no-owner"], stdout=output)
            manifest["databases"][name] = {"sha256": hashlib.sha256(dump.read_bytes()).hexdigest(), "counts": counts(name, env, env["POSTGRES_DB"])}
        archive = directory/"product-media.tar.gz"
        with archive.open("wb") as output:
            compose(["run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", "product-service", "-czf", "-", "-C", "/app/media", "."], stdout=output)
        manifest["media_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        (directory/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        succeeded = True
        print("Backup complete:", directory)
    finally:
        if writers and resume:
            # start retains the existing container configuration and SMTP/TLS overrides.
            compose(["start", *writers], stdout=subprocess.DEVNULL)
        if not succeeded:
            print("Backup incomplete; do not use this directory for restoration.")


def verify(directory):
    manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    config = configuration()
    for name in NAMES:
        env = config[name+"-db"]["environment"]
        dump = directory/(name+".dump")
        if hashlib.sha256(dump.read_bytes()).hexdigest() != manifest["databases"][name]["sha256"]:
            raise RuntimeError(f"Checksum mismatch: {name}")
        database = "restore_verify_"+uuid4().hex
        assert re.fullmatch(r"restore_verify_[a-f0-9]{32}", database)
        created = False
        try:
            db_command(name, env, ["createdb", "-U", env["POSTGRES_USER"], database]); created = True
            with dump.open("rb") as source:
                db_command(name, env, ["pg_restore", "-U", env["POSTGRES_USER"], "-d", database, "--no-owner", "--exit-on-error"], stdin=source, stdout=subprocess.DEVNULL)
            assert counts(name, env, database) == manifest["databases"][name]["counts"], f"Restored row counts differ: {name}"
            print(name+": temporary PostgreSQL restore and row counts verified")
        finally:
            if created:
                db_command(name, env, ["dropdb", "-U", env["POSTGRES_USER"], database])
    import tarfile
    archive = directory/"product-media.tar.gz"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == manifest["media_sha256"]
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            if member.isfile():
                stream = source.extractfile(member)
                while stream.read(1024*1024):
                    pass
    print("Media archive checksum and readability verified. Live databases were not overwritten.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "verify"])
    parser.add_argument("directory", nargs="?")
    parser.add_argument("--maintenance", action="store_true")
    parser.add_argument("--leave-stopped", action="store_true", help="Release maintenance: keep app writers stopped after backup")
    args = parser.parse_args()
    directory = Path(args.directory).resolve() if args.directory else ROOT/"backups"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if args.action == "backup":
        backup(directory, args.maintenance, resume=not args.leave_stopped)
    else:
        if not args.directory:
            parser.error("verify requires a backup directory")
        verify(directory)


if __name__ == "__main__":
    main()
