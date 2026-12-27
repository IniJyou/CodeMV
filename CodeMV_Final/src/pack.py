"""V2 本地网格文件的编译、分片和读取。"""
import base64
import ctypes as ct
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import time
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WIDTH,HEIGHT,FPS,FRAMES,GROUP = 3840,2160,24,5908,12


def compile_library(compiler, file):
    directory=file.resolve().parent
    directory.mkdir(parents=True,exist_ok=True)
    found=shutil.which(compiler)
    if not found:
        raise FileNotFoundError('请用 --compiler 指定 MinGW-w64 的 g++.exe')
    env=dict(os.environ,TMP=str(directory),TEMP=str(directory),TMPDIR=str(directory))
    env['PATH']=str(Path(found).resolve().parent)+os.pathsep+env.get('PATH','')
    link = '-static' if os.name == 'nt' else '-fPIC'
    sp.run([found,'-std=c++17','-O3','-march=native','-ffast-math','-shared',link,
            '-o',str(file.resolve()),str(HERE/'mesh.cpp')],env=env,check=True)
    return ct.CDLL(str(file.resolve()))


def await_file(file, follow):
    if file.is_file():
        return
    if not follow:
        raise FileNotFoundError(str(file))
    deadline=time.monotonic()+300
    while not file.is_file():
        if time.monotonic()>=deadline:
            raise TimeoutError(f'未在 5 分钟内收到 {file}，请先检查上一阶段')
        time.sleep(.18)


def write_group(folder, number, frames):
    b64=base64.b64encode(zlib.compress(b''.join(frames),3))
    file=folder / f'{number:03d}.js'
    temp=file.with_suffix('.tmp')
    temp.write_bytes(f'window.feedMesh({number},"'.encode()+b64+b'");\n')
    temp.replace(file)


def read_group(folder,number,follow=False):
    file=folder / f'{number:03d}.js'
    await_file(file,follow)
    js=file.read_bytes()
    head=f'window.feedMesh({number},"'.encode()
    if not js.startswith(head) or not js.endswith(b'");\n'):
        raise ValueError(f'分片格式错误 {file.name}')
    raw=zlib.decompress(base64.b64decode(memoryview(js)[len(head):-4],validate=True))
    p=0
    for f in range(number*GROUP,min(FRAMES,(number+1)*GROUP)):
        size,n,m=struct.unpack_from('<III',raw,p)
        if not (943<=n<=260000 and m==2*n-126 and 12+6*n+2*m<=size<=12+8*n+6*m and p+size<=len(raw)):
            raise ValueError(f'第 {f} 帧长度异常')
        yield f,raw[p:p+size]
        p+=size
    if p!=len(raw):
        raise ValueError(f'{file.name} 存在多余数据')

def read_png(path):
    # OpenCV on Windows may interpret a UTF-8 filename through the system code
    # page. Passing the compressed bytes handles arbitrary workspace names.
    import cv2 as cv
    import numpy as np
    if str(path).isascii():
        return cv.imread(str(path),cv.IMREAD_COLOR)
    return cv.imdecode(np.frombuffer(Path(path).read_bytes(),np.uint8),cv.IMREAD_COLOR)
