"""Small-area compositor for the Japanese lettering and the animated line.
BGR byte surfaces, antialiased FreeType mattes, fixed subpixel vector paths.
"""
from __future__ import annotations
from functools import lru_cache
from math import sin,cos,pi,ceil,floor
from typing import NamedTuple

import cv2 as cv
from PIL import Image,ImageDraw,ImageFont
import numpy as np

from score import DIR,W,H

def col(x):
    return tuple(int(x[i:i+2],16) for i in (4,2,0))

def mix(a,b,t):
    return tuple(u+(v-u)*t for u,v in zip(a,b))

class Ink(NamedTuple):
    text:tuple
    accent:tuple
    mark:tuple
    glint:tuple
    bed:tuple
    rim:float
    bloom:float

def ink(a,b,c,d,e,r,g):
    return Ink(*(col(h) for h in (a,b,c,d,e)),r,g)

PALETTE = {
   'sky':   ink('122d4e','0a5876','1c6285','fffaf0','f5fcff',.315,.31),
   'paper': ink('17243e','9e4439','993e33','ffb166','fffdf6',.485,.47),
   'deep':  ink('f6f9ff','9fdef8','aadffa','fbfcf9','051333',.49,.53),
   'arch':  ink('fff9ed','ffdcaf','ffd797','fff9e5','0a122e',.72,.71),
   'fire':  ink('361b36','6e2b37','662435','fff5cc','ffd5af',.21,.22),
   'vellum': ink('0c1d35','612939','9d332b','ffb166','fff5e8',.65,.67),
   'afterglow': ink('fff8e9','ffe4bf','ffd9a9','fffef8','272038',.74,.65),
   'dusk':  ink('fff8e9','ffe4bf','ffd9a9','fffef8','251c38',.57,.52),
}
AMBER=col('e27b4c')
MINT=col('a7e3ff')
WHITE=col('fffaf2')
DUSK=col('673549')

def sat(x):
    return min(1.,max(0.,x))

def smooth(x):
    x=sat(x)
    return x*x*(3.-2.*x)

def ease(x):
    return 1.-(1.-sat(x))**3

def step(x,a,b):
    return smooth((x-a)/(b-a))

@lru_cache(maxsize=128)
def font(hand,size):
    file = DIR/('KleeOne/KleeOne-SemiBold.ttf' if hand else 'ShipporiMincho/ShipporiMincho-SemiBold.ttf')
    if not file.is_file():
        raise FileNotFoundError(f'缺少日文字体 {file.name}，请参阅 docs/rebuild.md 中的字体路径')
    return ImageFont.truetype(str(file),size,layout_engine=ImageFont.Layout.BASIC)

@lru_cache(maxsize=900)
def glyph(ch,size,hand,vert,bold):
    # Rasterize at twice the final size. Use a common ideographic baseline,
    # preserving the side bearings and the relative sizes of the kana.
    em=size*2
    face=font(hand,em)
    length=ceil(size*1.70)
    cx=cy=length
    box=face.getbbox('国',anchor='ls')
    base=cy-(box[1]+box[3])/2
    if vert and ch in 'っゃゅょぁぇぃぉぅッャュョァィゥェォ':
        cx+=em*.112
        base-=em*.102
    canvas=Image.new("L",(length*2,length*2))
    drawer=ImageDraw.Draw(canvas)
    pen=2 if bold else 1
    if vert and ch in '、。':
        cx+=em*.575
        base-=em*.608
    drawer.text((round(cx-face.getlength(ch)/2),round(base)),ch,anchor='ls',
                font=face,fill=255,stroke_width=pen,stroke_fill=255)
    matte=cv.resize(np.asarray(canvas),(length,length),interpolation=cv.INTER_AREA)
    # A narrow contrasting rim and a soft bloom, cached separately so that
    # transitions can change their strength without blurring the ink.
    rim=cv.dilate(matte,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
    rim=cv.GaussianBlur(rim,(7,7),.92)
    aura=cv.dilate(matte,cv.getStructuringElement(cv.MORPH_ELLIPSE,(11,11)))
    aura=cv.GaussianBlur(aura,(0,0),size*.090)
    yy,xx=np.mgrid[0:length,0:length].astype(np.float32)
    write=(xx-length*.5+.14*(yy-length*.5))/size+.5
    return tuple(t.astype(np.float32)*(1./255.) for t in (matte,rim,aura))+(write,)

def stamp(dst,mat,x,y,fg,pal,alpha,write):
    if alpha<.003 or write<=0:
        return
    fill,rim,aura,edge=mat
    h,w=fill.shape
    x=round(x-w/2); y=round(y-h/2)
    assert x>=0 and x+w<=W and y>=0 and y+h<=H, (x,y,w,h)
    roi=dst[y:y+h,x:x+w]
    a=alpha
    if write<1:
        a=np.clip((write*1.48-.1-edge)*4.5,0.,1.)*alpha
    f=fill*a
    b=(rim*pal.rim + (1.-rim*pal.rim)*aura*pal.bloom)*(1.-f)*a
    remain=1.-f-b
    # Fixed cropping and arithmetic across frames keep static captions stable.
    roi[:]=cv.merge([cv.convertScaleAbs(roi[:,:,i]*remain+f*fg[i]+b*pal.bed[i])
                     for i in range(3)])

def blend(tile,mask,paint,opacity):
    if tile.size==0 or opacity<.003:
        return
    a=mask.astype(np.float32)*(min(opacity,1.)/255.)
    b=1.-a
    tile[:]=cv.merge([cv.convertScaleAbs(tile[:,:,i]*b+a*paint[i]) for i in range(3)])

def path(dst,xy,paint,alpha=.9,width=3,closed=False):
    if alpha<.005 or len(xy)<2:
        return
    pts=np.asarray(xy,dtype=np.float32)
    x,y,w,h=cv.boundingRect(pts)
    pad=int(width)+3
    l=max(0,x-pad); t=max(0,y-pad)
    r=min(W,x+w+pad); b=min(H,y+h+pad)
    if r<=l or b<=t:return
    mask=np.zeros((b-t,r-l),np.uint8)
    cv.polylines(mask,[np.rint((pts-(l,t))*16).astype(np.int32)],closed,255,width,cv.LINE_AA,4)
    blend(dst[t:b,l:r],mask,paint,alpha)

def dot(dst,x,y,r,paint,alpha=.9,stroke=-1):
    if r<.5 or alpha<.005:return
    pad=ceil(r+max(0,stroke))+4
    l=max(0,floor(x)-pad); t=max(0,floor(y)-pad)
    u=min(W,ceil(x)+pad); v=min(H,ceil(y)+pad)
    if u<=l or v<=t:return
    mask=np.zeros((v-t,u-l),np.uint8)
    cv.circle(mask,(round((x-l)*16),round((y-t)*16)),round(r*16),255,stroke,cv.LINE_AA,4)
    blend(dst[t:v,l:u],mask,paint,alpha)

def star(dst,x,y,r,paint,alpha=.9):
    if r<1 or alpha<.005:return
    for ux,uy in ((.94,.0),(.0,1.25)):
        path(dst,[(x-ux*r,y-uy*r),(x+ux*r,y+uy*r)],paint,alpha,2)
    dot(dst,x,y,r*.25,paint,alpha)

def curve(p0,p1,p2,p3,end=1.,begin=0.,n=66):
    # Bezier control points are in native output pixels.
    t=np.linspace(begin,end,n,dtype=np.float32)[:,None]
    u=1-t
    return (u*u*u*p0+3*u*u*t*p1+3*u*t*t*p2+t*t*t*p3)
