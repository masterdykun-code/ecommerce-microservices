"""Exercise actual Product handlers and row locking in isolated PostgreSQL; HTTP has separate tests."""
from postgres_checks import run_check
SOURCE = r"""
from concurrent.futures import ThreadPoolExecutor
import os, sys, threading
from uuid import UUID, uuid4
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from commerce_security import Principal
from app.database import Base
from app.models import InventoryReservation, Product, StockAdjustment
from app.routers import create_product, get_product, reserve_stock, release_stock_reservation, update_product
from app.schemas import ProductCreate, ProductRead, ProductUpdate, StockReservationCreate

engine = create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(engine)
actor = Principal(uuid4(), 'admin')
try:
    with factory() as db:
        product = ProductRead.model_validate(create_product(ProductCreate(name='Concurrent stock',price='100',stock=3),session=db,actor=actor))
    def read():
        with factory() as db:
            return ProductRead.model_validate(get_product(product.id,session=db))
    barrier = threading.Barrier(2)
    def reserve(index):
        with factory() as db:
            barrier.wait(timeout=10)
            try:
                result = reserve_stock(StockReservationCreate(order_id=uuid4(), items=[{'product_id':product.id,'quantity':2}]),Response(),session=db)
                return 201, result['order_id']
            except HTTPException as error:
                return error.status_code, None
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(reserve, range(2)))
    assert sorted(code for code,_ in results) == [201,409]
    order_id = next(value for code,value in results if code == 201)
    assert read().stock == 1 and read().stock_version == 1
    with factory() as db:
        try:
            update_product(ProductUpdate(description='Metadata edit',stock=3,expected_stock_version=0),product.id,db,actor)
            raise AssertionError('Stale stock edit accepted')
        except HTTPException as error:
            assert error.status_code == 409
    with factory() as db:
        assert update_product(ProductUpdate(description='Metadata edit'),product.id,db,actor).stock == 1
    barrier = threading.Barrier(2)
    def adjust(index):
        with factory() as db:
            barrier.wait(timeout=10)
            try:
                update_product(ProductUpdate(stock=2+index,expected_stock_version=1),product.id,db,actor)
                return 200
            except HTTPException as error:
                return error.status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(adjust, range(2))) == [200,409]
    available = read().stock
    barrier = threading.Barrier(2)
    def release(index):
        with factory() as db:
            barrier.wait(timeout=10)
            return release_stock_reservation(order_id,db)['status']
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert list(executor.map(release,range(2))) == ['RELEASED','RELEASED']
    assert read().stock == available+2
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(StockAdjustment)) == 1
        assert db.scalar(select(func.count()).select_from(InventoryReservation)) == 1
    print('PASS PostgreSQL: concurrent reservation, stale form conflict, concurrent admin edit, idempotent concurrent release and persisted audit.')
finally:
    engine.dispose()
"""
if __name__ == '__main__':
    run_check('product', SOURCE)
