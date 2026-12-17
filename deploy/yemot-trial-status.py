"""Compare current root with the verified private backup. No provider writes."""
import getpass,os,re,stat,subprocess,sys,warnings
from pathlib import Path

def report():
    try:
        unit='mirkam-direct-trial.service'
        state=subprocess.run(['systemctl','is-active',unit],capture_output=True,timeout=5).stdout.strip()
        print('TRIAL_UNIT',state.decode() if state in (b'active',b'inactive',b'failed',b'activating',b'deactivating') else 'UNKNOWN')
        lines=subprocess.check_output(['journalctl','-u',unit,'-n','60','--no-pager','-o','cat'],
            stderr=subprocess.DEVNULL,timeout=6).decode(errors='replace').splitlines()
        allowed={'HTTPS_ORIGINAL_MENU_1_5_OK','CADDY_ROUTES_UNCHANGED_AFTER_TEST',
            'ROOT_ORIGINAL_VERIFIED','URGENT_ROOT_RESTORE_UNCONFIRMED','TRIAL_CLEANUP_VERIFIED',
            'TRIAL_INCOMPLETE_CHECK_SERVICE_STATUS'}
        for row in lines:
            if row in allowed:print('LOG',row)
    except Exception:print('JOURNAL_UNAVAILABLE')

def compare(raw,read):
    a=read()
    if a!=read():return 'ROOT_CHANGING'
    if a==raw:return 'ROOT_EXACT_MATCH'
    if b'type=api' in a.splitlines():return 'ROOT_API_STILL_SET'
    return 'ROOT_DIFFERS_FROM_BACKUP'

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():raise ValueError
    report()
    b={'__name__':'backup'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',
        'c805bd2b8d8e391d761d5050f83d081f6669dcbc'],stderr=subprocess.DEVNULL),b)
    folder=b['PRIVATE']
    meta=folder.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid!=0 or meta.st_mode&0o022:raise ValueError
    path,=folder.glob('root-'+b['SYSTEM']+'-*.ini')
    original=b['load_original'](path)
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=getpass.getpass('Temporary Yemot key (hidden): ').strip()
    if not re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key):raise ValueError
    provider=b['helper']()
    if provider['query']('GetSession',key).get('username')!=b['SYSTEM']:raise ValueError
    read,_=b['provider_io'](provider,key)
    print(compare(original,read))

if __name__=='__main__':
    try:main()
    except (Exception,KeyboardInterrupt):sys.exit('ROOT_STATUS_UNCONFIRMED')
