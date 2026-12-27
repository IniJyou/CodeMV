"""Losslessly pack native YUV420p crops and a fixed-scale heat map for offline comparison."""
import argparse
import base64
import json
from pathlib import Path
import subprocess as sp
import zlib

import cv2 as cv
import numpy as np
from plot import f, heat, ROOT

SCENES = [
    ('bench', '站台长椅', '看椅背的横线和靠近扶手的浅色块。'),
    ('hat', '帽檐与发丝', '帽檐斜线下方，头发边缘仍随风轻动。'),
    ('window', '教室窗框', '留意浅色墙面与竖直窗框的交界。'),
    ('early_water', '海上波纹', '注意远近两层波纹，细纹的移动应当保留。'),
    ('grass', '草坡', '横移时草叶本身在动。灰色区域没有计入近静止统计。'),
    ('diver', '水下', '比较深色的轮廓与周围细小的气泡。')
]


def frames(movie,sample,exe):
    n,k,x,y,w,h=sample
    vf=f'crop={w*2}:{h*2}:{x*2}:{y*2}:exact=1,settb=1/24,setpts=N'
    cmd=[exe,'-v','error','-xerror','-nostdin','-threads','2','-ss',str((n-.5)/24),
         '-i',str(movie),'-an','-sn','-filter_threads','1','-vf',vf,'-frames:v',str(k),
         '-fps_mode','passthrough','-pix_fmt','yuv420p','-f','rawvideo','pipe:1']
    with sp.Popen(cmd,stdout=sp.PIPE) as proc:
        try:
            for _ in range(k):
                data=proc.stdout.read(6*w*h)
                if len(data)!=6*w*h:
                    raise ValueError(f'截取失败 {movie.name}')
                yield np.frombuffer(data,np.uint8)
            if proc.wait():
                raise sp.CalledProcessError(proc.returncode,cmd)
        finally:
            if proc.poll() is None:
                proc.kill()


def encode(movie,ref,sample,exe):
    n,k,x,y,w,h=sample
    buf=bytearray()
    z=zlib.compressobj(8)
    def channel():
        previous=None
        for frame in frames(movie,sample,exe):
            change=frame if previous is None else np.subtract(frame,previous,dtype=np.uint8)
            buf.extend(z.compress(change))
            previous=frame
            yield frame[:4*w*h].reshape(2*h,2*w)
    chart,score=heat(ref,channel())
    # Every RGB value in the diagnostic chart is kept as computed in plot.py.
    # The encoded picture frames preceding it have not been resized or transcoded.
    buf.extend(z.compress(np.ascontiguousarray(chart)))
    buf.extend(z.flush())
    return dict(rms=score,data=base64.b64encode(buf).decode('ascii'))


def build(a):
    a.output.mkdir(exist_ok=True,parents=True)
    index=[]
    for name,title,tip in SCENES:
        sample=f.SAMPLES[name]
        n,k,x,y,w,h=sample
        ref=list(f.crop(a.ffmpeg,a.source,sample,1))
        old=encode(a.old,ref,sample,a.ffmpeg)
        new=encode(a.movie,ref,sample,a.ffmpeg)
        index.append(dict(id=name,title=title,n=n,k=k,w=2*w,h=2*h,old=old['rms'],new=new['rms'],tip=tip))
        path=a.output/(name+'.js')
        pack=[old['data'],new['data']]
        path.write_text('window.decodePair("'+name+'",'+json.dumps(pack,separators=(',',':'))+');\n',encoding='ascii')
        print(name,old['rms'],new['rms'],path.stat().st_size,flush=True)
    manifest='const samples='+json.dumps(index,ensure_ascii=False,indent=2)+';\n'
    (a.output/'samples.js').write_text(manifest,encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('movie',type=Path)
    p.add_argument('--old',type=Path,required=True)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--ffmpeg',default='ffmpeg')
    p.add_argument('--output',type=Path,default=ROOT/'checks'/'samples')
    build(p.parse_args())
