"""One temporary POST matcher. No edits to Caddyfile, Yemot, fax or live application."""
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import urllib.parse

PRIVATE='3a70b07a7a6095ecd7116ac2ab75f43512490570'
HOST='mirkam-line.159-195-86-97.sslip.io'
PATH='/api/yemot/line'
BASE='/config/apps/http/servers/'
ADMIN=2019

class Stop(Exception): pass

def require(ok,label):
    if not ok:raise Stop(label)

def admin(method,path,value=None,etag=None):
    conn=http.client.HTTPConnection('127.0.0.1',ADMIN,timeout=10)
    try:
        headers={'Content-Type':'application/json','Cache-Control':'no-cache'}
        if etag:headers['If-Match']=etag
        conn.request(method,path,None if value is None else json.dumps(value).encode(),headers)
        response=conn.getresponse()
        raw=response.read(4000000)
        require(response.status==200,'CADDY_'+method+'_'+str(response.status))
        return json.loads(raw) if raw else None,response.getheader('ETag')
    finally:conn.close()

def find_routes():
    servers,_=admin('GET',BASE)
    paths=[]
    for name,server in servers.items():
        if not re.fullmatch('[A-Za-z0-9_-]+',name):continue
        if not any(x.endswith(':443') for x in server.get('listen',[])):continue
        for rule in server.get('routes',[]):
            if any(HOST in m.get('host',[]) for m in rule.get('match',[])):
                paths.append(BASE+name+'/routes')
    require(len(paths)==1,'CADDY_HOST_REVIEW')
    return paths[0]

def menu_proxy(port):
    # Scope failure handling to this one isolated route. Keep 4xx authorization failures.
    end=[{'handle':[{'handler':'static_response','status_code':200,
         'headers':{'Content-Type':['text/plain; charset=utf-8'],'Cache-Control':['no-store']},
         'body':'go_to_folder=hangup'}]}]
    proxy={'handler':'reverse_proxy','upstreams':[{'dial':'127.0.0.1:'+str(port)}],
           'transport':{'protocol':'http','dial_timeout':'1s','response_header_timeout':'3s'},
           'handle_response':[{'match':{'status_code':[5]},'routes':end}]}
    return {'handler':'subroute','routes':[{'handle':[proxy]}],'errors':{'routes':end}}

def temporary(port,test,*,accept_provider=False):
    path=find_routes()
    original,tag=admin('GET',path)
    require(isinstance(original,list) and original and all(isinstance(r,dict) for r in original),
            'CADDY_ROUTES_REVIEW')
    require(not any(str(r.get('@id','')).startswith('ml-test-') for r in original),
            'PREVIOUS_TEST_ROUTE_REVIEW')
    require(PATH not in json.dumps(original),'EXISTING_ROUTE_REVIEW')
    proof=secrets.token_hex(24)
    uid='ml-test-'+secrets.token_hex(12)
    route={'@id':uid,'match':[{'host':[HOST],'method':['POST'],'path':[PATH],
           'header':{'X-Mirkam-Test':[proof]}}],
           'handle':[menu_proxy(port)],
           'terminal':True}
    if accept_provider:
        # Only the isolated listener, which validates the separate POST body token.
        del route['match'][0]['header']
        proof=None
    if not tag:
        # Older Caddy has no conditional writes. Re-read immediately before
        # insert and refuse any observed drift. This is not an atomic lock.
        require(find_routes()==path,'CADDY_HOST_CHANGED')
        fresh,tag=admin('GET',path)
        require(fresh==original,'CADDY_ROUTES_CHANGED')
        print('CADDY_RECHECKED_INSERT_ONLY',flush=True)
    try:
        # Caddy PUT on an array inserts; never PATCH the full collection.
        admin('PUT',path+'/0',route,tag)
        current,_=admin('GET',path)
        require(current==[route]+original,'CADDY_VERIFY_FAILED')
        test(proof)
    finally:
        # Delete only this specific test route. Never restore an old config over another change.
        try:
            current,etag=admin('GET',path)
            owned=[r for r in current if r.get('@id')==uid]
            if owned:
                require(owned==[route] and (not tag or etag),'CLEANUP_REVIEW')
                # Look up the immutable random id, never delete by array index.
                require(admin('GET','/id/'+uid)[0]==route,'CLEANUP_REVIEW')
                admin('DELETE','/id/'+uid,etag=etag)
            restored,_=admin('GET',path)
            require(not any(r.get('@id')==uid for r in restored),'CLEANUP_REVIEW')
        except Exception:
            print('CHECK_CADDY_ROUTE',uid,flush=True)
            raise Stop('CLEANUP_UNCONFIRMED') from None
        require(restored==original,'CADDY_OTHER_CHANGES')
        print('CADDY_ROUTES_UNCHANGED_AFTER_TEST')

