import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest


def module(monkeypatch,tmp_path):
    spec=importlib.util.spec_from_file_location('secret_configuration',Path(__file__).resolve().parents[1]/'configure-secrets.py')
    target=importlib.util.module_from_spec(spec);spec.loader.exec_module(target)
    monkeypatch.setattr(target,'ROOT',tmp_path)
    (tmp_path/'.env.example').write_text('JWT_SECRET_KEY=replace-me\nGOOGLE_CLIENT_ID=public-client-id\n',encoding='utf-8')
    return target


def test_fresh_initialization_generates_secrets_preserves_other_settings_and_refuses_overwrite(tmp_path,monkeypatch):
    target=module(monkeypatch,tmp_path)
    monkeypatch.setattr('sys.argv',['configure-secrets','--init'])
    target.main()
    content=(tmp_path/'.env').read_text(encoding='utf-8')
    assert 'replace-me' not in content and 'GOOGLE_CLIENT_ID=public-client-id' in content
    assert all(name.upper()+'_DB_PASSWORD=' in content for name in target.NAMES)
    with pytest.raises(SystemExit):target.main()
    assert (tmp_path/'.env').read_text(encoding='utf-8')==content


def test_role_rotation_failure_rolls_back_completed_roles_and_keeps_original_env(tmp_path,monkeypatch):
    target=module(monkeypatch,tmp_path)
    original='JWT_SECRET_KEY=original-value\n'
    (tmp_path/'.env').write_text(original,encoding='utf-8')
    services={name+'-db':{'environment':{'POSTGRES_USER':name,'POSTGRES_DB':name+'_db','POSTGRES_PASSWORD':'old-'+name}} for name in target.NAMES}
    services['auth-service']={}
    executions=[]
    def command(args,**options):
        # New credentials must be safely written before any database mutation.
        assert (tmp_path/'.env.generated').exists()
        if args[0]=='config':return SimpleNamespace(stdout=json.dumps({'services':services}))
        if args[0]=='exec':
            executions.append((args,options['input']))
            if args[2]=='product-db':raise subprocess.CalledProcessError(1,['docker'])
        return SimpleNamespace(stdout='')
    monkeypatch.setattr(target,'command',command)
    monkeypatch.setattr('sys.argv',['configure-secrets','--rotate-existing'])
    with pytest.raises(SystemExit):target.main()
    assert (tmp_path/'.env').read_text(encoding='utf-8')==original
    assert len(executions)==3 and 'old-auth' in executions[-1][1]
