"""生成独立的无声对照短片和三组原尺寸局部。输入为两版导出的 MP4。"""
from pathlib import Path
import argparse
import shutil
import subprocess as sp
import tempfile

# 首帧从零计数，裁切起点以第一版的像素为单位。所有镜头都处于同一条 24 fps 时间线。
SHOTS = [(84,978,580,'站台'), (990,816,544,'草坡'), (2280,524,36,'桥下'),
         (3864,810,566,'深海'), (4302,398,164,'草帽'), (4476,1250,580,'堤岸')]
STILLS = [(96,1010,600), (2310,558,52), (4330,420,176)]
FONT = "fontfile='C\\:/Windows/Fonts/msyh.ttc'"
COLOR = '0x0e1d30'


def labels(scene=''):
    def text(label, x, size=27, color='white'):
        return f"drawtext={FONT}:text='{label}':x={x}:y=(72-th)/2:fontsize={size}:fontcolor={color}"
    tags = [text('第一版    /    1080p', 'w/4-tw/2'), text('第二版    /    4K', 'w*3/4-tw/2')]
    if scene:
        tags.append(text(scene, '(w-tw)/2', 23, '0xaac7de'))
    return ','.join(tags)


def main(a):
    ff = a.ffmpeg or shutil.which('ffmpeg')
    if not ff:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    def call(*cmd):
        sp.run([ff,'-hide_banner','-nostdin','-v','error','-n',*map(str,cmd)],check=True)
    def pair(i,x,y,w,h,tail,dest,still=False):
        t = (i-.25)/24
        # 按各自的编码矩阵解读片源。左边等比例放大两倍，右边为 4K 原尺寸。
        planes = []
        for k,mat in enumerate(('bt601','bt709')):
            z = k+1
            plane = (f'[{k}:v]settb=1/24,setpts=N,crop={w*z//2}:{h*z//2}:{x*z}:{y*z},'
                     f'scale={w}:{h}:in_color_matrix={mat}:out_color_matrix=bt709:'
                     'flags=bicubic+accurate_rnd+full_chroma_int,setsar=1')
            if still:
                plane+=',format=rgb24'
            planes.append(plane+f'[v{k}]')
        planes.append('[v0][v1]hstack=inputs=2,drawbox=x=iw/2-1:y=0:w=2:h=ih:color='+COLOR+':t=fill'+tail+'[v]')
        opts=['-frames:v','1'] if still else [
            '-frames:v','60','-r','24','-fps_mode','cfr','-enc_time_base','1:24',
            '-c:v','libx264','-tune','animation','-preset','fast',
            '-threads','4','-crf','12','-pix_fmt','yuv420p','-colorspace','bt709',
            '-color_primaries','bt709','-color_trc','bt709','-color_range','tv']
        call('-threads','2','-ss',t,'-i',a.first,'-threads','2','-ss',t,'-i',a.second,
             '-filter_complex_threads','2','-filter_complex',';'.join(planes),
             '-map','[v]','-an',*opts,dest)
    a.output.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=a.output) as folder:
        tmp=Path(folder)
        pieces=[]
        for n,(i,x,y) in enumerate(STILLS):
            file=tmp/f'still-{n}.png'
            pair(i,x,y,768,380,'',file,True)
            pieces+=['-i',file]
        filters=(f'[0:v]pad=iw:ih+72:0:72:{COLOR},{labels()}[a];'
                 f'[1:v]pad=iw:ih+4:0:4:{COLOR}[b];[2:v]pad=iw:ih+4:0:4:{COLOR}[c];'
                 '[a][b][c]vstack=inputs=3[v]')
        call(*pieces,'-filter_complex',filters,'-map','[v]','-frames:v','1',a.output/'同帧局部.png')
        if a.still:
            return
        clips=[]
        for n,(i,x,y,shot) in enumerate(SHOTS):
            name=f'clip-{n}.mp4'
            pair(i,x,y,960,640,f',pad=iw:ih+72:0:72:{COLOR},'+labels(shot),tmp/name)
            clips.append(f"file '{name}'\nduration 2.5\n")
            print(shot,flush=True)
        (tmp/'clips.txt').write_text(''.join(clips),encoding='utf8')
        call('-f','concat','-safe','1','-i',tmp/'clips.txt','-map','0:v','-c','copy',
             '-movflags','+faststart',a.output/'15秒同帧对比.mp4')


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('first',type=Path)
    p.add_argument('second',type=Path)
    p.add_argument('-o','--output',type=Path,required=True)
    p.add_argument('--ffmpeg')
    p.add_argument('--still',action='store_true')
    main(p.parse_args())
