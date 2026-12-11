"""Read-only checkout audit. Run while the local shop is quiet; no test orders are created."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "order": """
from app.models import Order, ReturnRequest
orders=[{'id':str(o.id),'customer_id':str(o.customer_id),'status':o.status,'payment_id':str(o.payment_id) if o.payment_id else None,'payment_status':o.payment_status,'subtotal':str(o.subtotal_amount),'discount':str(o.discount_amount),'shipping_fee':str(o.shipping_fee),'total':str(o.total_amount),'currency':o.currency,'cleanup':o.cart_cleanup_status,'items':[{'product_id':i.product_id,'quantity':i.quantity,'price':str(i.unit_price)} for i in o.items]} for o in db.scalars(select(Order).where(Order.status.in_(['PAID','PAYMENT_FAILED','CANCELLED'])))]
returns={str(r.order_id):{'customer_id':str(r.customer_id),'status':r.status,'amount':str(r.amount),'stock_returned':r.stock_returned,'restock_items':r.restock_items,'refund_method':r.refund_method,'refund_confirmed_by':str(r.refund_confirmed_by) if r.refund_confirmed_by else None,'refunded_at':r.refunded_at.isoformat() if r.refunded_at else None} for r in db.scalars(select(ReturnRequest))}
rows={'orders':orders,'returns':returns}
""",
    "payment": """
from app.models import Payment
rows=[{'id':str(p.id),'order_id':str(p.order_id),'customer_id':str(p.customer_id),'amount':str(p.amount),'currency':p.currency,'status':p.status} for p in db.scalars(select(Payment))]
""",
    "product": """
from app.models import Product, InventoryReservation, InventoryReservationItem
rows={'stocks':[p.stock for p in db.scalars(select(Product))],'reservations':{str(r.order_id):{'status':r.status,'items':[{'product_id':i.product_id,'quantity':i.quantity,'restocked_quantity':i.restocked_quantity} for i in db.scalars(select(InventoryReservationItem).where(InventoryReservationItem.order_id==r.order_id))]} for r in db.scalars(select(InventoryReservation))}}
""",
    "cart": """
