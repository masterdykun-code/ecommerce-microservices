"""Deploy immutable images on Linux; never automatically downgrade a database."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IS_WINDOWS = os.name == "nt"
NAMES = ("auth", "product", "cart", "order", "payment", "review")
FILES = ("compose.yml", "compose.cloud.yml", "compose.resources.yml", "compose.monitoring.yml", "compose.release.yml")
WRITERS = ("edge", "gateway", "order-worker", "notification-worker", "payment-ipn", *(name+"-service" for name in NAMES))


def validate(tag, prefix):
    if not re.fullmatch(r"[a-f0-9]{40}", tag):
        raise ValueError("Tag must be a full lowercase commit SHA")
    if not re.fullmatch(r"ghcr\.io/[a-z0-9][a-z0-9_.-]*/[a-z0-9][a-z0-9_.-]*", prefix):
        raise ValueError("Image prefix must be ghcr.io/owner/repository in lowercase")


def command(arguments):
    # Never print rendered Compose configuration or environment values.
    return subprocess.run(arguments, cwd=ROOT, check=True)


def compose_arguments(arguments, pinned=True):
    return ["docker", "compose", "--env-file", ".env", "--env-file", ".env.release",
                    *[part for name in (*FILES, *((".deploy/images.json",) if pinned and (ROOT/".deploy/images.json").exists() else ())) for part in ("-f", name)], *arguments]


def compose(arguments, pinned=True):
    return command(compose_arguments(arguments, pinned))


def save(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    if os.name != "nt":
        temporary.chmod(0o600)
    temporary.replace(path)


@contextmanager
def locked(directory):
    directory.mkdir(mode=0o700, exist_ok=True)
    lock = directory/"operations.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.write(descriptor, str(os.getpid()).encode())
        os.close(descriptor)
        yield
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("deploy", "rollback"))
    parser.add_argument("--tag")
    parser.add_argument("--prefix")
    parser.add_argument("--schema-compatible", action="store_true", help="Operator confirms old image supports the current schema")
    args = parser.parse_args()
    if IS_WINDOWS:
        parser.error("Run releases on the Linux VM; use regular Compose for Windows local development")
    directory = ROOT/".deploy"
    with locked(directory):
        state_path = directory/"release-state.json"
        state = json.loads(state_path.read_text()) if state_path.exists() else {}
        target = {"tag": args.tag, "prefix": args.prefix}
        if args.action == "rollback":
            if not args.schema_compatible:
                parser.error("Rollback needs --schema-compatible after reviewing migrations; restore is a separate operation")
            target = state.get("previous") or {}
        validate(target.get("tag", ""), target.get("prefix", ""))
        env_file = ROOT/".env.release"
        previous_env = env_file.read_bytes() if env_file.exists() else None
        env_file.write_text("RELEASE_TAG="+target["tag"]+"\nIMAGE_PREFIX="+target["prefix"]+"\n", encoding="utf-8")
        env_file.chmod(0o600)
        pins_path = directory/"images.json"
        previous_pins = pins_path.read_bytes() if pins_path.exists() else None
        maintenance = False
        snapshot = ROOT/"backups"/("release-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        try:
            command([sys.executable, "scripts/preflight.py", "--cloud", "--monitoring", "--release"])
            if args.action == "rollback":
                if not target.get("images"):
                    raise ValueError("Previous release has no recorded image digests")
                images = dict(target["images"])
                if "payment-ipn" not in images:
                    # Older releases receive IPN on the primary Payment API.
                    images["payment-ipn"] = {**images["payment-service"], "scale": 0}
                save(pins_path, {"services": images})
                compose(["pull", "--quiet"])
            else:
                compose(["pull", "--quiet"], pinned=False)
                images = {}
                for name in (*NAMES, "gateway"):
                    repository = target["prefix"]+"/"+name
                    inspected = subprocess.run(["docker", "image", "inspect", repository+":"+target["tag"], "--format", "{{json .RepoDigests}}"], capture_output=True, text=True, check=True)
                    digest = next((r for r in json.loads(inspected.stdout) if r.startswith(repository+"@sha256:")), None)
                    if not digest:
                        raise ValueError("Registry digest missing for "+name)
                    images[name+"-service" if name != "gateway" else name] = {"image": digest}
                images["payment-ipn"] = images["payment-service"]
                images["order-worker"] = images["order-service"]
                images["notification-worker"] = images["order-service"]
                target["images"] = images
                save(pins_path, {"services": images})
            # Stop application writers before even a database-container recreate.
            maintenance = True
            compose(["stop", "--timeout", "30", *WRITERS])
            compose(["up", "-d", "--wait", *[name+"-db" for name in NAMES]])
            # backups.py uses this same config, including published images and existing volumes.
            environment = dict(os.environ, COMPOSE_FILE=os.pathsep.join((*FILES, ".deploy/images.json")),
                               RELEASE_TAG=target["tag"], IMAGE_PREFIX=target["prefix"])
            subprocess.run([sys.executable, "scripts/backups.py", "backup", str(snapshot), "--maintenance", "--leave-stopped"], cwd=ROOT, env=environment, check=True)
            subprocess.run([sys.executable, "scripts/backups.py", "verify", str(snapshot)], cwd=ROOT, env=environment, check=True)
            if args.action == "deploy":
                for name in NAMES:
                    compose(["run", "--rm", "--no-deps", "-T", name+"-service", "alembic", "upgrade", "head"])
            compose(["up", "-d", "--no-build", "--wait", "--wait-timeout", "240"])
            resolved=json.loads(subprocess.run(compose_arguments(["config","--format","json"]),capture_output=True,text=True,check=True).stdout)
            services=resolved["services"]
            public_url="https://"+services["edge"]["environment"]["DOMAIN"]
            prometheus_port=services["prometheus"]["ports"][0]["published"]
            grafana_port=services["grafana"]["ports"][0]["published"]
            command([sys.executable,"scripts/check-stack.py","--base-url",public_url,"--monitoring",
                     "--prometheus",f"http://127.0.0.1:{prometheus_port}","--grafana",f"http://127.0.0.1:{grafana_port}"])
            save(state_path, {"current": target, "previous": state.get("current"), "backup": str(snapshot)})
            print("Release verified:", target["tag"])
        except Exception:
            if maintenance:
                compose(["stop", "--timeout", "30", *WRITERS])
                print("Deployment failed during maintenance; app writers remain stopped.")
                print("Inspect migrations and backup before manual recovery:", snapshot)
            else:
                if previous_env is None:
                    env_file.unlink(missing_ok=True)
                else:
                    env_file.write_bytes(previous_env)
                if previous_pins is None:
                    pins_path.unlink(missing_ok=True)
                else:
                    pins_path.write_bytes(previous_pins)
                print("Deployment failed before maintenance; existing containers were retained.")
            raise


if __name__ == "__main__":
    main()
