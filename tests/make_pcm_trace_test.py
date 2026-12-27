"""Generate a Mesen DDA sample verifier for the two-note PCM test fixture."""
import argparse
from pathlib import Path
import struct

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rom", type=Path)
    p.add_argument("lua", type=Path)
    args = p.parse_args()
    rom = args.rom.read_bytes()
    if len(rom) < 8192 or rom[0x7ff] != 1:
        p.error("expected a PCE-GWI PCM ROM")
    addr, bank = struct.unpack_from("<HB", rom, 0x800 + 5 * 3)
    off = bank * 8192 + addr - 0x4000
    expected = []
    for _ in range(2):
        duration, length, inst, volume, _, _ = struct.unpack_from("<HHBBBB", rom, off)
        if not duration or not volume & 128:
            p.error("expected the two-note H6 PCM fixture with one rest after each note")
        desc = struct.unpack_from("<H", rom, 0x824 + inst * 2)[0] - 0xe000
        addr2, bank2 = struct.unpack_from("<HB", rom, desc)
        sample = bank2 * 8192 + addr2 - 0x6000
        data = rom[sample:sample + length]
        if len(data) != length or any(x > 31 for x in data):
            p.error("invalid PCM data")
        expected.append(data)
        off += 16
    lua = "local expected={" + ",".join("{" + ",".join(map(str, d)) + "}" for d in expected) + "}\n"
    lua += """
local ch=0; local active=false; local note=0; local n=0; local bad=false; local first=0; local ack=0
local startacks={1,218*32+2}
emu.addMemoryCallback(function(a,v) ack=ack+1 end,emu.callbackType.write,0x1403,0x1403)
emu.addMemoryCallback(function(a,v)
 if a==0x0800 then ch=v&7;return end
 if ch~=5 then return end
 if a==0x0804 then
  local on=(v&0xc0)==0xc0
  if on then
   if active and n~=#expected[note] then bad=true end
   note=note+1;n=0;active=true
   if ack~=startacks[note] then bad=true end
   emu.log("start "..note.." ack "..ack)
  elseif active then
   if n~=#expected[note] then bad=true end
   active=false
   emu.log("end "..note.." samples "..n)
  end
 elseif a==0x0806 and active then
  n=n+1
  if not expected[note] or expected[note][n]~=v then bad=true end
  if n==1 then first=emu.getState()["cpu.cycleCount"]
  elseif expected[note] and n==#expected[note] then
   local cycles=emu.getState()["cpu.cycleCount"]-first
   local interval=cycles/(n-1)
   if math.abs(interval-1024)>8 then bad=true end
   emu.log("sample interval cycles "..tostring(interval))
  end
 end
end,emu.callbackType.write,0x0800,0x0806)
local frame=0
emu.addEventCallback(function()
 frame=frame+1
 if frame==125 then emu.log((not bad and note==2 and not active) and "ROM_PASS" or "ROM_FAIL") end
end,emu.eventType.endFrame)
"""
    args.lua.parent.mkdir(parents=True, exist_ok=True)
    args.lua.write_text(lua, encoding="utf-8")

if __name__ == "__main__":
    main()
