# Product Service

FastAPI service for product catalog CRUD, search, and non-negative stock management.

Trong kiến trúc mục tiêu, service này là phần Catalog Service phụ trách sản phẩm và tồn kho. Workspace đã có Cart và Order để thực hiện checkout và giữ/hủy tồn kho; xem [tài liệu kiến trúc](../../../docs/architecture.md) và [Order Service](../order/README.md).

## Run with Docker Compose

From the repository root:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The API is available at `http://localhost:8080/products`; Swagger is at `/docs/product` and service health at `/health/product`. Compose starts PostgreSQL, waits for its health check, applies the Alembic migration, then starts the API. Data is stored in the `product_postgres_data` volume. Direct port 8001 requires the local [debug override](../../../gateway/README.md).

For a non-demo deployment, set `PRODUCT_DB_PASSWORD` and `PRODUCT_SERVICE_PORT` through an untracked `.env` file or a secrets manager. Do not use the development password in production.

## Endpoints

Product reads are public. Creating/updating/deleting products and setting stock require a bearer JWT with the `admin` role. Every `/internal/stock/*` endpoint requires `X-Internal-Token`; a user/admin JWT does not grant internal API access. See [Auth](../auth/README.md) to create an admin and log in.

- `GET /products?search=...&category=...&offset=0&limit=50` — list and optionally filter products by search and exact category.
- `GET /products/search?q=...` — search names and descriptions.
- `GET /products/{id}` — product detail.
- `POST /products` — create a product; returns `201`.
- `PUT /products/{id}` — replace a product; include `expected_stock_version` from the latest read.
- `PATCH /products/{id}` — update supplied fields only.
- `PATCH /products/{id}/stock` — set non-negative `stock` with `expected_stock_version`; stale edits return 409. Metadata PATCH should omit stock.
- `POST /internal/stock/reservations` — atomically reserve all items for an order; repeated requests with the same order ID and items are idempotent.
- `POST /internal/stock/reservations/{order_id}/commit` — commit a reservation after successful payment.
- `POST /internal/stock/reservations/{order_id}/release` — return reserved quantities after payment failure or expiry.
- `POST /internal/stock/consume` — legacy immediate reduction; requires an `Idempotency-Key` header. New checkout flows should use reservation endpoints instead. Keep this route off the public API gateway.
- `DELETE /products/{id}` — delete a product; returns `204`.
- `GET /health` — checks service and database connectivity; returns `503` if the database is unavailable.

Prices must be positive and have no more than two decimal places. Stock must be an integer greater than or equal to zero. PostgreSQL check constraints provide a second guard against invalid prices and negative inventory.

Storefront metadata: `category` is a trimmed string of 1–80 characters, default `Khác`; `image_url` is nullable, max 2000 characters, accepts http(s) URLs without credentials or local `/images/...` or `/products/media/...` paths. `PATCH` can clear `image_url` with null. Migration `0003_product_presentation` preserves all existing products, prices and stock. The [frontend](../../../frontend/README.md) includes a demo collection seeder that uses the admin API and does not overwrite existing stock.

`stock` represents units available for new orders. Reserving an order subtracts its quantities immediately; committing keeps them consumed, while releasing restores them. The reservation and all its product lines are written in one database transaction. Internal reservation routes must not be exposed through the public gateway.

## Run tests locally

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m pytest backend/services/product/tests -q
```

Tests use an isolated in-memory SQLite database. The Compose setup runs the service against PostgreSQL.

## Inventory versions and uploads

Product responses include `stock_version`. Stock changes require `expected_stock_version` to prevent a stale admin form restoring reserved units. Admin multipart uploads use `POST /products/media`; validated/re-encoded images persist in `product_media`. Stock adjustments and product changes are audited. See [setup, API and verification](../../../docs/identity-and-operations.md); PostgreSQL contention checks: `python backend/testsupport/check_postgres_inventory.py`.
