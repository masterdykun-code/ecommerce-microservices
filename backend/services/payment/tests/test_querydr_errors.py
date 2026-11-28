"""Provider responses are not financial evidence unless signed and bound to the order."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from app import vnpay
from test_vnpay import gateway, SECRET

# Independent protocol field order, including optional promotion fields.
FIELDS=("vnp_ResponseId", "vnp_Command", "vnp_ResponseCode", "vnp_Message", "vnp_TmnCode",
        "vnp_TxnRef", "vnp_Amount", "vnp_BankCode", "vnp_PayDate", "vnp_TransactionNo",
        "vnp_TransactionType", "vnp_TransactionStatus", "vnp_OrderInfo", "vnp_PromotionCode", "vnp_PromotionAmount")


def signed(body):
    data="|".join("" if body.get(field) is None else str(body[field]) for field in FIELDS)
    return {**body,"vnp_SecureHash":hmac.new(SECRET.encode(),data.encode(),hashlib.sha512).hexdigest()}


@pytest.fixture
def record():
    return SimpleNamespace(id=uuid4(),created_at=datetime(2026,11,28,13,1,15,tzinfo=timezone.utc),
                           client_ip="127.0.0.1",provider_transaction_id="15752425")


@pytest.fixture
def response_body(record):
    return {"vnp_ResponseId":"test-response", "vnp_Command":"querydr", "vnp_ResponseCode":"00",
            "vnp_Message":"Success", "vnp_TmnCode":"TESTSHOP", "vnp_TxnRef":record.id.hex,
            "vnp_Amount":"69000000", "vnp_BankCode":"NCB", "vnp_PayDate":"20261128200145",
            "vnp_TransactionNo":"15752425", "vnp_TransactionType":"01", "vnp_TransactionStatus":"00",
            "vnp_OrderInfo":"Thanh toan don hang", "vnp_PromotionCode":None, "vnp_PromotionAmount":None}


def transport(monkeypatch,body,status=200):
    requests=[]
    class FakeClient:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,json):
            requests.append(json.copy())
            return httpx.Response(status,json=body,request=httpx.Request("POST",url))
    monkeypatch.setattr(vnpay.httpx,"Client",FakeClient)
    return requests


@pytest.mark.parametrize("code", ["02","03","91","94","97","99"])
def test_unsigned_provider_rejection_is_diagnostic_only(monkeypatch,gateway,record,code):
    # The real sandbox failure was exactly HTTP 200 + these two fields for code 99.
    transport(monkeypatch,{"vnp_ResponseCode":code,"vnp_Message":"Unexpected error"})
    with pytest.raises(vnpay.QueryError) as failure:vnpay.query_transaction(record)
    assert failure.value.diagnostic=="QUERY_PROVIDER_"+code
    assert failure.value.status_code==(429 if code=="94" else 503)
    if code=="94":assert failure.value.headers["Retry-After"]=="300"


def test_optional_reference_and_null_fields_follow_querydr_protocol(monkeypatch,gateway,record,response_body):
    calls=transport(monkeypatch,signed(response_body))
    assert vnpay.query_transaction(record)["vnp_TransactionStatus"]=="00"
    request=calls[0]
    assert request["vnp_TransactionNo"]=="15752425"
    assert request["vnp_TransactionDate"]=="20261128200115"
    fields=("vnp_RequestId","vnp_Version","vnp_Command","vnp_TmnCode","vnp_TxnRef",
            "vnp_TransactionDate","vnp_CreateDate","vnp_IpAddr","vnp_OrderInfo")
    checksum=hmac.new(SECRET.encode(),"|".join(request[field] for field in fields).encode(),hashlib.sha512).hexdigest()
    assert request["vnp_SecureHash"]==checksum


@pytest.mark.parametrize("tamper", ["unsigned", "amount", "status"])
def test_query_success_needs_signature_covering_financial_data(monkeypatch,gateway,record,response_body,tamper):
    result=signed(response_body)
    if tamper=="unsigned":result.pop("vnp_SecureHash")
    elif tamper=="amount":result["vnp_Amount"]="1"
    else:result["vnp_TransactionStatus"]="02"
    transport(monkeypatch,result)
    with pytest.raises(vnpay.QueryError) as failure:vnpay.query_transaction(record)
    assert failure.value.diagnostic=="QUERY_INVALID_SIGNATURE"


@pytest.mark.parametrize("body,status,diagnostic", [([],200,"QUERY_INVALID_RESPONSE"),
    ({"vnp_ResponseCode":"unexpected"},200,"QUERY_INVALID_RESPONSE"), ({},503,"QUERY_HTTP_ERROR")])
def test_bad_response_is_not_a_payment_failure(monkeypatch,gateway,record,body,status,diagnostic):
    transport(monkeypatch,body,status)
    with pytest.raises(vnpay.QueryError) as failure:vnpay.query_transaction(record)
    assert failure.value.diagnostic==diagnostic and failure.value.status_code==503


def test_same_transaction_has_five_minute_cooldown():
    now=datetime.now(timezone.utc)
    record=SimpleNamespace(last_queried_at=now-timedelta(seconds=240))
    assert vnpay.query_retry_after(record,now)==60
    assert vnpay.query_retry_after(record,now+timedelta(seconds=60))==0


@pytest.mark.parametrize("error,diagnostic", [(httpx.ReadTimeout,"QUERY_TIMEOUT"),(httpx.ConnectError,"QUERY_HTTP_ERROR")])
def test_network_error_is_reported_without_exposing_credentials(monkeypatch,gateway,record,error,diagnostic):
    class UnavailableClient:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,*args,**kwargs):raise error("sensitive provider response must stay private")
    monkeypatch.setattr(vnpay.httpx,"Client",UnavailableClient)
    with pytest.raises(vnpay.QueryError) as failure:vnpay.query_transaction(record)
    assert failure.value.diagnostic==diagnostic
    assert "sensitive" not in failure.value.detail and SECRET not in failure.value.detail


@pytest.mark.parametrize("changes", [{"vnp_Command":"refund"},{"vnp_TransactionType":"02"}])
def test_signed_refund_response_cannot_be_used_as_a_purchase_result(monkeypatch,gateway,record,response_body,changes):
    transport(monkeypatch,signed({**response_body,**changes}))
    with pytest.raises(vnpay.QueryError) as failure:vnpay.query_transaction(record)
    assert failure.value.diagnostic=="QUERY_UNEXPECTED_RESPONSE"
