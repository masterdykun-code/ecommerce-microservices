"""Run service suites in independent processes; keep generated test files under .tools."""
import argparse
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--browser',action='store_true',help='Also build frontend and run the real-browser suite; npm dependencies/browser must be installed')
args=parser.parse_args()
suites=[('security','backend/shared/security/tests')]+[(name,f'backend/services/{name}/tests') for name in ('auth','product','cart','payment','review','order')]+[('gateway','gateway/tests'),('scripts','scripts/tests')]
if args.browser:
    npm='npm.cmd' if sys.platform=='win32' else 'npm'
    subprocess.run([npm,'test'],cwd=ROOT/'frontend',check=True)
    subprocess.run([npm,'run','build'],cwd=ROOT/'frontend',check=True)
    suites.append(('browser','frontend/tests/test_browser.py'))
for name,suite in suites:
    (ROOT/'.tools'/'test-runs').mkdir(parents=True,exist_ok=True)
    temporary=ROOT/'.tools'/'test-runs'/(name+'-'+uuid4().hex)
    print('Testing '+name,flush=True)
    subprocess.run([sys.executable,'-m','pytest',suite,'-q','--tb=short','--basetemp='+str(temporary),'-p','no:cacheprovider'],cwd=ROOT,check=True)
print('Requested test suites completed.')
