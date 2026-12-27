"""Encode either picture directly from the stabilized PNGs. The source AAC is stream copied."""
import argparse
from collections import deque
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess as sp
import time
import cv2 as cv
from pack import ROOT,WIDTH,HEIGHT,FPS,FRAMES,await_file,read_png

cv.setNumThreads(1)


def executable(name):
    if name or shutil.which("ffmpeg"):
        return name or shutil.which("ffmpeg")
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def command(args,exe,out):
    # FFmpeg's implicit RGB conversion on Windows sometimes defaults to BT.601.
    # Set both the conversion matrix and the signalling for this 4K master.
    cmd=[exe,'-v','error','-xerror','-n','-f','rawvideo','-pix_fmt','bgr24','-s:v',f'{WIDTH}x{HEIGHT}',
         '-framerate',str(FPS),'-i','pipe:0','-i',str(args.audio),'-map','0:v:0','-map','1:a:0',
         '-vf',('scale=out_color_matrix=bt709:in_range=pc:out_range=tv:flags=bicubic+accurate_rnd,'
                'format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709'),
         '-filter_threads','2','-c:v','libx264','-preset',args.preset,'-crf',str(args.crf),
         '-threads:v',str(args.threads),'-tune','animation','-g','120','-pix_fmt','yuv420p',
         '-x264-params','colorprim=bt709:transfer=bt709:colormatrix=bt709',
         '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv',
         '-c:a','copy','-movflags','+faststart']
    if args.limit<FRAMES:
        cmd.extend(['-t',str(args.limit/FPS)])
    cmd.extend([str(out)])
    return cmd


def encode(args):
    files=[args.export]+([args.pair] if args.pair else [])
    if len({f.resolve() for f in files})!=len(files):
        raise ValueError('无字幕和有字幕成片须使用不同的文件名')
    for file in files:
        if file.suffix.lower()!='.mp4' or file.exists():
            raise ValueError(f'输出须为尚不存在的 MP4 文件 {file}')
        file.parent.mkdir(parents=True,exist_ok=True)
    if not args.audio.is_file():
        raise FileNotFoundError(args.audio)
    if args.lyrics or args.pair:
        from lyrics import draw
    exe=executable(args.ffmpeg)
    temps=[f.with_suffix(f'.{os.getpid()}.part.mp4') for f in files]
    def prepare(index):
        path=args.cache/f'{index:04d}.png'
        await_file(path,args.follow)
        frame=read_png(path)
        if frame is None or frame.shape!=(HEIGHT,WIDTH,3):
            raise ValueError(f'缓存帧损坏 {path}')
        if args.lyrics:
            draw(frame,index)
        return frame

    def with_subtitles(i,frame):
        draw(frame,i)
        return frame

    def write_frame(proc,frame):
        if proc.stdin.write(frame)!=frame.nbytes:
            raise OSError('未能向 FFmpeg 写入完整视频帧')

    start=time.monotonic()
    pending=deque()
    annotated=deque()
    with ExitStack() as stack:
        pipes=[stack.enter_context(sp.Popen(command(args,exe,f),stdin=sp.PIPE)) for f in temps]
        pool=stack.enter_context(ThreadPoolExecutor(args.readers))
        if args.pair:
            lyrics_pool=stack.enter_context(ThreadPoolExecutor(2))
        try:
            warmup=args.readers
            for j in range(args.limit+warmup):
                if j<args.limit:
                    pending.append(pool.submit(prepare,j))
                if j<warmup:
                    continue
                i=j-warmup
                image=pending.popleft().result()
                # Finish the synchronous write before drawing on the same surface.
                write_frame(pipes[0],image)
                if args.pair:
                    annotated.append(lyrics_pool.submit(with_subtitles,i,image))
                    if len(annotated)>3:
                        write_frame(pipes[1],annotated.popleft().result())
                if (i+1)%96==0:
                    print(f'{i+1}/{args.limit}  {(i+1)/(time.monotonic()-start):.2f} fps',flush=True)
            while annotated:
                write_frame(pipes[1],annotated.popleft().result())
            for proc in pipes:
                proc.stdin.close()
            for proc in pipes:
                if proc.wait():
                    raise sp.CalledProcessError(proc.returncode,proc.args)
        except BaseException:
            for proc in pipes:
                if proc.poll() is None:
                    proc.kill()
            raise
    for tmp,file in zip(temps,files,strict=True):
        tmp.rename(file)
    print(f'完成 {args.limit} 帧，耗时 {time.monotonic()-start:.1f} 秒',*files)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--export',type=Path,required=True)
    view=p.add_mutually_exclusive_group()
    view.add_argument('--lyrics',action='store_true',help='只写出日语特效字幕版')
    view.add_argument('--pair',type=Path,help='同步写出日语特效版的路径，此时 --export 指定无字幕版路径')
    p.add_argument('--audio',type=Path,default=ROOT.parent/'CodeMV_4K'/'music.m4a')
    p.add_argument('--ffmpeg')
    p.add_argument('--threads',type=int,default=8)
    p.add_argument('--readers',type=int,default=3)
    p.add_argument('--preset',default='fast')
    p.add_argument('--crf',type=float,default=11.)
    p.add_argument('--limit',type=int,default=FRAMES)
    p.add_argument('--follow',action='store_true')
    args=p.parse_args()
    if not (1<=args.limit<=FRAMES and args.threads>0 and args.readers>0 and 0<=args.crf<=51):
        p.error('帧数、CRF 或线程数无效')
    encode(args)
