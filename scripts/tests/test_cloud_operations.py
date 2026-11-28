import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

SCRIPTS=Path(__file__).resolve().parents[1]


def module(name):
    spec=importlib.util.spec_from_file_location(name.replace('-','_'),SCRIPTS/(name+'.py'))
    target=importlib.util.module_from_spec(spec);spec.loader.exec_module(target)
    return target


@pytest.mark.parametrize('tag,prefix', [
    ('latest','ghcr.io/owner/repo'), ('a'*40,'http://example.com/repo'),
    ('a'*40,'ghcr.io/owner/repo;touch'), ('a'*40,'ghcr.io/../repo')])
def test_release_rejects_noncommit_tags_and_unsafe_repositories(tag,prefix):
    with pytest.raises(ValueError):module('release').validate(tag,prefix)


def test_backup_and_deployment_lock_excludes_concurrent_operations_and_releases_after_error(tmp_path):
    target=module('release')
    with pytest.raises(RuntimeError):
        with target.locked(tmp_path):
            with pytest.raises(FileExistsError):
                with target.locked(tmp_path):pass
            raise RuntimeError('injected failure')
    assert not (tmp_path/'operations.lock').exists()
    with target.locked(tmp_path):pass


@pytest.mark.parametrize('value',['https://bucket','s3://bucket/prefix/../other','s3://bucket/prefix --delete','s3://bucket/prefix?token=x'])
def test_offsite_destination_rejects_wrong_scheme_and_arguments(value):
    with pytest.raises(ValueError):module('backup-offsite').destination(value)


def test_offsite_upload_accepts_only_complete_snapshot_and_never_env(tmp_path):
    target=module('backup-offsite')
    directory=tmp_path/'snapshot';directory.mkdir()
    for name in target.EXPECTED:(directory/name).write_text('snapshot data')
    command=target.upload_arguments(directory,'s3://course-backups/shop')
    assert command[:3]==['aws','s3','cp'] and command[4]=='s3://course-backups/shop/snapshot/'
    assert '--sse' in command and '--delete' not in command
    (directory/'.env').write_text('PRIVATE=secret')
    with pytest.raises(ValueError):target.upload_arguments(directory,'s3://course-backups/shop')


@pytest.mark.parametrize('name',['ecommerce-microservices','commerce-lab-default','commerce-lab-123456789abc --all'])
def test_fault_injection_refuses_main_project_and_arbitrary_names(name):
    with pytest.raises(ValueError):module('cloud-demo').ensure_lab(name)


def release_fixture(tmp_path,monkeypatch,failure=None):
    target=module('release');monkeypatch.setattr(target,'ROOT',tmp_path);monkeypatch.setattr(target,'IS_WINDOWS',False)
    (tmp_path/'.env').write_text('private config')
    (tmp_path/'.env.release').write_text('old release vars')
    events=[]
    def command(arguments):
        events.append(arguments)
        if failure=='smoke' and 'scripts/check-stack.py' in arguments:raise RuntimeError('smoke failed')
    def compose(arguments,pinned=True):
        events.append(arguments)
        if failure=='migration' and 'alembic' in arguments:raise RuntimeError('migration failed')
        if failure=='pull' and arguments[0]=='pull':raise RuntimeError('registry unavailable')
    def run(arguments,**options):
        events.append(arguments)
        if 'config' in arguments:
            return SimpleNamespace(stdout=json.dumps({'services':{'edge':{'environment':{'DOMAIN':'shop.example.com'}},'prometheus':{'ports':[{'published':'9090'}]},'grafana':{'ports':[{'published':'3000'}]}}}))
        if arguments[:3]==['docker','image','inspect']:
            repo=arguments[3].rsplit(':',1)[0]
            return SimpleNamespace(stdout=json.dumps([repo+'@sha256:'+'b'*64]))
        return SimpleNamespace(stdout='')
    monkeypatch.setattr(target,'command',command);monkeypatch.setattr(target,'compose',compose);monkeypatch.setattr(target.subprocess,'run',run)
    monkeypatch.setattr('sys.argv',['release','deploy','--tag','a'*40,'--prefix','ghcr.io/owner/repo'])
    return target,events


def test_release_verifies_snapshot_before_migration_and_records_digest_pins(tmp_path,monkeypatch):
    target,events=release_fixture(tmp_path,monkeypatch)
    target.main()
    backup=next(i for i,a in enumerate(events) if 'scripts/backups.py' in a and 'backup' in a)
    verify=next(i for i,a in enumerate(events) if 'scripts/backups.py' in a and 'verify' in a)
    migrate=next(i for i,a in enumerate(events) if 'alembic' in a)
    stop=next(i for i,a in enumerate(events) if a[:3]==['stop','--timeout','30'])
    databases=next(i for i,a in enumerate(events) if a[:3]==['up','-d','--wait'])
    assert stop < databases < backup < verify < migrate
    assert '--leave-stopped' in events[backup]
    migrations=[a for a in events if 'alembic' in a]
    assert len(migrations)==6 and all(a[-2:]==['upgrade','head'] for a in migrations)
    state=json.loads((tmp_path/'.deploy/release-state.json').read_text())
    assert all('@sha256:' in entry['image'] for entry in state['current']['images'].values())
    assert state['current']['images']['order-worker']==state['current']['images']['order-service']
    assert not (tmp_path/'.deploy/operations.lock').exists()


@pytest.mark.parametrize('failure',['migration','smoke'])
def test_failed_release_keeps_writers_stopped_and_never_downgrades_or_changes_state(tmp_path,monkeypatch,failure):
    target,events=release_fixture(tmp_path,monkeypatch,failure)
    with pytest.raises(RuntimeError):target.main()
    assert any(a[:3]==['stop','--timeout','30'] for a in events)
    assert not any('downgrade' in a for a in events)
    assert not (tmp_path/'.deploy/release-state.json').exists()
    assert 'RELEASE_TAG=' in (tmp_path/'.env.release').read_text()


def test_registry_failure_keeps_old_release_and_does_not_stop_existing_app(tmp_path,monkeypatch):
    target,events=release_fixture(tmp_path,monkeypatch,'pull')
    with pytest.raises(RuntimeError):target.main()
    assert (tmp_path/'.env.release').read_text()=='old release vars'
    assert not any(a[0]=='stop' for a in events)


def test_rollback_requires_explicit_schema_compatibility_before_touching_images(tmp_path,monkeypatch):
    target,events=release_fixture(tmp_path,monkeypatch)
    monkeypatch.setattr('sys.argv',['release','rollback'])
    with pytest.raises(SystemExit):target.main()
    assert not events
    assert (tmp_path/'.env.release').read_text()=='old release vars'


def test_smoke_rejects_http_200_product_with_invalid_business_data(monkeypatch):
    target=module('check-stack')
    def read(url):
        return ({'status':'ok'}, {}) if '/health/' in url else ([{'stock':-1,'price':'20'}],{'X-Request-ID':'test'})
    monkeypatch.setattr(target,'read',read)
    with pytest.raises(AssertionError):target.check('http://example.com')
