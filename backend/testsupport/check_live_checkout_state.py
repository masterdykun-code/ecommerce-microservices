"""Read-only cross-database check of actual settled orders in the local Compose stack."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
SOURCES={
'order':"""
from app.models import Order
rows=[{'id':str(o.id),'customer_id':str(o.customer_id),'status':o.status,'payment_id':str(o.payment_id),'payment_status':o.payment_status,'subtotal':str(o.subtotal_amount),'discount':str(o.discount_amount),'total':str(o.total_amount),'currency':o.currency,'cleanup':o.cart_cleanup_status,'items':[{'product_id':i.product_id,'quantity':i.quantity,'price':str(i.unit_price)} for i in o.items]} for o in db.scalars(select(Order).where(Order.status.in_(['PAID','PAYMENT_FAILED'])))]
""",
'payment':"""
from app.models import Payment
rows=[{'id':str(p.id),'order_id':str(p.order_id),'customer_id':str(p.customer_id),'amount':str(p.amount),'currency':p.currency,'status':p.status} for p in db.scalars(select(Payment))]
""",
'product':"""
from app.models import Product,InventoryReservation,InventoryReservationItem
rows={'stocks':[p.stock for p in db.scalars(select(Product))],'reservations':{str(r.order_id):{'status':r.status,'items':[{'product_id':i.product_id,'quantity':i.quantity} for i in db.scalars(select(InventoryReservationItem).where(InventoryReservationItem.order_id==r.order_id))]} for r in db.scalars(select(InventoryReservation))}}
""",
'cart':"""
from app.models import CartCompletion,CartItem
rows={'receipts':{str(r.order_id):{'customer_id':str(r.customer_id),'removed_items':r.removed_items} for r in db.scalars(select(CartCompletion))},'quantities':[i.quantity for i in db.scalars(select(CartItem))]}
"""}


def read(name):
    source="from sqlalchemy import select\nfrom app.database import SessionLocal\nimport json\nwith SessionLocal() as db:\n"+''.join('    '+line+'\n' for line in SOURCES[name].strip().splitlines())+"    print(json.dumps(rows))\n"
    result=subprocess.run(['docker','compose','exec','-T',name+'-service','python','-'],cwd=ROOT,input=source,text=True,encoding='utf-8',capture_output=True,check=True)
    return name,json.loads(result.stdout)


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:data=dict(pool.map(read,SOURCES))
    payments={p['order_id']:p for p in data['payment']}
    paid=failed=removed=0
    for o in data['order']:
        p=payments[o['id']];r=data['product']['reservations'][o['id']]
        assert p['id']==o['payment_id'] and p['customer_id']==o['customer_id']
        assert Decimal(p['amount'])==Decimal(o['total']) and p['currency']==o['currency']=='VND'
        assert sum(Decimal(i['price'])*i['quantity'] for i in o['items'])==Decimal(o['subtotal'])
        assert Decimal(o['subtotal'])-Decimal(o['discount'])==Decimal(o['total'])
        assert sorted((i['product_id'],i['quantity']) for i in r['items'])==sorted((i['product_id'],i['quantity']) for i in o['items'])
        if o['status']=='PAID':
            assert o['payment_status']==p['status']=='SUCCEEDED' and r['status']=='COMMITTED'
            assert o['cleanup']=='APPLIED'
            receipt=data['cart']['receipts'][o['id']]
            assert receipt['customer_id']==o['customer_id']
            removed+=sum(i['quantity'] for i in receipt['removed_items']);paid+=1
        else:
            assert o['payment_status']==p['status']=='FAILED' and r['status']=='RELEASED'
            assert o['cleanup']=='NOT_REQUIRED' and o['id'] not in data['cart']['receipts'];failed+=1
    assert all(stock>=0 for stock in data['product']['stocks'])
    assert all(quantity>0 for quantity in data['cart']['quantities'])
    print(f'PASS live PostgreSQL: {paid} paid and {failed} failed orders match payments, money, quantities and reservations; {removed} cart units recorded as removed.')
    print(f"PASS live PostgreSQL: {len(data['product']['stocks'])} product stocks nonnegative; {sum(data['cart']['quantities'])} units currently remain in carts. Read-only check.")

if __name__=='__main__':main()
