"""Offline, isolated menu verification on the installed image. No phone changes."""
import fcntl,os,subprocess,sys
from pathlib import Path
REV='dc3583bec7383aa18ca54fcbad23bbc8de29b3c2'
HELPER='ee454e1a246f188532d65fd2a532bd478543f824'

def readiness(run,app):
    # Print only fixed labels. Do not retrieve credentials or query member records.
    labels=run('docker','exec',app,'node','-e',"""
const fs=require('node:fs'), env=process.env;
const flags=[
 env.MIRKAM_ENTRY_PROMPT?.trim(),
 env.YEMOT_LINE_TEST_USER_ID||env.YEMOT_LINE_TEST_ENABLED==='yes',
 env.YEMOT_MEMBER_MENU_ENABLED==='yes',
 !env.DATA_ENCRYPTION_KEY,
 env.MIRKAM_DATA_DIR!=='/data',
 fs.existsSync('/app/src/mirkam/yemot-line.js')
];
console.log(flags.map(x=>+!!x).join(''));
""").strip()
    names=['ENTRY_PROMPT_CONFIGURED','TEST_CONFIG_PRESENT','MEMBER_MENU_ALREADY_ENABLED',
           'ENCRYPTION_CONFIG_REVIEW','DATA_PATH_REVIEW','LINE_ADAPTER_PRESENT']
    if len(labels)!=len(names) or set(labels)-set(b'01'):raise ValueError
    for flag,name in zip(labels,names):
        if flag==49:print(name)
    if labels[-1:]==b'0':print('LINE_ADAPTER_NOT_INSTALLED')
    if b'1' not in labels[:5]:print('NO_ENV_CONFLICT_DETECTED')

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):raise ValueError
    env={'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',HELPER],stderr=subprocess.DEVNULL),env)
    env['REV']=REV
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=env['containers']()
        readiness(env['run'],before[0][0])
        env['verify'](before[0][1],env['bundle']())
        if env['containers']()!=before:raise ValueError
        print('ISOLATED_MEMBER_MENU_OK_APP_FAX_HEALTHY_NO_ROUTING')

if __name__=='__main__':
    try:main()
    except Exception:sys.exit('MEMBER_CHECK_INCOMPLETE_NO_ROUTING')
