"""Run PostgreSQL failure/recovery + k6 scaling experiments in a disposable Compose project."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("auth", "product", "cart", "order", "payment", "review")


def ensure_lab(name):
    if not re.fullmatch(r"commerce-lab-[a-f0-9]{12}", name):
        raise ValueError("Refusing fault injection or volume cleanup outside an isolated commerce-lab project")


class Lab:
    def __init__(self, port):
        self.name = "commerce-lab-"+uuid4().hex[:12]
        ensure_lab(self.name)
        self.directory = ROOT/".tools"/self.name
        self.directory.mkdir(parents=True, mode=0o700)
        self.result = ROOT/"results"/self.name
        self.result.mkdir(parents=True)
        self.base = f"http://127.0.0.1:{port}"
        env = {name.upper()+"_DB_PASSWORD": secrets.token_urlsafe(32) for name in NAMES}
        env.update(JWT_SECRET_KEY=secrets.token_urlsafe(48), INTERNAL_API_TOKEN=secrets.token_urlsafe(48),
                   GATEWAY_PORT=str(port), GATEWAY_BIND_ADDRESS="127.0.0.1", APP_ENV="development", PAYMENT_PROVIDER="mock", ORDER_EMAIL_ENABLED="false",
                   EMAIL_VERIFICATION_REQUIRED="true", REQUIRE_ACCOUNT_PHONE="true", BACKEND_SUBNET="172.30.20.0/24")
        (self.directory/".env").write_text("\n".join(k+"="+v for k,v in env.items())+"\n", encoding="utf-8")
        override = {"services": {name+"-service": {"image": "ecommerce-microservices-"+name+"-service", "build": None} for name in NAMES}}
        override["services"].update({"gateway": {"image": "ecommerce-microservices-gateway", "build": None},
                                    "payment-ipn": {"image": "ecommerce-microservices-payment-service", "build": None},
                                    "order-worker": {"image": "ecommerce-microservices-order-worker", "build": None},
                                    "notification-worker": {"image":"ecommerce-microservices-notification-worker","build":None}})
        (self.directory/"images.json").write_text(json.dumps(override), encoding="utf-8")
        self.prefix = ["docker", "compose", "--project-name", self.name, "--env-file", str(self.directory/".env"),
                       "-f", str(ROOT/"compose.yml"), "-f", str(ROOT/"compose.resources.yml"), "-f", str(self.directory/"images.json")]
        self.token = None

    def compose(self, *args, **kwargs):
        ensure_lab(self.name)
        return subprocess.run([*self.prefix, *args], cwd=ROOT, check=True, **kwargs)

    def python(self, service, source):
        result = self.compose("exec", "-T", service+"-service", "python", "-", input=source, text=True,
                              encoding="utf-8", capture_output=True)
        return json.loads(result.stdout)

    def api(self, method, path, payload=None, expected=(200,), headers=None):
        request_headers = {"Content-Type": "application/json", "X-Request-ID": self.name}
        if self.token:
            request_headers["Authorization"] = "Bearer "+self.token
        request_headers.update(headers or {})
        req = Request(self.base+path, data=json.dumps(payload).encode() if payload is not None else None,
                      headers=request_headers, method=method)
        try:
            with urlopen(req, timeout=25) as response:
                status, raw = response.status, response.read()
        except HTTPError as exc:
            status, raw = exc.code, exc.read()
        assert status in expected, f"{method} {path}: expected {expected}, received {status}: {raw[:500]!r}"
        return json.loads(raw) if raw else None

    def ready(self, service):
        deadline = time.monotonic()+90
        while time.monotonic() < deadline:
            try:
                if self.api("GET", "/health/"+service)["status"] == "ok":
                    return
            except (AssertionError, URLError, TimeoutError):
                time.sleep(1)
        raise AssertionError(service+" did not recover")

    def seed(self):
        password = secrets.token_urlsafe(24)
        self.python("auth", "from app.database import SessionLocal\nfrom app.models import User\nfrom app.security import password_hash\nfrom datetime import datetime, timezone\nwith SessionLocal() as db:\n    db.add(User(email='lab-admin@example.com',password_hash=password_hash.hash("+repr(password)+"),role='admin',is_email_verified=True,phone='+84901234567'))\n    db.commit()\nprint('{}')")
        self.token = self.api("POST", "/auth/login", {"email": "lab-admin@example.com", "password": password})["access_token"]
        product = self.api("POST", "/products", {"name": "Lab product", "price": "120000.00", "stock": 20}, expected=(201,))
        return product["id"]

    def checkout(self, expected=(201,)):
        return self.api("POST", "/orders/checkout", {"shipping": {"full_name": "Lab customer", "phone": "+84901234567", "address": "123 Test Street", "city": "Ho Chi Minh"}}, expected=expected, headers={"Idempotency-Key": uuid4().hex})

    def snapshot(self):
        # Query the databases directly: the API under test may be deliberately stopped.
        queries = {
            "order": "SELECT coalesce(json_agg(json_build_object('id',id,'status',status,'cleanup',cart_cleanup_status,'payment_status',payment_status,'total',total_amount::text)), '[]') FROM orders;",
            "payment": "SELECT coalesce(json_agg(json_build_object('id',id,'order_id',order_id,'status',status,'amount',amount::text)), '[]') FROM payments;",
            "product": "SELECT json_build_object('stocks',(SELECT coalesce(json_object_agg(id,stock),'{}') FROM products),'reservations',(SELECT coalesce(json_object_agg(order_id,status),'{}') FROM inventory_reservations));",
            "cart": "SELECT json_build_object('items',(SELECT coalesce(json_agg(json_build_object('product_id',product_id,'quantity',quantity)),'[]') FROM cart_items),'receipts',(SELECT coalesce(json_agg(order_id),'[]') FROM cart_completions));"}
        data={}
        for name,query in queries.items():
            completed=self.compose("exec","-T",name+"-db","sh","-c",'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -v ON_ERROR_STOP=1', input=query,text=True,capture_output=True)
            data[name]=json.loads(completed.stdout)
        return data

    def trace_evidence(self):
        completed=self.compose("logs","--no-color","--no-log-prefix",*[name+"-service" for name in ("auth","product","cart","order","payment")],capture_output=True,text=True,encoding="utf-8")
        groups,roots={},{}
        for line in completed.stdout.splitlines():
            try: event=json.loads(line)
            except (ValueError,TypeError): continue
            if isinstance(event,dict) and "request_id" in event and "service" in event:
                groups.setdefault(event["request_id"],set()).add(event["service"])
                if event["service"]=="order" and event.get("route")=="/orders/checkout":
                    roots[event["request_id"]]=event["route"]
        traces=[{"request_id":rid,"route":route,"services":sorted(groups[rid])} for rid,route in roots.items() if len(groups[rid])>=4]
        assert traces, "Checkout request ID did not propagate across four services"
        (self.result/"request-correlation.json").write_text(json.dumps(traces,indent=2),encoding="utf-8")
        return traces

    def catalog_requests(self, index):
        source="import urllib.request,json; print(json.dumps(urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode()))"
        completed=self.compose("exec","--index",str(index),"-T","product-service","python","-c",source,capture_output=True,text=True)
        metrics=json.loads(completed.stdout)
        return sum(float(line.rsplit(' ',1)[1]) for line in metrics.splitlines() if line.startswith('commerce_http_requests_total{') and 'method="GET"' in line and 'route="/products"' in line)

    def load(self, replicas, seconds):
        self.compose("up", "-d", "--no-build", "--no-deps", "--wait", "--scale", "product-service="+str(replicas), "product-service", stdout=subprocess.DEVNULL)
        # Give nginx DNS resolution time to discover the second replica.
        time.sleep(11)
        before = [self.catalog_requests(index) for index in range(1,replicas+1)]
        output = self.result/("load-"+str(replicas)+"-replicas.json")
        args = ["docker", "run", "--rm", "--network", self.name+"_backend", "--user", str(os.getuid()) if os.name != "nt" else "0",
                "-v", str(ROOT/"tests/load")+":/scripts:ro", "-v", str(self.result)+":/results",
                "-e", "STAGE_SECONDS="+str(seconds), "grafana/k6:2.4.0", "run", "--quiet", "--summary-export", "/results/"+output.name, "/scripts/catalog.js"]
        completed = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
        (self.result/("load-"+str(replicas)+".log")).write_text(completed.stdout+completed.stderr, encoding="utf-8")
        data = json.loads(output.read_text())
        stats = self.compose("ps", "-q", "product-service", capture_output=True, text=True).stdout.splitlines()
        resources = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", *stats], capture_output=True, text=True, check=True)
        (self.result/("resources-"+str(replicas)+".jsonl")).write_text(resources.stdout, encoding="utf-8")
        counts = [self.catalog_requests(index)-before[index-1] for index in range(1,replicas+1)]
        assert all(count>0 for count in counts), "A product replica received no catalog traffic"
        return {"replicas": replicas, "exit_code": completed.returncode, "summary": data, "summary_file": str(output), "catalog_requests_by_replica": counts}

    def faults(self, product, results=None):
        results = [] if results is None else results
        self.compose("stop", "order-worker", stdout=subprocess.DEVNULL)
        self.api("PUT", f"/cart/items/{product}", {"quantity": 2})
        first = self.checkout(); oid=first["id"]
        assert first["status"] == "PENDING_PAYMENT"
        self.compose("stop", "cart-service", stdout=subprocess.DEVNULL)
        try:
            paid = self.api("POST", f"/orders/{oid}/pay", {"outcome":"success"})
            assert paid["status"] == "PAID" and paid["cart_cleanup_status"] == "PENDING"
            repeat = self.api("POST", f"/orders/{oid}/pay", {"outcome":"success"})
            assert repeat["payment_id"] == paid["payment_id"]
            data=self.snapshot()
            assert data["product"]["stocks"][str(product)] == 18
            assert data["product"]["reservations"][oid] == "COMMITTED"
            assert len(data["payment"]) == 1 and data["payment"][0]["status"] == "SUCCEEDED"
            assert data["cart"]["items"][0]["quantity"] == 2
        finally:
            self.compose("start", "cart-service", "order-worker", stdout=subprocess.DEVNULL)
        started=time.monotonic();self.ready("cart")
        while time.monotonic()-started < 90:
            recovered=self.api("GET", f"/orders/{oid}")
            if recovered["cart_cleanup_status"] == "APPLIED": break
            time.sleep(1)
        assert recovered["status"] == "PAID" and recovered["cart_cleanup_status"] == "APPLIED"
        data=self.snapshot()
        assert not data["cart"]["items"] and data["cart"]["receipts"] == [oid]
        assert len(data["payment"]) == 1 and data["product"]["stocks"][str(product)] == 18
        results.append({"case":"cart outage, payment replay, worker recovery", "passed":True,"recovery_seconds":round(time.monotonic()-started,2)})

        self.api("PUT", f"/cart/items/{product}", {"quantity":3})
        second=self.checkout();oid2=second["id"]
        failed=self.api("POST", f"/orders/{oid2}/pay", {"outcome":"failure"})
        assert failed["status"] == "PAYMENT_FAILED" and failed["payment_status"] == "FAILED"
        self.api("POST", f"/orders/{oid2}/pay", {"outcome":"failure"})
        self.api("POST", f"/orders/{oid2}/pay", {"outcome":"success"}, expected=(409,))
        data=self.snapshot()
        assert data["product"]["stocks"][str(product)] == 18
        assert data["product"]["reservations"][oid2] == "RELEASED"
        assert data["cart"]["items"][0]["quantity"] == 3
        assert len([p for p in data["payment"] if p["order_id"]==oid2]) == 1
        assert oid2 not in data["cart"]["receipts"]
        results.append({"case":"failed payment, repeat and forbidden state reversal", "passed":True})

        exhausted=self.api("POST", "/products", {"name":"Last unit", "price":"50000", "stock":1}, expected=(201,))
        self.api("PUT", f"/cart/items/{exhausted['id']}", {"quantity":1})
        self.api("PATCH", f"/products/{exhausted['id']}", {"stock":0,"expected_stock_version":exhausted["stock_version"]})
        self.checkout(expected=(409,))
        data=self.snapshot()
        assert data["product"]["stocks"][str(exhausted["id"])] == 0 and len(data["payment"]) == 2
        assert len(data["order"]) == 2 and len(data["product"]["reservations"]) == 2
        assert data["product"]["stocks"][str(product)] == 18
        self.api("DELETE", f"/cart/items/{exhausted['id']}", expected=(204,))
        results.append({"case":"stock exhausted between cart and checkout, no payment", "passed":True})

        self.api("PUT", f"/cart/items/{product}", {"quantity":1})
        pending=self.checkout();oid3=pending["id"]
        self.compose("stop", "order-worker", stdout=subprocess.DEVNULL)
        self.compose("pause", "payment-service", stdout=subprocess.DEVNULL)
        timeout_started=time.monotonic()
        try:
            self.api("POST", f"/orders/{oid3}/pay", {"outcome":"success"}, expected=(503,))
            pending=self.api("GET", f"/orders/{oid3}")
            assert pending["status"] == "PAYMENT_PENDING"
            data=self.snapshot()
            assert len(data["payment"]) == 2 and data["product"]["reservations"][oid3] == "RESERVED"
        finally:
            self.compose("unpause", "payment-service", stdout=subprocess.DEVNULL)
        timeout_duration=time.monotonic()-timeout_started
        assert timeout_duration >= 2, "Expected a real upstream timeout"
        self.ready("payment")
        self.compose("restart", "order-service", stdout=subprocess.DEVNULL)
        self.ready("order")
        assert self.api("GET", f"/orders/{oid3}")["status"] == "PAYMENT_PENDING"
        recovered=self.api("POST", f"/orders/{oid3}/pay", {"outcome":"success"})
        assert recovered["status"] == "PAID" and recovered["cart_cleanup_status"] == "APPLIED"
        self.api("POST", f"/orders/{oid3}/pay", {"outcome":"success"})
        self.compose("up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "90", "order-worker", stdout=subprocess.DEVNULL)
        data=self.snapshot()
        assert data["product"]["stocks"][str(product)] == 17 and not data["cart"]["items"]
        assert len(data["payment"]) == 3 and len(data["cart"]["receipts"]) == 2
        assert all(stock >= 0 for stock in data["product"]["stocks"].values())
        for order in data["order"]:
            payments=[p for p in data["payment"] if p["order_id"]==order["id"]]
            if order["status"] == "PAID":
                assert len(payments)==1 and payments[0]["status"]=="SUCCEEDED"
                assert payments[0]["amount"]==order["total"]
                assert data["product"]["reservations"][order["id"]]=="COMMITTED"
        results.append({"case":"payment timeout, order process restart and idempotent retry", "passed":True,"timeout_seconds":round(timeout_duration,2)})
        (self.result/"postgres-evidence.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
        return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=18080)
    parser.add_argument("--stage-seconds",type=int,default=15)
    parser.add_argument("--skip-load",action="store_true")
    parser.add_argument("--keep",action="store_true",help="Retain lab containers and isolated volumes for inspection")
    args=parser.parse_args()
    if not 1024 <= args.port <= 65535 or not 2 <= args.stage_seconds <= 300:
        parser.error("Choose an unprivileged port and stage duration 2..300 seconds")
    lab=Lab(args.port)
    report={"project":lab.name,"started_at":datetime.now(timezone.utc).isoformat(),"base_url":lab.base,"cases":[],"load":[]}
    try:
        lab.compose("up","-d","--no-build","--wait","--wait-timeout","240",stdout=subprocess.DEVNULL)
        product=lab.seed()
        lab.faults(product, report["cases"])
        report["request_correlation"]=lab.trace_evidence()
        if not args.skip_load:
            for replicas in (1,2):
                report["load"].append(lab.load(replicas,args.stage_seconds))
            assert all(r["exit_code"]==0 for r in report["load"]), "k6 thresholds failed; inspect retained summaries"
        report["passed"]=True
    except Exception as exc:
        report["passed"]=False
        report["error"]=str(exc)
        raise
    finally:
        (lab.result/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print("Experiment evidence:",lab.result,flush=True)
        if not args.keep:
            ensure_lab(lab.name)
            lab.compose("down","--volumes","--remove-orphans",stdout=subprocess.DEVNULL)
    print("PASS: isolated PostgreSQL failure/recovery and requested load experiments.")


if __name__ == "__main__":
    main()
