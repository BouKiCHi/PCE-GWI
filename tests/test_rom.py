import argparse, ctypes as c, os, time
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("core",type=Path)
p.add_argument("--rom",type=Path,default=Path("output/test-six.pce"))
p.add_argument("--script",type=Path,default=Path(__file__).with_name("test-rom.lua"))
p.add_argument("--timeout",type=float,default=10)
a=p.parse_args()
root=Path.cwd()
home=root/"output"/"mesen-home"
home.mkdir(parents=True,exist_ok=True)
if os.name=="nt":
    dll_dir=os.add_dll_directory(str(a.core.resolve().parent))
d=c.CDLL(str(a.core.resolve()))
def fn(name,restype,args):
    f=getattr(d,name);f.restype=restype;f.argtypes=args;return f
init=fn("InitDll",None,[])
init()
fn("InitializeEmu",None,[c.c_char_p,c.c_void_p,c.c_void_p,c.c_bool,c.c_bool,c.c_bool,c.c_bool])(os.fsencode(home),None,None,True,True,True,True)
fn("Pause",None,[])()
flag=fn("SetEmulationFlag",None,[c.c_int,c.c_bool])
flag(0x10,True)
load=fn("LoadRom",c.c_bool,[c.c_char_p,c.c_char_p])
if not load(os.fsencode(a.rom.resolve()),b""):
    raise SystemExit("ROM could not load")
print("ROM loaded",flush=True)
sid=fn("LoadScript",c.c_int,[c.c_char_p,c.c_char_p,c.c_char_p,c.c_int])(os.fsencode(a.script.name),os.fsencode(a.script.resolve().parent),a.script.read_bytes(),-1)
print("script id",sid,flush=True)
flag(0x04,True)
fn("Resume",None,[])()
running=fn("IsRunning",c.c_bool,[])
deadline=time.monotonic()+a.timeout
buf=c.create_string_buffer(100000)
getlog=fn("GetScriptLog",None,[c.c_int,c.c_char_p,c.c_uint])
result=1
while running() and time.monotonic()<deadline:
    time.sleep(.1)
    getlog(sid,buf,len(buf))
    log=buf.value.decode("utf-8","replace")
    if "ROM_PASS" in log:
        result=0
        break
    if "ROM_FAIL" in log or "attempt to" in log:
        break
print(buf.value.decode("utf-8","replace"),flush=True)
print("ROM test result",result,flush=True)
fn("Stop",None,[])()
fn("Release",None,[])()
raise SystemExit(result)
