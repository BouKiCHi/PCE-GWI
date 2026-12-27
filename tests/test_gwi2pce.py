import math
import struct
import unittest
import wave
from pathlib import Path
import sys
FIXTURES = Path(__file__).resolve().parent
ROOT = FIXTURES.parent
sys.path.insert(0, str(ROOT))
from gwi2pce import *
DRIVER = (ROOT/"driver.pce").read_bytes()
WAVE = "'@ H 0," + ",".join("31" if i<16 else "0" for i in range(32))+"\n"

def build(parts):
    return compile_gwi(WAVE+parts,DRIVER)

class CompilerTests(unittest.TestCase):
    def test_six(self):
        p,h,t,tempo,title=compile_gwi((FIXTURES/"test-six.gwi").read_text(encoding="utf-8-sig"),DRIVER)
        self.assertEqual((len(p),len(h),tempo),(16384,16416,120))
        self.assertEqual(h[32:],p)
        self.assertEqual({x[0] for x in t},set(range(1,7)))
        self.assertEqual(len([x for x in t if x[4]]),12)
        self.assertEqual(t[0],(1,0,109,427,20,240,0))
        self.assertEqual(t[8+1][5],15)
        self.assertEqual(p[:0x7ff],DRIVER[:0x7ff])
        self.assertEqual(p[0x1ff6:0x2000],DRIVER[0x1ff6:])
    def test_player_template(self):
        player=(ROOT/"player.pce").read_bytes()
        source=(FIXTURES/"test-six.gwi").read_text(encoding="utf-8-sig")
        p,h,t,tempo,title=compile_gwi(source,DRIVER,player=player)
        plain,h0,t0,tempo0,title0=compile_gwi(source,DRIVER)
        self.assertEqual((h,t,tempo,title),(h0,t0,tempo0,title0))
        self.assertEqual(p[:0x700],plain[:0x700])
        self.assertEqual(p[0x7ff:0x1ff8],plain[0x7ff:0x1ff8])
        self.assertEqual(p[0x1ffa:0x1ffe],plain[0x1ffa:0x1ffe])
        self.assertEqual(struct.unpack_from("<H",p,0x1ff8)[0],0xe720)
        self.assertEqual(p[0x2000:0x4000],plain[0x2000:0x4000])
        self.assertEqual(p[0x7fe],2)
        self.assertEqual(struct.unpack_from("<H",p,0x1ffe)[0],0xe700)
        self.assertEqual(p[0x5fc0:0x5fdd],b"SIX CHANNEL TEST".ljust(29,b"\x00"))
        self.assertEqual(p[0x5fe0],0)
        auto,h_auto,t_auto,_,_=compile_gwi(source,DRIVER,player=player,autostart=True)
        self.assertEqual(auto[0x5fe0],1)
        self.assertEqual((h_auto,t_auto),(h,t))
        with self.assertRaises(CompileError):
            compile_gwi(source,DRIVER,player=b"invalid")
    def test_player_bank_limit(self):
        player=(ROOT/"player.pce").read_bytes()
        rom=DRIVER+bytes((MAX_BANKS-2)*BANK_SIZE)
        pce=attach_player(rom,DRIVER,player,"MAX")
        self.assertEqual(len(pce),MAX_BANKS*BANK_SIZE)
        self.assertEqual(pce[0x7fe],MAX_BANKS-1)
        with self.assertRaisesRegex(CompileError,"--no-player"):
            attach_player(rom+bytes(BANK_SIZE),DRIVER,player,"TOO BIG")
    def test_player_title(self):
        self.assertEqual(display_title("Example"),b"EXAMPLE")
        self.assertEqual(display_title("X"*40),b"X"*28)
        self.assertEqual(display_title("\u3042\u3044","song"),b"SONG")
        self.assertEqual(display_title("\u3042\u3044"),b"UNTITLED")
        self.assertEqual(display_title("song\x00"),b"SONG?")
    def test_player_font(self):
        from tools.generate_player_font import font_bytes
        font=font_bytes()
        self.assertEqual(len(font),140*32)
        self.assertEqual(font[:32],bytes(32))
        self.assertEqual((ROOT/"player.pce").read_bytes().count(font),1)
    def test_loop_equal(self):
        p,_,_,_,_=build("'H1 @0 L c4 r4\n'H2 @0 L e4 r4")
        self.assertEqual(p[0x800:0x806],p[0x812:0x818])
    def test_invalid(self):
        for body in ["'H7 @0 c","'H1 @0 c M1","'H1 @2 c","'H1 @0 p16,0 c","'H1 @0 c0","'H1 @0 c L","'H1 @0 L c\n'H2 @0 L c2","'H1 @0 T120 T140 c","'H1 c","'H1 @0 t120 c"]:
            with self.subTest(body=body),self.assertRaises(CompileError): build(body)
    def test_dotted(self):
        _,_,t,_,_=build("'H1 @0 o4 l8 c. r16 >c4")
        self.assertEqual([x[2] for x in t],[82,27,109])
        self.assertLess(t[-1][3],t[0][3])
    def test_wave_multiline_utf8(self):
        _,_,t,_,_=compile_gwi("'@ H 255,\n'@ "+",".join(["31"]*16)+"\n'@ "+",".join(["0"]*16)+"\n'H1 @255 v15 c",DRIVER)
        self.assertEqual(t[0][4],15)
    def test_multiple_banks(self):
        p,h,t,_,_=compile_gwi(WAVE+"'H1 @0 "+("c#1 "*1200),DRIVER,compress=False)
        self.assertEqual(len(t),1200)
        self.assertEqual(len(p),32768)
        self.assertEqual(h[32:],p)
    def test_noise_and_gate(self):
        _,_,t,_,_=build("'H5 @0 P1 w25 Q4 c4 r4 P0 c4")
        self.assertEqual([row[6] for row in t if row[4]],[153,25])
        self.assertEqual(t[0][2],round(24*Fraction(240,120*192)*TICK_RATE))
        with self.assertRaises(CompileError):build("'H1 @0 P1 c")
    def test_envelope(self):
        _,_,t,_,_=build("'@ E 0,31,0,2,12,0,0,3,HuC6280\n'H1 @0 @E0 c4")
        self.assertEqual([row[4] for row in t if row[4]],[31,28,25,22,19,16,13])
    def test_raw_lengths(self):
        _,_,t,_,_=build("'H1 @0 l#12 c r#24 c#48")
        self.assertEqual(sum(x[2] for x in t),round(84*Fraction(240,120*192)*TICK_RATE))
    def test_modulation(self):
        _,_,t,_,_=compile_gwi((FIXTURES/"test-mod.gwi").read_text(encoding="utf-8-sig"),DRIVER)
        h1=[r for r in t if r[0]==1 and r[4]]
        self.assertEqual([(x[3],x[4]) for x in h1[:6]],[(855,25),(848,23),(843,19),(840,19),(838,19),(837,19)])
        h5=[r for r in t if r[0]==5 and r[4]]
        self.assertEqual([x[6] for x in h5[:5]],[26,152,151,150,151])
    def test_arpeggio_unsupported(self):
        for text in ("'@ ARP 0,2,#2,0","'@ VAR 0,0,|","'@ CAR 0,w,1,#2,0"):
            with self.subTest(text=text),self.assertRaises(CompileError):build(text+"\n'H1 @0 c")
    def test_tied_notes(self):
        _,_,t,_,_=build("'H1 @0 Q4 c8&d8 r4")
        sounded=[x for x in t if x[4]]
        self.assertEqual([x[3] for x in sounded],[427,380])
        self.assertEqual(sounded[1][1],round(24*Fraction(240,120*192)*TICK_RATE))
        self.assertEqual(sounded[-1][1]+sounded[-1][2],round(36*Fraction(240,120*192)*TICK_RATE))
        _,_,t,_,_=build("'H1 @0 Q4 c8&8")
        self.assertEqual(sum(x[2] for x in t if x[4]),round(24*Fraction(240,120*192)*TICK_RATE))
    def test_repeat_nested_escape(self):
        _,_,t,_,_=build("'H1 @0 [[c8 d8]2 / e4]2")
        self.assertEqual([x[3] for x in t if x[4]],[427,380,427,380,339,427,380,427,380])
        _,_,t,_,_=build("'H1 @0 [c8\n'H1 d8] r4")
        self.assertEqual([x[3] for x in t if x[4]],[427,380,427,380])
    def test_tie_repeat_errors(self):
        for text in ("c8 &", "c8 & r8", "c8&v20 c8", "c8&L c8 r8", "c8~4", "c8]", "[c8", "[c8]0", "c8/d8", "[c8/d8/e8]2", "[[c8]1000]1000", "[]2"):
            with self.subTest(text=text),self.assertRaises(CompileError):build("'H1 @0 "+text)
    def test_alias_tempo_and_pitch(self):
        _,_,t,tempo,_=compile_gwi((FIXTURES/"test-control.gwi").read_text(encoding="utf-8-sig"),DRIVER)
        self.assertEqual(tempo,75)
        h1=[x[3] for x in t if x[0]==1 and x[4]]
        self.assertEqual(h1[:9],[427,380,339,427,380,339,417,422,419])
        h2=[x[4] for x in t if x[0]==2 and x[4]]
        self.assertEqual(h2[:5],[20,24,28,24,20])
        self.assertEqual(max(x[1]+x[2] for x in t),round(Fraction(24,5)*TICK_RATE))
    def test_alias_errors(self):
        for text in ("'%A %A\n'H1 @0 %A","'%A %B\n'%B %A\n'H1 @0 %A","'H1 @0 %z"):
            with self.subTest(text=text),self.assertRaises(CompileError):build(text)
    def test_native_repeat_escape(self):
        import struct
        def event(n):return struct.pack("<HHBBBB",10,n,0,20,255,0)
        a,b,c=(event(n) for n in (427,380,339))
        records=[a,b,c]*5+[a,b]
        packed=pack_repeats(records)
        self.assertLess(len(packed),len(records)*8)
        ops=[packed[i+2] for i in range(0,len(packed),8) if packed[i:i+2]==b"\x00\x00"]
        self.assertEqual(ops,[1,3,2])
        p,h,t,_,_=compile_gwi(WAVE+"'H1 @0 T273 [c#4 d#4 / e#4]100",DRIVER)
        p2,h2,t2,_,_=compile_gwi(WAVE+"'H1 @0 T273 [c#4 d#4 / e#4]100",DRIVER,compress=False)
        self.assertEqual(t,t2)
        self.assertLess(len(p.rstrip(b"\xff")),len(p2.rstrip(b"\xff")))
    def test_pcm(self):
        source=ROOT/"output/pcm-probe/test-pcm.gwi"
        if not source.exists():self.skipTest("Generate the original PCM fixture first")
        p,h,t,_,_=compile_gwi(source.read_text(encoding="utf-8-sig"),DRIVER,base_dir=source.parent)
        self.assertEqual(p[0x7ff],1)
        self.assertEqual([x[3] for x in t if x[4]],[1399,934])
        self.assertTrue(all(x[4]&128 for x in t if x[4]))
        self.assertEqual(h[32:],p)
    def test_cumulative_timing(self):
        _,_,t,_,_=build("'H1 @0 T137 "+"c16 "*100)
        self.assertEqual(sum(x[2] for x in t),round(100*12*Fraction(240,137*192)*TICK_RATE))

