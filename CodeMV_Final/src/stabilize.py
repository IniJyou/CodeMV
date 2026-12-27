"""Repaint the original CodeMV_4K geometry, then stabilize the pixels without another mesh fit."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from collections import deque
import ctypes as ct
from pathlib import Path
import argparse
import time
import shutil
import subprocess as sp
import threading
import numpy as np
import cv2 as cv
import torch

from pack import compile_library, read_group, ROOT, HERE, WIDTH, HEIGHT, GROUP, FRAMES, FPS
from cuda_bridge import Kernels

cv.setNumThreads(1)
local = threading.local()
# Original cuts and deliberate short inserts. Further scene changes are detected photometrically.
CUTS = {34,35,58,59,152,193,238,285,327,347,373,396,615,649,659,661,663,665,878,914,946,
        976,1073,1162,1202,1251,1345,1391,1428,1484,1520,1522,1524,1525,1530,1532,1533,1534,
        1536,1547,1551,1553,1605,1620,1622,1624,1630,1644,1656,1664,1666,1689,1716,1759,1760,
        1761,1827,1851,2031,2082,2223,2224,2358,2359,2407,2455,2608,2678,2775,2852,2910,2960,
        2990,3001,3002,3004,3005,3008,3030,3049,3079,3080,3095,3116,3176,3211,3243,3256,3281,
        3305,3328,3562,3563,3564,3565,4244,4370,4371,4373,4384,4473,4586,4706,4851,5124,5242,
        5281,5310,5405,5443,5470,5494,5594,5668,5720,5769,5792,5803,5812,5813,5814,5815,5816,
        5817,5818,5843}


def ffmpeg_exe(name):
    path = name or shutil.which('ffmpeg')
    if not path:
        import imageio_ffmpeg
        path = imageio_ffmpeg.get_ffmpeg_exe()
    return str(path)


@contextmanager
def read_guide(exe, source, first, end):
    cmd = [exe,'-v','error','-nostdin','-threads','2','-ss',str(max(0,first-.5)/FPS),
           '-i',str(source),'-an','-sn','-filter_threads','1','-vf','extractplanes=y,settb=1/24,setpts=N',
           '-frames:v',str(end-first),'-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','pipe:1']
    with sp.Popen(cmd,stdout=sp.PIPE) as proc:
        def get():
            raw = proc.stdout.read(1920*1080)
            if len(raw) != 1920*1080:
                raise EOFError('原片时间线不完整')
            return np.frombuffer(raw,np.uint8).reshape(1080,1920).copy()
        try:
            yield get
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.stdout.close()
            proc.wait()


def bind(compiler, library=None):
    if library:
        dll=ct.CDLL(str(Path(library).resolve()))
    else:
        dll=compile_library(compiler, ROOT/'.build'/'geometry.dll')
    fn=dll.draw_mesh
    fn.argtypes=[ct.c_char_p,ct.c_int,ct.c_void_p]
    fn.restype=ct.c_int
    return fn


def packets(folder, first, end):
    def packet(g): return list(read_group(folder,g))
    with ThreadPoolExecutor(1) as reader:
        pending = reader.submit(packet,first//GROUP)
        for group in range(first//GROUP,(end+GROUP-1)//GROUP):
            frames=pending.result()
            if (group+1)*GROUP < end:
                pending=reader.submit(packet,group+1)
            for i, raw in frames:
                if first <= i < end:
                    yield i,raw


def camera(a,b):
    """A coherent camera prior handles repeating vertical edges and long rails."""
    p = cv.goodFeaturesToTrack(a,520,.004,14,blockSize=5)
    bad=(9.,0.,0.,0.)
    if p is None or len(p)<10:
        return bad,bad
    kwargs=dict(winSize=(21,21),maxLevel=3,criteria=(cv.TERM_CRITERIA_EPS|cv.TERM_CRITERIA_COUNT,14,.018))
    q,keep,err=cv.calcOpticalFlowPyrLK(a,b,p,None,**kwargs)
    r,keep2,_=cv.calcOpticalFlowPyrLK(b,a,q,None,**kwargs)
    ok=(keep.ravel()>0)&(keep2.ravel()>0)&(err.ravel()<13.)&(np.sum((p-r)**2,axis=2).ravel()<.5)
    if ok.sum()<10:
        return bad,bad
    x=p[ok,0]*2.+.5
    y=q[ok,0]*2.+.5
    affine,inliers=cv.estimateAffinePartial2D(x,y,method=cv.RANSAC,ransacReprojThreshold=.96,
                                            maxIters=300,confidence=.995,refineIters=8)
    if affine is None or inliers.sum()<max(8,len(x)*.18):
        return bad,bad
    box=np.ptp(x[inliers.ravel()>0],axis=0)
    if max(box)<250 or abs(affine[0,0]-1)>.08 or abs(affine[0,1])>.08:
        return bad,bad
    def project(m):
        return tuple(float(q) for q in (m[0,0]-1,m[1,0],m[0,2],m[1,2]))
    return project(affine),project(cv.invertAffineTransform(affine))


def flow_pair(a,b):
    if getattr(local,'dis',None) is None:
        dis=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
        dis.setFinestScale(1)
        dis.setVariationalRefinementIterations(3)
        dis.setGradientDescentIterations(18)
        local.dis=dis
    return (local.dis.calc(a,b,None), local.dis.calc(b,a,None),*camera(a,b))


def prepare(fn, index, raw, guide, prev, small):
    image=np.empty((HEIGHT,WIDTH,3),np.uint8)
    if fn(raw,len(raw),image.ctypes.data) <= 0:
        raise ValueError(f'4K 网格解码失败 {index}')
    flow = None
    if prev is not None and index not in CUTS:
        diff=cv.absdiff(prev,small)
        if cv.mean(diff)[0] <= 12.5:
            if diff.max() == 0:
                flow = ()
            else:
                flow = flow_pair(prev,small)
    return index,image,guide,flow


def inputs(fn,args,first,end):
    prev = None
    q=deque()
    with (ThreadPoolExecutor(args.workers) as pool,
          read_guide(ffmpeg_exe(args.ffmpeg),args.clean,first,end) as get):
        for i,raw in packets(args.base/'mesh',first,end):
            g=get()
            small=cv.resize(g,(960,540),interpolation=cv.INTER_AREA)
            q.append(pool.submit(prepare,fn,i,raw,g,prev,small))
            prev=small
            if len(q)>=args.workers*2:
                yield q.popleft().result()
        while q:
            yield q.popleft().result()


# Subtle wave crests are genuine low-contrast motion. Use the plate as a
# directional guide on the coastal shots. Fade in over the sky-to-shore blend.
COAST = ((1761,1827),(4933,5124),(5242,5405),(5720,5843))

def protect_surface(index):
    if not any(lo<=index<hi for lo,hi in COAST):
        return 0.
    if 4933<=index<4965:
        u=(index-4933)/32.
        return u*u*(3.-2.*u)
    return 1.


class Stabilizer:
    def __init__(self,radius=10,strength=1.):
        self.kernel=Kernels(HERE/'stabilize.cu')
        self.radius=radius
        self.strength=float(strength)
        self.slots=n=2*radius+1
        def device(*shape,dtype=torch.uint8):
            return torch.empty(shape,device='cuda',dtype=dtype)
        self.packed=device(n,HEIGHT,WIDTH,4)
        self.guides=device(n,1080,1920)
        self.flow=device(n,2,540,960,4,dtype=torch.float32)
        self.raw=device(HEIGHT,WIDTH,3)
        self.out=device(HEIGHT,WIDTH,3)
        self.filtered=device(HEIGHT,WIDTH,4,dtype=torch.float32)
        self.ab=device(540,960,2,dtype=torch.float32)
        self.ba=torch.empty_like(self.ab)

    def add(self,i,image,guide,field):
        k=i%self.slots
        prev=(i-1)%self.slots
        self.raw.copy_(torch.from_numpy(image))
        self.kernel('pack_colors',WIDTH,HEIGHT,self.raw,self.packed[k])
        self.guides[k].copy_(torch.from_numpy(guide))
        if field is None:
            self.flow[prev,1].zero_()
            self.flow[k,0].zero_()
            return
        if len(field)==0:
            cam1=cam2=(0.,0.,0.,0.)
            self.ab.zero_()
            self.ba.zero_()
        else:
            cam1,cam2=field[2:]
            self.ab.copy_(torch.from_numpy(field[0]))
            self.ba.copy_(torch.from_numpy(field[1]))
        self.kernel('motion_link',960,540,self.guides[prev],self.guides[k],self.ab,self.ba,self.flow[prev,1],*cam1)
        self.kernel('motion_link',960,540,self.guides[k],self.guides[prev],self.ba,self.ab,self.flow[k,0],*cam2)

    def render(self,index,first,end):
        texture=protect_surface(index)
        self.kernel('restore_pixel',WIDTH,HEIGHT,self.packed,self.flow,self.filtered,
                    self.slots,index%self.slots,min(index-first,self.radius),
                    min(end-1-index,self.radius),self.strength,self.guides,texture)
        self.kernel('restore_edge',WIDTH,HEIGHT,self.filtered,self.out,texture)
        return self.out.cpu().numpy()


def stabilize(fn,model,args,start,end):
    # Include the same context when resuming in the middle of a shot.
    first=max(0,start-model.radius)
    stop=min(FRAMES,end+model.radius)
    next_out=start
    for i,image,guide,velocity in inputs(fn,args,first,stop):
        model.add(i,image,guide,velocity)
        if i>=next_out+model.radius:
            yield next_out,model.render(next_out,first,stop)
            next_out+=1
    while next_out<end:
        yield next_out,model.render(next_out,first,stop)
        next_out+=1

def save(dest,idx,image):
    tmp=dest/f'{idx:04d}.part.png'
    options=[cv.IMWRITE_PNG_COMPRESSION,1]
    if str(tmp).isascii():
        if not cv.imwrite(str(tmp),image,options):
            raise OSError(tmp)
    else:
        ok,data=cv.imencode('.png',image,options)
        if not ok: raise OSError(tmp)
        tmp.write_bytes(data.tobytes())
    tmp.replace(dest/f'{idx:04d}.png')


def run(args):
    args.cache.mkdir(parents=True,exist_ok=True)
    start=args.first
    if args.resume:
        while start<args.end and (args.cache/f'{start:04d}.png').is_file():
            start+=1
    if start==args.end:
        return
    if any((args.cache/f'{i:04d}.png').is_file() for i in range(start,args.end)) and not args.resume:
        raise FileExistsError('请指定一个新的缓存目录，或用相同参数 --resume')
    decoder=bind(args.compiler)
    model=Stabilizer(args.radius,args.strength)
    todo=deque()
    t0=time.monotonic()
    with ThreadPoolExecutor(args.writers) as io:
        for i,frame in stabilize(decoder,model,args,start,args.end):
            todo.append(io.submit(save,args.cache,i,frame))
            if len(todo)>=args.writers*2:
                todo.popleft().result()
            if (i+1)%96==0 or i+1==args.end:
                print(f'{i+1}/{args.end}   {(i+1-start)/(time.monotonic()-t0):.2f} fps',flush=True)
        for task in todo: task.result()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,default=ROOT.parent/'CodeMV_4K')
    p.add_argument('--clean',type=Path,required=True)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--compiler',default='g++')
    p.add_argument('--ffmpeg')
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--writers',type=int,default=3)
    p.add_argument('--first',type=int,default=0)
    p.add_argument('--end',type=int,default=FRAMES)
    p.add_argument('--radius',type=int,default=10)
    p.add_argument('--strength',type=float,default=1.)
    p.add_argument('--resume',action='store_true')
    a=p.parse_args()
    if not (1<=a.radius<=10 and 0<=a.strength<=1 and 0<=a.first<a.end<=FRAMES and
            a.writers>0 and a.workers>0):
        p.error('请检查时域半径、融合强度、帧号或并行线程数')
    run(a)
