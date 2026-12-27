"""把第二份片源的可靠线条移到原始 24 fps 画面，再做动画超分与稳定。
两个片源及时间线都是本项目专用。只在本地处理，原片的字幕空白区也会保留。
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from collections import deque
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import time
import cv2 as cv
import numpy as np
import torch
from upscale import AnimeDetail

FRAMES = 5908
W, H = 1920,1080
SAFE = 864  # 新片只解码顶部 864 行作参考，完全避开双语歌词。
cv.setNumThreads(1)


def ref_index(frame):
    # 30 fps 参考片与 24 fps 原片的剪辑点相差约 142 帧，绝对换算避免漂移。
    return (frame*5+570)//4


def ffmpeg_exe(supplied=None):
    found = supplied or shutil.which('ffmpeg')
    if not found:
        import imageio_ffmpeg
        found = imageio_ffmpeg.get_ffmpeg_exe()
    return str(found)


@contextmanager
def raw_frames(exe, file, start, reference=False):
    shape = (SAFE,W) if reference else (H,W,3)
    filt = ('crop=1920:864:0:0,extractplanes=y' if reference else
            'scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=bicubic+accurate_rnd+full_chroma_int')
    # 仅重设裸帧管道的显示时间。绝不插帧，保留每个原始样本。
    filt+=f',settb=1/{30 if reference else 24},setpts=N'
    # 从指定帧之前的半个帧间隔开始，兼容来源的毫秒级时间戳取整。
    cmd=[exe,'-v','error','-nostdin','-threads','2','-ss',
         str(max(0,start-0.5)/(30 if reference else 24)), '-i',str(file),
         '-an','-filter_threads','1','-vf',filt,'-fps_mode','passthrough',
         '-pix_fmt','gray' if reference else 'bgr24','-f','rawvideo','pipe:1']
    with sp.Popen(cmd,stdout=sp.PIPE) as proc:
        def read():
            raw = proc.stdout.read(int(np.prod(shape)))
            if not raw:
                return None
            if len(raw) != np.prod(shape):
                raise RuntimeError('片源解码提前中断')
            return np.frombuffer(raw,np.uint8).reshape(shape)
        try:
            yield read
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.stdout.close()
            proc.wait()


def luminance(bgr):
    return cv.transform(bgr,np.array([[0.0722,0.7152,0.2126]],np.float32))


def local_band(img):
    f=img.astype(np.float32)
    return f-cv.GaussianBlur(f,(13,13),2.15)


def align_luma(base, other):
    # 两个版本经历过不同的调色、压缩与帧率转换。
    # 仅在相位一致的局部细节上借用参考片亮度，底色、构图和运动仍由原片决定。
    def half(a):
        y=cv.resize(a,(W//2,SAFE//2),interpolation=cv.INTER_AREA).astype(np.float32)
        return y-cv.GaussianBlur(y,(7,7),1.25)
    (x,y),score=cv.phaseCorrelate(half(base),half(other))
    if score<.14 or not (abs(x)<1.75 and abs(y)<1.75):
        return None
    shift=np.float32([[1,0,-2*x],[0,1,-2*y]])
    return cv.warpAffine(other,shift,(W,SAFE),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REFLECT_101)


def fuse(frame, main, ref):
    if ref is None or frame<58 or frame>=5668:
        return main,0.0
    y=luminance(main[:SAFE])
    aligned=align_luma(y,ref)
    if aligned is None:
        return main,0.0
    a=local_band(y)
    b=local_band(aligned)*(255/219)
    # 窗口内的相关性低、能量太弱或出现叠帧时不传递高频。
    box=lambda v: cv.blur(v,(13,13))
    aa=box(a*a)
    bb=box(b*b)
    cross=box(a*b)
    rho=cross/np.sqrt((aa+.45)*(bb+.45))
    ratio=np.sqrt((aa+1.0)/(bb+1.0))
    reliable=np.clip((rho-.55)*3.1,0.,1.)*np.clip((1.55-ratio)*3.0,0.,1.)
    reliable*=np.clip((ratio-.36)*3.2,0.,1.)
    reliable=cv.GaussianBlur(reliable,(7,7),1.4)
    reliable[-48:]*=np.linspace(1,0,48,dtype=np.float32)[:,None]
    delta=(b*np.clip(ratio*1.08,.75,1.42)-a)*(.73*reliable)
    # 参考图的任意单点变化有上限，避免把另一个姿态的边缘叠到当前帧。
    delta=np.clip(np.rint(delta),-14,14).astype(np.int16)
    result=main.copy()
    result[:SAFE]=cv.add(main[:SAFE],cv.merge([delta]*3),dtype=cv.CV_8U)
    return result, float(reliable.mean())


def fine_texture(source, sr):
    # 网络有时会将微弱的星点、弧线、草叶视为噪声。对比超分前后的同频亮度，
    # 在这些减弱的细节上补回原片信息，不在强边缘外侧制造亮圈。
    original=luminance(source)
    reduced=luminance(cv.resize(sr,(W,H),interpolation=cv.INTER_AREA))
    a=local_band(original)
    b=local_band(reduced)
    high=np.clip((np.abs(a)-1.8)*.31,0,1)
    edge=cv.dilate(np.abs(a),np.ones((5,5),np.uint8))
    high*=np.clip((52.-edge)/32,0,1)
    delta=np.sign(a)*np.maximum(0,1.12*np.abs(a)-np.abs(b))*high
    delta=np.clip(delta,-14,14)
    residual=cv.resize(delta,(2*W,2*H),interpolation=cv.INTER_CUBIC)
    residual=np.rint(residual).astype(np.int16)
    return cv.add(sr,cv.merge([residual]*3),dtype=cv.CV_8U)


class StillAreas:
    """仅平滑确实静止的局部。移动区域、转场和明显亮度变化直接采用当前结果。"""
    def __init__(self):
        self.prev=None
        self.last=None

    def __call__(self, base, current):
        small=cv.resize(base,(W//2,H//2),interpolation=cv.INTER_AREA)
        out=current
        if self.last is not None:
            d=cv.absdiff(small,self.prev)
            d=cv.max(cv.max(d[:,:,0],d[:,:,1]),d[:,:,2]).astype(np.float32)
            mask=np.clip((2.1-cv.blur(d,(5,5)))*.48,0.,1.)*.60
            mask*=np.clip((9-cv.dilate(d,np.ones((3,3),np.uint8)))/7,0,1)
            if mask.mean()>.015:
                # 用小整数掩码混合，减少长镜头中模型锐化造成的逐帧闪动。
                weights=cv.resize(mask,(2*W,2*H),interpolation=cv.INTER_LINEAR)
                out=cv.blendLinear(self.last,current,weights,1-weights)
        self.last=out
        self.prev=small
        return out


def save_frame(path,im):
    target=path.with_suffix('.tmp.png')
    ok,encoded=cv.imencode('.png',im,[cv.IMWRITE_PNG_COMPRESSION,1])
    if not ok:
        raise OSError(path)
    target.write_bytes(encoded.tobytes())
    target.replace(path)


def process(args):
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    up=AnimeDetail(args.weights,args.device)
    dest=args.cache
    dest.mkdir(parents=True,exist_ok=True)
    start=args.start
    end=min(args.stop,FRAMES)
    if args.resume:
        while start<end and (dest/f'{start:04d}.png').exists():
            start+=1
        if start==end:
            return
    resuming = args.resume and start > args.start
    first = start-1 if resuming else max(0, start-4)
    ref_start=min(ref_index(first),7478)
    clock=time.monotonic()
    pending,writing=deque(),deque()
    stab=StillAreas()
    log_path=dest/'restore.tsv'
    with (ThreadPoolExecutor(2) as pre, ThreadPoolExecutor(2) as post, ThreadPoolExecutor(2) as io,
          raw_frames(args.ffmpeg,args.clean,first) as read_clean,
          raw_frames(args.ffmpeg,args.reference,ref_start,True) as read_new,
          log_path.open('a' if args.resume else 'w',encoding='utf-8') as log):
        if resuming:
            # 用最后一张已落盘的无损帧重建时间平滑状态，保持断点两侧一致。
            previous_png=(dest / f'{first:04d}.png').read_bytes()
            stab.last = cv.imdecode(np.frombuffer(previous_png,np.uint8),cv.IMREAD_COLOR)
            previous = read_clean()
            if stab.last is None or previous is None or stab.last.shape != (H*2,W*2,3):
                raise ValueError('无法读取断点前的中间帧')
            stab.prev = cv.resize(previous,(W//2,H//2),interpolation=cv.INTER_AREA)
            first = start
        next_ref=ref_start
        def pairs():
            nonlocal next_ref
            for i in range(first,end):
                main=read_clean()
                if main is None:
                    raise ValueError(f'原片在第 {i} 帧之前结束')
                aux=None
                if 58<=i<5668:
                    while next_ref<=ref_index(i):
                        aux=read_new()
                        if aux is None:
                            raise ValueError(f'参考片在第 {next_ref} 帧之前结束')
                        next_ref+=1
                yield i,main,aux
        def inputs():
            for i,main,ref in pairs():
                pending.append((i,main,pre.submit(fuse,i,main,ref)))
                if len(pending)>=4:
                    yield pending.popleft()
            while pending:
                yield pending.popleft()
        def restored():
            queue=deque()
            for i,main,future in inputs():
                source,coverage=future.result()
                if not np.any(main):
                    result=np.zeros((H*2,W*2,3),np.uint8)
                else:
                    result=up(source)
                queue.append((i,main,coverage,post.submit(fine_texture,source,result)))
                if len(queue)>=3:
                    yield queue.popleft()
            while queue:
                yield queue.popleft()
        for i,main,coverage,task in restored():
            out=stab(main,task.result())
            if i<start:
                continue
            path=dest/f'{i:04d}.png'
            writing.append(io.submit(save_frame,path,out))
            if len(writing)>4:
                writing.popleft().result()
            print(i,ref_index(i) if coverage else -1,round(coverage,5),file=log,sep='\t')
            if i%48==47 or i==end-1:
                log.flush()
                speed=(i+1-start)/(time.monotonic()-clock)
                print(f'{i+1}/{end}   {speed:.2f} fps   ETA {(end-i-1)/speed:.0f}s',flush=True)
        for task in writing:
            task.result()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('clean',type=Path)
    parser.add_argument('reference',type=Path)
    parser.add_argument('--weights',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--ffmpeg')
    parser.add_argument('--start',type=int,default=0)
    parser.add_argument('--stop',type=int,default=FRAMES)
    parser.add_argument('--device',default='cuda')
    parser.add_argument('--resume',action='store_true')
    a=parser.parse_args()
    if not 0 <= a.start < a.stop <= FRAMES:
        parser.error('请检查起止帧')
    a.ffmpeg=ffmpeg_exe(a.ffmpeg)
    process(a)