def https(method,path,proof=None,data=None):
    conn=http.client.HTTPSConnection(HOST,443,timeout=8)
    try:
        headers={'Cache-Control':'no-store'}
        if proof:headers['X-Mirkam-Test']=proof
        if data is not None:headers['Content-Type']='application/x-www-form-urlencoded'
        conn.request(method,path,None if data is None else urllib.parse.urlencode(data),headers)
        r=conn.getresponse()
        return r.status,r.getheader('Content-Type',''),r.read(32768)
    finally:conn.close()

def verify(proof,credentials):
    code,pin,key=credentials
    form={'ApiCallId':'https-'+secrets.token_hex(16)}
    require(https('POST',PATH,proof,form)[0]==403,'ACCESS_CHECK_FAILED')
    form['BridgeToken']=key
    def send():
        status,mime,body=https('POST',PATH,proof,form)
        require(status==200 and mime=='text/plain; charset=utf-8','HTTPS_CHECK_FAILED')
        return body.decode()
    try:
        out=send()
        for digit,phrase in [(code,'הקוד האישי'),(pin,'כותבים עתירה'),('0','כותבים עתירה'),
            ('1','הכנת עתירה'),('8','כותבים עתירה'),('2','המשך טיוטה'),('8','כותבים עתירה'),
            ('3','שיחה חדשה'),('8','כותבים עתירה'),('4','הודעה חדשה'),('8','כותבים עתירה'),
            ('5','הודעות החברה'),('8','כותבים עתירה'),('7','go_to_folder=hangup')]:
            field=re.search(r'=(ML[a-f0-9]{20}),no,',out)
            require(field,'PROMPT_MISSING')
            form[field[1]]=digit
            out=send()
            require(phrase in out,'MENU_CHECK_FAILED')
    finally:
        form['hangup']='yes'
        send()
    print('HTTPS_ORIGINAL_MENU_1_5_OK')

def verify_outage():
    # Reserve a port without listening. No live service is stopped.
    def probe(proof):
        reply=https('POST',PATH,proof,{'ApiCallId':'isolated-outage'})
        require(reply==(200,'text/plain; charset=utf-8',b'go_to_folder=hangup'),'OUTAGE_CHECK_FAILED')
    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1',0))
        temporary(reserved.getsockname()[1],probe)
    print('HTTPS_OUTAGE_HANGUP_OK')

def module(sha):
    env={'__name__':'private_check'}
    data=subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL)
    exec(compile(data,'verified-module','exec'),env)
    return env

def main():
    require(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line'),'WRONG_CONTEXT')
    helper=module(PRIVATE)
    stage=module(helper['STAGE'])
    run=stage['run']
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=stage['containers']()
        require(https('GET','/health')[0]==200,'HEALTH_BEFORE_FAILED')
        stage['REV']='3b7e6f1017d6b3797015cf0a3f4129f2bddc670b'
        helper['NAME']='mirkam-outage-'+secrets.token_hex(8)
        data=stage['bundle']()
        stage['verify'](before[0][1],data)
        cid=helper['launch'](run,before[0][1],data,helper['blob'](helper['LISTENER']))
        try:
            require(re.fullmatch('[0-9a-f]{64}',cid),'INSTANCE_UNCONFIRMED')
            require(run('docker','inspect','--format','{{.Image}}',cid).decode().strip()==before[0][1],'IMAGE_CHANGED')
            addr=run('docker','port',cid,'3186/tcp').decode().strip()
            require(re.fullmatch(r'127\.0\.0\.1:[0-9]{1,5}',addr),'PORT_NOT_PRIVATE')
            port=int(addr.split(':')[1])
            credentials=json.loads(run('docker','exec',cid,'cat','/tmp/line-ready'))
            helper['check'](port,*credentials)
            temporary(port,lambda proof:verify(proof,credentials))
        finally:
            run('docker','rm','-f',cid)
        verify_outage()
        require(before==stage['containers']() and https('GET','/health')[0]==200,'CHECK_SERVICE_STATE')
        print('APP_FAX_HEALTHY_NO_PBX_CHANGE')

if __name__=='__main__':
    def interrupt(*_):raise KeyboardInterrupt()
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,interrupt)
    try:main()
    except Stop as exc:sys.exit(str(exc))
    except BaseException:sys.exit('CHECK_INCOMPLETE')
