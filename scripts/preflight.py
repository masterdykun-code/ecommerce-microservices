"""Fail early on placeholder secrets or missing public-deployment configuration."""
import argparse
import json
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("--cloud", action="store_true")
parser.add_argument("--monitoring", action="store_true")
parser.add_argument("--release", action="store_true")
args = parser.parse_args()
command = ["docker", "compose"]
if args.release:
    command += ["--env-file", ".env", "--env-file", ".env.release"]
command += ["-f", "compose.yml"]
if args.cloud:
    command += ["-f", "compose.cloud.yml", "-f", "compose.resources.yml"]
if args.monitoring:
    command += ["-f", "compose.monitoring.yml"]
if args.release:
    command += ["-f", "compose.release.yml"]
config = json.loads(subprocess.run(command+["config", "--format", "json"], check=True, capture_output=True, text=True).stdout)
issues = []
for name, service in config["services"].items():
    environment = service.get("environment", {})
    for key in ("JWT_SECRET_KEY", "INTERNAL_API_TOKEN", "POSTGRES_PASSWORD"):
        value = str(environment.get(key, ""))
        if key in environment and (len(value) < 24 or value.startswith(("replace-", "local-demo-")) or value.endswith("_dev_password")):
            issues.append(f"{name}: replace {key} with a private random value")
    if service.get("restart", "no") == "no":
        issues.append(f"{name}: restart policy missing")
auth = config["services"]["auth-service"]["environment"]
if args.cloud:
    if config["services"]["order-service"]["environment"].get("REQUIRE_ACCOUNT_PHONE") != "true":
        issues.append("Public checkout requires the saved account phone to match the recipient")
    from urllib.parse import urlsplit
    payment = config["services"]["payment-service"]["environment"]
    if any(config["services"][name].get("environment", {}).get("PAYMENT_PROVIDER") != "vnpay_sandbox"
           for name in ("payment-service", "payment-ipn", "order-service", "order-worker")):
        issues.append("Public payment requires VNPAY Sandbox; mock is development-only")
    receiver = config["services"]["payment-ipn"]
    receiver_env = receiver.get("environment", {})
    matching_keys = ("DATABASE_URL", "VNPAY_TMN_CODE", "VNPAY_HASH_SECRET",
                     "VNPAY_LEGACY_TMN_CODE", "VNPAY_LEGACY_HASH_SECRET")
    if any(receiver_env.get(key) != payment.get(key) for key in matching_keys):
        issues.append("Payment IPN receiver must use the same database and signing settings as Payment")
    if receiver.get("ports"):
        issues.append("Payment IPN receiver must be exposed only through the gateway")
    if not payment.get("VNPAY_TMN_CODE") or not payment.get("VNPAY_HASH_SECRET"):
        issues.append("Configure VNPAY_TMN_CODE and VNPAY_HASH_SECRET")
    for key, path in (("VNPAY_PAYMENT_URL", "/paymentv2/vpcpay.html"),
                      ("VNPAY_QUERY_URL", "/merchant_webapi/api/transaction"),
                      ("VNPAY_LEGACY_PAYMENT_URL", "/paymentv2/vpcpay.html"),
                      ("VNPAY_LEGACY_QUERY_URL", "/merchant_webapi/api/transaction")):
        value = payment.get(key)
        if not value:
            continue
        parts = urlsplit(value)
        if (parts.scheme != "https" or parts.netloc not in {"sandbox.vnpayment.vn", "sandbox.vnpaytest.vn"}
                or parts.path != path or parts.query or parts.fragment):
            issues.append("Payment: use an official Sandbox endpoint for " + key)
    previous_code = payment.get("VNPAY_LEGACY_TMN_CODE", "")
    previous_secret = payment.get("VNPAY_LEGACY_HASH_SECRET", "")
    if bool(previous_code) != bool(previous_secret):
        issues.append("Previous merchant requires both its code and signing key")
    if previous_code and previous_code == payment.get("VNPAY_TMN_CODE"):
        issues.append("Previous merchant must have a different terminal code")
    if urlsplit(payment.get("VNPAY_RETURN_URL", "")).scheme != "https":
        issues.append("Public VNPAY return URL must use HTTPS")
    notification=config["services"].get("notification-worker",{}).get("environment",{})
    if notification.get("ORDER_EMAIL_ENABLED")=="true":
        if not notification.get("SMTP_HOST") or not notification.get("SMTP_FROM") or notification.get("SMTP_HOST")=="mailpit":
            issues.append("Order notification worker needs real SMTP")
        if notification.get("SMTP_STARTTLS")!="true" and notification.get("SMTP_SSL")!="true":
            issues.append("Order notification SMTP must use TLS")
        if urlsplit(notification.get("STORE_PUBLIC_URL","")).scheme!="https":
            issues.append("Order emails require an HTTPS storefront URL on cloud")
    if auth.get("AUTH_COOKIE_SECURE") != "true":
        issues.append("Secure Google nonce cookie required")
    if not auth.get("SMTP_HOST") or not auth.get("SMTP_FROM"):
        issues.append("Real SMTP must be configured")
    if auth.get("SMTP_HOST") == "mailpit" or (auth.get("SMTP_SSL") != "true" and auth.get("SMTP_STARTTLS") != "true"):
        issues.append("Public SMTP delivery must use TLS")
    if auth.get("EMAIL_VERIFICATION_REQUIRED") != "true":
        issues.append("Email verification must remain enabled")
    if not auth.get("GOOGLE_CLIENT_ID"):
        issues.append("Set GOOGLE_CLIENT_ID to enable requested Google sign-in")
if args.monitoring:
    grafana = config["services"]["grafana"]["environment"].get("GF_SECURITY_ADMIN_PASSWORD", "")
    if len(grafana) < 24 or grafana.startswith(("replace-", "change-")):
        issues.append("Set a random GRAFANA_ADMIN_PASSWORD of at least 24 characters")
    for name in ("grafana", "prometheus", "alertmanager"):
        if any(port.get("host_ip") != "127.0.0.1" for port in config["services"][name].get("ports", [])):
            issues.append(name+": monitoring ports must be loopback-only")
if args.cloud:
    for name in ("auth", "product", "cart", "order", "payment", "review"):
        if not config["networks"][name+"_db"].get("internal"):
            issues.append(name+": database network must be internal")
        if config["services"][name+"-db"].get("ports"):
            issues.append(name+": database must not publish a host port")
    for name in ("gateway", "order-worker", "notification-worker", "payment-ipn", *(n+"-service" for n in ("auth", "product", "cart", "order", "payment", "review"))):
        service = config["services"][name]
        if not service.get("mem_limit") or not service.get("cpus"):
            issues.append(name+": CPU and memory limits required")
if issues:
    print("\n".join(sorted(set(issues))))
    raise SystemExit(1)
print("Configuration checks passed. Secret values were not printed.")
