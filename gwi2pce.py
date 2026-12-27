"""Small independent GWI -> native HuC6280 compiler, version 0.07."""
from __future__ import annotations
import argparse
import math
from bisect import bisect_right
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
import re
import struct
import csv
import wave as wav
import sys

VERSION = "0.07"
CPU_CLOCK = Fraction(236250000, 33)
TICK_RATE = CPU_CLOCK / 32768
PCM_RATE = CPU_CLOCK / 1024
SONG = 0x800
LIMIT = 0x1ff6
ROM_BASE = 0xe000
WAVE_TABLE_SIZE = 512
BANK_SIZE = 8192
MAX_BANKS = 128
NOTE = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}

class CompileError(ValueError):
    pass

def fail(line, message):
    raise CompileError(f"line {line}: {message}")

@dataclass(frozen=True)
class Note:
    start: int
    duration: int
    pitch: int | None
    wave: int
    volume: int
    pan: int
    gate: int
    noise: int
    env: tuple[int, ...] | None
    effects: tuple = ()
    tied: bool = False
    pitch_changes: tuple = ()
    detune: int = 0
    bend_to: int | None = None
    lfos: tuple = ()
    pcm: bool = False

def parse_int(value, line, name, low, high):
    try:
        n = int(value[1:], 16) if value.startswith("$") else int(value)
    except ValueError:
        fail(line, f"invalid {name}: {value}")
    if not low <= n <= high:
        fail(line, f"{name} must be {low}..{high}")
    return n

@dataclass(frozen=True)
class Pattern:
    steps: tuple[tuple[int,int], ...]
    loop: int | None

def parse_pattern(values,line,cmd):
    steps=[]
    length=1
    loop=None
    for token in values:
        if token.startswith("#"):
            length=parse_int(token[1:],line,"arpeggio clock",1,65535)
        elif token=="|":
            if loop is not None: fail(line,"only one arpeggio loop supported")
            loop=len(steps)
        else:
            lo,hi=(-4095,4095) if cmd=="pitch" else (-31,31) if cmd=="volume" else (0,31) if cmd=="w" else (0,1)
            steps.append((length,parse_int(token,line,"arpeggio value",lo,hi)))
    if not steps or loop==len(steps): fail(line,"empty arpeggio")
    return Pattern(tuple(steps),loop)

def pattern_changes(pattern,limit):
    t=0;i=0
    while t<limit:
        if i==len(pattern.steps):
            if pattern.loop is None: break
            i=pattern.loop
        length,value=pattern.steps[i]
        yield t,value
        t+=length;i+=1

