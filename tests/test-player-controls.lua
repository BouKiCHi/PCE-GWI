-- Run a default (RUN-waiting) output/test-six-manual.pce.
-- Supply deterministic joypad input through the controller register callback.
local frame=0
local bad=false
local buttons=0
local timer=0
local master=0
local keyons=0
local timerStarts=0
local timerAcks=0
local pausedSnapshot
local pausedAcks
local pausedKeyons
local mem=emu.memType.pceMemory
local vram=emu.memType.pceVideoRam
local function read(a) return emu.read(a,mem) end
local function check(cond,msg)
    if not cond then bad=true;emu.log("FAIL "..msg) end
end
local function checkState(n,msg)
    check(read(0x2256)==n,msg.." state "..read(0x2256))
end
local function snapshot()
    local values={}
    for a=0x2200,0x2249 do values[#values+1]=read(a) end
    for a=0x2250,0x2255 do values[#values+1]=read(a) end
    return table.concat(values,",")
end
local function clock()
    return string.format("%d%d:%d%d",read(0x2251),read(0x2252),read(0x2254),read(0x2255))
end
local function status(expected)
    for i=1,#expected do
        check(emu.read16(2*(20*32+11+i-1),vram)==0x100+expected:byte(i)-32,"status "..expected.." index "..i)
    end
end
-- The test also checks SEL/CLR so a direction read cannot trigger RUN.
local selectClear=0
emu.addMemoryCallback(function(a,v) selectClear=v&3 end,emu.callbackType.write,0x1000,0x1000)
emu.addMemoryCallback(function(a,v)
    if selectClear==0 then return (v&0xf0)|((~buttons)&0x0f) end
    return (v&0xf0)|0x0f
end,emu.callbackType.read,0x1000,0x1000)
emu.addMemoryCallback(function(a,v)
    timer=v&1
    if timer==1 then timerStarts=timerStarts+1 end
end,emu.callbackType.write,0x0c01,0x0c01)
emu.addMemoryCallback(function(a,v) timerAcks=timerAcks+1 end,emu.callbackType.write,0x1403,0x1403)
emu.addMemoryCallback(function(a,v)
    if a==0x0801 then master=v
    elseif a==0x0804 and (v&128)~=0 then keyons=keyons+1 end
end,emu.callbackType.write,0x0801,0x0804)
emu.addEventCallback(function()
    frame=frame+1
    if frame==20 then
        checkState(0,"initial")
        check(timer==0 and master==0 and keyons==0 and timerAcks==0,"ready silent")
        status("PRESS RUN ")
        check(clock()=="00:00","ready clock")
        buttons=8
    elseif frame==30 then
        checkState(1,"RUN")
        check(timer==1 and master==255 and timerStarts==1,"RUN held starts once")
        status(" PLAYING  ")
        buttons=0
    elseif frame==150 then
        check(clock()=="00:02","running clock "..clock())
        buttons=8
    elseif frame==158 then
        checkState(2,"pause")
        status(" PAUSED   ")
        check(timer==0 and master==0,"pause silent")
        pausedSnapshot=snapshot();pausedAcks=timerAcks;pausedKeyons=keyons
        buttons=0
    elseif frame==240 then
        checkState(2,"still paused")
        check(snapshot()==pausedSnapshot and timerAcks==pausedAcks and keyons==pausedKeyons,"paused clock and music position frozen")
        buttons=8
    elseif frame==250 then
        checkState(1,"resume")
        check(timer==1 and master==255 and timerStarts==2,"resume timer/master")
        buttons=0
    elseif frame==310 then
        check(clock()=="00:03","resumed clock "..clock())
        buttons=4
    elseif frame==320 then
        checkState(1,"restart")
        check(timerStarts==3 and clock()=="00:00","SELECT held restart once")
        buttons=0
    elseif frame==775 then
        checkState(3,"finished")
        check(clock()=="00:07" and timer==0 and master==0,"finished time/silence")
        status(" FINISHED ")
        buttons=8
    elseif frame==785 then
        checkState(1,"RUN after finished")
        check(clock()=="00:00" and timerStarts==4 and master==255,"restart after end")
        emu.log("READY, PLAY, PAUSE, RESUME, SELECT RESTART, FINISHED and RUN restart verified")
        emu.log(bad and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
