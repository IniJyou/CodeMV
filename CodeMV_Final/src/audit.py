"""Check the entire picture timeline and verify the visibility of the lyrics.
All inputs are decoded only. No frame or audio is written to the source files.
"""
import argparse
import json
from pathlib import Path
import subprocess as sp

import cv2 as cv
import numpy as np

from pack import FPS,FRAMES
from score import CUES,DIR,SCORE,at
from lyrics import layout,motion

cv.setNumThreads(1)


def small(exe,path,w,h):
    vf=(f'scale={w}:{h}:in_color_matrix=bt709:out_color_matrix=bt709:flags=area+accurate_rnd,'
        'format=gray,settb=1/24,setpts=N')
    cmd=[exe,'-nostdin','-v','error','-xerror','-threads','3','-i',str(path),
         '-filter_threads','2','-vf',vf,'-an','-fps_mode','passthrough',
         '-pix_fmt','gray','-f','rawvideo','pipe:1']
    with sp.Popen(cmd,stdout=sp.PIPE) as proc:
        try:
            for i in range(FRAMES):
                buf=proc.stdout.read(w*h)
                if len(buf)!=w*h:
                    raise ValueError(f'{path} 缺少第 {i} 帧')
                yield np.frombuffer(buf,np.uint8).reshape(h,w)
            if proc.stdout.read(1) or proc.wait():
                raise ValueError(f'{path} 帧数异常或解码失败')
        finally:
            if proc.poll() is None:proc.kill()


def timing(a):
    last_x=last_y=None
    rows=[]
    original=small(a.ffmpeg,a.source,384,216)
    final=small(a.ffmpeg,a.plain,384,216)
    for i,(x,y) in enumerate(zip(original,final,strict=True)):
        error=cv.absdiff(x,y)
        if last_x is not None:
            rows.append([i,error.mean(),error[173:,:240].mean(),cv.absdiff(last_x,y).mean(),
                         cv.absdiff(last_y,x).mean(),cv.absdiff(x,last_x).mean(),cv.absdiff(y,last_y).mean()])
        last_x,last_y=x,y
    t=np.array(rows)
    return dict(frames=len(t)+1,avg_luma_error=t[:,1].mean(),max_luma_error=t[:,1].max(),
                max_old_caption_zone_error=t[:,2].max(),
                missing_cuts=int(np.sum((t[:,5]>12)&(t[:,6]<3))),
                extra_cuts=int(np.sum((t[:,5]<3)&(t[:,6]>12))),
                phase_mismatches=int(np.sum((t[:,5]>4)&((t[:,3]<t[:,1])|(t[:,4]<t[:,1])))),
                delta_correlation=np.corrcoef(t[:,5],t[:,6])[0,1])


def lettering(a):
    def clock(sec):
        ms=round(sec*1000)
        return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    rows=(DIR/'日本語.srt').read_text('utf-8-sig').strip().split('\n\n')
    if len(rows)!=len(CUES):
        raise ValueError('SRT 句数不同')
    for c,row in zip(CUES.values(),rows,strict=True):
        if row.splitlines()!=[str(c['id']),clock(c['start'])+' --> '+clock(c['end']),c['text']]:
            raise ValueError(f"SRT 时间或内容不同，句号 {c['id']}")
    # Compare actual encodes at a quarter of native width, not an idealized
    # overlay on black. l.slot distinguishes even consecutive identical letters.
    active=0
    outside_max=0
    lines=set()
    exposure={(s.cue,s.first,l.slot):0 for s in SCORE for l in layout(s).chars}
    plain=small(a.ffmpeg,a.plain,960,540)
    sub=small(a.ffmpeg,a.subtitled,960,540)
    for i,(x,y) in enumerate(zip(plain,sub,strict=True)):
        d=cv.absdiff(x,y)
        s=at(i)
        if s is None:
            outside_max=max(outside_max,int(d.max()))
            continue
        active+=1
        if cv.countNonZero(cv.threshold(d,24,255,cv.THRESH_BINARY)[1])>=55:lines.add(s.cue)
        b=layout(s)
        for l in b.chars:
            tx,ty,_,alpha,write=motion(s,l,b,(i+.5)/FPS)
            if alpha*write<=.77:continue
            r=l.size*.425
            local=d[round((ty-r)/4):round((ty+r)/4),round((tx-r)/4):round((tx+r)/4)]
            n=cv.countNonZero(cv.threshold(local,27,255,cv.THRESH_BINARY)[1])
            exposure[s.cue,s.first,l.slot]+=int(n>=6)
    return dict(frames=i+1,blank_frames=i+1-active,cue_frames=active,shots=len(SCORE),
                phrases=sum(len(c['parts']) for c in CUES.values()),
                expected_lines=len(CUES),detected_lines=len(lines),srt_lines=len(rows),
                expected_glyphs=len(exposure),visible_glyphs=sum(v>0 for v in exposure.values()),
                visible_frames_min=min(exposure.values()),
                visible_frames_median=int(np.median(list(exposure.values()))),
                max_unsubtitled_difference=outside_max)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('plain',type=Path)
    p.add_argument('subtitled',type=Path)
    p.add_argument('--ffmpeg',default='ffmpeg')
    p.add_argument('--save',type=Path)
    a=p.parse_args()
    t=timing(a)
    print(json.dumps(t,indent=2),flush=True)
    b=lettering(a)
    print(json.dumps(b,indent=2),flush=True)
    if not (t['frames']==b['frames']==FRAMES and
            t['missing_cuts']==t['extra_cuts']==t['phase_mismatches']==0 and
            b['detected_lines']==b['expected_lines']==63 and
            b['visible_glyphs']==b['expected_glyphs']==705 and
            b['visible_frames_min']>0 and b['max_unsubtitled_difference']<=24):
        raise ValueError('请复核时序、歌词区间与无字幕区间差异')
    if a.save:
        if a.save.suffix.lower()!='.json':p.error('--save 须为 JSON 路径')
        a.save.write_text(json.dumps(dict(timing=t,lettering=b),indent=2),encoding='utf8')


if __name__=='__main__':main()
