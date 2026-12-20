"""Print only capability flags. No external provider requests or customer data."""
import json, subprocess, sys
from pathlib import Path
CHECK = """
import {liveProviders} from './src/mirkam/providers.js';
const p=liveProviders(), e=process.env;
const yes=flag=>flag?'PRESENT':'MISSING';
const mail=p.supports('email');
let library=false;
try{await import('nodemailer');library=true;}catch{}
console.log(JSON.stringify({
 MEMBER:e.YEMOT_MEMBER_MENU_ENABLED==='yes'?'ON':'OFF',
 AI_KEY:yes(e.OPENAI_API_KEY?.trim()),
 AUDIO_FOLDER:yes(/^\\/[1-9]\\d{0,5}(?:\\/\\d{1,6})*$/.test(e.YEMOT_LINE_AUDIO_DIR||'')),
 AUDIO_ACCESS:yes(e.YEMOT_LINE_AUDIO_TOKEN&&e.YEMOT_LINE_AUDIO_TOKEN!==e.YEMOT_MEMBER_MENU_TOKEN),
 EMAIL_CONFIG:yes(mail),EMAIL_LIBRARY:yes(library),
 FAX_CONFIG:p.supports('fax')?(e.MIRKAM_FAX_MODE==='live'?'LIVE':'PILOT'):'MISSING',
 CHECKOUT:yes(typeof p.checkout==='function')
}));
"""
def status(raw):
    flags=json.loads(raw)
    if set(flags)!=set('MEMBER AI_KEY AUDIO_FOLDER AUDIO_ACCESS EMAIL_CONFIG EMAIL_LIBRARY FAX_CONFIG CHECKOUT'.split()):raise ValueError
    if any(x not in ('PRESENT','MISSING','ON','OFF','LIVE','PILOT') for x in flags.values()):raise ValueError
    return '\n'.join(k+' '+v for k,v in flags.items())
def main():
    if Path.cwd()!=Path('/opt/mirkam-line'):raise ValueError
    result=subprocess.run(['docker','exec','-w','/app','mirkam-line','node','--input-type=module','-e',CHECK],
        capture_output=True,timeout=15,check=True)
    print(status(result.stdout),flush=True)
    print('CONFIG_ONLY_NO_SEND_NO_CHARGE',flush=True)
if __name__=='__main__':
    try:main()
    except Exception:sys.exit('READINESS_CHECK_INCOMPLETE')
