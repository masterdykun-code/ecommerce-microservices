# Cart Service

FastAPI service for customer shopping carts. It stores product IDs and quantities in its own PostgreSQL database and checks product existence and current stock through Product Service.

## Run with Docker Compose

From the repository root:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The API is available through `http://localhost:8080/cart`; Swagger is at `/docs/cart` and service health at `/health/cart`. Compose starts the Cart database and Product Service, applies migrations, then starts the gateway after the APIs are healthy. Direct port 8002 requires the local [debug override](../../../gateway/README.md).

## Endpoints

- `GET /cart` — list the signed-in customer's cart.
- `PUT /cart/items/{product_id}` with `{"quantity": 2}` — set an absolute quantity. Repeating the request is safe; quantity must be positive and no greater than the current catalog stock.
- `DELETE /cart/items/{product_id}` — remove an item; returns `404` if it is not in this customer's cart.
- `DELETE /cart` — clear this customer's cart.
- `GET /health` — checks Cart database connectivity.
- `GET /internal/carts/{customer_id}` — Order reads a verified customer's cart using `X-Internal-Token`.

Cart rows contain `customer_id`, `product_id`, and `quantity`; there is no cross-service foreign key. Cart does not reserve stock and does not own prices. Stock and prices can change after an item is added, so Order Service must fetch authoritative product data and reserve inventory again during checkout.

Public cart routes require `Authorization: Bearer <access_token>` from Auth. Cart validates JWT locally and takes the customer UUID from its signed subject; `X-User-ID` is ignored. The internal cart route requires the separate internal token. See [Auth](../auth/README.md) for configuration, login, and permissions.

## Run tests locally

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m pytest backend/services/cart/tests -q
```

Tests use an isolated in-memory SQLite database and a stub Product Service client.
