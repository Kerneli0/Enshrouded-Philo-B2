"""Public configuration merge and safe native JSON/path primitives."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import unicodedata

class ConfigError(RuntimeError):
    pass

def need(ok, code):
    if not ok: raise ConfigError(code)

def catalog():
    # Source tree and eventual immutable image install use this one dictionary.
    local=Path(__file__).resolve().parents[2]/"schema/enshrouded-config.zh-CN.json"
    path=Path("/opt/b2/schema/enshrouded-config.zh-CN.json") if __file__.startswith("/opt/b2/") else local
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError): raise ConfigError("CATALOG_UNAVAILABLE") from None

def strict(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            need(k not in out,"DUPLICATE_KEY")
            out[k]=v
        return out
    def finite(v):
        x=float(v)
        need(math.isfinite(x),"NONFINITE")
        # Refuse precision loss of even an unmanaged numeric field.
        need(Decimal(v)==Decimal(repr(x)),"NUMBER_PRECISION")
        return x
    def reject(_): raise ConfigError("NONFINITE")
    try:
        data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
        need(type(data) is dict,"CONFIG_OBJECT")
        # Reject escaped unpaired surrogate code points at parse time.
        json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf-8")
        return data
    except (ValueError,UnicodeError,RecursionError,InvalidOperation): raise ConfigError("JSON_INVALID") from None

def safe_dir(root,raw,*,case_insensitive=False):
    need(type(raw) is str and raw and "\\" not in raw and ":" not in raw
         and not any(unicodedata.category(ch) in ("Cc","Cs") for ch in raw),"CONFIG_PATH")
    p=PurePosixPath(raw)
    need(not p.is_absolute() and p.parts and ".." not in p.parts,"CONFIG_PATH")
    q=root
    for part in p.parts:
        need(not part.endswith((".", " ")) and not any(ch in '<>"|?*' for ch in part)
             and not re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?",part,re.IGNORECASE),
             "CONFIG_PATH")
        # Match Wine's case-insensitive lookup against existing directories so
        # backup and runtime select the same path on case-sensitive Linux.
        matches=[]
        if case_insensitive and q.is_dir():
            folded=part.casefold()
            try:
                matches=[entry for entry in q.iterdir() if entry.name.casefold()==folded]
            except OSError:
                raise ConfigError("CONFIG_PATH") from None
        need(len(matches)<=1,"CONFIG_PATH")
        q=matches[0] if matches else q/part
        if os.path.lexists(q):
            need(not q.is_symlink() and q.is_dir() and q.resolve()==q,"CONFIG_PATH")
    need(q.resolve().is_relative_to(root),"CONFIG_PATH")
    return q

def name_ok(v):
    return (type(v) is str and bool(v.strip())
            and not any(unicodedata.category(x) in ("Cc","Cs") for x in v)
            and len(v.encode("utf-8"))<=256)

def read_config(path):
    try:
        need(path.is_absolute() and path.parent.resolve()==path.parent and path.parent.is_dir(),"VOLUME_PATH")
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            st=os.fstat(f.fileno())
            need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and 0<st.st_size<=4*1024**2,"CONFIG_FILE")
            raw=f.read(4*1024**2+1)
            now=os.fstat(f.fileno())
            need(len(raw)==st.st_size and stamp(now)==stamp(st) and stamp(path.lstat())==stamp(st),"CONFIG_CHANGED")
        return raw,st
    except OSError: raise ConfigError("CONFIG_READ") from None

def stamp(st):
    return (st.st_dev,st.st_ino,st.st_mode,st.st_nlink,st.st_uid,st.st_gid,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

def serialize(data):return (json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode("utf-8")

def parse_value(raw,row):
    need(type(raw) is str,"OVERRIDE_FORMAT")
    kind=row["kind"]
    if kind=="bool":
        need(raw in ("0","1"),"OVERRIDE_BOOL");return raw=="1"
    if kind=="enum":
        need(raw in row["candidate"],"OVERRIDE_ENUM");return raw
    need(re.fullmatch(r"[0-9]{1,3}",raw) is not None,"OVERRIDE_NUMBER")
    n=int(raw);values=row["candidate"]
    need(n in values if kind=="percent_enum" else values[0]<=n<=values[1],"OVERRIDE_RANGE")
    return n*60_000_000_000 if kind=="minutes" else n/100

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def create_initial_config(root):
    """Create the native template once, with independent random role passwords."""
    import secrets
    path=root/"enshrouded_server.json"
    if os.path.lexists(path):
        return False
    data=template_data()
    for group in data["userGroups"]:
        group["password"]=secrets.token_urlsafe(24)
    fd,name=tempfile.mkstemp(dir=root,prefix=".philo-config-")
    temporary=Path(name)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(serialize(data));f.flush();os.fsync(f.fileno())
        # Exclusive publication: never overwrite a file created in the meantime.
        try:os.link(temporary,path,follow_symlinks=False)
        except FileExistsError:return False
        temporary.unlink()
        sync_dir(root)
        return True
    finally:temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class PublicConfigResult:
    changed:bool
    fields:tuple
    deferred:tuple
    save_path:Path
    log_path:Path


# Compatible roles are matched by their exact names, never by array position.
ROLES={"SRV_PW":"Admin","SRV_PW2":"Friend","SRV_PW3":"Guest","SRV_PW4":"Visitor"}


def public_variables():
    cat=catalog()
    rows={k:{**v,"custom":False} for k,v in cat["top_variables"].items()}
    rows.update({row["variable"]:{**row,"path":k,"custom":True}
                 for k,row in cat["gameSettings"].items() if "variable" in row})
    return rows


def allocation(env):
    port=env.get("SERVER_PORT","")
    need(type(port) is str and re.fullmatch(r"[1-9][0-9]{0,4}",port) is not None
         and int(port)<=65535,"ALLOCATION")
    return int(port)


def template_data():
    base=Path("/opt/b2") if __file__.startswith("/opt/b2/") else Path(__file__).resolve().parents[2]
    return strict((base/"schema/native-template.sanitized.json").read_bytes())


def atomic_public_write(path,raw,st,data):
    """Single same-volume replacement; never require an external approval."""
    fd,name=tempfile.mkstemp(dir=path.parent,prefix=".philo-config-")
    tmp=Path(name)
    replaced=False
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o600)
            f.write(serialize(data));f.flush();os.fsync(f.fileno())
        current,actual=read_config(path)
        need(current==raw and stamp(actual)==stamp(st),"CONFIG_CHANGED")
        os.replace(tmp,path);replaced=True;sync_dir(path.parent)
    except OSError:raise ConfigError("CONFIG_COMMIT_UNKNOWN" if replaced else "CONFIG_WRITE") from None
    finally:tmp.unlink(missing_ok=True)


def paths_overlap(first,second):
    # The game resolves Windows paths under Proton, including case aliases.
    left = PurePosixPath(first.as_posix().casefold())
    right = PurePosixPath(second.as_posix().casefold())
    return left.is_relative_to(right) or right.is_relative_to(left)


def validate_paths(data,root):
    save=safe_dir(root,data.get("saveDirectory","./savegame"),case_insensitive=True)
    logs=safe_dir(root,data.get("logDirectory","./logs"),case_insensitive=True)
    need(not paths_overlap(save,logs),"PATH_OVERLAP")
    for p in (save,logs):
        for internal in (root/".philo",root/".steam",root/"steamcmd",root/"steamapps"):
            need(not paths_overlap(p,internal),"PATH_OVERLAP")
    return save,logs


def validate_public(data,root):
    # Validate only fields needed by this adapter and filesystem safety.
    # Future/optional fields are preserved and the native game validates them.
    need(name_ok(data.get("name")),"NAME_INVALID")
    need(type(data.get("slotCount")) is int and 1<=data["slotCount"]<=16,"SLOTS_INVALID")
    save,logs=validate_paths(data,root)
    if "gameSettings" in data:need(type(data["gameSettings"]) is dict,"SCHEMA_GAME")
    groups=data.get("userGroups")
    if groups is not None:
        need(type(groups) is list,"SCHEMA_GROUPS")
        names=[];passwords=[]
        for g in groups:
            need(type(g) is dict and name_ok(g.get("name")) and type(g.get("password")) is str,"ROLE_INVALID")
            need("reservedSlots" not in g or (type(g["reservedSlots"]) is int and 0<=g["reservedSlots"]<=data["slotCount"]),"ROLE_SLOTS")
            # Empty password is a deliberate native-file option for public access.
            names.append(g["name"]);passwords.append(g["password"])
        need(len(names)==len(set(names)) and len(passwords)==len(set(passwords)),"ROLE_DUPLICATE")
    elif "password" in data:
        need(type(data["password"]) is str,"ROLE_INVALID")
    return save,logs


def create_or_merge_config(root,env):
    """Caller owns the instance lock. Apply only explicit panel overrides."""
    port=allocation(env)
    mode=env.get("B2_CONFIG_MODE","panel")
    need(mode in ("panel","file"),"CONFIG_MODE")
    create_initial_config(root)
    path=root/"enshrouded_server.json"
    raw,st=read_config(path);data=strict(raw)
    original=strict(raw)
    data["queryPort"]=port
    # The allocation is published by Docker on the host, not bound in Wine.
    data["ip"]="0.0.0.0"
    deferred=[]
    if mode=="panel":
        name=env.get("SRV_NAME","inherit")
        if name!="inherit":
            need(name_ok(name),"NAME_INVALID");data["name"]=name
        slots=env.get("MAX_PLAYERS","inherit")
        if slots!="inherit":
            need(type(slots) is str and re.fullmatch(r"[0-9]{1,2}",slots) is not None
                 and 1<=int(slots)<=16,"SLOTS_INVALID")
            data["slotCount"]=int(slots)
        for key,role in ROLES.items():
            value=env.get(key,"inherit")
            if value=="inherit":continue
            # Match community Egg rules; never reveal the rejected value.
            need(type(value) is str and bool(value.strip()) and not value.isdecimal()
                 and len(value)<=256 and not any(unicodedata.category(x) in ("Cc","Cs") for x in value),"ROLE_PASSWORD_"+key)
            groups=data.get("userGroups")
            need(type(groups) is list and all(type(g) is dict for g in groups),"ROLE_MIGRATION_USE_FILE")
            found=[g for g in groups if g.get("name")==role]
            need(len(found)<=1,"ROLE_DUPLICATE")
            if not found:
                # Do not silently reinterpret a legacy custom role.
                need(role!="Visitor" or not any(g.get("name")=="Role 4" for g in groups),"RENAME_ROLE4_TO_VISITOR")
                row=next(g for g in template_data()["userGroups"] if g["name"]==role)
                groups.append(row);found=[row]
            found[0]["password"]=value
        variables=public_variables()
        for key in sorted(variables,key=lambda k:(k!="GAME_PRESET",k)):
            value=env.get(key,"inherit")
            if value=="inherit":continue
            row=variables[key];parsed=parse_value(value,row)
            if row["custom"] and data.get("gameSettingsPreset")!="Custom":
                deferred.append(key);continue
            if row["custom"]:
                need(type(data.get("gameSettings",{})) is dict,"SCHEMA_GAME")
                target=data.setdefault("gameSettings",{})
            else:target=data
            target[row["path"]]=parsed
    save,logs=validate_public(data,root)
    fields=tuple(sorted(k for k in data if data[k]!=original.get(k)))
    if fields:atomic_public_write(path,raw,st,data)
    return PublicConfigResult(bool(fields),fields,tuple(deferred),save,logs)
