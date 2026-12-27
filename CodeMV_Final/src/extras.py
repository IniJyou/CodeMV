"""Export the plain Japanese track, an offline seek index, and optional viewing stills."""
import argparse
import json
from pathlib import Path
from score import ROOT,CUES,DIR
from pack import read_png

def timestamp(sec):
    m,ms=divmod(round(sec*1000),1000)
    h,m=divmod(m,3600)
    m,s=divmod(m,60)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'

def export_text():
    rows=[]
    data=[]
    for n,c in CUES.items():
        t=timestamp(c['start'])+' --> '+timestamp(c['end'])
        rows.append(f"{n}\n{t}\n{c['text']}\n")
        data.append([c['start'],c['end'],c['text'],c['section'],
                     [[p['start'],p['text']] for p in c['parts']]])
    (DIR/'日本語.srt').write_text('\n'.join(rows)+'\n',encoding='utf-8-sig',newline='\r\n')
    (ROOT/'timeline.js').write_text('const lyrics = '+json.dumps(data,ensure_ascii=False,indent=None)+';\n',encoding='utf8')
    print(len(data),'cues',sum(len(row[2]) for row in data),'characters')

def stills(cache):
    import cv2 as cv
    import numpy as np
    from lyrics import draw
    cv.setNumThreads(1)
    def read(idx,captions=True):
        path=cache/f'{idx:04d}.png'
        frame=read_png(path)
        if frame is None:raise FileNotFoundError(path)
        if captions:draw(frame,idx)
        return frame
    def save(path,frame):
        ok,data=cv.imencode('.jpg',frame,[cv.IMWRITE_JPEG_QUALITY,96])
        if not ok:raise OSError(path)
        path.write_bytes(data.tobytes())
    def resize(frame,w):
        return cv.resize(frame,(w,w*9//16),interpolation=cv.INTER_AREA)
    save(ROOT/'cover.jpg',resize(read(1010,False),1920))
    # A silent contact print of the intended overlays. Never added to the movie.
    selected=[412,1248,3322,4081,4608,5825]
    nx=864
    ny=nx*9//16
    printout=np.full((ny*3+12,nx*2+6,3),(34,23,15),np.uint8)
    for j,k in enumerate(selected):
        x=(j%2)*(nx+6)
        y=(j//2)*(ny+6)
        printout[y:y+ny,x:x+nx]=resize(read(k),nx)
    save(ROOT/'字幕选帧.jpg',printout)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,help='Use the pre-encoding 4K PNGs to also export viewing stills')
    args=p.parse_args()
    export_text()
    if args.cache:stills(args.cache)
