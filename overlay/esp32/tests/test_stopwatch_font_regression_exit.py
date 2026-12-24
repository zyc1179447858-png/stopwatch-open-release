"""Font regression scripts must FAIL (nonzero) on nondeterminism / blank
frames / draw-unit config mismatch -- printing JSON is not a gate."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
D=Path(__file__).resolve().parent/"stopwatch_font_regression"
STUB='''#!/usr/bin/env python3
import os,sys
from pathlib import Path
out=Path(sys.argv[sys.argv.index("--screenshot")+1])
mode=os.environ.get("STUB_MODE","det"); c=out.parent/"count"
n=int(c.read_text())+1 if c.exists() else 1; c.write_text(str(n))
px=bytearray(466*466*3)
if mode!="blank":
    for i in range(0,466*100*3,3): px[i:i+3]=b"\\xff\\xff\\xff"
if mode=="varying": px[0]=n%250
out.write_bytes(b"P6\\n466 466\\n255\\n"+bytes(px))
print("UI up: 466x466")
'''
class T(unittest.TestCase):
    def run_reg(self,mode,extra=(),script="regression.py"):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); r=Path(td.name)
        exe=r/"sim"; exe.write_text(STUB); exe.chmod(0o755)
        args=[sys.executable,str(D/script),str(exe),str(r/"out")]
        if script=="regression.py": args+=["--units","1","--only","short_8",*extra]
        return subprocess.run(args,capture_output=True,text=True,
                              env=dict(os.environ,STUB_MODE=mode))
    def test_deterministic_passes(self): self.assertEqual(self.run_reg("det").returncode,0)
    def test_varying_fails(self): self.assertNotEqual(self.run_reg("varying").returncode,0)
    def test_blank_fails(self): self.assertNotEqual(self.run_reg("blank").returncode,0)
    def test_config_mismatch_fails(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        conf=Path(td.name)/"lv_conf.h"; conf.write_text("#define LV_DRAW_SW_DRAW_UNIT_CNT 2\n")
        self.assertNotEqual(self.run_reg("det",["--lv-conf",str(conf)]).returncode,0)
    def test_font_regression_varying_fails_by_default(self):
        self.assertNotEqual(self.run_reg("varying",script="font_regression.py").returncode,0)
if __name__=="__main__": unittest.main()
