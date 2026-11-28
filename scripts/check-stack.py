"""Read-only deployment smoke check, including business shape and private telemetry."""
import argparse
import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SERVICES = ("auth", "product", "cart", "order", "payment", "review")
JOBS = {"commerce-"+name for name in (*SERVICES, "worker")}


def read(url):
    with urlopen(Request(url, headers={"X-Request-ID": "deployment-smoke"}), timeout=8) as response:
        return json.load(response), response.headers


def check(base, monitoring=False, prometheus="http://127.0.0.1:9090", grafana="http://127.0.0.1:3000", timeout=120):
    for name in SERVICES:
        data, headers = read(base+"/health/"+name)
        assert data.get("status") in ("ok", "healthy"), f"{name}: unhealthy body"
    products, headers = read(base+"/products?limit=8")
    assert isinstance(products, list), "Unexpected product representation"
    assert all(p["stock"] >= 0 and float(p["price"]) >= 0 for p in products)
    assert headers.get("X-Request-ID"), "Missing request correlation header"
    for path in ("/metrics", "/internal/inventory/reservations"):
        try:
            read(base+path)
        except HTTPError as exc:
            assert exc.code == 404, f"{path} unexpectedly reachable"
        else:
            raise AssertionError(f"{path} is public")
    if monitoring:
        deadline = time.monotonic()+timeout
        while True:
            try:
                targets, _ = read(prometheus+"/api/v1/targets")
                up = {t["labels"].get("job") for t in targets["data"]["activeTargets"] if t["health"] == "up"}
                if JOBS <= up:
                    break
            except (URLError, KeyError):
                up = set()
            if time.monotonic() >= deadline:
                raise AssertionError("Missing healthy metric jobs: "+", ".join(sorted(JOBS-up)))
            time.sleep(2)
        data, _ = read(grafana+"/api/health")
        assert data.get("database") == "ok", "Grafana storage unhealthy"
        while True:
            series, _ = read(prometheus+"/api/v1/query?query=commerce_http_requests_total")
            if series["status"] == "success" and series["data"]["result"]:
                break
            if time.monotonic() >= deadline:
                raise AssertionError("No HTTP metric samples after scrape deadline")
            time.sleep(2)
        print("PASS: all seven commerce metric jobs are UP; HTTP samples and Grafana database verified.")
    print("PASS: six health bodies, product data, request ID and private-route boundaries verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--monitoring", action="store_true")
    parser.add_argument("--prometheus", default="http://127.0.0.1:9090")
    parser.add_argument("--grafana", default="http://127.0.0.1:3000")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    deadline=time.monotonic()+args.timeout
    while True:
        try:
            check(args.base_url.rstrip("/"), args.monitoring, args.prometheus, args.grafana, timeout=max(1,deadline-time.monotonic()))
            break
        except (HTTPError, URLError, TimeoutError, AssertionError):
            if time.monotonic() >= deadline: raise
            time.sleep(2)


if __name__ == "__main__":
    main()
