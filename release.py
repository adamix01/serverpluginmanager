import os,sys,subprocess,base64,shutil,tempfile
from pathlib import Path
sys.path.insert(0,'app')
import updates as u, publisher as p
repo='adamix01/serverpluginmanager'
assert os.environ['GITHUB_REPOSITORY']==repo and os.environ['GITHUB_REF']=='refs/heads/main'
secret=os.environ.pop('SPM_SIGNING_KEY','')
exe,=Path('dist').glob('*.exe')
info=u.inspect_exe(exe)
assert info[0]==u.VERSION
old=u.latest(repo)
if u.number(u.VERSION)<=u.number(old['version']):
    sys.exit('Refusing downgrade') if u.number(u.VERSION)<u.number(old['version']) else sys.exit(0)
if not secret:sys.exit('Configure SPM_SIGNING_KEY in Actions Secrets')
key=p.Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret,validate=True))
m=p.sign(repo,info,key)
u.verify(m,repo,old['key'])
with tempfile.TemporaryDirectory() as d:
    binary=Path(d)/u.ASSET
    manifest=Path(d)/u.MANIFEST
    shutil.copyfile(exe,binary)
    u.verify_file(binary,m)
    u.write_json(manifest,m)
    subprocess.run(['gh','release','create','v'+u.VERSION,str(binary),str(manifest),'--repo',repo,'--target',os.environ['GITHUB_SHA'],'--latest','--title','Windows '+u.VERSION,'--notes','ServerPlugin Manager dla Windows x64'],check=True)
