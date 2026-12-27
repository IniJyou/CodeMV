"""把增强帧转成三角网格。整个阶段不生成或复制视频。"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
from pathlib import Path
import struct
import time

import cv2 as cv
import numpy as np
from pack import ROOT,WIDTH,HEIGHT,FRAMES,GROUP,compile_library,await_file,write_group

cv.setNumThreads(1)


def create_frame(index,fn,args):
    file=args.cache / f'{index:04d}.png'
    await_file(file,args.follow)
    bgr=cv.imdecode(np.frombuffer(file.read_bytes(),np.uint8),cv.IMREAD_COLOR)
    if bgr is None or bgr.shape!=(HEIGHT,WIDTH,3):
        raise ValueError(f'无法读取 4K 增强帧 {file}')
    packet=np.empty(24*args.max_points+64,np.uint8)
    size=fn(bgr.ctypes.data,args.max_points,args.threshold,packet.ctypes.data,None)
    if size<=0 or size>len(packet):
        raise ValueError(f'无法创建网格 {index}，错误码 {size}')
    return packet[:size].tobytes()


def generate(args):
    dest=args.output/'mesh'
    dest.mkdir(parents=True,exist_ok=True)
    dll=compile_library(args.compiler,args.output/'.build'/'bake.dll')
    fn=dll.make_mesh
    fn.argtypes=[ct.c_void_p,ct.c_int,ct.c_float,ct.c_void_p,ct.c_void_p]
    fn.restype=ct.c_int
    begin=args.first_group
    if args.resume:
        while (dest/f'{begin:03d}.js').is_file():
            begin+=1
    first=begin*GROUP
    stop=min(args.end_group*GROUP,FRAMES)
    clock=time.monotonic()
    pending=deque()
    saved=None
    with (ThreadPoolExecutor(args.workers) as pool,ThreadPoolExecutor(1) as storage,
          (args.output/'.build'/'frames.tsv').open('a' if args.resume else 'w',encoding='utf8') as log):
        next_i=first
        chunk=[]
        for i in range(first,stop):
            while next_i<stop and len(pending)<args.workers*2:
                pending.append(pool.submit(create_frame,next_i,fn,args))
                next_i+=1
            data=pending.popleft().result()
            size,n,m=struct.unpack_from('<III',data)
            if m!=2*n-126 or size!=len(data):
                raise ValueError(f'网格拓扑有误 {i}')
            print(i,n,m,size,sep='\t',file=log)
            chunk.append(data)
            if len(chunk)==GROUP or i+1==FRAMES:
                if saved:
                    saved.result()
                saved=storage.submit(write_group,dest,i//GROUP,chunk)
                chunk=[]
                log.flush()
                if (i+1)%48==0 or i+1==stop:
                    print(f'{i+1}/{stop}   {(i+1-first)/(time.monotonic()-clock):.2f} fps',flush=True)
        if saved:
            saved.result()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('-o','--output',type=Path,default=ROOT)
    parser.add_argument('--compiler',default='g++')
    parser.add_argument('--workers',type=int,default=5)
    parser.add_argument('--max-points',type=int,default=144000)
    parser.add_argument('--threshold',type=float,default=5.45)
    parser.add_argument('--first-group',type=int,default=0)
    parser.add_argument('--end-group',type=int,default=(FRAMES+GROUP-1)//GROUP)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--follow',action='store_true')
    args=parser.parse_args()
    if not (1024<=args.max_points<=260000 and 1<=args.threshold<=255 and
            args.workers>0 and 0<=args.first_group<args.end_group<=(FRAMES+GROUP-1)//GROUP):
        parser.error('网格参数或分片范围超出限制')
    generate(args)
