"""Offline settings for a direct, isolated Mirkam acceptance call. No API writes.
See https://f2.freeivr.co.il/topic/56/ and https://f2.freeivr.co.il/post/77476 .
Do not print the generated settings. Merge updates require a separate restore plan.
"""
import re

URL='https://mirkam-line.159-195-86-97.sslip.io/api/yemot/line'

def direct_settings(root, bridge_token, management_token):
    if (not isinstance(root,dict) or root.get('type')!='menu'
        or any(not isinstance(k,str) or k.strip().lower().startswith(('api_', 'say_api_answer'))
               for k in root)):
        raise ValueError('ROOT_REVIEW_REQUIRED')
    if (not isinstance(bridge_token,str) or not re.fullmatch('[0-9a-f]{64}',bridge_token)
        or not management_token or bridge_token==management_token):
        raise ValueError('DEDICATED_TOKEN_REQUIRED')
    return {'type':'api','api_link':URL,'api_url_post':'yes',
            'api_add_0':'BridgeToken='+bridge_token,'api_end_goto':'hangup',
            'voice':'Sivan','tts_voice':'Sivan','rate':'-3','tts_rate':'-3',
            'api_log':'no','api_phone_send':'no','api_did_send':'no',
            'api_enter_id_send':'no','api_enter_id_name_send':'no'}

def check_readback(actual, expected):
    if not isinstance(actual,dict) or any(actual.get(k)!=v for k,v in expected.items()):
        raise ValueError('ROOT_SETTINGS_MISMATCH')
    for key in actual:
        if (not isinstance(key,str) or
            (key.strip().lower().startswith(('api_', 'say_api_answer')) and key not in expected)):
            raise ValueError('UNEXPECTED_API_SETTING')
