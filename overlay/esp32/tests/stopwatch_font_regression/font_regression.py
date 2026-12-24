"""Deterministic headless StopWatch frame capture; no physical device or audio."""
import argparse
import hashlib
import json
import os
import resource
from pathlib import Path
import struct
import subprocess
import zlib

SEED='今天我们在圆形手表上查看完整的中文回复上长这一行必须可以读到底'
SAMPLES={
 'short_2':'你好','short_8':'今天回复清晰可读',
 'cn_19':(SEED*10)[:19],'cn_40':(SEED*10)[:40],
 'cn_100':(SEED*10)[:100],'cn_300':(SEED*10)[:296]+'末行完整',
 'mixed':'Muse 回复 OK，温度 23°C。下一行，中文与 English。',
 'fallback_sample':'龘这个字需要回退。',
}

def png(ppm):
    magic,size,depth,raw=ppm.split(b'\n',3)
    width,height=map(int,size.split())
    assert (magic,width,height,depth)==(b'P6',466,466,b'255')
    assert len(raw)==width*height*3
    def chunk(tag,value):
        return struct.pack('!I',len(value))+tag+value+struct.pack('!I',zlib.crc32(tag+value))
    stride=width*3
    pixels=b''.join(b'\0'+raw[i:i+stride] for i in range(0,len(raw),stride))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!IIBBBBB',width,height,8,2,0,0,0))
            +chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b''))

def render(exe,out,name,captions,review,steps=0):
    scenario=out/(name+'.scenario')
    scenario.write_text('face=speaking\npaired=true\nlink=online\n'+ ('glyph.probe=1\n' if review and name=='fallback_sample' else '')+''.join(
        f'{"review" if review else "caption"}={text}\nadvance=80\n' for text in captions)
        + 'review.next=1\nadvance=80\n'*steps
        + (f'review.assert_tail={captions[-1][-4:]}\n' if steps else ''),encoding='utf-8')
    capture=out/(name+'.ppm')
    env=dict(os.environ,MUSE_SIM_BOARD='stopwatch',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',
             ASAN_OPTIONS='detect_leaks=1:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1')
    hashes=[]
    for i in range(2):
        run=subprocess.run([str(exe),'--headless','--scenario',str(scenario),'--run-ms','80',
                            '--screenshot',str(capture)],
                           env=env,capture_output=True,text=True)
        (out/(name+f'-{i+1}.log')).write_text(run.stdout+run.stderr)
        if run.returncode:
            return dict(name=name,lengths=list(map(len,captions)),error=run.returncode)
        previous=capture.read_bytes()
        hashes.append(hashlib.sha256(previous).hexdigest())
        (out/(name+f'-{i+1}.ppm')).write_bytes(previous)
    (out/(name+'.png')).write_bytes(png(previous))
    return dict(name=name,lengths=list(map(len,captions)),frame_sha256=hashes[-1],repeat_sha256=hashes[0],deterministic=hashes[0]==hashes[1])

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('executable',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--review',action='store_true')
    cli.add_argument('--strict',action='store_true',default=True,help='default: nonzero on nondeterminism/comparison failure')
    cli.add_argument('--no-strict',dest='strict',action='store_false')
    args=cli.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    cases={n:[value] for n,value in SAMPLES.items()}
    cases.update(short_to_long=[SAMPLES['short_8'],SAMPLES['cn_300']],
                 long_to_short=[SAMPLES['cn_300'],SAMPLES['short_8']],
                 refresh_50=[SAMPLES['short_8'],SAMPLES['cn_300']]*25)
    if args.review:
        cases['cn_300_last']=[SAMPLES['cn_300']]
        cases['cn_300_last_hold']=[SAMPLES['cn_300']]
    records=[render(args.executable.absolute(),args.output,n,value,args.review,
                    steps={'cn_300_last':20,'cn_300_last_hold':21}.get(n,0)) for n,value in cases.items()]
    by_name={r['name']:r['frame_sha256'] for r in records if 'frame_sha256' in r}
    def same(first,second):
        return by_name[first]==by_name[second] if first in by_name and second in by_name else None
    result=dict(board='stopwatch',capture_size=[466,466],records=records,review=args.review,
          host_children_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
          frame_comparison={
            'short_to_long_equals_direct_long':same('short_to_long','cn_300'),
            'long_to_short_equals_direct_short':same('long_to_short','short_8'),
            'refresh_50_equals_direct_long':same('refresh_50','cn_300'),
            'last_page_differs_from_first':not same('cn_300_last','cn_300') if 'cn_300_last' in by_name and 'cn_300' in by_name else None,
            'last_page_stays_after_extra_step':same('cn_300_last','cn_300_last_hold')})
    print(json.dumps(result,indent=2))
    if args.strict and (not all(r.get('deterministic') for r in records)
                        or any(v is False for v in result['frame_comparison'].values())):
        raise SystemExit(1)
