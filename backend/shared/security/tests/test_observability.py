import json
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.testclient import TestClient
from commerce_security.observability import instrument, request_headers


def make_app():
    app=FastAPI()
    @app.get('/items/{item_id}')
    def item(item_id:int):return request_headers()
    @app.get('/broken')
    def broken():raise RuntimeError('secret-must-not-be-returned')
    instrument(app,'test')
    return app


def test_metrics_use_route_templates_not_ids_queries_or_secrets():
    with TestClient(make_app(),raise_server_exceptions=False) as client:
        for value in range(12):
            response=client.get(f'/items/{value}?password=hidden-value',headers={'X-Request-ID':'trace-safe'})
            assert response.json()['X-Request-ID']=='trace-safe'
            assert response.headers['x-request-id']=='trace-safe'
        failed=client.get('/broken',headers={'X-Request-ID':'trace-failure'})
        assert failed.status_code==500 and failed.headers['x-request-id']=='trace-failure'
        assert 'secret' not in failed.text
        for value in range(4):assert client.get('/not-found-'+str(value)).status_code==404
        body=client.get('/metrics').text
        assert 'route="/items/{item_id}"' in body and 'route="__unmatched__"' in body
        assert 'hidden-value' not in body and 'trace-safe' not in body and '/items/11' not in body
        assert 'status="500"' in body and 'commerce_http_request_duration_seconds_bucket' in body
        assert 'commerce_http_inflight{service="test"} 0.0' in body


def test_request_context_is_isolated_across_concurrent_requests():
    with TestClient(make_app()) as client:
        def call(index):
            expected=f'parallel-{index}'
            assert client.get('/items/1',headers={'X-Request-ID':expected}).json()['X-Request-ID']==expected
        with ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(call,range(30)))
    assert request_headers()=={}
