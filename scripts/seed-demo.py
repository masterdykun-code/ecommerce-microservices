"""Add the storefront collection through the public API; never reset existing stock."""
import argparse
import getpass
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8080')
    parser.add_argument('--email', required=True, help='Existing admin account; password is prompted')
    args = parser.parse_args()
    base = args.url.rstrip('/')

    def api(path, *, method='GET', body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        request = urllib.request.Request(base + path, method=method, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)

    try:
        login = api('/auth/login', method='POST', body={'email': args.email, 'password': getpass.getpass('Admin password: ')})
        token = login['access_token']
        if api('/auth/me', token=token)['role'] != 'admin':
            raise ValueError('This account is not an admin')
        existing = set()
        offset = 0
        while True:
            page = api(f'/products?offset={offset}&limit=100')
            existing.update(item['name'] for item in page)
            if len(page) < 100:
                break
            offset += 100
        catalog = Path(__file__).resolve().parents[1] / 'frontend/src/data/catalog.json'
        added = skipped = 0
        for item in json.loads(catalog.read_text(encoding='utf-8')):
            if item['name'] in existing:
                skipped += 1
                continue
            api('/products', method='POST', token=token, body={k: v for k, v in item.items() if k != 'id'})
            existing.add(item['name'])
            added += 1
        print(f'Added {added}; skipped {skipped} existing products. Existing prices and stock unchanged.')
    except (urllib.error.URLError, ValueError, KeyError) as error:
        print(f'Seeding stopped: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