from app.models import CartCompletion, CartItem
rows={'receipts':{str(r.order_id):{'customer_id':str(r.customer_id),'removed_items':r.removed_items} for r in db.scalars(select(CartCompletion))},'quantities':[i.quantity for i in db.scalars(select(CartItem))]}
""",
}


def read(name):
    source = "from sqlalchemy import select\nfrom app.database import SessionLocal\nimport json\nwith SessionLocal() as db:\n"
    source += "".join("    " + line + "\n" for line in SOURCES[name].strip().splitlines())
    source += "    print(json.dumps(rows))\n"
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", name + "-service", "python", "-"],
        cwd=ROOT,
        input=source,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    if result.returncode:
        raise ValueError(name + ": cannot read service data; check its health and migration")
    try:
        return name, json.loads(result.stdout)
    except ValueError as error:
        raise ValueError(name + ": unexpected service response") from error


def require(condition, message, oid=None):
    if not condition:
        raise ValueError(("order #" + oid[:8] + ": " if oid else "") + message)


def money(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("invalid monetary value") from error
    require(result.is_finite() and result >= 0, "invalid monetary value")
    return result


def quantities(items):
    result = {}
    for item in items:
        pid, quantity = item["product_id"], item["quantity"]
        require(type(quantity) is int and quantity > 0, "invalid item quantity")
        require(pid not in result, "duplicate product line")
        result[pid] = quantity
    return result


def validate(data):
    payments = {row["order_id"]: row for row in data["payment"]}
    result = dict(paid=0, failed=0, cancelled=0, refunded=0, cart_pending=0, removed_units=0)
    for order in data["order"]["orders"]:
        oid = order["id"]
        receipt = data["product"]["reservations"].get(oid)
        require(receipt is not None, "missing inventory receipt", oid)
        ordered = quantities(order["items"])
        require(ordered == quantities(receipt["items"]), "inventory quantities differ", oid)
        subtotal = sum(money(line["price"]) * line["quantity"] for line in order["items"])
        require(subtotal == money(order["subtotal"]), "subtotal differs from item snapshots", oid)
        require(
            subtotal - money(order["discount"]) + money(order["shipping_fee"])
            == money(order["total"]),
            "amount breakdown differs",
            oid,
        )
        payment = payments.get(oid)
        cart_receipt = data["cart"]["receipts"].get(oid)
        claim = data["order"]["returns"].get(oid)
        if order["status"] == "CANCELLED":
            require(receipt["status"] == "RELEASED", "cancelled inventory was not released", oid)
            require(
                not payment or payment["status"] != "SUCCEEDED",
                "cancelled order has a successful payment",
                oid,
            )
            require(
                order["cleanup"] == "NOT_REQUIRED" and not cart_receipt,
                "cancelled order changed paid cart",
                oid,
            )
            result["cancelled"] += 1
            continue
        require(payment is not None, "missing payment", oid)
        require(
            payment["id"] == order["payment_id"] and payment["customer_id"] == order["customer_id"],
            "payment binding differs",
            oid,
        )
        require(
            money(payment["amount"]) == money(order["total"])
            and payment["currency"] == order["currency"] == "VND",
            "payment amount or currency differs",
            oid,
        )
        if order["status"] == "PAYMENT_FAILED":
            require(
                order["payment_status"] == payment["status"] == "FAILED"
                and receipt["status"] == "RELEASED",
                "failed payment or inventory differs",
                oid,
            )
            require(
                order["cleanup"] == "NOT_REQUIRED" and not cart_receipt,
                "failed order changed paid cart",
                oid,
            )
            result["failed"] += 1
            continue
        require(
            order["status"] == "PAID"
            and order["payment_status"] == payment["status"] == "SUCCEEDED",
            "paid state differs",
            oid,
        )
        require(order["cleanup"] in ("APPLIED", "PENDING"), "invalid paid cart cleanup state", oid)
        if claim:
            require(
                claim["customer_id"] == order["customer_id"]
                and money(claim["amount"]) == money(order["total"]),
                "return owner or amount differs",
                oid,
            )
        if receipt["status"] == "RETURNED":
            # A lost response may leave Order's acknowledgement pending after Product commits.
            requested = claim.get("restock_items") if claim else None
            require(
                claim
                and (claim["stock_returned"] or requested)
                and claim["status"]
                in ("APPROVED", "RETURN_RECEIVED", "REFUND_PENDING", "REFUND_FAILED", "REFUNDED"),
                "returned inventory has no matching return",
                oid,
            )
            actual = {
                line["product_id"]: line.get("restocked_quantity", line["quantity"])
                for line in receipt["items"]
                if line.get("restocked_quantity", line["quantity"])
            }
            require(actual == (ordered if requested is None else quantities(requested)),
                    "restocked inventory quantities differ", oid)
        else:
            require(
                receipt["status"] == "COMMITTED" and not (claim and claim["stock_returned"]),
                "paid inventory state differs",
                oid,
            )
        if claim and claim["status"] == "REFUNDED":
            require(
                claim["refunded_at"],
                "refund date is missing",
                oid,
            )
            require(
                claim["refund_method"] in ("MANUAL", "PROVIDER"),
                "refund provenance is missing",
                oid,
            )
            if claim["refund_method"] == "MANUAL":
                require(claim["refund_confirmed_by"], "manual refund actor is missing", oid)
            result["refunded"] += 1
        if order["cleanup"] == "APPLIED":
            require(cart_receipt is not None, "missing paid cart receipt", oid)
        else:
            result["cart_pending"] += 1
        if cart_receipt:
            require(
                cart_receipt["customer_id"] == order["customer_id"],
                "cart receipt owner differs",
                oid,
            )
            removed = quantities(cart_receipt["removed_items"])
            require(
                all(pid in ordered and count <= ordered[pid] for pid, count in removed.items()),
                "cart removed more than purchased",
                oid,
            )
            result["removed_units"] += sum(removed.values())
        result["paid"] += 1
    require(all(stock >= 0 for stock in data["product"]["stocks"]), "negative product stock")
    require(
        all(quantity > 0 for quantity in data["cart"]["quantities"]), "nonpositive cart quantity"
    )
    return result


def main():
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            data = dict(pool.map(read, SOURCES))
        result = validate(data)
    except (ValueError, KeyError, TypeError) as error:
        print("FAIL live PostgreSQL: " + str(error))
        print("No data was changed. If checkout/refund jobs are active, retry after they finish.")
        raise SystemExit(1)
    print("PASS live PostgreSQL: " + json.dumps(result))
    print("Payment, shipping, returns, inventory and cart receipts match. Read-only check.")


if __name__ == "__main__":
    main()
