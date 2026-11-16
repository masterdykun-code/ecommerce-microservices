from uuid import uuid4

from testsupport.security import authorization
from conftest import CUSTOMER


def test_admin_can_reply_but_cannot_change_customer_rating(client, session_factory):
    customer = authorization(CUSTOMER)
    admin = authorization(uuid4(), "admin")
    created = client.post("/reviews", headers=customer, json={"product_id": 1, "rating": 2, "comment": "Gom bi sut."})
    assert created.status_code == 201, created.text
    review = created.json()
    endpoint = "/reviews/" + review["id"] + "/reply"
    assert client.put(endpoint, json={"comment": "Reply"}).status_code == 401
    assert client.put(endpoint, headers=customer, json={"comment": "Reply"}).status_code == 403
    reply = client.put(endpoint, headers=admin, json={"comment": "  Moc se kiem tra va ho tro ban.  "})
    assert reply.status_code == 200
    assert reply.json()["rating"] == 2 and reply.json()["comment"] == "Gom bi sut."
    assert reply.json()["reply_comment"] == "Moc se kiem tra va ho tro ban." and reply.json()["replied_at"]
    assert "reply_by" not in reply.json()
    assert client.patch("/reviews/" + review["id"], headers=admin, json={"rating": 5}).status_code == 404
    listing = client.get("/reviews/admin/list?rating=2&has_reply=true", headers=admin).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == review["id"]
    assert client.get("/reviews/admin/list", headers=customer).status_code == 403
    assert client.get("/reviews/admin/list").status_code == 401
    assert client.get("/reviews?product_id=1&rating=5").json() == []
    assert client.get("/reviews?product_id=1&rating=2").json()[0]["reply_comment"]
    assert client.put(endpoint, headers=admin, json={"comment": "  "}).status_code == 422
    assert client.delete(endpoint, headers=admin).json()["reply_comment"] is None
    assert client.put(endpoint, headers=admin, json={"comment": "New reply"}).status_code == 200
    changed = client.patch("/reviews/" + review["id"], headers=customer, json={"comment": "Updated by customer"})
    assert changed.json()["reply_comment"] is None and changed.json()["rating"] == 2
    assert client.get("/reviews/mine?product_id=1", headers=customer).json()["id"] == review["id"]
    assert client.get("/reviews/mine?product_id=1", headers=authorization(uuid4())).json() is None
