local ch=0
local low,high=0,0
local count=0
local wave=0
local bad=false
emu.addMemoryCallback(function(a,v)
 if a==0x0800 then ch=v&7;return end
 if ch~=0 then return end
 if a==0x0802 then low=v
 elseif a==0x0803 then high=v
 elseif a==0x0806 then wave=wave+1
 elseif a==0x0804 and (v&128)~=0 then
  count=count+1
  local expected
  if count<=1000 then expected=count%2==1 and 427 or 380
  else expected=count%2==1 and 339 or 320 end
  if low+high*256~=expected or (v&31)~=20 then bad=true end
 end
end,emu.callbackType.write,0x0800,0x0806)
local finished=false
emu.addEventCallback(function()
 if count>=1240 and not finished then
  finished=true
  emu.log(string.format("key-ons=%d wave writes=%d",count,wave))
  emu.log((not bad and wave==32) and "ROM_PASS" or "ROM_FAIL")
 end
end,emu.eventType.endFrame)
