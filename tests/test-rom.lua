-- Mesen headless test: observe native PSG bus writes, not merely ROM header.
local selected=0
local reg={}
local count={}
local wave={}
local fail=false
for i=0,5 do reg[i]={lo=0,hi=0,pan=0}; count[i]=0; wave[i]=0 end
local expected={
  [0]={{427,240,20},{427,240,20}},
  [1]={{380,15,20},{339,15,20}},
  [2]={{339,204,18},{285,204,18}},
  [3]={{320,200,20},{226,200,20}},
  [4]={{570,140,18},{855,140,18}},
  [5]={{508,204,20},{678,204,20}}
}
emu.addMemoryCallback(function(a,v)
    if a==0x0800 then selected=v & 7; return end
    if selected>5 then return end
    local r=reg[selected]
    if a==0x0802 then r.lo=v
    elseif a==0x0803 then r.hi=v
    elseif a==0x0805 then r.pan=v
    elseif a==0x0806 then wave[selected]=wave[selected]+1
    elseif a==0x0804 and (v & 128)~=0 then
        count[selected]=count[selected]+1
        local e=expected[selected][count[selected]]
        if not e or math.abs((r.lo+256*r.hi)-e[1])>1 or r.pan~=e[2] or (v&31)~=e[3] then fail=true end
    end
end,emu.callbackType.write,0x0800,0x0806)
local frame=0
emu.addEventCallback(function()
    frame=frame+1
    if frame==340 then
        for i=0,5 do if count[i]~=2 or wave[i]~=32 then fail=true end end
        for i=0,5 do emu.log(string.format("H%d key-ons=%d wave samples=%d",i+1,count[i],wave[i])) end
        emu.log(fail and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
