#!/usr/bin/env python3
"""Record ONLY time,distance_m,carry,rssi_dbm from serial text.
Accepted firmware line (NOT emitted by 1.2.33; see review notes): SWPROX RSSI -67
All other text is discarded, never stored. No address/MAC/RPA/IRK/slot fields.
Usage: serial-cat | sw_rssi_measure.py --distance 2 --carry pocket --seconds 60 --out rssi.csv
"""
import argparse,csv,re,statistics,sys,time,pathlib
a=argparse.ArgumentParser(); a.add_argument('--distance',type=float,choices=[0.5,1,2,3,5],required=True)
a.add_argument('--carry',choices=['hand','pocket'],required=True); a.add_argument('--seconds',type=float,default=60)
a.add_argument('--out',default='rssi.csv'); x=a.parse_args()
pat=re.compile(r'\bSWPROX RSSI (-\d{2,3})\b'); rows=[]; end=time.time()+x.seconds
for line in sys.stdin:
    if time.time()>end: break
    m=pat.search(line)
    if m: rows.append((time.strftime('%Y-%m-%dT%H:%M:%S%z'),x.distance,x.carry,int(m.group(1))))
p=pathlib.Path(x.out); new=not p.exists()
with p.open('a',newline='') as f:
    w=csv.writer(f)
    if new: w.writerow(['time','distance_m','carry','rssi_dbm'])
    w.writerows(rows)
v=[r[3] for r in rows]
print(f"samples={len(v)}" + (f" min={min(v)} median={statistics.median(v)} mean={statistics.mean(v):.1f} max={max(v)}" if v else " NO_SAMPLES"))
