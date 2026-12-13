import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


def cloud_configuration():
    names = ('auth','product','cart','order','payment','review')
    services = {name+'-service':{'restart':'unless-stopped','mem_limit':536870912,'cpus':1,'environment':{}} for name in names}
    services.update({name+'-db':{'restart':'unless-stopped','environment':{'POSTGRES_PASSWORD':'private-test-password-long-enough'}} for name in names})
    services['gateway'] = {'restart':'unless-stopped','mem_limit':268435456,'cpus':1}
    services['order-worker'] = {'restart':'unless-stopped','mem_limit':536870912,'cpus':1}
    services['notification-worker'] = {'restart':'unless-stopped','mem_limit':201326592,'cpus':0.5,'environment':{'ORDER_EMAIL_ENABLED':'false'}}
    services['order-service']['environment']['REQUIRE_ACCOUNT_PHONE'] = 'true'
    for name in ('order-service','order-worker','payment-service'):
        services[name].setdefault('environment', {})['PAYMENT_PROVIDER'] = 'vnpay_sandbox'
    services['payment-service']['environment'].update(VNPAY_TMN_CODE='TESTSHOP', VNPAY_HASH_SECRET='test-key-only', VNPAY_RETURN_URL='https://example.com/thanh-toan/ket-qua')
    services['payment-ipn'] = {**services['payment-service'], 'environment': dict(services['payment-service']['environment'])}
    services['auth-service']['environment'] = {
        'AUTH_COOKIE_SECURE':'true', 'SMTP_HOST':'smtp.example.com', 'SMTP_FROM':'shop@example.com',
        'SMTP_STARTTLS':'true', 'SMTP_SSL':'false', 'EMAIL_VERIFICATION_REQUIRED':'true', 'GOOGLE_CLIENT_ID':'public-client-id'}
    return {'services':services,'networks':{name+'_db':{'internal':True} for name in names}}


@pytest.mark.parametrize('invalid', [None,'account-phone-disabled','smtp-without-tls','mock-payment','missing-vnpay-secret','http-return'])
def test_public_email_phone_flow_requires_secure_smtp_and_account_match_but_no_sms_credentials(invalid, monkeypatch, capsys):
    config = cloud_configuration()
    if invalid == 'account-phone-disabled':
        config['services']['order-service']['environment']['REQUIRE_ACCOUNT_PHONE'] = 'false'
    if invalid == 'smtp-without-tls':
        config['services']['auth-service']['environment']['SMTP_STARTTLS'] = 'false'
    if invalid == 'mock-payment':config['services']['payment-service']['environment']['PAYMENT_PROVIDER']='mock'
    if invalid == 'missing-vnpay-secret':config['services']['payment-service']['environment']['VNPAY_HASH_SECRET']=''
    if invalid == 'http-return':config['services']['payment-service']['environment']['VNPAY_RETURN_URL']='http://localhost:8080/thanh-toan/ket-qua'
    monkeypatch.setattr('sys.argv',['preflight','--cloud'])
    monkeypatch.setattr('subprocess.run',lambda *args,**kwargs:SimpleNamespace(stdout=json.dumps(config)))
    script = Path(__file__).resolve().parents[1]/'preflight.py'
    if invalid:
        with pytest.raises(SystemExit) as failure:runpy.run_path(str(script),run_name='__main__')
        assert failure.value.code == 1
    else:
        runpy.run_path(str(script),run_name='__main__')
        assert 'Configuration checks passed' in capsys.readouterr().out


@pytest.mark.parametrize("changes", [
    {"VNPAY_PAYMENT_URL": "https://sandbox.vnpaytest.vn.evil.example/paymentv2/vpcpay.html"},
    {"VNPAY_QUERY_URL": "http://sandbox.vnpayment.vn/merchant_webapi/api/transaction"},
    {"VNPAY_LEGACY_PAYMENT_URL": "https://evil.example/paymentv2/vpcpay.html"},
    {"VNPAY_LEGACY_TMN_CODE": "OLDTEST"},
    {"VNPAY_LEGACY_TMN_CODE": "TESTSHOP", "VNPAY_LEGACY_HASH_SECRET": "previous-test-key"},
])
def test_release_rejects_bad_endpoints_and_incomplete_merchant_rotation(changes, monkeypatch):
    config = cloud_configuration()
    config["services"]["payment-service"]["environment"].update(changes)
    monkeypatch.setattr('sys.argv', ['preflight', '--cloud'])
    monkeypatch.setattr('subprocess.run', lambda *a, **kw: SimpleNamespace(stdout=json.dumps(config)))
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(Path(__file__).resolve().parents[1] / 'preflight.py'), run_name='__main__')
    assert error.value.code == 1