def parse_source(text,base_dir=None):
    waves = {}
    pcms={}
    aliases={}
    envs = {}
    arps,vars_,cars={}, {}, {}
    tracks = [[] for _ in range(6)]
    clock = 192
    info = False
    wave_id = None
    wave_data = []
    wave_line = 0
    title = ""
    def wave_values(value, line):
        nonlocal wave_id, wave_data
        for token in re.split(r"[\s,]+", value.strip()):
            if token:
                wave_data.append(parse_int(token, line, "wave sample", 0, 31))
        if len(wave_data) > 32:
            fail(line, "waveform must contain exactly 32 samples")
        if len(wave_data) == 32:
            waves[wave_id] = wave_data
            wave_id, wave_data = None, []
    for line, raw in enumerate(text.lstrip('\ufeff').splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith(";"):
            continue
        if s in ("{", "'{"):
            if info: fail(line, "nested metadata")
            info = True
            continue
        if s in ("}", "'}"):
            if not info: fail(line, "unexpected metadata close")
            info = False
            continue
        if info:
            if "=" not in s: fail(line, "expected metadata key=value")
            key, value = [x.strip() for x in s.lstrip("'").split("=", 1)]
            if key.lower() == "clockcount":
                clock = parse_int(value, line, key, 4, 4096)
            elif key.lower() in ("title", "titlej","titlename","titlenamej"):
                title = value
            elif key.lower() in ("composer", "composerj", "author", "authorj", "game", "gamej", "system", "systemj", "comment", "notes", "date","gamename","gamenamej","systemname","systemnamej"):
                pass
            elif key.lower() == "format" and value.lower() == "vgm":
                pass
            elif key.lower() == "parthuc6280" and value == "H":
                pass
            else:
                fail(line, f"unsupported metadata setting: {key}")
            continue
        if not s.startswith("'"):
            continue  # GWI unmarked lines are comments.
        s = s[1:].split(";", 1)[0].strip()
        if not s: continue
        pm=re.fullmatch(r"@\s*P\s+(.+)",s)
        if pm:
            if wave_id is not None:fail(wave_line,"incomplete waveform")
            if base_dir is None:fail(line,"PCM requires input directory")
            fields=next(csv.reader([pm[1]],skipinitialspace=True),[])
            fields=[x.strip() for x in fields]
            if len(fields)!=5 or fields[4].lower() not in ("huc6280","huc8"):
                fail(line,"expected @ P No,FileName,BaseFreq,Volume,HuC6280")
            n=parse_int(fields[0],line,"PCM number",0,255)
            if n in pcms:fail(line,"duplicate PCM")
            folder=Path(base_dir).resolve()
            src=(folder/fields[1]).resolve()
            if not src.is_relative_to(folder):fail(line,"PCM file must be within input folder")
            gain=parse_int(fields[3],line,"PCM gain",0,200)
            try:
                if src.stat().st_size>2_000_000:fail(line,"PCM file too large")
                with wav.open(str(src),"rb") as f:
                    if f.getnchannels()!=1 or f.getsampwidth() not in (1,2) or f.getcomptype()!="NONE":
                        fail(line,"PCM requires mono uncompressed 8/16-bit WAV")
                    rate=f.getframerate();length=f.getnframes()
                    if length==0:fail(line,"empty PCM sample")
                    raw=f.readframes(length)
                    if f.getsampwidth()==1:values=[(x-128)/128 for x in raw]
                    else:values=[x/32768 for x in struct.unpack("<"+"h"*length,raw)]
                freq=parse_int(fields[2],line,"PCM base frequency",0,48000) if fields[2] else rate
                pcms[n]=(freq or rate,gain,values)
            except (OSError,wav.Error) as e:fail(line,f"PCM read error: {e}")
            continue
        alias=re.fullmatch(r"%([A-Za-z0-9_]+)\s+(.+)",s)
        if alias:
            if wave_id is not None:fail(wave_line,"incomplete waveform")
            if alias[1] in aliases:fail(line,"duplicate alias")
            aliases[alias[1]]=alias[2]
            continue
        fx=re.fullmatch(r"@\s*(ARP|VAR|CAR)\s+(.+)",s)
        if fx:
            if wave_id is not None: fail(wave_line,"incomplete waveform")
            tokens=[v for v in re.split(r"[\s,]+",fx[2].strip()) if v]
            if len(tokens)<3: fail(line,"incomplete arpeggio")
            n=parse_int(tokens[0],line,"arpeggio number",0,255)
            if fx[1]=="ARP":
                if tokens[1]!="3": fail(line,"only ARP mode 3 (tied frequency delta) supported")
                table,cmd,data=arps,"pitch",tokens[2:]
            elif fx[1]=="VAR":
                if tokens[1]!="0": fail(line,"only VAR mode 0 supported")
                table,cmd,data=vars_,"volume",tokens[2:]
            else:
                if len(tokens)<4 or tokens[1] not in ("P","w") or tokens[2]!="0":
                    fail(line,"only key-synced CAR P/w supported")
                table,cmd,data=cars,tokens[1],tokens[3:]
            if n in table: fail(line,"duplicate arpeggio")
            table[n]=(cmd,parse_pattern(data,line,cmd))
            continue
        em = re.fullmatch(r"@\s*E\s+(.+)", s)
        if em:
            if wave_id is not None: fail(wave_line, "incomplete waveform")
            parts = [v.strip() for v in em[1].split(",")]
            if len(parts) != 9 or parts[-1].lower() not in ("huc6280","huc8"):
                fail(line, "expected @ E No,SV,AR,DR,SL,SR,RR,ST,HuC6280")
            e = tuple(parse_int(v,line,"envelope field",0,255 if j in (0,2,3,5,6) else 31) for j,v in enumerate(parts[:-1]))
            if e[0] in envs: fail(line, "duplicate envelope")
            if not e[-1]: fail(line, "envelope step must be positive")
            envs[e[0]] = e[1:]
            continue
        m = re.fullmatch(r"@\s*H\s+(\d+|\$[0-9A-Fa-f]{2})\s*,?\s*(.*)", s)
        if m:
            if wave_id is not None: fail(wave_line, "incomplete waveform")
            wave_id = parse_int(m[1], line, "wave number", 0, 255)
            if wave_id in waves: fail(line, "duplicate waveform")
            wave_line = line
            wave_values(m[2], line)
            continue
        if s.startswith("@") and wave_id is not None:
            wave_values(s[1:], line)
            continue
        if wave_id is not None: fail(wave_line, "incomplete waveform")
        m = re.fullmatch(r"(H[1-6])\s+(.+)", s)
        if not m: fail(line, "only H1..H6 and @ H waveforms are supported")
        tracks[int(m[1][1])-1].append((line, m[2]))
    if info: fail(line, "unclosed metadata")
    if wave_id is not None: fail(wave_line, "incomplete waveform")
    if not any(tracks): raise CompileError("no H1..H6 tracks")
    return clock, waves, pcms, envs, arps, vars_, cars, [expand_aliases(t,aliases) for t in tracks], title

def expand_aliases(lines, aliases):
    names=sorted(aliases,key=lambda n:(-len(n),n))
    def expand(text,line,stack=()):
        if len(stack)>=32:fail(line,"alias nesting limit (32)")
        out=[];length=0;i=0
        while i<len(text):
            if text[i]!="%":
                out.append(text[i]);length+=1;i+=1
            else:
                name=next((n for n in names if text.startswith(n,i+1)),None)
                if name is None:fail(line,"undefined alias")
                if name in stack:fail(line,"recursive alias "+name)
                body=expand(aliases[name],line,(*stack,name))
                out.append(body);length+=len(body);i+=1+len(name)
            if length>1_000_000:fail(line,"expanded alias too large")
        return "".join(out)
    result=[(line,expand(text,line)) for line,text in lines]
    if sum(len(t) for _,t in result)>1_000_000:raise CompileError("expanded alias track too large")
    return result

def expand_repeats(lines):
    """Expand nested [body/last-skipped]n with original line numbers."""
    if not any(any(ch in text for ch in "[]/") for _,text in lines):
        return lines
    chars=[]
    for line,text in lines:
        chars.extend((line,ch) for ch in text+" ")
    stack=[]
    current=[]
    buf=[]
    bufline=None
    size_limit=1_000_000
    def flush():
        nonlocal buf,bufline
        if buf:current.append((bufline,"".join(buf)))
        buf=[];bufline=None
    i=0
    while i<len(chars):
        line,ch=chars[i];i+=1
        if ch not in "[]/":
            if bufline is not None and bufline!=line:flush()
            if bufline is None:bufline=line
            buf.append(ch)
            continue
        flush()
        if ch=="[":
            if i<len(chars) and chars[i][1] in ("|","'","`"):
                fail(line,"part replacement/arpeggio bracket unsupported")
            if len(stack)>=32:fail(line,"repeat nesting limit (32)")
            stack.append((current,None,line));current=[]
        elif ch=="/":
            if not stack:fail(line,"repeat escape outside repeat")
            parent,prefix,startline=stack[-1]
            if prefix is not None:fail(line,"multiple repeat escapes")
            stack[-1]=(parent,current,startline);current=[]
        else:
            if not stack:fail(line,"unmatched repeat end")
            parent,prefix,startline=stack.pop()
            j=i
            while j<len(chars) and chars[j][1].isspace():j+=1
            k=j
            while k<len(chars) and chars[k][1].isascii() and chars[k][1].isdigit():k+=1
            repeat=2
            if k>j:
                repeat=parse_int("".join(c for _,c in chars[j:k]),line,"repeat count",1,65535)
                i=k
            if prefix is None:
                prefix=current;suffix=[]
            else:suffix=current
            if not any(text.strip() for _,text in prefix+suffix):fail(startline,"empty repeat")
            length=sum(len(text) for _,text in prefix)*(repeat)+sum(len(text) for _,text in suffix)*(repeat-1)
            if length>size_limit:fail(startline,"expanded repeat too large")
            if len(prefix)*repeat+len(suffix)*(repeat-1)>size_limit:fail(startline,"expanded repeat too large")
            current=parent+((prefix+suffix)*(repeat-1))+prefix
            if sum(len(t) for _,t in current)>size_limit:fail(startline,"expanded track too large")
    flush()
    if stack:fail(stack[-1][2],"unclosed repeat")
    if sum(len(t) for _,t in current)>size_limit:raise CompileError("expanded track too large")
    return current

def merge_ties(notes,loop):
    """Tie attacks/ADSR together, retaining pitch changes within the note."""
    merged=[]
    i=0
    while i<len(notes):
        first=notes[i]
        if not first.tied:
            merged.append(first);i+=1;continue
        j=i
        while notes[j].tied:
            j+=1
            if j==len(notes):raise CompileError("dangling tie")
        group=notes[i:j+1]
        if any(n.pitch is None for n in group):raise CompileError("tie requires pitched notes")
        props=lambda n:(n.wave,n.volume,n.pan,n.noise,n.env,n.effects,n.detune,n.lfos,n.pcm)
        if any(props(n)!=props(first) for n in group):
            raise CompileError("tie with instrument/volume/pan/effect change unsupported")
        if first.effects or first.lfos or first.pcm or any(n.bend_to is not None for n in group):
            raise CompileError("tie with active arpeggios, LFO or bend unsupported")
        duration=sum(n.duration for n in group)
        if loop is not None and first.start<loop<first.start+duration:
            raise CompileError("loop boundary inside a tie unsupported")
        gate=sum(n.duration for n in group[:-1])+group[-1].gate
        changes=tuple((n.start,n.pitch) for n in group[1:])
        merged.append(replace(first,duration=duration,gate=gate,tied=False,pitch_changes=changes))
        i=j+1
    return merged

def parse_track(lines, clock, waves, pcms, envs, arps, vars_, cars, channel):
    octave, length, volume, pan, wave = 4, clock//4, 31, 255, None
    env, env_on = None, False
    noise, noise_on = 0, False
    gate_mode, gate_value = 'Q', 8
    ap=vp=None
    ap_on=vp_on=False
    ca={}
    ca_on=set()
    time = 0
    tempos = []
    detune=0;transpose=0;last_pitch=None;pcm_mode=False
    lfos={};lfo_on=set()
    loop = None
    notes = []
    tie_pending=False
    def gate_length(dur):
        gate=dur*gate_value//8 if gate_mode=="Q" else dur*(8-gate_value)//8 if gate_mode=="Q*" else dur-gate_value if gate_mode=="q" else gate_value
        return max(1,min(dur,gate))
    for line, s in expand_repeats(lines):
        i = 0
        def number(required=True,signed=False):
            nonlocal i
            while i < len(s) and s[i].isspace(): i += 1
            m = re.match(r"\$[0-9a-fA-F]{2}|"+(r"[+-]?\d+" if signed else r"\d+"), s[i:])
            if not m:
                if required: fail(line, f"expected number at column {i+1}")
                return None
            i += len(m[0])
            return int(m[0][1:], 16) if m[0][0] == "$" else int(m[0])
        def checked(n, low, high, name):
            if not low <= n <= high: fail(line, f"{name} must be {low}..{high}")
            return n
        while i < len(s):
            ch = s[i]; i += 1
            if ch.isspace(): continue
            if ch == "T":
                new=checked(number(),1,1200,"tempo")
                if tempos and tempos[-1][0]==time and tempos[-1][1]!=new:fail(line,"conflicting tempo")
                tempos.append((time,new))
            elif ch=="D":
                relative=s[i:i+1] if s[i:i+1] in (">","<") else ""
                if relative:i+=1
                value=number(signed=True)
                detune=checked(detune+value if relative==">" else detune-value if relative=="<" else value,-4095,4095,"detune")
            elif ch=="K":
                relative=s[i:i+1]=="K"
                if relative:i+=1
                v=number(signed=True)
                transpose=checked(transpose+v if relative else v,-96,96,"transpose")
            elif ch in "()":
                n=number(False)
                volume=max(0,min(31,volume+(n if n is not None else 1)*(1 if ch==")" else -1)))
            elif ch=="M":
                if i+1>=len(s) or s[i] not in "PQRS" or s[i+1] not in "TV":
                    fail(line,"only software MxT/MxV LFO supported")
                slot=s[i];kind=s[i+1];i+=2
                args=[number(signed=True)]
                while i<len(s) and s[i]==",":
                    i+=1;args.append(number(signed=True))
                if not 4<=len(args)<=9:fail(line,"expected LFO Delay,Speed,Delta,Depth[,Type,Sw,Trans,DepthSpeed,DepthDelta]")
                defaults=[0,1,0,0,0]
                args+=defaults[len(args)-4:]
                delay,speed,step,depth,shape,reset,phase,depthspeed,depthdelta=args
                if not 0<=delay<=65535 or not 1<=speed<=255 or not -32768<=step<=32767 or not -32768<=depth<=32767:
                    fail(line,"invalid LFO parameters")
                if shape not in (0,1,2,3) or reset!=1 or depthspeed or depthdelta or (shape!=2 and depth<0):
                    fail(line,"only reset-on-key deterministic LFO without depth sweep supported")
                lfos[slot]=(kind,tuple(args))
            elif ch=="S":
                if i>=len(s) or s[i] not in "PQRS":fail(line,"expected S[PQRS]n")
                slot=s[i];i+=1
                if checked(number(),0,1,"LFO switch"):
                    if slot not in lfos:fail(line,"undefined LFO")
                    lfo_on.add(slot)
                else:lfo_on.discard(slot)
            elif ch=="m":
                pcm_mode=bool(checked(number(),0,1,"PCM mode"));wave=None
            elif ch == "o": octave = checked(number(), 1, 8, "octave")
            elif ch in "<>":
                octave = checked(octave + (1 if ch == ">" else -1), 1, 8, "octave")
            elif ch == "l":
                direct=i<len(s) and s[i]=="#"
                if direct: i+=1
                value=checked(number(),1,65535 if direct else clock,"length")
                length=value if direct else clock//value
            elif ch in "qQ":
                gate_mode=ch
                if i<len(s) and s[i]=="*":
                    gate_mode+="*";i+=1
                gate_value=checked(number(),0 if ch=="q" else 1,65535 if ch=="q" else 8,"gate")
            elif ch == "w":
                if channel<5: fail(line,"noise available only on H5/H6")
                noise=checked(number(),0,31,"noise frequency")
            elif ch == "P":
                if channel<5: fail(line,"noise available only on H5/H6")
                noise_on=bool(checked(number(),0,1,"noise switch"))
            elif ch == "E":
                if s[i:i+2]=="ON": env_on=True;i+=2
                elif s[i:i+2]=="OF": env_on=False;i+=2
                else: fail(line,"expected EON or EOF")
                if env_on and env is None: fail(line,"select @En first")
            elif ch in ("A","V") and s[i:i+1]=="P":
                i+=1
                table=arps if ch=="A" else vars_
                if s[i:i+2] in ("ON","OF"):
                    active=s[i:i+2]=="ON";i+=2
                    if ch=="A":
                        if active and ap is None: fail(line,"select APn first")
                        ap_on=active
                    else:
                        if active and vp is None: fail(line,"select VPn first")
                        vp_on=active
                else:
                    n=checked(number(),0,255,"arpeggio number")
                    if n not in table: fail(line,"undefined arpeggio")
                    if ch=="A": ap=table[n]
                    else: vp=table[n]
            elif ch=="C" and s[i:i+1]=="A":
                i+=1
                if channel<5: fail(line,"CAR P/w only on H5/H6")
                if s[i:i+2] in ("ON","OF"):
                    active=s[i:i+2]=="ON";i+=2
                    slot=checked(number(),0,3,"CAR slot")
                    if active:
                        if slot not in ca: fail(line,"select CA slot first")
                        ca_on.add(slot)
                    else: ca_on.discard(slot)
                else:
                    slot=checked(number(),0,3,"CAR slot")
                    while i<len(s) and s[i].isspace(): i+=1
                    if i>=len(s) or s[i]!=",":fail(line,"expected CAslot,number")
                    i+=1
                    n=checked(number(),0,255,"CAR number")
                    if n not in cars: fail(line,"undefined CAR")
                    ca[slot]=cars[n]
            elif ch == "v": volume = checked(number(), 0, 31, "volume")
            elif ch == "@":
                if i<len(s) and s[i]=="E":
                    i+=1
                    e=checked(number(),0,255,"envelope number")
                    if e not in envs: fail(line,f"undefined envelope {e}")
                    env=envs[e];env_on=True
                else:
                    wave = checked(number(), 0, 255, "wave number")
                    if wave not in (pcms if pcm_mode else waves): fail(line, f"undefined instrument {wave}")
            elif ch == "p":
                left = checked(number(), 0, 15, "left pan")
                while i < len(s) and s[i].isspace(): i += 1
                if i >= len(s) or s[i] != ",": fail(line, "expected pL,R")
                i += 1
                right = checked(number(), 0, 15, "right pan")
                pan = left * 16 + right
            elif ch in "&~^":
                if not notes or notes[-1].pitch is None or tie_pending:
                    fail(line,"tie/length change requires preceding pitched note")
                direct=i<len(s) and s[i]=="#"
                if direct:
                    i+=1;length_change=checked(number(),1,65535,"clock length")
                else:
                    denom=number(False)
                    length_change=clock//checked(denom,1,clock,"length") if denom is not None else None
                if length_change is None:
                    if ch!="&":fail(line,"expected length after ~")
                    notes[-1]=replace(notes[-1],tied=True)
                    tie_pending=True
                else:
                    add=length_change
                    while i<len(s) and s[i]==".":
                        add//=2;length_change+=add;i+=1
                    delta=length_change if ch in "&^" else -length_change
                    new_length=notes[-1].duration+delta
                    if new_length<=0:fail(line,"invalid note length after extension/subtraction")
                    notes[-1]=replace(notes[-1],duration=new_length,gate=gate_length(new_length))
                    time+=delta
            elif ch=="_":
                if not notes or notes[-1].pitch is None or notes[-1].pcm or tie_pending or notes[-1].bend_to is not None:
                    fail(line,"bend requires preceding pitched note")
                bo=octave
                while i<len(s):
                    if s[i].isspace():i+=1;continue
                    if s[i]=="o":i+=1;bo=checked(number(),1,8,"bend octave");continue
                    if s[i] in "<>":bo=checked(bo+(1 if s[i]==">" else -1),1,8,"bend octave");i+=1;continue
                    break
                if i>=len(s) or s[i] not in NOTE:fail(line,"expected bend target")
                dest=NOTE[s[i]];i+=1
                while i<len(s) and s[i] in "+-":dest+=1 if s[i]=="+" else -1;i+=1
                target=checked((bo+1)*12+dest+transpose,24,119,"bend pitch")
                notes[-1]=replace(notes[-1],bend_to=target)
            elif ch == "L":
                if loop is not None: fail(line, "multiple loop markers")
                loop = time
            elif ch in "cdefgabrx":
                shift = 0
                while i < len(s) and s[i] in "+-" and ch != "r":
                    shift += -1 if s[i] == "-" else 1; i += 1
                direct=i<len(s) and s[i]=="#"
                if direct:
                    i+=1;dur=checked(number(),1,65535,"clock length")
                else:
                    denom=number(False)
                    dur=clock//checked(denom,1,clock,"length") if denom is not None else length
                add = dur
                while i < len(s) and s[i] == ".":
                    add //= 2
                    dur += add
                    i += 1
                pitch = None if ch == "r" else last_pitch if ch=="x" else (octave+1)*12+NOTE[ch]+shift+transpose
                if ch=="x" and pitch is None:fail(line,"x requires preceding pitched note")
                if pitch is not None:
                    if wave is None: fail(line, "select a defined waveform with @n before a note")
                    if not 24 <= pitch <= 119: fail(line, "pitch outside octaves 1..8")
                    last_pitch=pitch
                gate=gate_length(dur)
                if tie_pending and pitch is None:fail(line,"tie into rest unsupported")
                tie_pending=False
                effects=tuple(([ap] if ap_on else [])+([vp] if vp_on else [])+[ca[k] for k in sorted(ca_on)])
                if pitch is not None and (ap_on or vp_on) and (not env_on or env is None or env[5]!=0):
                    fail(line,"AP/VP requires an enabled ADSR with RR=0 (key-off)")
                if len({x[0] for x in effects})!=len(effects):fail(line,"duplicate active arpeggio command")
                if pitch is not None and pcm_mode and (env_on or effects or lfo_on or detune or noise_on):
                    fail(line,"PCM does not yet support envelopes, arpeggios, LFO, detune or noise")
                notes.append(Note(time,dur,pitch,wave or 0,volume,pan,gate,(128 if noise_on else 0)|noise,env if env_on else None,effects,detune=detune,lfos=tuple(lfos[k] for k in sorted(lfo_on)),pcm=pcm_mode))
                time += dur
            else:
                fail(line, f"unsupported command {ch!r} at column {i}")
    if tie_pending: raise CompileError("dangling tie")
    if loop is not None and loop == time:
        raise CompileError("loop must contain at least one note or rest")
    return merge_ties(notes,loop), time, loop, tempos

def period(pitch):
    freq = 440 * 2 ** ((pitch-69)/12)
    value = int(3579545 / (32 * freq))
    if not 1 <= value <= 4095: raise CompileError(f"out-of-range pitch {pitch}")
    return value

def envelope_spans(note, stop):
    """Generate timed logical-volume intervals in GWI clocks, no PSG writes."""
    start=note.start
    keyoff=start+note.gate
    if note.env is None:
        if note.volume: yield start,min(keyoff,stop),note.volume
        return
    sv,ar,dr,sl,sr,rr,step=note.env
    value=sv
    phase="attack"
    def settle(phase,value):
        # Zero-length stages do not consume time.
        while True:
            if phase=="attack" and (ar==0 or value>=31):
                phase,value="decay",31
            elif phase=="decay" and (dr==0 or value<=sl):
                phase,value="sustain",sl
            elif phase=="sustain" and (sr==0 or value<=0):
                phase,value="done",0
            else: return phase,value
    phase,value=settle(phase,value)
    now=start
    released=False
    def delay(phase):
        return {"attack":ar,"decay":dr,"sustain":sr,"release":rr,"done":0}[phase]
    next_step=now+delay(phase) if phase!="done" else stop
    while now<stop and phase!="done":
        end=min(stop,next_step,keyoff if not released else stop)
        level=max(0,value-(31-note.volume))
        if end>now and level>0: yield now,end,level
        now=end
        if now>=stop: break
        if not released and now>=keyoff:
            released=True
            if rr==0: break
            phase="release";value=max(0,value-step)
            if value==0: break
            next_step=now+rr
            continue
        if now==next_step:
            if phase=="attack": value=min(31,value+step)
            else: value=max(sl if phase=="decay" else 0,value-step)
            if phase=="release" and value==0: break
            phase,value=settle(phase,value)
            next_step=now+delay(phase) if phase!="done" else stop

def lfo_changes(spec,limit):
    delay,speed,step,depth,shape,reset,phase,_,_=spec
    v=0;direction=1 if step>=0 else -1
    if delay>=limit:return
    if shape==2:direction=1 if step>=0 else -1
    for t in range(delay,limit,speed):
        if shape==2:
            v=step if direction>0 else depth
            direction=-direction
        else:
            v+=abs(step)*direction
            if (direction>0 and v>=depth) or (direction<0 and v<=-depth):
                if shape==0:
                    v=depth*direction
                    direction=-direction
                elif shape==1:v=-depth*direction
                else:
                    v=depth*direction
                    yield t,v+phase
                    return
        yield t,v+phase

def bend_changes(note):
    target=note.bend_to
    if target is None or target==note.pitch:return
    count=abs(target-note.pitch)
    if note.duration<2:raise CompileError("bend too short")
    sign=1 if target>note.pitch else -1
    # Allocate bend clocks across semitone intervals. Each interval interpolates
    # between its two hardware periods rather than between endpoint frequencies.
    time=0;carry=Fraction(1)
    for k in range(count):
        carry+=Fraction(note.duration-1,count)
        slots=int(carry)
        carry-=slots
        a=period(note.pitch+k*sign);b=period(note.pitch+(k+1)*sign)
        for j in range(slots):
            yield time,int(a+Fraction((b-a)*j,slots))-period(note.pitch)
            time+=1
    if time<note.duration:yield time,period(target)-period(note.pitch)

def modulate_raw(note,stop):
    """Combine logical volume, frequency-delta and command-arpeggio segments."""
    base=list(envelope_spans(note,stop))
    if not note.effects and not note.lfos and note.bend_to is None:
        for a,b,v in base: yield a,b,v,note.detune,note.noise
        return
    if not base: return
    stop=max(b for a,b,v in base)
    changes={}
    for cmd,pat in note.effects:
        for t,v in pattern_changes(pat,stop-note.start):
            changes.setdefault(note.start+t,[]).append((cmd,v))
    for slot,(kind,spec) in enumerate(note.lfos):
        for t,v in lfo_changes(spec,stop-note.start):
            changes.setdefault(note.start+t,[]).append((("v" if kind=="T" else "f")+str(slot),v))
    for t,v in bend_changes(note):
        if note.start+t<stop:changes.setdefault(note.start+t,[]).append(("bend",v))
    # Keep volume data within the ADSR's key-on envelope. Positive accumulated
    # offsets could resurrect a note on key-off in upstream, so reject them.
    events=set(changes)
    for a,b,_ in base: events.update((a,b))
    events.update((note.start,stop))
    now=sorted(events)
    vdelta=fdelta=bend=0
    lfo_v={};lfo_f={}
    noise=note.noise
    idx=0
    for a,b in zip(now,now[1:]):
        for cmd,v in changes.get(a,[]):
            if cmd=="pitch":fdelta+=v
            elif cmd=="volume":
                vdelta+=v
                if vdelta>0: raise CompileError("VAR positive accumulated volume shift is unsupported")
            elif cmd=="P": noise=(noise&31)|(128 if v else 0)
            elif cmd=="w": noise=(noise&128)|v
            elif cmd=="bend":bend=v
            elif cmd.startswith("v"):lfo_v[cmd]=v
            elif cmd.startswith("f"):lfo_f[cmd]=v
        while idx<len(base) and base[idx][1]<=a:idx+=1
        if idx<len(base) and base[idx][0]<=a<base[idx][1]:
            v=max(0,min(31,base[idx][2]+vdelta+sum(lfo_v.values())))
            if v:yield a,b,v,fdelta+bend+note.detune+sum(lfo_f.values()),noise

def tied_spans(note,stop):
    changes=note.pitch_changes
    for a,b,v,d,n in modulate_raw(note,stop):
        current=note.pitch
        for t,p in changes:
            if t<=a:current=p
            elif t<b:
                yield a,t,v,d+period(current)-period(note.pitch),n
                a=t
                current=p
            else:break
        yield a,b,v,d+period(current)-period(note.pitch),n

def modulate(note,stop):
    previous=None
    for a,b,v,d,n in tied_spans(note,stop):
        if previous is not None and previous[1]==a and previous[2:]==(v,d,n):
            previous=(previous[0],b,v,d,n)
        else:
            if previous is not None: yield previous
            previous=(a,b,v,d,n)
    if previous is not None: yield previous

def bank_pointer(offset):
    """Physical bank and CPU window address of an event byte offset."""
    bank=1+offset//BANK_SIZE
    if bank>=MAX_BANKS:raise CompileError("song exceeds 1 MiB ROM")
    return struct.pack("<HB",0x4000+offset%BANK_SIZE,bank)

def pack_repeats(records,base=0):
    """Greedy exact-repeat packing of quantized event records.

    Uses a single loop level, up to 255 repetitions and 128-event body.
    A partial final copy becomes a last-iteration escape. Never approximate
    event values or durations, and never search across an external L boundary.
    """
    encoded=bytearray();i=0;n=len(records)
    while i<n:
        best=None
        for size in range(1,min(128,(n-i)//2)+1):
            if records[i]!=records[i+size]:continue
            body=records[i:i+size]
            count=1
            while count<255 and i+(count+1)*size<=n and records[i+count*size:i+(count+1)*size]==body:
                count+=1
            if count<2:continue
            partial=0
            if count<255:
                while partial<size-1 and i+count*size+partial<n and records[i+count*size+partial]==body[partial]:
                    partial+=1
            consumed=count*size+partial
            saved=consumed-(size+2+(1 if partial else 0))
            if saved>0 and (best is None or saved>best[0]):
                best=(saved,size,count,partial)
        if best is None:
            encoded.extend(records[i]);i+=1;continue
        _,size,count,partial=best
        body=records[i:i+size]
        encoded.extend(bytes((0,0,1,count+(1 if partial else 0),0,0,0,0)))
        if partial:
            encoded.extend(b"".join(body[:partial]))
            # target = after ESCAPE + remaining body + END.
            target=base+len(encoded)+(size-partial+2)*8
            encoded.extend(b"\0\0\3"+bank_pointer(target)+b"\0\0")
            encoded.extend(b"".join(body[partial:]))
        else:
            encoded.extend(b"".join(body))
        encoded.extend(b"\0\0\2\0\0\0\0\0")
        i+=count*size+partial
    return bytes(encoded)

def pad_rom(rom):
    banks=(len(rom)+BANK_SIZE-1)//BANK_SIZE
    banks=1 << (banks-1).bit_length()
    return bytes(rom)+b"\xff"*(banks*BANK_SIZE-len(rom))

def display_title(title, fallback=""):
    """The built-in font supports printable ASCII; use the file name if needed."""
    def ascii_title(value):
        return "".join(c if 32 <= ord(c) < 127 else "?" for c in value.upper()).strip()
    label=ascii_title(title or "")
    if not any(c.isalnum() for c in label):
        label=ascii_title(fallback)
    return (label if any(c.isalnum() for c in label) else "UNTITLED")[:28].encode("ascii")

def attach_player(rom, driver, player, title, fallback="", autostart=False):
    # Verify that the player template was assembled against this exact driver.
    # Only the reserved player stub/IRQ1/reset vectors differ from the HES ROM.
    if (len(player)!=2*BANK_SIZE
            or player[:0x700]!=driver[:0x700]
            or player[0x7fe:BANK_SIZE]!=driver[0x7fe:BANK_SIZE]
            or driver[0x700:0x7fe]!=b"\xff"*0xfe
            or player[0x700:0x702]!=b"\x78\xd4"
            or player[0x720]!=0x48):
        raise CompileError("player template does not match driver")
    bank=(len(rom)+BANK_SIZE-1)//BANK_SIZE
    if bank>=MAX_BANKS:
        raise CompileError("no room for player bank; use --no-player")
    pce=bytearray(rom)
    pce[0x700:0x7fe]=player[0x700:0x7fe]
    pce[0x7fe]=bank
    struct.pack_into("<H",pce,0x1ff8,0xe720)
    struct.pack_into("<H",pce,0x1ffe,0xe700)
    pce.extend(b"\xff"*(bank*BANK_SIZE-len(pce)))
    display=bytearray(player[BANK_SIZE:])
    display[0x1fc0:0x1fc0+29]=display_title(title,fallback).ljust(29,b"\x00")
    display[0x1fe0]=int(bool(autostart))
    pce.extend(display)
    return pad_rom(pce)

def compile_gwi(text, driver, compress=True, base_dir=None, player=None, fallback_title="", autostart=False):
    if len(driver) != 8192 or driver[:1] != b"\x78":
        raise CompileError("invalid driver template")
    clock, waves, pcms, envs, arps, vars_, cars, tracks, title = parse_source(text,base_dir)
    parsed = [parse_track(t, clock, waves, pcms, envs, arps, vars_, cars, i+1) for i,t in enumerate(tracks)]
    tm={0:120}
    explicit={}
    for _,_,_,changes in parsed:
        for at,value in changes:
            if at in explicit and explicit[at]!=value:raise CompileError(f"conflicting tempo at clock {at}")
            explicit[at]=value
    tm.update(explicit)
    tempo=tm[0]
    active = [t for t in parsed if t[0]]
    if not active: raise CompileError("no notes or rests")
    loops = {(t[1], t[2]) for t in active}
    if any(t[2] is not None for t in active) and (len(loops) != 1 or any(t[2] is None for t in active)):
        raise CompileError("looping tracks must have the same length and L position")
    times=sorted(tm)
    rates=[Fraction(240,tm[t]*clock)*TICK_RATE for t in times]
    ticks=[Fraction(0)]
    for i in range(1,len(times)):
        ticks.append(ticks[-1]+(times[i]-times[i-1])*rates[i-1])
    def tick(n):
        i=bisect_right(times,n)-1
        return round(ticks[i]+(n-times[i])*rates[i])
    used=sorted({n.wave for t,*_ in parsed for n in t if n.pitch is not None and n.volume and not n.pcm})
    pcm_channels=[i for i,(t,*_) in enumerate(parsed) if any(n.pcm and n.pitch is not None and n.volume for n in t)]
    if len(pcm_channels)>1:raise CompileError("only one PCM track supported in this prototype")
    if pcm_channels:
        # A long wave-RAM upload within the fast PCM timer IRQ can exceed one
        # sample interval. First-version validation bounds simultaneous uploads.
        wave_tracks=[[n for n in t if n.pitch is not None and n.volume and not n.pcm] for t,*_ in parsed]
        active_waves=[t for t in wave_tracks if t]
        if len(active_waves)>1:
            if any(t[0].start!=0 or len({n.wave for n in t})!=1 for t in active_waves):
                raise CompileError("mixed PCM with multiple PSG tracks requires each waveform fixed from time zero")
            if wave_tracks[pcm_channels[0]]:
                raise CompileError("PCM/PSG switching on the PCM track with multiple PSG tracks unsupported")

    pcm_keys=sorted({(n.wave,n.pitch) for t,*_ in parsed for n in t if n.pcm and n.pitch is not None and n.volume})
    if len(pcm_keys)+len(used)>255:raise CompileError("too many instruments")
    pcm_data={}
    for key in pcm_keys:
        freq,gain,values=pcms[key[0]]
        step=freq*2**((key[1]-60)/12)/float(PCM_RATE)
        length=math.ceil(len(values)/step)
        if not 1<=length<=65535:raise CompileError("resampled PCM exceeds 65535 samples")
        pcm_data[key]=bytes(max(0,min(31,round((values[min(int(i*step),len(values)-1)]*gain/100+1)*15.5))) for i in range(length))
    pcm_ids={key:len(used)+i for i,key in enumerate(pcm_keys)}
    ids={w:i for i,w in enumerate(used)}
    header=bytearray(36+WAVE_TABLE_SIZE)
    for w in used:
        addr=ROM_BASE+SONG+len(header)
        if SONG+len(header)+32>LIMIT: raise CompileError("too many waveforms for fixed bank")
        struct.pack_into("<H",header,36+ids[w]*2,addr)
        header.extend(waves[w])
    pcm_desc={}
    for key in pcm_keys:
        if SONG+len(header)+3>LIMIT:raise CompileError("PCM descriptor table full")
        struct.pack_into("<H",header,36+pcm_ids[key]*2,ROM_BASE+SONG+len(header))
        pcm_desc[key]=len(header)
        header.extend(b"\x00"*3)
    data=bytearray()
    def pointer(offset):
        header[offset:offset+3]=bank_pointer(len(data))
    trace=[]
    for channel,(notes,end,loop,_) in enumerate(parsed):
        pointer(channel*3)
        records=[]
        loop_idx=None
        def emit(a,b,n,vol,fdelta=0,noise_override=None):
            nonlocal loop_idx
            if b<=a: return
            if loop is not None and a<loop<b:
                emit(a,loop,n,vol,fdelta,noise_override)
                emit(loop,b,n,vol,fdelta,noise_override)
                return
            if a==loop and loop_idx is None:
                loop_idx=len(records)
            ta,tb=tick(a),tick(b)
            if tb<=ta: return
            if n.pcm and vol:
                key=(n.wave,n.pitch)
                f=len(pcm_data[key]);instrument=pcm_ids[key]
                if tb-ta>65535:raise CompileError("PCM gate too long")
                vol|=128
            else:
                f=max(0,min(4095,period(n.pitch)+fdelta)) if vol else 0
                instrument=ids[n.wave] if vol else 0
            pan=n.pan
            noise=(n.noise if noise_override is None else noise_override) if vol and not n.pcm else 0
            while tb>ta:
                duration=min(65535,tb-ta)
                if len(records)>=1_000_000:raise CompileError("too many logical events in track")
                records.append(struct.pack("<HHBBBB",duration,f,instrument,vol,pan,noise))
                trace.append((channel+1,ta,duration,f,vol,pan,noise))
                ta+=duration
        cursor=0
        for idx,n in enumerate(notes):
            if n.pitch is None:
                a=max(cursor,n.start);b=n.start+n.duration
                emit(a,b,n,0);cursor=max(cursor,b)
                continue
            if tick(n.start+n.duration)==tick(n.start):
                raise CompileError(f"H{channel+1}: note shorter than one driver tick")
            stop=n.start+n.duration
            if n.env is not None:
                next_note=next((x.start for x in notes[idx+1:] if x.pitch is not None),end)
                stop=next_note
                if loop is not None and n.start<loop<stop: stop=loop
            cursor=n.start
            for a,b,v,fdelta,noise in modulate(n,stop):
                emit(cursor,a,n,0)
                emit(a,b,n,v,fdelta,noise)
                cursor=b
            # Keep release tails through following rests, but don't stretch silence
            # when no more envelope changes occur.
            cursor=max(cursor,n.start)
            silence_end=max(cursor,n.start+n.duration)
            emit(cursor,silence_end,n,0)
            cursor=silence_end
        if loop is not None and loop_idx is None:raise CompileError("loop has no representable event")
        def pack(records):
            return pack_repeats(records,len(data)) if compress else b"".join(records)
        if loop_idx is not None:
            data.extend(pack(records[:loop_idx]))
            pointer(18+channel*3)
            data.extend(pack(records[loop_idx:]))
        else:data.extend(pack(records))
        data.extend(b"\x00"*8)
    if pcm_keys:
        # Keep PCM sample storage apart from song-event streams.
        data.extend(b"\xff"*((-len(data))%BANK_SIZE))
        for key in pcm_keys:
            offset=len(data)
            bank=1+offset//BANK_SIZE
            if bank>=MAX_BANKS:raise CompileError("PCM exceeds ROM capacity")
            struct.pack_into("<HB",header,pcm_desc[key],0x6000+offset%BANK_SIZE,bank)
            data.extend(pcm_data[key])
    if len(data)>(MAX_BANKS-1)*BANK_SIZE: raise CompileError("song exceeds 1 MiB ROM")
    rom=bytearray(driver)
    rom[0x7ff]=1 if pcm_keys else 0
    rom[SONG:SONG+len(header)]=header
    rom.extend(data)
    # Construct HES from the original audio-only driver and data.
    audio_rom=pad_rom(rom)
    hes=b"HESM"+bytes([0,0])+struct.pack("<H",0xe000)+bytes([255,248,1,0,0,0,0,0])
    hes+=b"DATA"+struct.pack("<III",len(audio_rom),0,0)+audio_rom
    pce=attach_player(rom,driver,player,title,fallback_title,autostart) if player is not None else audio_rom
    return pce,hes,trace,tempo,title

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("-o","--output",type=Path)
    parser.add_argument("--version",action="version",version=VERSION)
    parser.add_argument("--no-compress",action="store_true",help="disable native repeat packing")
    parser.add_argument("--no-player",action="store_true",help="emit a PCE ROM without a display bank")
    parser.add_argument("--auto-start",action="store_true",help="start PCE playback immediately instead of waiting for RUN")
    args=parser.parse_args()
    try:
        template=Path(__file__).with_name("driver.pce")
        player=None if args.no_player else template.with_name("player.pce").read_bytes()
        rom,hes,trace,tempo,title=compile_gwi(args.input.read_text(encoding="utf-8-sig"),template.read_bytes(),compress=not args.no_compress,base_dir=args.input.resolve().parent,player=player,fallback_title=args.input.stem,autostart=args.auto_start)
        base=args.output or args.input.with_suffix("")
        base.parent.mkdir(parents=True,exist_ok=True)
        base.with_suffix(".pce").write_bytes(rom)
        base.with_suffix(".hes").write_bytes(hes)
        import csv
        with base.with_suffix(".csv").open("w",newline="",encoding="utf-8") as f:
            writer=csv.writer(f)
            writer.writerow(("channel","start_tick","duration_ticks","period","volume","pan","noise"))
            writer.writerows(trace)
        print(f"{title or args.input.stem}: tempo={tempo}, {len(trace)} events, PCE={len(rom)} bytes, HES={len(hes)} bytes")
    except (CompileError,OSError,UnicodeError) as ex:
        parser.exit(1,f"Error: {ex}\n")

if __name__=="__main__":
    main()
