"""Launch the real nginx binary with the production routing template for tests."""

import os
import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx


ROOT = Path(__file__).resolve().parents[2]


def nginx_binary() -> str | None:
    configured = os.getenv("NGINX_BINARY")
    if configured:
        return str(Path(configured).resolve())
    available = shutil.which("nginx")
    if available:
        return available
    for candidate in sorted((ROOT / ".tools").glob("nginx-*/nginx.exe"), reverse=True):
        return str(candidate.resolve())
    return None


def nginx_prefix(preferred: Path) -> Path:
    # Managed Windows temp ACLs can allow Python while denying native nginx.
    # Keep native test artifacts under the explicitly writable workspace.
    if os.name == "nt":
        return ROOT / ".tools" / "nginx-test-runs" / uuid4().hex
    return preferred


@contextmanager
def running_gateway(prefix: Path, listen_port: int, upstreams: dict[str, str], *, rate="1000r/s", timeout="15s", trusted_proxy="192.0.2.254/32"):
    binary = nginx_binary()
    if binary is None:
        raise RuntimeError("nginx not installed; set NGINX_BINARY to run real gateway tests")
    prefix.mkdir(parents=True, exist_ok=True)
    (prefix / "logs").mkdir(exist_ok=True)
    (prefix / "temp").mkdir(exist_ok=True)
    settings = {
        "DNS_RESOLVER": "127.0.0.1", "TRUSTED_PROXY_CIDR": trusted_proxy, "GATEWAY_LISTEN": f"127.0.0.1:{listen_port}",
        "GATEWAY_CONFIG_DIR": (ROOT / "gateway").as_posix(),
        "FRONTEND_ROOT": (ROOT / "frontend/dist").as_posix(),
        "AUTH_RATE_LIMIT": rate, "UPSTREAM_READ_TIMEOUT": timeout,
        **{f"{name.upper()}_UPSTREAM": address for name, address in upstreams.items()},
    }
    settings.setdefault("PAYMENT_IPN_UPSTREAM", settings["PAYMENT_UPSTREAM"])
    # The include path's quotes must surround the complete filename, not just its directory.
    template = (ROOT / "gateway/nginx.conf.template").read_text(encoding="utf-8")
    template = template.replace('${GATEWAY_CONFIG_DIR}/proxy-common.conf', '"${GATEWAY_CONFIG_DIR}/proxy-common.conf"')
    rendered = re.sub(r"\$\{([A-Z_]+)\}", lambda match: settings[match[1]], template)
    # Test prefixes are isolated from the installed nginx conf directory.
    mime_types = Path(binary).resolve().parent / "conf/mime.types"
    if not mime_types.exists():
        mime_types = Path(binary).resolve().parent.parent / "conf/mime.types"
    if not mime_types.exists():
        mime_types = Path("/etc/nginx/mime.types")
    rendered = rendered.replace("include mime.types;", f'include "{mime_types.as_posix()}";')
    # Test logs are files instead of Docker's stdout/stderr sinks.
    rendered = rendered.replace("/dev/stdout", "logs/access.log").replace("/dev/stderr", "logs/error.log")
    (prefix / "gateway.conf").write_text(rendered, encoding="utf-8")
    config = ('worker_processes 1;\npid logs/nginx.pid;\nerror_log logs/error.log warn;\n'
              'events { worker_connections 256; }\nhttp { '
              'client_body_temp_path temp/client_body; proxy_temp_path temp/proxy; '
              'fastcgi_temp_path temp/fastcgi; scgi_temp_path temp/scgi; uwsgi_temp_path temp/uwsgi; '
              'include gateway.conf; }\n')
    (prefix / "nginx.conf").write_text(config, encoding="utf-8")
    command = [binary, "-p", prefix.as_posix() + "/", "-c", "nginx.conf"]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    checked = subprocess.run(command + ["-t"], capture_output=True, text=True, creationflags=creationflags)
    if checked.returncode:
        raise RuntimeError(f"nginx -t failed: {checked.stdout}\n{checked.stderr}")
    with open(prefix / "logs/process.log", "w", encoding="utf-8") as log:
        process = subprocess.Popen(command + ["-g", "daemon off;"], cwd=prefix, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=creationflags)
        try:
            deadline = time.monotonic() + 10
            with httpx.Client(timeout=0.5, trust_env=False) as probe:
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        if probe.get(f"http://127.0.0.1:{listen_port}/health").status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.05)
                else:
                    error_log = (prefix / "logs/error.log").read_text(encoding="utf-8", errors="replace")
                    raise RuntimeError(f"nginx did not start: {error_log}")
            yield f"http://127.0.0.1:{listen_port}"
        finally:
            if process.poll() is None:
                subprocess.run(command + ["-s", "quit"], capture_output=True, timeout=5, creationflags=creationflags)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    # Terminate only the process tree that this fixture created.
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                    else:
                        process.kill()
                    process.wait(timeout=5)
