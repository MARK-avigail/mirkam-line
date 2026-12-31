"""Private read-only account check. No number allocation, call, file output or IVR update.
See GetCustomerData / SecondaryDidEntry in zevisvei/yemot_api src/yemot_api/types.py.
Only the customer secondary DID array is counted. Usage is a description, not availability.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

LIMIT = 8 * 1024 * 1024

class Unknown(Exception):
    pass

def helper(sha):
    namespace={'__name__':'isolated'}
    data=subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],
                                 stderr=subprocess.DEVNULL,timeout=10)
    exec(data,namespace)
    return namespace

def customer(provider,key):
    conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        conn.request('POST','/ym/api/GetCustomerData',b'{}',{
            'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        reply=conn.getresponse()
        if reply.status!=200:
            raise Unknown('ACCOUNT_ACCESS_UNCONFIRMED' if reply.status in (401,403) else 'HTTP_UNCONFIRMED')
        data=reply.read(LIMIT+1)
        if not data or len(data)>LIMIT:
            raise Unknown('INCOMPLETE_RESPONSE')
        obj=json.loads(data)
        if not isinstance(obj,dict) or obj.get('responseStatus')!='OK':
            raise Unknown('CUSTOMER_DATA_NOT_APPROVED')
        return obj
    finally:
        conn.close()

def normalized(value):
    if type(value) not in (str,int):
        return None
    value=re.sub(r'[ ()-]','',str(value).strip())
    if not re.fullmatch(r'\+?[0-9]{7,15}',value):
        return None
    # Compare Israeli local and international representations without emitting either.
    if re.fullmatch(r'(?:\+|00)?972[2-9][0-9]{7,8}',value):
        return '0'+value.split('972',1)[1]
    return value.lstrip('+')

def summarize(data,system):
    primary=normalized(system)
    if not primary or normalized(data.get('mainDid'))!=primary:
        raise Unknown('PRIMARY_MISMATCH_OR_MISSING')
    candidates=[data[k] for k in ('secondary_dids','secondaryDids') if k in data]
    if len(candidates)!=1 or not isinstance(candidates[0],list):
        raise Unknown('SECONDARY_LIST_UNAVAILABLE')
    rows=candidates[0]
    if data.get('hasMore') or data.get('nextPage') or data.get('nextPageToken'):
        raise Unknown('INCOMPLETE_RESPONSE')
    notes={}
    repeated=excluded=invalid=0
    for item in rows:
        number=normalized(item.get('did')) if isinstance(item,dict) else None
        if not number:
            invalid+=1
            continue
        if number==primary:
            excluded+=1
            continue
        usage=item.get('usage')
        state='unknown' if 'usage' not in item or (usage is not None and not isinstance(usage,str)) else (
             'noted' if usage and usage.strip() else 'blank')
        if number in notes:
            repeated+=1
            if notes[number]!=state:
                notes[number]='unknown'
        else:
            notes[number]=state
    if invalid and not notes:
        raise Unknown('SECONDARY_ROWS_UNRECOGNIZED')
    result=['ACCOUNT_MATCH YES',
            ('SECONDARY_DIDS_VALID_SUBSET ' if invalid else 'SECONDARY_DIDS_LISTED ')+str(len(notes))]
    if notes:
        result.extend(['USAGE_NOTED '+str(sum(v=='noted' for v in notes.values())),
                       'USAGE_BLANK '+str(sum(v=='blank' for v in notes.values())),
                       'USAGE_UNKNOWN '+str(sum(v=='unknown' for v in notes.values()))])
    if repeated or excluded or invalid:
        result.append(f'DUPLICATES {repeated} PRIMARY_EXCLUDED {excluded} INVALID {invalid}')
    return result

def check(provider,key,system):
    session=provider['query']('GetSession',key)
    if session.get('responseStatus')!='OK' or session.get('username')!=system:
        raise Unknown('SESSION_UNCONFIRMED')
    data=customer(provider,key)
    lines=summarize(data,system)
    if lines[1]!='SECONDARY_DIDS_LISTED 0':
        # This flag alone cannot establish whether ApiRealDID arrives in a live callback.
        flag='UNKNOWN'
        try:
            obj=provider['query']('GetIVR2Dir',key,'/')
            fields=obj.get('extIni')
            if (obj.get('responseStatus')=='OK' and obj.get('thisPath') in ('/','ivr2:','ivr2:/')
                    and isinstance(fields,dict) and fields.get('type')=='api'
                    and fields.get('api_link','').endswith('/api/yemot/line')):
                flag={'yes':'YES','no':'NO'}.get(fields.get('api_did_send'),'NOT_CONFIRMED')
        except Exception:
            pass
        lines.append('ROOT_API_DID_SEND '+flag)
        lines.append('PERSONAL_USE_UNVERIFIED')
    return lines

def run():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):
        raise Unknown('WRONG_CONTEXT')
    system=helper('d8536d2bf71c3df242535d25aae0a2403cfadc86')['SYSTEM']
    saved=helper('cdb224d6457fc3e189607c3508821ad0272ab400')['saved']
    key=saved(Path('/opt/mirkam-private'),system)
    return check(helper('a6f71a2cd71cf93ac65d174540733b8816598837'),key,system)

def main():
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            summary=run()
    except Unknown as e:
        print('INVENTORY_UNKNOWN',str(e))
        return 1
    except Exception:
        print('INVENTORY_UNKNOWN READ_FAILED')
        return 1
    print(*summary,'READ_ONLY_DONE',sep='\n')
    return 0

if __name__=='__main__':
    sys.exit(main())
