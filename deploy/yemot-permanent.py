"""Persistent member gateway. Run on the VPS from a private terminal."""
import fcntl, getpass, os, re, secrets, signal, stat, subprocess, sys, time, warnings
from pathlib import Path

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def report(message):
    try:
        print(message, flush=True)
    except OSError:
        pass

def transact(action, backup, path, payload, read, install, restore, verify, ask, protect):
    original = backup['load_original'](path)
    current = read()
    live = current == payload
    require(live or current == original, 'ROOT_CHANGED_NO_WRITE')
    if action == '--restore':
        if live:
            require(ask('Return all callers to the original menu. Type RESTORE: ') == 'RESTORE', 'CANCELLED')
            protect()
            try:
                backup['restore'](path, payload, read, restore)
            except Exception:
                report('URGENT_RESTORE_UNCONFIRMED')
                raise
        report('ROOT_ORIGINAL_VERIFIED')
        return
    require(action == '--connect', 'UNKNOWN_ACTION')
    verify()
    if live:
        require(read() == payload, 'ROOT_CHANGED_NO_WRITE')
        report('LIVE_MENU_VERIFIED')
        return
    require(ask('Permanent read-only Mirkam menu for ALL callers, including key 0. Type LIVE: ') == 'LIVE', 'CANCELLED')
    verify()
    require(backup['load_original'](path) == original and read() == original and read() == original,
            'ROOT_CHANGED_NO_WRITE')
    protect()
    try:
        install(payload)
        require(read() == payload, 'READBACK_FAILED')
        verify()
        require(read() == payload, 'READBACK_FAILED')
    except BaseException:
        def retry_read():
            for delay in (0, 1, 3):
                time.sleep(delay)
                try:
                    return read()
                except Exception:
                    if delay == 3:
                        raise
        try:
            backup['restore'](path, payload, retry_read, restore)
            report('ROOT_ORIGINAL_VERIFIED')
        except BaseException:
            report('URGENT_RESTORE_UNCONFIRMED')
        raise
    report('LIVE_MENU_VERIFIED')

def protect():
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)

def audit_entry(read, original, payload, verify):
    first = read()
    if first == payload:
        report('ROOT_DIRECT_API_MATCH')
    elif first == original:
        report('ROOT_ORIGINAL_MENU_FOUND')
    else:
        report('ROOT_DIFFERENT_REVIEW_REQUIRED')
    verify()
    report('HTTPS_MIRKAM_DIRECT_CODE_6')
    require(read() == first, 'ROOT_CHANGED_NO_WRITE')
    report('ENTRY_CHECK_COMPLETE_NO_ROUTING_CHANGE')

def probe(h, token, strict=False):
    current='t-ברוכים הבאים למרקם ליין.t-לכניסה, הקישו את שש הספרות של קוד המשתמש.t-להצטרפות או לעזרה בכניסה, הקישו תשע וסולמית'
    form = {'ApiCallId':'verify-'+secrets.token_hex(16), 'BridgeToken':token}
    def send():
        return h['https']('POST', h['PATH'], None, form)
    try:
        code, mime, body = send()
        require(code == 200 and mime.startswith('text/plain') and body.startswith(b'read=t-')
                and ('תפריט מידע בלבד'.encode() in body or body.startswith(('read='+current+'=').encode())) and re.search(rb'=ML[a-f0-9]{20},no,6,(?:6,30,No|1,10,No,no,no,,,1,Ok,EMPTY,)$', body),
                'PROMPT_UNAVAILABLE')
        if strict:
            greeting = body.split(b'=',2)[1].decode()
            require(greeting in (current,
                't-שלום, הגעתם למרקם ליין, זהו תפריט מידע בלבד, הקישו עכשיו את שש הספרות של קוד המשתמש, ללא סולמית',
                't-שלום, הגעתם למרקם ליין.t-זהו תפריט מידע בלבד.t-הקישו את שש הספרות של קוד המשתמש, ללא סולמית'
            ), 'GREETING_DIFFERS')
    finally:
        form['hangup'] = 'yes'
        code, _, body = send()
        require(code == 200 and not body, 'SESSION_CLOSE_FAILED')

def main(action):
    t = {'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',
        'f0a1367eb765704802eab03406a778f5c0ffe75a'], stderr=subprocess.DEVNULL), t)
    b, settings, h, release = [t['module'](t[k]) for k in ('BACKUP','SETTINGS','HTTPS','MEMBER_RELEASE')]
    folder = b['PRIVATE']
    info = folder.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022, 'PRIVATE_FOLDER')
    paths = list(folder.glob('root-'+b['SYSTEM']+'-*.ini'))
    require(len(paths) == 1, 'BACKUP_CHECK')
    path = paths[0]
    root = b['original'](b['load_original'](path))
    require(set(root) <= {'type','title','digits','timeout','attempts'}, 'ROOT_REVIEW')
    env = folder/'member.env'
    info = env.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077, 'PRIVATE_FILE')
    match = re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=([a-f0-9]{64})\n', env.read_bytes())
    require(match, 'MEMBER_CONFIG')
    token = match[1].decode()
    provider = b['helper']()
    provider['upload_fields'] = b['upload_fields']
    warnings.simplefilter('error', getpass.GetPassWarning)
    key = getpass.getpass('Temporary Yemot key (hidden): ').strip()
    require(re.fullmatch('[a-zA-Z0-9_.=-]{25,512}', key) and
            provider['query']('GetSession',key).get('username') == b['SYSTEM'], 'CHECK_YEMOT_KEY')
    read, restore = b['provider_io'](provider, key)
    fields = settings['direct_settings'](root, token, key)
    payload = ''.join(k+'='+v+'\n' for k,v in fields.items()).encode('ascii')
    ids = []
    def verify():
        pair = release['layout']()
        if not ids:
            ids.append(pair)
        require(pair == ids[0], 'SERVICE_CHANGED')
        release['verify_enabled'](pair[0])
        probe(h, token, action == '--inspect')
    if action == '--inspect':
        return audit_entry(read, b['load_original'](path), payload, verify)
    transact(action, b, path, payload, read, lambda data:t['install_once'](provider,key,data),
             restore, verify, input, protect)

if __name__ == '__main__':
    try:
        require(os.geteuid() == 0 and Path.cwd() == Path('/opt/mirkam-line') and sys.stdin.isatty()
                and sys.argv[1:] in (['--connect'],['--restore'],['--inspect']), 'USE_VPS_TTY')
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            main(sys.argv[1])
    except (Exception, KeyboardInterrupt) as exc:
        reason = str(exc)
        report(reason if reason in {'CANCELLED','GREETING_DIFFERS','ROOT_CHANGED_NO_WRITE','PROMPT_UNAVAILABLE','CHECK_YEMOT_KEY',
              'SERVICE_CHANGED','SESSION_CLOSE_FAILED','BACKUP_CHECK','MEMBER_CONFIG','READBACK_FAILED'}
              else 'OPERATION_INCOMPLETE')
        sys.exit(1)
