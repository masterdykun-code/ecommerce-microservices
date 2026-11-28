"""Generate local secrets. Existing databases require --rotate-existing, never --init."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("auth", "product", "cart", "order", "payment", "review")


def command(args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true", help="Fresh installation only; refuses if .env already exists")
    parser.add_argument("--rotate-existing", action="store_true", help="Stop app writers, rotate DB roles and .env; restart with the same compose overrides afterwards")
    args = parser.parse_args()
    path = ROOT/".env"
    if args.init == args.rotate_existing:
        parser.error("Choose --init or --rotate-existing")
    if args.init and path.exists():
        parser.error(".env exists; do not replace existing database credentials using --init")
    source = path.read_text(encoding="utf-8") if path.exists() else (ROOT/".env.example").read_text(encoding="utf-8")
    values = {"JWT_SECRET_KEY": secrets.token_urlsafe(64), "INTERNAL_API_TOKEN": secrets.token_urlsafe(48)}
    values.update({name.upper()+"_DB_PASSWORD": secrets.token_urlsafe(32) for name in NAMES})
    if args.init or not re.search(r"(?m)^GRAFANA_ADMIN_PASSWORD=.+$", source):
        values["GRAFANA_ADMIN_PASSWORD"] = secrets.token_urlsafe(32)
    for key, value in values.items():
        pattern = rf"(?m)^{re.escape(key)}=.*$"
        if re.search(pattern, source):
            source = re.sub(pattern, f"{key}={value}", source)
        else:
            source += f"\n{key}={value}\n"
    # Private temporary file, then replace atomically. This file must never be committed.
    temporary = ROOT/".env.generated"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(source)
    changed = []
    if args.rotate_existing:
        config = json.loads(command(["config", "--format", "json"], capture_output=True, text=True).stdout)["services"]
        apps = [name for name in config if not name.endswith("-db")]
        command(["stop", "--timeout", "30", *apps], stdout=subprocess.DEVNULL)
        try:
            for name in NAMES:
                env = config[name+"-db"]["environment"]
                user, database = env["POSTGRES_USER"], env["POSTGRES_DB"]
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", user):
                    raise RuntimeError("Unsupported database role name")
                sql = f'ALTER ROLE "{user}" WITH PASSWORD \'{values[name.upper()+"_DB_PASSWORD"]}\';\n'
                command(["exec", "-T", name+"-db", "psql", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database], input=sql, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                changed.append((name, env))
            os.replace(temporary, path)
        except Exception:
            # Roll back roles already updated. Do not print password-bearing SQL/errors.
            for name, env in reversed(changed):
                old = env["POSTGRES_PASSWORD"].replace("'", "''")
                sql = f'ALTER ROLE "{env["POSTGRES_USER"]}" WITH PASSWORD \'{old}\';\n'
                command(["exec", "-T", name+"-db", "psql", "-v", "ON_ERROR_STOP=1", "-U", env["POSTGRES_USER"], "-d", env["POSTGRES_DB"]], input=sql, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            raise SystemExit("Rotation failed; app services remain stopped. Existing .env was retained. Check database access before restarting.")
    if args.init:
        os.replace(temporary, path)
    if os.name != "nt":
        path.chmod(0o600)
    print("Secrets written to ignored .env; no secret values were printed.")
    if args.rotate_existing:
        print("Database roles rotated. App services remain stopped; run docker compose up -d with your existing overrides. All old JWT sessions are invalidated.")


if __name__ == "__main__":
    main()
