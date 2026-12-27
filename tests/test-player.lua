-- Run with output/test-six.pce. Validate the native BAT and player state.
local frame=0
local bad=false
local mem=emu.memType.pceVideoRam
local ram=emu.memType.pceMemory
local function tile(x,y)
    return emu.read16(2*(32*y+x),mem)
end
local function check(condition,message)
    if not condition then bad=true;emu.log("FAIL "..message) end
end
local function text(x,y,expected)
    for i=1,#expected do
        check(tile(x+i-1,y)==0x100+expected:byte(i)-32,"text "..expected.." position "..i)
    end
end
local function clock(expected)
    for i=1,5 do
        local n=expected:sub(i,i)
        local d=n==":" and 10 or tonumber(n)
        for row=0,1 do
            for col=0,1 do
                check(tile(11+2*(i-1)+col,16+row)==0x1160+4*d+2*row+col,
                    "clock "..expected.." glyph "..i)
            end
        end
    end
end
emu.addEventCallback(function()
    frame=frame+1
    if frame==130 then
        text(9,3,"PCE-GWI PLAYER")
        text(2,10,"SIX CHANNEL TEST")
        text(11,20," PLAYING  ")
        clock("00:02")
        check(emu.read(0x2256,ram)==1,"playing state")
        -- VCE backdrop/overscan color $100 must match BG color 0.
        local pal=emu.memType.pcePaletteRam
        check(emu.read16(0,pal)==1,"BG palette color 0")
        check(emu.read16(0x200,pal)==1,"overscan palette color $100")
        -- Font character A has a nonzero plane-0 row; the second plane is zero.
        local a=0x2000+(string.byte("A")-32)*32
        check(emu.read(a,mem)~=0 and emu.read(a+1,mem)==0,"font upload")
        emu.log("PLAYING 00:02 verified")
    elseif frame==500 then
        text(11,20," FINISHED ")
        clock("00:07")
        check(emu.read(0x2256,ram)==3,"finished state")
    elseif frame==560 then
        clock("00:07")
        emu.log("FINISHED 00:07; clock stopped")
        emu.log(bad and "ROM_FAIL" or "ROM_PASS")
    end
end,emu.eventType.endFrame)
