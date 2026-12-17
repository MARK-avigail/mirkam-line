"""Run the verified menu in a disposable private container for up to two hours."""
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.parse

NAME='mirkam-yemot-acceptance'
HOST='mirkam-line.159-195-86-97.sslip.io'
STAGE='ee454e1a246f188532d65fd2a532bd478543f824'
LISTENER='d7672956c3ba55dcdf46b8e5d7ec9e30c12eb934'
PATH='/api/yemot/line'

def require(condition,label):
    if not condition:raise ValueError(label)

def local(port,method,path,data=None):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=4)
    try:
        headers={'Content-Type':'application/x-www-form-urlencoded'} if data is not None else {}
        conn.request(method,path,urllib.parse.urlencode(data) if data is not None else None,headers)
        r=conn.getresponse()
        return r.status,r.getheader('Content-Type',''),r.read(1048576)
    finally:conn.close()

def inspect_caddy():
    # Read only. Never export site addresses, headers, secrets or raw configuration.
    try:
        code,_,payload=local(2019,'GET','/config/apps/http/servers/')
        require(code==200,'UNAVAILABLE')
        servers=json.loads(payload)
        def routes(rows):
            for row in rows:
                yield row
                for handler in row.get('handle',[]):
                    yield from routes(handler.get('routes',[]))
        matches=[]
        for server in servers.values():
            for row in routes(server.get('routes',[])):
                if any(HOST in m.get('host',[]) for m in row.get('match',[])):
                    matches.append(row)
        print('CADDY_HOST_MATCHES',len(matches))
        if len(matches)==1:
            existing=any(PATH in m.get('path',[]) for r in routes(matches) for m in r.get('match',[]))
            print('CADDY_EXACT_PATH_PRESENT' if existing else 'CADDY_NO_EXACT_PATH')
    except Exception:
        print('CADDY_LAYOUT_UNCONFIRMED')

def launch(run,image,archive,listener):
    # No production volumes, environment, Docker socket or public port.
    loader='umask 077; tar --no-same-owner -xf -; test -f scripts/yemot-line-http.mjs'
    boot='for i in $(seq 1 60); do if test -f /tmp/ready; then exec node scripts/private.mjs; fi; sleep 1; done; exit 1'
    cid=run('docker','run','-d','--rm','--name',NAME,'--pull=never','--read-only',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--memory=384m','--cpus=1',
        '--pids-limit=90','--no-healthcheck','--user','1000:1000','--tmpfs',
        '/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777','--workdir','/tmp',
        '--publish','127.0.0.1::3186','--entrypoint','/bin/sh',image,'-ec',boot).decode().strip()
    require(re.fullmatch('[0-9a-f]{64}',cid),'BAD_CONTAINER')
    try:
        run('docker','exec','-i',cid,'sh','-ec',loader,data=archive)
        run('docker','exec','-i',cid,'sh','-ec','umask 077; cat >scripts/private.mjs; touch /tmp/ready',data=listener)
        ready=run('docker','exec',cid,'sh','-ec','for i in $(seq 1 12); do if test -s /tmp/line-ready; then cat /tmp/line-ready; exit; fi; sleep 1; done; exit 1')
        code,pin,key=json.loads(ready)
        addr=run('docker','port',cid,'3186/tcp').decode().strip()
        require(re.fullmatch(r'127\.0\.0\.1:[0-9]{1,5}',addr),'PORT_NOT_PRIVATE')
        port=int(addr.split(':')[1])
        check(port,code,pin,key)
        return cid
    except BaseException:
        run('docker','rm','-f',cid)
        raise

def check(port,code,pin,key):
    form={'ApiCallId':'isolated-'+os.urandom(12).hex()}
    require(local(port,'GET','/')[0]==404,'UNEXPECTED_ROUTE')
    require(local(port,'POST',PATH,form)[0]==403,'UNEXPECTED_ACCESS')
    form['BridgeToken']=key
    def post():
        status,mime,raw=local(port,'POST',PATH,form)
        require(status==200 and mime=='text/plain; charset=utf-8','UNEXPECTED_RESPONSE')
        return raw.decode()
    try:
        out=post()
        for digit,expected in [(code,'הקוד האישי'),(pin,'כותבים עתירה'),('0','כותבים עתירה'),
                               ('3','שיחה חדשה'),('8','כותבים עתירה'),('7','go_to_folder=hangup')]:
            match=re.search(r'=(ML[a-f0-9]{20}),no,',out)
            require(match,'MISSING_PROMPT')
            form[match[1]]=digit
            out=post()
            require(expected in out,'WRONG_PROMPT')
    finally:
        form['hangup']='yes'
        post()

def blob(sha):
    return subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL)

def main():
    require(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line'),'WRONG_CONTEXT')
    stage={'__name__':'stage'}
    exec(compile(blob(STAGE),'stage','exec'),stage)
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=stage['containers']()
        run=stage['run']
        inspect_caddy()
        require(not run('docker','ps','-aq','--filter','name=^/'+NAME+'$').strip(),'PRIVATE_INSTANCE_ALREADY_EXISTS')
        data=stage['bundle']()
        target=stage['PRIVATE']/('line-test-'+stage['REV']+'.tar')
        require(not target.is_symlink() and target.read_bytes()==data,'BUNDLE_MISMATCH')
        cid=launch(run,before[0][1],data,blob(LISTENER))
        try:
            require(before==stage['containers'](),'SERVICE_STATE_CHANGED')
        except BaseException:
            run('docker','rm','-f',cid)
            raise
        print('PRIVATE_LISTENER_VERIFIED_2H')
        print('APP_FAX_HEALTHY_UNCHANGED')
        print('NO_PUBLIC_ROUTE_NO_YEMOT_CHANGE')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        label=str(exc)
        sys.exit(label if re.fullmatch('[A-Z_]{3,60}',label) else 'PRIVATE_START_INCOMPLETE')
