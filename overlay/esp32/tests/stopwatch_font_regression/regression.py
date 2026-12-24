"""Repeat the existing StopWatch renderer cases and time a silent refresh workload."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parent))
from font_regression import SAMPLES, png


def cases():
    data={n:([v],0,80) for n,v in SAMPLES.items()}
    short,long=SAMPLES['short_8'],SAMPLES['cn_300']
    data.update(short_to_long=([short,long],0,80),long_to_short=([long,short],0,80),
                refresh_50=([short,long]*25,0,80),cn_300_last=([long],20,80),
                cn_300_last_hold=([long],21,80),silent_refresh_100=([short,long]*50,0,40))
    return data


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('executable',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--repeat',type=int,default=10)
    cli.add_argument('--units',type=int,choices=(1,2),required=True)
    cli.add_argument('--only')
    cli.add_argument('--lv-conf',type=Path,help='lv_conf.h the binary was built with; --units must match it')
    a=cli.parse_args()
    assert a.repeat>=10
    if a.lv_conf:
        m=re.search(r'#define\s+LV_DRAW_SW_DRAW_UNIT_CNT\s+(\d+)',a.lv_conf.read_text())
        if not m or int(m.group(1))!=a.units:
            print(f'draw-unit mismatch: --units {a.units} vs {a.lv_conf}',file=sys.stderr); return 2
    a.output.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,MUSE_SIM_BOARD='stopwatch',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',
             ASAN_OPTIONS='detect_leaks=1:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1')
    rows={}
    for name,(text,steps,tick) in cases().items():
        if a.only and name!=a.only:
            continue
        scenario=a.output/(name+'.scenario')
        probe='glyph.probe=1\n' if name=='fallback_sample' else ''
        tail=f'review.assert_tail={text[-1][-4:]}\n' if steps else ''
        scenario.write_text('face=speaking\npaired=true\nlink=online\n'+probe+
            ''.join(f'review={item}\nadvance={tick}\n' for item in text)+
            'review.next=1\nadvance=80\n'*steps+tail,encoding='utf-8')
        frame=a.output/(name+'.ppm')
        hashes=[]
        durations=[]
        facts=set()
        for i in range(a.repeat):
            t=perf_counter()
            run=subprocess.run([str(a.executable.absolute()),'--headless','--scenario',str(scenario),
                 '--run-ms','80','--screenshot',str(frame)],env=env,capture_output=True,text=True)
            durations.append(round((perf_counter()-t)*1000,3))
            combined=run.stdout+run.stderr
            if run.returncode:
                (a.output/(name+'-failure.log')).write_text(combined)
            run.check_returncode()
            image=frame.read_bytes()
            if i==0:
                raw=image.split(b'\n',3)[3]
                ink=sum(1 for j in range(0,len(raw)-2,3) if raw[j:j+3]!=raw[:3])
            hashes.append(hashlib.sha256(image).hexdigest())
            if i==0 or (hashes[-1]!=hashes[0] and not (a.output/(name+'-different.png')).exists()):
                postfix='' if i==0 else '-different'
                (a.output/(name+postfix+'.png')).write_bytes(png(image))
            facts.update(line.strip() for line in combined.splitlines()
                         if re.search('review_tail position|font_probe native|UI up: 466x466',line))
        rows[name]=dict(runs=a.repeat,glyph_counts=list(map(len,text)),unique_frames=len(set(hashes)),
            frame_sha256=hashes,ink_px=ink,wall_ms=durations,median_wall_ms=median(durations),product_logs=sorted(facts))
    def same(a,b):
        return set(rows[a]['frame_sha256'])==set(rows[b]['frame_sha256']) if a in rows and b in rows else None
    checks=dict(short_to_long=same('short_to_long','cn_300'),long_to_short=same('long_to_short','short_8'),
        refresh_50=same('refresh_50','cn_300'),last_stays=same('cn_300_last','cn_300_last_hold'))
    print(json.dumps(dict(units=a.units,records=rows,checks=checks),indent=2))
    bad=[n for n,r in rows.items() if r['unique_frames']>1 or not r['ink_px']]
    bad+=[k for k,v in checks.items() if v is False]
    if bad:
        print(f'FONT REGRESSION FAIL: {bad}',file=sys.stderr); return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
