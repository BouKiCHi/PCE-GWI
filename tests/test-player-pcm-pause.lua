-- Run the two-note auto-start PCM fixture (isolated or mixed PSG).
local frame=0
local buttons=0
local sel=0
local bad=false
local ch=0
local active=false
local note=0
local n=0
local timer=0
local master=0
local pausedN
local rom=emu.memType.pcePrgRom
local ram=emu.memType.pceMemory
local function r8(a) return emu.read(a,rom) end
local function r16(a) return r8(a)+256*r8(a+1) end
local event=r8(0x800+5*3+2)*8192+r16(0x800+5*3)-0x4000
local expected={}
for i=1,2 do
    local length=r16(event+2)
    local desc=r16(0x824+r8(event+4)*2)-0xe000
    expected[i]={length=length,off=r8(desc+2)*8192+r16(desc)-0x6000}
    event=event+16
end
local function check(cond,msg)
    if not cond then bad=true;emu.log("FAIL "..msg) end
end
emu.addMemoryCallback(function(a,v) sel=v&3 end,emu.callbackType.write,0x1000,0x1000)
emu.addMemoryCallback(function(a,v)
    return (v&0xf0)|(sel==0 and ((~buttons)&0xf) or 0xf)
end,emu.callbackType.read,0x1000,0x1000)
emu.addMemoryCallback(function(a,v) timer=v&1 end,emu.callbackType.write,0x0c01,0x0c01)
emu.addMemoryCallback(function(a,v)
    if a==0x0800 then ch=v&7;return end
    if a==0x0801 then master=v;return end
    if ch~=5 then return end
    if a==0x0804 then
        if (v&0xc0)==0xc0 then
            if active then check(n==expected[note].length,"previous sample length") end
            note=note+1;n=0;active=true
        elseif active then
            check(n==expected[note].length,"sample length")
            emu.log("note "..note.." samples "..n)
            active=false
        end
    elseif a==0x0806 and active then
        n=n+1
        if not expected[note] or n>expected[note].length or v~=r8(expected[note].off+n-1) then
            if not bad then emu.log("FAIL sample data") end
            bad=true
        end
    end
end,emu.callbackType.write,0x0800,0x0806)
emu.addEventCallback(function()
    frame=frame+1
    if frame==5 then buttons=8
    elseif frame==10 then
        check(emu.read(0x2256,ram)==2 and timer==0 and master==0,"PCM paused")
        check(active and n>0 and n<expected[1].length,"pause during sample")
        pausedN=n;buttons=0
        emu.log("paused at sample "..n)
    elseif frame==40 then
        check(n==pausedN and active,"PCM pointer frozen")
        buttons=8
    elseif frame==45 then
        check(emu.read(0x2256,ram)==1 and timer==1 and master==255,"PCM resumed")
        check(n>pausedN,"PCM pointer advanced")
        buttons=0
    elseif frame==180 then
        check(note==2 and not active,"both notes complete")
        emu.log(bad and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
