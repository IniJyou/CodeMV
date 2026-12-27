"""Visualize the three-frame RMS values at locations defined by the clean source.
The masks, sampling windows and luminance planes are shared with flicker.py.
"""
from pathlib import Path
import argparse
import subprocess as sp

import flicker as f
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
SAMPLES=[('bench','站台长椅'),('hat','帽檐与发丝'),('window','教室窗框'),('grass','草坡'),('sea','海堤暮云')]
C0='#0b1726'
C1='#eef6ff'
C2='#98b1c9'
C3='#70dedc'
# The same nonlinear transfer curve is used for both sides and all samples.
PALETTE=np.array([[13,35,55],[25,84,113],[60,164,192],[134,226,217],[255,209,113],[254,123,89]],np.float32)
STOPS=[0.,.22,.44,.72,1.16,1.8]

def colorize(rms):
    return np.stack([np.interp(rms,STOPS,c) for c in PALETTE.T],axis=2).astype(np.uint8)

def heat(ref,frames):
    a=b=None
    for idx,c in enumerate(frames):
        if idx==0:
            power=np.zeros(c.shape,np.float32)
            count=np.zeros(c.shape,np.float32)
        if idx>=2:
            prev,mid,nxt=ref[idx-2:idx+1]
            e=cv.max(cv.absdiff(prev,mid),cv.absdiff(mid,nxt))
            mask=f.bigger((cv.dilate(e,None)<=1).astype(np.float32))
            power+=np.square(f.temporal(a,b,c))*mask
            count+=mask
        a,b=b,c
    metric=(cv.sumElems(power)[0]/cv.sumElems(count)[0])**.5
    out=colorize(np.sqrt(power/np.maximum(count,1.)))
    out[count<1]=(46,55,70)
    return out,metric

def still(movie,sample,exe):
    n,k,x,y,w,h=sample
    vf=f'crop={2*w}:{2*h}:{2*x}:{2*y}:exact=1,scale=in_color_matrix=bt709:flags=accurate_rnd+bicubic,format=rgb24'
    data=sp.check_output([exe,'-v','error','-nostdin','-threads','2','-ss',str((n+k//2-.5)/24),
            '-i',str(movie),'-an','-sn','-filter_threads','1','-vf',vf,'-frames:v','1',
            '-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
    return np.frombuffer(data,np.uint8).reshape(2*h,2*w,3)

def chart(a):
    canvas=Image.new('RGB',(1776,1456),C0)
    pen=ImageDraw.Draw(canvas)
    def label(x,y,s,sz,color=C1,bold=False,anchor='lm'):
        face=ImageFont.truetype(str(a.bold if bold else a.font),sz)
        pen.text((x,y),s,font=face,fill=color,anchor=anchor)
    def place(x,y,arr):
        h,w=arr.shape[:2]
        scale=min(356/w,176/h)
        u,v=round(w*scale),round(h*scale)
        out=cv.resize(arr,(u,v),interpolation=cv.INTER_AREA)
        canvas.paste(Image.fromarray(out),(round(x-u/2),round(y-v/2)))
    label(68,70,'画面稳定性对照',49,C1,True)
    label(70,134,'只统计原片几乎静止的位置。图中越亮，连续三帧的亮度波动越大。',23,C2)
    ramp=colorize(np.linspace(0.,1.8,379).reshape(1,379).repeat(11,0))
    canvas.paste(Image.fromarray(ramp),(1324,62))
    label(1324,105,'0',19,C2)
    label(1513,105,'0.9',19,C2,anchor='mm')
    label(1704,105,'1.8+',19,C2,anchor='rm')
    for x,title in ((443,'稳定版取样画面'),(824,'上一版的亮度波动'),(1205,'稳定版的亮度波动')):
        label(x,220,title,23,C1,True,'mm')
    label(70,220,'取样镜头',23,C1,True)
    label(1685,220,'均方根降幅',23,C1,True,'rm')
    for j,(name,title) in enumerate(SAMPLES):
        sample=f.SAMPLES[name]
        ref=list(f.crop(a.ffmpeg,a.source,sample,1))
        old,x=heat(ref,f.crop(a.ffmpeg,a.old,sample,2))
        new,y=heat(ref,f.crop(a.ffmpeg,a.movie,sample,2))
        n,k=sample[:2]
        top=260+211*j
        pen.line((67,top,1704,top),fill='#274050',width=2)
        label(70,top+85,title,28,C1,True)
        label(70,top+129,f'{n//1440:02d}:{n//24%60:02d}  ·  {k} 帧',21,C2)
        place(443,top+105,still(a.movie,sample,a.ffmpeg))
        place(824,top+105,old)
        place(1205,top+105,new)
        label(1685,top+85,f'{100*(1-y/x):.1f}%',38,C3,True,'rm')
        label(1685,top+132,f'{x:.3f}  →  {y:.3f}',22,C2,False,'rm')
        print(name,x,y,flush=True)
    pen.line((67,1316,1704,1316),fill='#274050',width=2)
    label(69,1362,'取样以 4K 原尺寸计算，示意图按比例缩小。灰色为未纳入比较的位置，色条单位为 8 位亮度码值。',21,C2)
    label(69,1406,'这里展示 22 组取样中的 5 组。降幅根据各区全部有效像素计算，不能等同于观看时的主观感受。',21,C2)
    a.output.parent.mkdir(exist_ok=True,parents=True)
    canvas.save(a.output)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('movie',type=Path)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--old',type=Path,required=True)
    p.add_argument('--ffmpeg',default='ffmpeg')
    p.add_argument('--font',type=Path,default=Path('C:/Windows/Fonts/msyh.ttc'))
    p.add_argument('--bold',type=Path,default=Path('C:/Windows/Fonts/msyhbd.ttc'))
    p.add_argument('--output',type=Path,default=ROOT/'checks'/'去闪对照.png')
    chart(p.parse_args())
