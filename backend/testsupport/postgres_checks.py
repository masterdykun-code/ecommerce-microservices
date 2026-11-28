"""Shared runner for isolated PostgreSQL checks; never targets an application database."""
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4
ROOT = Path(__file__).resolve().parents[2]


def run_check(service, source, *, fresh_container=False):
    def run(args, **options):
        return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, capture_output=True, **options)
    config = json.loads(run(["config", "--format", "json"], text=True, encoding="utf-8").stdout)
    user = config["services"][service+"-db"]["environment"]["POSTGRES_USER"]
    database = "commerce_verify_" + uuid4().hex
    assert re.fullmatch(r"commerce_verify_[a-f0-9]{32}", database)
    created = False
    try:
        run(["exec", "-T", service+"-db", "createdb", "-U", user, database]); created = True
        invocation = ["run", "--rm", "--no-deps", "-T", "--entrypoint", "python", service+"-service", "-", database] if fresh_container else ["exec", "-T", service+"-service", "python", "-", database]
        result = run(invocation, input=source, text=True, encoding="utf-8", timeout=120)
        print(result.stdout.strip())
    except subprocess.CalledProcessError as error:
        print(error.stderr.decode(errors="replace") if isinstance(error.stderr, bytes) else error.stderr)
        raise
    finally:
        if created:
            run(["exec", "-T", service+"-db", "dropdb", "-U", user, database])
            print("Temporary PostgreSQL database removed; live business data was not changed.")
