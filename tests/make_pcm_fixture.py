"""Generate original PCM fixtures locally (no external recordings)."""
import math
import wave
from pathlib import Path
root=Path(__file__).resolve().parent.parent
d=root/"output/pcm-probe"
d.mkdir(parents=True,exist_ok=True)
with wave.open(str(d/"test-tone.wav"),"wb") as w:
    w.setnchannels(1)
    w.setsampwidth(1)
    w.setframerate(8000)
    w.writeframes(bytes(round(128+100*math.sin(2*math.pi*440*i/8000)*math.exp(-i/900)) for i in range(1600)))
solo="{\nTitleName=PCM test\nClockCount=192\nFormat=VGM\n}\n'@ P 0,\"test-tone.wav\",8000,100,HuC6280\n'H6 T120 m1 @0 v31 p15,15 o4 c4 r4 g4 r4\n"
(d/"test-pcm.gwi").write_text(solo,encoding="utf-8-sig")
mixed=solo.replace("'H6 T120 m1 @0 v31 p15,15","'@ H 0,"+",".join(["31"]*16+["0"]*16)+"\n'@ H 1,"+",".join(["31"]*8+["0"]*24)+"\n'H1 T120 @0 v14 p15,0 o4 c4 d4 @1 e4 f4\n'H6 T120 m1 @0 v31 p0,15")
(d/"test-mixed.gwi").write_text(mixed,encoding="utf-8-sig")
print(d)
