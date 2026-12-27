"""将已经打包的 4K 网格光栅化为 MP4。无需恢复缓存、原视频画面或模型。"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import ctypes as ct
import os
import shutil
import subprocess as sp
import time

import numpy as np
from pack import ROOT,WIDTH,HEIGHT,FRAMES,FPS,GROUP,compile_library,read_group


def get_decoder(compiler, output):
    dll=compile_library(compiler,output/'.build'/'raster.dll')
    fn=dll.draw_mesh
    fn.argtypes=[ct.c_char_p,ct.c_int,ct.c_void_p]
    fn.restype=ct.c_int
    return fn


def render(fn,i,data):
    out=np.empty((HEIGHT,WIDTH,3),np.uint8)
    result=fn(data,len(data),out.ctypes.data)
    if result<=0:
        raise ValueError(f'第 {i} 帧解码错误，返回值 {result}')
    return out


def read_frames(args):
    for g in range((args.limit+GROUP-1)//GROUP):
        for index,data in read_group(args.root/'mesh',g,args.follow):
            if index>=args.limit:
                return
            yield index,data


def main(args):
    args.root=args.root.resolve()
    exe=args.ffmpeg or shutil.which('ffmpeg')
    if not exe:
        import imageio_ffmpeg
        exe=imageio_ffmpeg.get_ffmpeg_exe()
    if args.export.suffix.lower()!='.mp4' or args.export.exists():
        raise ValueError('请指定一个尚未使用的 MP4 文件名')
    audio=args.root/'music.m4a'
    if args.clean:
        if args.clean.resolve()==args.export.resolve():
            raise ValueError('禁止覆盖输入 MP4')
        args.root.mkdir(parents=True,exist_ok=True)
        audio_tmp=audio.with_suffix('.part.m4a')
        sp.run([exe,'-v','error','-y','-i',str(args.clean),'-map','0:a:0','-c:a','copy',
                '-movflags','+faststart',str(audio_tmp)],check=True)
        audio_tmp.replace(audio)
    if not audio.exists():
        raise FileNotFoundError('请传入 --clean 或准备 music.m4a')
    fn=get_decoder(args.compiler,args.root)
    args.export.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.export.with_suffix(f'.{os.getpid()}.part.mp4')
    # 统一 Rec.709 矩阵和信号范围。音轨不重编码，输出时钟和第一版一样。
    cmd=[exe,'-v','error','-n','-f','rawvideo','-pix_fmt','bgr24','-s:v',f'{WIDTH}x{HEIGHT}',
         '-framerate',str(FPS),'-i','pipe:0','-i',str(audio),'-map','0:v:0','-map','1:a:0',
         '-vf',('scale=out_color_matrix=bt709:in_range=pc:out_range=tv:flags=bicubic+accurate_rnd,'
                'format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709'),
         '-filter_threads','2','-c:v','libx264','-preset',args.preset,'-crf',str(args.crf),
         '-threads:v',str(args.threads),'-tune','animation','-g','120','-pix_fmt','yuv420p',
         '-x264-params','colorprim=bt709:transfer=bt709:colormatrix=bt709',
         '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv',
         '-c:a','copy','-movflags','+faststart']
    if args.limit<FRAMES:
        cmd.extend(['-t',str(args.limit/FPS)])
    cmd.extend([str(tmp)])
    start=time.monotonic()
    pending=deque()
    with sp.Popen(cmd,stdin=sp.PIPE) as proc,ThreadPoolExecutor(2) as pool:
        try:
            count=0
            for i,payload in read_frames(args):
                pending.append(pool.submit(render,fn,i,payload))
                if len(pending)>=4:
                    proc.stdin.write(pending.popleft().result())
                    count+=1
                    if count%96==0:
                        print(f'{count}/{args.limit}   {count/(time.monotonic()-start):.2f} fps',flush=True)
            while pending:
                proc.stdin.write(pending.popleft().result())
                count+=1
            proc.stdin.close()
            if proc.wait():
                raise sp.CalledProcessError(proc.returncode,proc.args)
            if count!=args.limit:
                raise ValueError(f'实际写出 {count} 帧，预期 {args.limit} 帧')
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            raise
    tmp.replace(args.export)
    print(f'完成 {count} 帧，耗时 {time.monotonic()-start:.1f} 秒',args.export)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--export',type=Path,required=True)
    p.add_argument('--clean',type=Path,help='可选。仅复制 24 fps 无字幕源的音轨')
    p.add_argument('--ffmpeg')
    p.add_argument('--compiler',default='g++')
    p.add_argument('--threads',type=int,default=8)
    p.add_argument('--preset',default='fast')
    p.add_argument('--crf',type=int,default=12)
    p.add_argument('--limit',type=int,default=FRAMES)
    p.add_argument('--follow',action='store_true')
    args=p.parse_args()
    if not (1<=args.limit<=FRAMES and args.threads>0 and 0<=args.crf<=51):
        p.error('帧数、CRF 或线程数无效')
    main(args)
