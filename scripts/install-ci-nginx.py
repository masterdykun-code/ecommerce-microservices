"""Install the pinned native Linux nginx used by the browser/HTTP CI fixtures."""
import argparse,hashlib,io,os,subprocess,tarfile,tempfile,urllib.request
from pathlib import Path
URL = 'https://nginx.org/download/nginx-1.30.0.tar.gz'
SHA256 = '058188c64bf22baecaa72b809a6318a4f9ba623889c554feab03f7cb853ab31b'

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--prefix',required=True);args=parser.parse_args()
    if os.name=='nt':raise SystemExit('Use the existing Windows nginx; this installer targets Linux CI.')
    prefix=Path(args.prefix).resolve()
    data=urllib.request.urlopen(URL,timeout=60).read()
    if hashlib.sha256(data).hexdigest()!=SHA256:raise SystemExit('nginx source checksum mismatch')
    with tempfile.TemporaryDirectory() as temporary:
        with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:archive.extractall(temporary,filter='data')
        source=next(Path(temporary).iterdir())
        subprocess.run(['./configure','--prefix='+str(prefix),'--with-http_stub_status_module','--with-http_realip_module','--with-http_sub_module'],cwd=source,check=True)
        subprocess.run(['make','-j2'],cwd=source,check=True)
        subprocess.run(['make','install'],cwd=source,check=True)
        smoke=Path(temporary)/'module-check.conf'
        smoke.write_text("events {}\nhttp { set_real_ip_from 127.0.0.1; real_ip_header X-Forwarded-For; server { listen 127.0.0.1:18080; sub_filter old new; } }\n",encoding='utf-8')
        subprocess.run([str(prefix/'sbin/nginx'),'-t','-c',str(smoke)],check=True)
    print(prefix/'sbin/nginx')
if __name__=='__main__':main()
