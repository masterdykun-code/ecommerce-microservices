from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_metadata_is_saved_filtered_and_image_can_be_cleared(client):
    first = client.post('/products', json={
        'name': '  Cốc gốm  ', 'price': '185000.00', 'stock': 3,
        'category': ' Đồ dùng hằng ngày ', 'image_url': '/images/mug.jpg',
    })
    assert first.status_code == 201
    product = first.json()
    assert product['category'] == 'Đồ dùng hằng ngày'
    assert product['image_url'] == '/images/mug.jpg'
    other = client.post('/products', json={'name': 'Other', 'price': '10', 'stock': 1}).json()
    assert other['category'] == 'Khác' and other['image_url'] is None
    listed = client.get('/products', params={'category': 'Đồ dùng hằng ngày'}).json()
    assert [item['id'] for item in listed] == [product['id']]
    cleared = client.patch(f"/products/{product['id']}", json={'image_url': None})
    assert cleared.status_code == 200 and cleared.json()['image_url'] is None
    assert cleared.json()['stock'] == 3


@pytest.mark.parametrize('image', ['javascript:alert(1)', '//example.com/file.jpg', '/images/../private',
                                   'https://user:secret@example.com/file.jpg', '/etc/passwd'])
def test_unsafe_image_urls_rejected(client, image):
    response = client.post('/products', json={'name': 'Image', 'price': '10', 'image_url': image})
    assert response.status_code == 422


def test_migration_preserves_existing_products(tmp_path, monkeypatch):
    service = Path(__file__).resolve().parents[1]
    url = f"sqlite+pysqlite:///{(tmp_path / 'old-catalog.sqlite').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(service / 'alembic.ini'))
    config.set_main_option('script_location', str(service / 'alembic'))
    command.upgrade(config, '0002_inventory_reservations')
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO products (name, price, stock) VALUES ('Existing', 12.25, 7)"))
        command.upgrade(config, 'head')
        with engine.connect() as connection:
            row = connection.execute(text('SELECT name, price, stock, category, image_url FROM products')).one()
            assert tuple(row) == ('Existing', 12.25, 7, 'Khác', None)
    finally:
        engine.dispose()
