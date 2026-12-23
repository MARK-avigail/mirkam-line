"""Read only the account's reported general units. No account changes or speech requests."""
import os,re,subprocess,sys
from pathlib import Path
from decimal import Decimal

def report(data,system):
    if not isinstance(data,dict) or data.get('username')!=system or data.get('responseStatus')!='OK':
        return 'SYSTEM_NOT_CONFIRMED'
    amount=str(data.get('units','')).strip()
    expiry=str(data.get('unitsExpireDate','')).strip()
    if not re.fullmatch(r'-?[0-9]{1,10}(?:\.[0-9]{1,8})?',amount):
        amount='UNKNOWN'
    if not re.fullmatch(r'[0-9]{1,4}[-/.][0-9]{1,2}[-/.][0-9]{1,4}(?:[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2})?Z?)?',expiry):
        expiry='UNKNOWN'
    state='UNKNOWN' if amount=='UNKNOWN' else ('NONPOSITIVE' if Decimal(amount)<=0 else 'POSITIVE')
    return f'GENERAL_UNITS {amount} {state}\nUNITS_EXPIRY {expiry}\nSPEECH_ENTITLEMENT_UNCONFIRMED'

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):sys.exit('WRONG_CONTEXT')
    stage={'__name__':'check'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob','d8536d2bf71c3df242535d25aae0a2403cfadc86'],stderr=subprocess.DEVNULL),stage)
    system=stage['SYSTEM']
    provider=stage['load'](stage['READ'])
    key=stage['load'](stage['PROBE'])['saved'](Path('/opt/mirkam-private'),system)
    print(report(provider['query']('GetSession',key),system))
if __name__=='__main__':
    try:main()
    except Exception:sys.exit('UNITS_CHECK_UNCONFIRMED')
