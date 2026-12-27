"""Check native luma in all matched 4K frames, using unscaled 1080p to identify motion.
Six groups of frames are also computed on the CPU by flicker.py to check the GPU reductions.
"""
import os
os.environ['OPENCV_LOG_LEVEL']='ERROR'
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import time
import numpy as np
import cv2 as cv
import torch

import flicker as f
from cuda_bridge import Kernels
from pack import WIDTH,HEIGHT,FPS,FRAMES,HERE


def decode(file,scale):
    f.check_movie(file,scale)
    cap=cv.VideoCapture(str(file),cv.CAP_FFMPEG,[
        cv.CAP_PROP_N_THREADS,2 if scale==1 else 4,cv.CAP_PROP_CONVERT_RGB,0])
    if not cap.isOpened():
        raise ValueError(f'无法读取 {file}')
    return cap


def receive(cap,factor):
    ok,image=cap.read()
    if not ok or image.shape!=(1080*factor,1920*factor) or image.dtype!=np.uint8:
        raise ValueError('需要原生 8 位亮度平面')
    return image


def summarize(values):
    v=values.sum(axis=0,dtype=np.int64).tolist()
    metrics={}
    for key,index,scale in [('flicker',0,4),('flicker_edge',3,4),('sharp',6,64),
                            ('sharp_move',9,64),('exact',12,4),('flash_rate',15,0)]:
        count=v[index] if scale else v[0]
        old,new=(v[index+1:index+3] if scale else v[15:17])
        if count<512:
            continue
        if scale:
            a,b=(old/count/scale)**.5,(new/count/scale)**.5
        else:
            a,b=old/count,new/count
        metrics[key]=dict(count=count,old=a,new=b,change=(b/a-1)*100 if a else None)
    return metrics


def check_cpu(first,values):
    gpu=summarize(values)
    for index,name in [(1,'old'),(2,'new')]:
        cpu=f.compare_frames(first[0],first[index],False)
        for key,m in gpu.items():
            if cpu[key] is None or abs(cpu[key]-m[name])>1.e-5:
                raise ValueError((key,name,cpu[key],m[name]))
    print('CPU verification OK',len(values),'center frames',flush=True)


def run(a):
    t=time.monotonic()
    driver=Kernels(HERE/'measure.cu')
    scales=(1,2,2)
    caps=[decode(path,s) for path,s in zip([a.source,a.old,a.movie],scales)]
    ring=[torch.empty((3,1080*s,1920*s),device='cuda',dtype=torch.uint8) for s in scales]
    totals=torch.zeros((17,135,60),dtype=torch.int32,device='cuda')
    result=torch.empty((a.end-2,17),device='cuda',dtype=torch.int64)
    probes={i:min(i+6,a.end) for i in (0,83,1441,2034,3558,5079) if a.end-i>=3}
    cpu=None
    try:
        with ThreadPoolExecutor(3) as pool:
            def submit():
                return [pool.submit(receive,cap,s) for cap,s in zip(caps,scales)]
            next_frame=submit()
            for i in range(a.end):
                frames=[v.result() for v in next_frame]
                if i+1<a.end:next_frame=submit()
                if i in probes:
                    begin=i
                    cpu=[[],[],[]]
                for j,x in enumerate(frames):
                    if cpu is not None:cpu[j].append(x)
                    ring[j][i%3].copy_(torch.from_numpy(x))
                if i<2:continue
                inputs=[r[k%3] for r in ring for k in range(i-2,i+1)]
                totals.zero_()
                driver('measure',1920,1080,*inputs,totals)
                torch.sum(totals,dim=(1,2),dtype=torch.int64,out=result[i-2])
                if cpu is not None and i+1==probes[begin]:
                    check_cpu(cpu,result[begin:i-1].cpu().numpy())
                    cpu=None
                if (i+1)%240==0:
                    print(i+1,'frames',round((i+1)/(time.monotonic()-t),2),'fps',flush=True)
            if a.end==FRAMES and any(cap.read()[0] for cap in caps):
                raise ValueError('遇到多余帧')
    finally:
        for cap in caps:cap.release()
    measures=result.cpu().numpy()
    if (measures<0).any():raise ValueError('计数异常')
    overall=summarize(measures)
    print(json.dumps(overall,indent=2),flush=True)
    windows=[]
    for first in range(0,a.end,FPS):
        start=max(1,first)
        stop=min(first+FPS,a.end-1)
        if stop<=start:continue
        part=summarize(measures[start-1:stop-1])
        windows.append(dict(first=start,stop=stop,metrics=part))
    if a.save:
        if a.save.suffix.lower()!='.json':raise ValueError('输出文件须为 JSON')
        a.save.write_text(json.dumps(dict(old=a.old.name,new=a.movie.name,frames=a.end,center_frames=a.end-2,
                  total_pixels=WIDTH*HEIGHT*(a.end-2),metrics=overall,seconds=windows),
                  ensure_ascii=False,separators=(',',':')),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('movie',type=Path)
    p.add_argument('--old',type=Path,required=True)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--end',type=int,default=FRAMES)
    p.add_argument('--save',type=Path)
    a=p.parse_args()
    if not 3<=a.end<=FRAMES:p.error('无效的末帧')
    run(a)
