"""Local FreeSWITCH capabilities only. No call, file write, registration or reconfiguration."""
import subprocess
import re
import json

def read(*args):
    try:
        r=subprocess.run(['docker','exec','mirkam-ictfax',*args],stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=6)
        if r.returncode or len(r.stdout)>2000000:
            return ''
        return r.stdout.decode('utf-8','replace').strip()
    except (OSError,subprocess.TimeoutExpired):
        return ''

def main():
    path=read('sh','-c','command -v fs_cli || for f in /usr/local/freeswitch/bin/fs_cli /usr/bin/fs_cli /opt/freeswitch/bin/fs_cli; do if [ -x "$f" ]; then echo "$f"; break; fi; done')
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]+/fs_cli',path):
        print('FS_CLI_NOT_LOCATED')
        return
    def query(cmd):
        return read(path,'-x',cmd)
    if not re.search(r'(?i)FreeSWITCH\s+(?:Version|[0-9])',query('version')):
        print('FS_CLI_CONNECTION_UNCONFIRMED')
        return
    print('FS_CLI_OK')
    for module in ['mod_sofia','mod_spandsp','mod_dptools','mod_sndfile']:
        value=query('module_exists '+module).lower()
        print(module.upper(),{'true':'YES','false':'NO'}.get(value,'UNKNOWN'))
    for table,wanted in [('applications',['txfax','rxfax','record_session','playback']),('codecs',['PCMA','PCMU'])]:
        try:
            obj=json.loads(query('show '+table+' as json'))
            rows=obj['rows']
            names={v.strip().lower() for row in rows for k,v in row.items()
                   if k in ('name','ikey','codec','codec_name') and isinstance(v,str)}
            complete=bool(names) and len(rows)==int(obj['row_count'])
        except (KeyError,TypeError,ValueError,AttributeError):
            names=set()
            complete=False
        for key in wanted:
            print(key.upper(),'LISTED' if key.lower() in names else 'NOT_LISTED' if complete else 'UNKNOWN')
    status=query('sofia status gateway')
    counts=re.findall(r'(?im)^\s*(\d+)\s+gateways?\s*:',status)
    registered=len(re.findall(r'(?m)^[^\r\n]*[ \t]REGED(?:[ \t]|$)',status))
    if len(counts)==1 and len(counts[0])<=6 and int(counts[0])>=registered:
        print('GATEWAYS_LISTED',int(counts[0]),'REGED_ROWS',registered)
    elif registered:
        print('REGED_ROWS',registered,'TOTAL_UNKNOWN')
    else:
        print('GATEWAY_STATUS_UNKNOWN')

if __name__=='__main__':
    try:
        main()
    except Exception:
        print('CHECK_INCOMPLETE')
    print('READ_ONLY_DONE')
