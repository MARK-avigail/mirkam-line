"""Prepare an offline acceptance bundle. Never modify the live checkout or call routes."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

REV='a99e3ee4f17f684338dc07b2c70de88bbf948043'
PRIVATE=Path('/opt/mirkam-private')
APP='mirkam-line'
FAX='mirkam-ictfax'
PROOF=b'ISOLATED_HTTP_LOGIN_ZERO_MENU_1_5_EXIT_OK'

class Stop(Exception):
    pass

def run(*cmd,data=None,timeout=20):
    result=subprocess.run(cmd,input=data,capture_output=True,timeout=timeout)
    if result.returncode:
        raise Stop('COMMAND_FAILED_'+cmd[0].upper())
    return result.stdout

def containers():
    result=[]
    for name in (APP,FAX):
        row=run('docker','inspect','--format','{{.Id}} {{.Image}} {{.State.Health.Status}} {{.State.StartedAt}}',name).decode().split()
        if len(row)!=4 or row[2]!='healthy':
            raise Stop('SERVICE_NOT_HEALTHY')
        result.append(row)
    return result

def bundle():
    data=run('git','--no-replace-objects','archive','--format=tar',REV,'--','package.json','src',
             'scripts/yemot-line-http.mjs','scripts/mirkam-tests/yemot-line.test.js')
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:') as archive:
        for item in archive:
            if not (item.isdir() or item.isfile()) or item.name.startswith('/') or '..' in item.name.split('/'):
                raise Stop('UNEXPECTED_ARCHIVE')
    return data

def verify(image,data):
    if not re.fullmatch(r'sha256:[a-f0-9]{64}',image):
        raise Stop('UNEXPECTED_IMAGE')
    output=run('docker','run','--rm','-i','--pull=never','--network','none','--read-only',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--memory=384m','--cpus=1',
        '--pids-limit=90','--no-healthcheck','--user','1000:1000','--tmpfs',
        '/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777','--workdir','/tmp',
        '--entrypoint','/bin/sh',image,'-ec',
        'tar --no-same-owner -xf -; node scripts/yemot-line-http.mjs && node scripts/mirkam-tests/yemot-line.test.js',
        data=data,timeout=60)
    if PROOF not in output.splitlines():
        raise Stop('HTTP_TEST_INCOMPLETE')

def save(folder,data):
    target=folder/('line-test-'+REV+'.tar')
    if not os.path.lexists(target):
        with tempfile.NamedTemporaryFile(dir=folder) as temp:
            os.fchmod(temp.fileno(),0o600)
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name,target)
    metadata=target.lstat()
    if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid!=os.geteuid()
            or metadata.st_mode & 0o077 or target.read_bytes()!=data):
        raise Stop('BUNDLE_CONFLICT_NO_OVERWRITE')
    print('PRIVATE_TEST_BUNDLE_VERIFIED',hashlib.sha256(data).hexdigest()[:12])

def inventory(folder):
    snapshots=[]
    for pattern in ['yemot-root-*.json','yemot-private-*/yemot-root-*.json']:
        for p in folder.glob(pattern):
            if p.parent.is_symlink() or p.is_symlink() or not p.is_file():continue
            m=p.stat()
            if m.st_uid==os.geteuid() and not m.st_mode & 0o077 and m.st_size<3000000:
                snapshots.append(p)
    if not snapshots:
        print('NO_PRIVATE_SNAPSHOT')
        return
    root=json.loads(max(snapshots,key=lambda p:p.stat().st_mtime_ns).read_bytes())
    settings=root['extIni']
    if settings.get('type')!='menu':
        print('ROOT_REVIEW_REQUIRED')
        return
    # Only known setting names, never values or arbitrary keys.
    extra=set(settings)-{'type'}
    known=extra & {'title','digits','timeout','attempts','timeout_goto','say_menu_voice','menu_template',
                   'go_to_folder','password','api_link','language','playfile_end_goto','check_did_and_go_to_folder'}
    print('SNAPSHOT_MENU',len(root['directories']),'KNOWN',','.join(sorted(known)) or 'NONE','OTHER',len(extra-known))

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):
        raise Stop('WRONG_CONTEXT')
    m=PRIVATE.lstat()
    if not stat.S_ISDIR(m.st_mode) or m.st_uid!=0 or m.st_mode & 0o022:
        raise Stop('CHECK_PRIVATE_DIRECTORY')
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        inventory(PRIVATE)
        for name in ('nginx','caddy','apache2'):
            if subprocess.run(['systemctl','is-active','--quiet',name],capture_output=True).returncode==0:
                print('ACTIVE_WEB_SERVICE',name)
        before=containers()
        data=bundle()
        verify(before[0][1],data)
        if before!=containers():
            raise Stop('SERVICE_STATE_CHANGED')
        save(PRIVATE,data)
        print(PROOF.decode())
        print('APP_FAX_HEALTHY_UNCHANGED')
        print('OFFLINE_ONLY_NO_ROUTING')

if __name__=='__main__':
    try:main()
    except Stop as error:sys.exit(str(error))
    except Exception:sys.exit('STAGE_INCOMPLETE')
