"""Read-only checks. Never print Docker metadata, file contents or credentials."""
import json,os,re,stat
from pathlib import Path
import subprocess
import sys

APP = "mirkam-line"
FAX = "mirkam-ictfax"
BRIDGE = "mirkam-voice-elements"
PRIVATE = Path("/opt/mirkam-private")

def require(condition, label):
    if not condition:
        raise ValueError(label)

def docker(*args):
    return subprocess.check_output(["docker", *args], stderr=subprocess.DEVNULL, text=True)

def healthy(item):
    state = item["State"]
    return state["Running"] and state["Health"]["Status"] == "healthy"

def inspect_layout(items, changes, runtime, defaults, extra=None):
    by_name = {item["Name"].lstrip("/"): item for item in items}
    require(APP in by_name and FAX in by_name, "EXPECTED_CONTAINERS_MISSING")
    app, fax = by_name[APP], by_name[FAX]
    require(healthy(fax), "FAX_NOT_HEALTHY")
    require(healthy(app), "APP_NOT_HEALTHY")
    host = app["HostConfig"]
    require(host["NetworkMode"] in ("default", "bridge") and
            set(app["NetworkSettings"]["Networks"]) == {"bridge"}, "CUSTOM_NETWORK")
    require(host["PortBindings"] == {"3000/tcp":[{"HostIp":"127.0.0.1","HostPort":"3000"}]}, "CUSTOM_PORTS")
    mounts = app["Mounts"]
    require(len(mounts)==1 and mounts[0]["Destination"]=="/data" and mounts[0]["RW"] and
            mounts[0]["Source"]==str(PRIVATE/"mirkam-data") and mounts[0]["Type"]=="bind", "CUSTOM_STORAGE")
    require(not any(p.partition(" ")[2].startswith("/app/") for p in changes.splitlines()), "LOCAL_APP_CHANGES")
    require(app["Config"]["Cmd"]==["node","src/mirkam-server.js"],"CUSTOM_START")
    env = dict(line.split("=",1) for line in app["Config"]["Env"] if "=" in line)
    expected = {}
    for line in runtime.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition("=")
        require(sep and key and key not in expected, "AMBIGUOUS_ENV")
        expected[key]=value
    require(expected and all(env.get(k)==v for k,v in expected.items()), "RUNTIME_DRIFT")
    baseline = dict(line.split("=",1) for line in defaults if "=" in line)
    if "YEMOT_BRIDGE_TOKEN" in env and "YEMOT_BRIDGE_TOKEN" not in expected:
        require(extra=="YEMOT_BRIDGE_TOKEN="+env["YEMOT_BRIDGE_TOKEN"]+"\n","TOKEN_DRIFT")
        expected["YEMOT_BRIDGE_TOKEN"]=env["YEMOT_BRIDGE_TOKEN"]
    require(env=={**baseline, **expected}, "CUSTOM_ENV")
    for name, item in by_name.items():
        if name == BRIDGE or not item["State"]["Running"]:
            continue
        mode = item["HostConfig"]["NetworkMode"]
        if mode.startswith("container:"):
            target=mode.split(":",1)[1]
            require(target!=APP and not app["Id"].startswith(target),"SHARED_NETWORK")
    require(not (BRIDGE in by_name and by_name[BRIDGE]["State"]["Running"]), "ACTIVE_BRIDGE_USE_PAIRED_RELEASE")
    return app["Id"],fax["Id"]

def include_member_env(runtime,env,folder):
    if not any(line.startswith('YEMOT_MEMBER_MENU_') for line in env):
        return runtime
    file=folder/'member.env'
    meta=file.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid==os.geteuid() and
            not meta.st_mode&0o077,'MEMBER_FILE_REVIEW')
    raw=file.read_bytes()
    require(re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=[a-f0-9]{64}\n',raw),
            'MEMBER_CONFIG_REVIEW')
    return runtime+'\n'+raw.decode('ascii')

def main():
    ids=docker("ps","-aq","--no-trunc").split()
    require(ids,"EMPTY_LAYOUT")
    items=json.loads(docker("inspect",*ids))
    runtime=(PRIVATE/"runtime.env").read_text()
    require((PRIVATE/"mirkam-data/mirkam.sqlite").is_file(),"MISSING_DATABASE")
    app=next(i for i in items if i["Name"]=="/"+APP)
    defaults=json.loads(docker("image","inspect",app["Image"]))[0]["Config"]["Env"]
    extra=PRIVATE/"yemot.env"
    runtime=include_member_env(runtime,app["Config"]["Env"],PRIVATE)
    return inspect_layout(items,docker("diff",APP),runtime,defaults,extra.read_text() if extra.exists() else None)

if __name__=="__main__":
    try:
        print(*main())
    except ValueError as error:
        sys.exit(str(error) if type(error) is ValueError and str(error).isidentifier() else "INVALID_LAYOUT")
    except Exception:
        sys.exit("INSPECTION_FAILED")
