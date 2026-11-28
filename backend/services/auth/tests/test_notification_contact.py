from uuid import uuid4
import pytest
from app.models import User


@pytest.mark.parametrize("verified",[False,True])
def test_internal_recipient_projection_is_minimal_and_verified(client,credentials,session_factory,verified):
    response=client.post("/auth/register",json=credentials)
    assert response.status_code==201
    from uuid import UUID
    user_id=UUID(response.json()["id"])
    with session_factory() as db:
        db.get(User,user_id).is_email_verified=verified;db.commit()
    result=client.get("/internal/auth/notification-contact",params={"customer_id":str(user_id)},headers={"X-Internal-Token":"test-internal-token"})
    assert result.status_code==200
    assert result.json()=={"customer_id":str(user_id),"email":credentials["email"],"eligible":verified}


def test_notification_contact_requires_internal_token_and_valid_customer(client):
    path="/internal/auth/notification-contact"
    assert client.get(path,params={"customer_id":str(uuid4())}).status_code==401
    assert client.get(path,params={"customer_id":str(uuid4())},headers={"X-Role":"admin"}).status_code==401
    assert client.get(path,params={"customer_id":"invalid"},headers={"X-Internal-Token":"test-internal-token"}).status_code==422
    assert client.get(path,params={"customer_id":str(uuid4())},headers={"X-Internal-Token":"test-internal-token"}).status_code==404