class AudioTest(unittest.TestCase):
    def test_audio(self):
        path=ROOT/"output/test-six.wav"
        if not path.exists(): self.skipTest("render test-six.hes with ffmpeg first")
        with wave.open(str(path)) as w:
            rate=w.getframerate()
            frames=w.getnframes()
            data=struct.unpack("<"+"h"*(frames*2),w.readframes(frames))
        self.assertEqual(rate,44100)
        self.assertGreater(max(map(abs,data)),100)
        self.assertLess(max(map(abs,data)),32767)
        targets=[(0.1,261.63),(0.6,293.66),(1.1,329.63),(1.6,349.23),(2.1,196.00),(2.6,220.00)]
        # H5 o3g is G3; H6 o3a is A3.
        def measure(sec):
            start=int(sec*rate)*2; end=start+int(.25*rate)*2
            l=data[start:end:2];r=data[start+1:end:2]
            rms=lambda a:math.sqrt(sum(x*x for x in a)/len(a))
            return l,r,rms(l),rms(r)
        for sec,freq in targets:
            l,r,lr,rr=measure(sec)
            self.assertGreater(max(lr,rr),100)
            a=(l if lr>rr else r)[::4]
            def power(f):
                return sum(x*math.cos(2*math.pi*f*j*4/rate) for j,x in enumerate(a))**2+sum(x*math.sin(2*math.pi*f*j*4/rate) for j,x in enumerate(a))**2
            found=max(range(round(freq)-10,round(freq)+11),key=power)
            self.assertLess(abs(found-freq),2.5)
            print(f"t={sec:.1f}: {found} Hz expected {freq:.2f} Hz; L/R RMS {lr:.1f}/{rr:.1f}")
        _,_,lr,rr=measure(.1);self.assertGreater(lr,rr*10+100)
        _,_,lr,rr=measure(.6);self.assertGreater(rr,lr*10+100)
        _,_,lr,rr=measure(3.2);self.assertGreater(min(lr,rr),100)
        _,_,lr,rr=measure(5.3);self.assertLess(max(lr,rr),1)

if __name__=="__main__": unittest.main()
