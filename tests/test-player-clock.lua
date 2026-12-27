-- Run with a looping ROM, e.g. output/test-loop.pce.
local frame=0
local ram=emu.memType.pceMemory
local mem=emu.memType.pceVideoRam
local bad=false
local function write(a,v) emu.write(a,v,ram) end
local function elapsed()
    return string.format("%d%d:%d%d",emu.read(0x2251,ram),emu.read(0x2252,ram),emu.read(0x2254,ram),emu.read(0x2255,ram))
end
emu.addEventCallback(function()
    frame=frame+1
    if frame==100 then
        write(0x2251,0);write(0x2252,0);write(0x2254,5);write(0x2255,9);write(0x2250,59)
    elseif frame==103 then
        if elapsed()~="01:00" then bad=true end
        emu.log("rollover "..elapsed())
        write(0x2251,9);write(0x2252,9);write(0x2254,5);write(0x2255,9);write(0x2250,59)
    elseif frame==106 then
        emu.log("maximum "..elapsed())
        if elapsed()~="99:59" then bad=true end
        emu.log(bad and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
