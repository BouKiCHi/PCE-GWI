"""Compare compiled event trace to a HuC6280-only VGM from the same test input."""
import argparse
import csv
import gzip
import struct
from fractions import Fraction
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from gwi2pce import TICK_RATE

def decode_vgm(data, grid=None):
    if data[:2]==b"\x1f\x8b": data=gzip.decompress(data)
    if data[:4]!=b"Vgm ": raise ValueError("not VGM")
    off=struct.unpack_from("<I",data,0x34)[0]
    i=0x34+off if off else 0x40
    samples=0
    pending=0
    ch=0
    regs=[[0]*16 for _ in range(6)]
    # Build intervals only after all register writes at the same timestamp.
    segments=[[] for _ in range(6)]
    def wait(n):
        nonlocal samples
        for idx,r in enumerate(regs):
            if r[4]&0x40: raise ValueError("DDA unsupported")
            vol=r[4]&31 if r[4]&128 else 0
            if vol==0: continue
            state=(r[2]+(r[3]&15)*256,vol,r[5],r[7] if idx>=4 and r[7]&128 else 0)
            rows=segments[idx]
            if rows and rows[-1][1]==samples and rows[-1][2:]==state:
                rows[-1]=(rows[-1][0],samples+n,*state)
            else:
                rows.append((samples,samples+n,*state))
        samples+=n
    while i<len(data):
        op=data[i];i+=1
        if op in (0x66,0xb9) and pending:
            wait(round(pending/grid)*grid if grid else pending)
            pending=0
        if op==0x66: return samples,segments
        if op==0x61:
            n=struct.unpack_from("<H",data,i)[0];i+=2;pending+=n
        elif op==0x62: pending+=735
        elif op==0x63: pending+=882
        elif 0x70<=op<=0x7f: pending+=(op&15)+1
        elif op==0xb9:
            a,v=data[i:i+2];i+=2
            if a>=16: raise ValueError("secondary chip unsupported")
            if a==0: ch=v&7
            elif ch<6: regs[ch][a]=v
        else: raise ValueError(f"unsupported VGM opcode {op:02x}")
    raise ValueError("missing VGM end")

def compare(trace,vgm,grid=None):
    total,expected=decode_vgm(vgm.read_bytes(),grid)
    actual=[[] for _ in range(6)]
    end=0
    for row in csv.DictReader(trace.open(encoding="utf-8")):
        ch,start,dur,period,vol,pan=(int(row[k]) for k in ("channel","start_tick","duration_ticks","period","volume","pan"))
        if vol&128:raise ValueError("PCM stream comparison requires dedicated DDA test")
        end=max(end,start+dur)
        if not vol: continue
        noise=int(row.get("noise",0));state=(period,vol,pan,noise if noise&128 else 0)
        items=actual[ch-1]
        if items and items[-1][1]==start and items[-1][2:]==state:
            items[-1]=(items[-1][0],start+dur,*state)
        else: items.append((start,start+dur,*state))
    errors=[]
    max_error=0
    count=0
    for ch,(a,e) in enumerate(zip(actual,expected),1):
        if len(a)!=len(e):
            errors.append(f"H{ch} interval counts differ: {len(a)} vs {len(e)}")
        for row,ref in zip(a,e):
            count+=1
            if row[2:]!=ref[2:]: errors.append(f"H{ch} state {row[2:]} vs {ref[2:]}")
            for tick,smp in zip(row[:2],ref[:2]):
                delta=abs(float(tick/TICK_RATE)-smp/44100)
                max_error=max(max_error,delta)
                if delta>float(1/TICK_RATE): errors.append(f"H{ch} timing error {delta*1000:.3f}ms")
    delta=abs(float(end/TICK_RATE)-total/44100)
    if delta>float(1/TICK_RATE): errors.append(f"total duration error {delta*1000:.3f}ms")
    print(f"{count} sounding intervals; max timing difference {max_error*1000:.3f} ms; duration PCE={float(end/TICK_RATE):.6f}s VGM={float(total/44100):.6f}s")
    for e in errors: print(e)
    return not errors

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace",type=Path)
    p.add_argument("vgm",type=Path)
    p.add_argument('--clock-grid',nargs=2,type=int,metavar=('TEMPO','CLOCK'),help='compare ideal clock times, separately from actual VGM waits')
    a=p.parse_args()
    grid=Fraction(44100*240,a.clock_grid[0]*a.clock_grid[1]) if a.clock_grid else None
    if grid: print('Clock-grid comparison (VGM wait quantization normalized)')
    raise SystemExit(0 if compare(a.trace,a.vgm,grid) else 1)
