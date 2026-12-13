import json
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from app.models import Review, ReviewPhoto
from conftest import OTHER
from testsupport.security import authorization


def picture(color="green", fmt="PNG", size=(80, 60)):
    data = BytesIO()
    image = Image.new("RGB", size, color)
    image.save(data, format=fmt)
    return ("images", ("example.png", data.getvalue(), "image/png"))


def post(client, headers, files, **extra):
    payload = {"product_id": 1, "rating": 5, **extra}
    return client.post(
        "/reviews/with-images", data={"payload": json.dumps(payload)}, headers=headers, files=files
    )


def test_edit_photos_preserves_ownership_and_deletes_removed_images(
    client, headers, session_factory
):
    response = post(client, headers, [picture(), picture("blue", "JPEG")])
    assert response.status_code == 201, response.text
    row = response.json()
    path = "/reviews/" + row["id"]
    first, second = row["image_ids"]
    public = client.get(path + "/images/" + first)
    assert public.headers["content-type"] == "image/webp"
    assert Image.open(BytesIO(public.content)).size == (80, 60)
    assert client.get("/reviews?product_id=1").json() == [row]
    assert client.get(f"/reviews/{uuid4()}/images/{first}").status_code == 404
    assert client.patch(path, headers=headers, json={"rating": 4}).json()["image_ids"] == [
        first,
        second,
    ]
    assert (
        client.patch(path, headers=headers, json={"keep_image_ids": [str(uuid4())]}).status_code
        == 422
    )
    payload = {"keep_image_ids": [second]}
    assert (
        client.patch(
            path + "/with-images",
            headers=authorization(OTHER),
            data={"payload": json.dumps(payload)},
            files=[picture()],
        ).status_code
        == 404
    )
    admin = authorization(uuid4(), "admin")
    assert client.put(path + "/reply", headers=admin, json={"comment": "Thanks"}).status_code == 200
    updated = client.patch(
        path + "/with-images",
        headers=headers,
        data={"payload": json.dumps(payload)},
        files=[picture("red", "WEBP")],
    ).json()
    kept, new = updated["image_ids"]
    assert kept == second and new != first and updated["reply_comment"] is None
    assert client.get(path + "/images/" + first).status_code == 404
    assert client.get("/reviews/admin/list", headers=admin).json()["items"] == [updated]
    assert client.patch(path, headers=headers, json={"keep_image_ids": [new]}).json()[
        "image_ids"
    ] == [new]
    assert client.delete(path, headers=admin).status_code == 204
    assert client.get(path + "/images/" + new).status_code == 404
    with session_factory() as db:
        assert db.query(ReviewPhoto).count() == 0


@pytest.mark.parametrize(
    "files,status",
    [
        ([picture(), ("images", ("fake.jpg", b"no image", "image/jpeg"))], 422),
        ([picture(size=(4097, 1))], 422),
        ([picture()] * 4, 422),
        ([("images", ("big.jpg", b"x" * (5 * 1024 * 1024 + 1), "image/jpeg"))], 413),
    ],
)
def test_rejects_bad_upload_without_partial_review(client, headers, session_factory, files, status):
    assert post(client, headers, files).status_code == status
    with session_factory() as db:
        assert db.query(Review).count() == db.query(ReviewPhoto).count() == 0


def test_upload_requires_purchase_and_cannot_spoof_name(client, headers, backend):
    assert post(client, headers, [picture()], customer_name="Admin").status_code == 422
    assert post(client, {}, [picture()]).status_code == 401
    backend.mode = "not_paid"
    assert post(client, headers, [picture()]).status_code == 403


def test_batch_names_include_old_reviews_and_fall_back_if_auth_offline(
    client, headers, monkeypatch
):
    old = post(client, headers, [picture()]).json()
    second = post(client, authorization(OTHER), [picture()]).json()
    monkeypatch.setenv("AUTH_SERVICE_URL", "http://auth.test")
    calls = []

    def names(url, json, headers, timeout):
        calls.append(url)
        assert set(json) == {old["customer_id"], second["customer_id"]}
        assert headers["X-Internal-Token"] == "test-internal-token"
        return httpx.Response(
            200, json={old["customer_id"]: "Nguyễn Minh An"}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", names)
    rows = client.get("/reviews?product_id=1").json()
    assert calls == ["http://auth.test/internal/auth/review-names"]
    assert {row["customer_name"] for row in rows} == {"Nguyễn Minh An", None}

    def offline(*args, **kwargs):
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(httpx, "post", offline)
    assert client.get("/reviews/" + old["id"]).json() == old
