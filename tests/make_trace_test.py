"""Build a Mesen test for the compiler's logical event CSV."""
from pathlib import Path
import argparse,csv
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("trace",type=Path)
p.add_argument("lua",type=Path)
a=p.parse_args()
notes=[[] for _ in range(6)]
end=0
with a.trace.open(encoding="utf-8") as f:
    for row in csv.DictReader(f):
        ch,start,dur,period,vol,pan,noise=(int(row[k]) for k in ("channel","start_tick","duration_ticks","period","volume","pan","noise"))
        if vol&128:raise ValueError("PCM requires the dedicated DDA test")
        end=max(end,start+dur)
        if vol:notes[ch-1].append((start,period,vol,pan,noise if ch>=5 else 0))
lines=["local expected={"]
for i,x in enumerate(notes):
    lines.append(f"[{i}]={{"+",".join("{"+",".join(map(str,n))+"}" for n in x)+"},")
lines.append("}")
lines.append(f"local end_tick={end}")
lines.append("""
local selected=0
local tick_count=0
local counts={}
local regs={}
local bad=false
local finished=false
for i=0,5 do counts[i]=0;regs[i]={lo=0,hi=0,pan=0,noise=0,on=false} end
emu.addMemoryCallback(function(a,v) tick_count=tick_count+1 end,emu.callbackType.write,0x1403,0x1403)
emu.addMemoryCallback(function(a,v)
    if a==0x0800 then selected=v&7;return end
    if selected>5 then return end
    local s=regs[selected]
    if a==0x0802 then s.lo=v
    elseif a==0x0803 then s.hi=v
    elseif a==0x0805 then s.pan=v
    elseif a==0x0807 then s.noise=v
    elseif a==0x0804 then
        s.on=(v&128)~=0
        if s.on then
            counts[selected]=counts[selected]+1
            local e=expected[selected][counts[selected]]
            local t=math.max(0,tick_count-2)
            if not e or e[1]~=t or e[2]~=s.lo+256*s.hi or e[3]~=(v&31) or e[4]~=s.pan or e[5]~=s.noise then
                if not bad then emu.log(string.format("Mismatch H%d event %d tick %d (expected %s) period=%d vol=%d pan=%d noise=%d",selected+1,counts[selected],t,e and e[1] or "none",s.lo+256*s.hi,v&31,s.pan,s.noise)) end
                bad=true
            end
        end
    end
end,emu.callbackType.write,0x0800,0x0807)
emu.addEventCallback(function()
    if tick_count>=end_tick+2 and not finished then
        finished=true
        for i=0,5 do
            emu.log(string.format("H%d events %d/%d",i+1,counts[i],#expected[i]))
            if counts[i]~=#expected[i] or regs[i].on then bad=true end
        end
        emu.log(bad and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
""")
a.lua.write_text("\n".join(lines),encoding="utf-8")
