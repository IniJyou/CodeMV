"""Render Japanese typography on one uncompressed BGR frame. No video is read here."""
from typing import NamedTuple
from functools import lru_cache
from math import sin,cos,pi
import numpy as np

from score import CUES,SCORE,Shot,FPS,W,H,at
from ink import (glyph,stamp,PALETTE,col,mix,WHITE,AMBER,smooth,sat,ease,step)
from marks import embellish

class Letter(NamedTuple):
    ch: str
    part: int
    row: int
    pos: int
    slot: int
    group: int
    count: int
    x: float
    y: float
    hit: float
    tail: float
    size: int
    bold: bool

class Layout(NamedTuple):
    chars: tuple
    left: float
    right: float
    top: float
    bottom: float

@lru_cache(maxsize=128)
def layout(shot):
    s=shot
    c=CUES[s.cue]
    p=c['parts']
    lines=[(s.first,s.stop)] if not s.split else [(s.first,s.split),(s.split,s.stop)]
    chars=[]
    for row,(first,stop) in enumerate(lines):
        row_data=[]
        pen=0.
        for group in range(first,stop):
            text=p[group]['text']
            hit=s.start if group==s.first else p[group]['start']
            end=p[group+1]['start'] if group+1<s.stop else s.end
            if group>first and s.fx=='list':
                pen+=.25*s.size
            if group>first and s.fx=='hollow' and group==2:
                pen+=.30*s.size
            if group>first and s.fx=='finish':
                pen+=.18*s.size
            count=len(text.rstrip('　'))
            for k,ch in enumerate(text):
                if ch=='　':
                    if group!=stop-1:pen+=.57*s.size
                    continue
                bold=((s.fx=='guard' and k<4) or (s.fx=='cut' and k<2) or
                      (s.cue in (48,49) and k<2) or (s.cue==63 and group>=1) or
                      (s.fx=='list' and k<count-1) or s.ink in ('arch','vellum') or
                      (s.fx=='thread' and group==3 and k==0))
                size=s.size
                if s.fx=='guard' and k<4:size=round(size*1.076)
                if s.fx=='cut' and k<2 and group==0:size=round(size*1.097)
                if s.fx=='thread' and group==3 and k==0:size=round(size*1.153)
                if s.fx=='list' and k==count-1:size=round(size*.84)
                if s.fx=='finish' and group==1 and k<2:size=round(size*1.086)
                advance=(.60 if ch in '、。' and not s.vertical else 1.)*size
                center=pen+size*.5
                row_data.append((ch,group,k,count,hit,end,size,bold,center))
                pen+=advance+s.spacing*s.size
        length=pen-s.spacing*s.size
        # Right-to-left vertical columns. Slightly stagger the shorter column.
        shift=(row-(len(lines)-1)*.5)*s.size*(1.62 if s.vertical else 1.51)
        for j,(ch,g,k,n,hit,end,size,bold,u) in enumerate(row_data):
            x=s.x-shift if s.vertical else s.x+u-length/2
            y=s.y+u-length/2+shift*.6 if s.vertical else s.y+shift
            if s.fx=='answer' and not s.vertical:
                x+=shift*.86
            if s.cue==21 and s.split and row==0:y+=.019*H
            if s.cue==50:x+=shift*1.20
            if s.fx=='list' and k==n-1:y+=.045*s.size
            chars.append(Letter(ch,g,row,j,len(chars),k,n,x,y,hit,end,size,bold))
    assert chars
    return Layout(tuple(chars),min(l.x-l.size/2 for l in chars),max(l.x+l.size/2 for l in chars),
                  min(l.y-l.size/2 for l in chars),max(l.y+l.size/2 for l in chars))

def motion(s,l,box,t):
    """Start with the whole thought in view, reserving longer rests for the word cues."""
    local=t-s.start
    dur=s.end-s.start
    left=s.end-t
    pal=PALETTE[s.ink]
    size=l.size
    fraction=l.slot/max(1,len(box.chars)-1)
    inside=l.group/max(1,l.count-1)
    span=l.tail-l.hit
    if s.late:
        pause=min(.135,span*.22)
        origin=max(s.start,l.hit-.10)
        if l.part==s.stop-1 and l.part>s.first and span<1.12:
            pause=min(.085,span*.13)
            origin=max(s.start,l.hit-(.12 if s.cue==63 else .167))
        delay=inside*pause
    elif s.hard:
        origin=s.start
        delay=fraction*.055
    else:
        origin=s.start
        delay=fraction*min(.245,dur*.145)
    if s.fx=='question' and l.slot==len(box.chars)-1:
        delay+=.185 if s.cue==49 else .07
    age=t-origin-delay
    onset=.115 if s.hard else .183
    if s.late:onset=min(.151 if span<1.12 else .18,span*.24)
    if s.fx in ('tide','question'):onset=.262
    if s.fx in ('station','still'):onset=.205
    rise=step(age,-.016,onset)
    fall=step(left,0.,min(.19,dur*.127))
    if s.fx in ('tide','star','dust','finish','question'):
        fall=step(left,.0,.255 if s.fx!='finish' else .295)
    if s.hard:fall=step(left,-.01,.074)
    if s.fx=='thread' and s.first==0:fall=step(left,.0,.234)
    if (s.cue in (3,6,16,36,61) and s.stop<len(CUES[s.cue]['parts'])):
        fall=step(left,-.015,.08)
    dx=0.
    dy=(1-ease(age/.31))*size*.137
    if s.vertical:
        dx=(1.-ease(age/.29))*size*.091
        dy=(1.-ease(age/.29))*size*-.14
    if s.fx=='wind':
        dx=(1.-ease(age/.45))*size*(.28 if s.first else -.27)
        dy*=.66
    if s.fx in ('cut','list','guard'):
        dy=-(1.-ease(age/.22))*size*(.095 if s.fx=='list' else .07)
        if s.fx=='cut':dx=(1.-ease(age/.18))*size*(.11 if l.slot>=2 else -.11)
    if s.fx in ('bridge','still','finish','station'):
        dy=0.
    if s.fx=='hollow' and l.part==2:
        dx=step(t,l.hit-.20,l.hit+.29)*size*.14
    if s.fx in ('tide','question'):
        f=sat(local/dur)
        dy=(.24*(1.-ease(age/.51))-.24*f-.12*(1.-fall))*size
        dx=sin(local*1.59+.39*l.slot)*.033*size
        if s.cue==49:
            dy*=.5
            dx=0.
    if s.fx=='star' or s.fx=='dust':
        dx=(l.x-s.x)*.015*(sat(local/dur)-.5)
    # An accent follows each phrase. It settles once, without periodic pulsing.
    time_in_group=(l.group+.08)/max(1,l.count)
    note=l.hit+time_in_group*span*.73
    pulse=step(t,note-.10,note+.075)*(1.-step(t,note+.10,note+.46))
    said=step(t,note-.16,note+.032)
    if s.fx=='keys':
        dy+=pulse*size*.116
    tone=.64*pulse
    if s.fx=='cut' and l.group<2:tone=.78+.22*pulse
    if s.fx=='guard' and l.group<4:tone=.48+.43*pulse
    if s.fx=='list' and l.group<l.count-1:tone=.39+.58*pulse
    if s.fx=='thread' and l.part==3 and l.group==0:tone=1.
    if s.fx=='finish':tone=.85*pulse if l.part==1 else .12*pulse
    if s.fx in ('still','bridge'):tone=.12*pulse
    fg=mix(pal.text,pal.accent,tone)
    alpha=rise*fall*(.86+.14*said if not s.late else 1.)
    write=1.
    if s.fx=='write':
        sweep=min(span*.60,.535) if s.late else min(dur*.42,.66)
        frac=inside if s.late else fraction
        write=step(t,origin+frac*sweep-.032,origin+frac*sweep+.155)
        dy=(1.-write)*size*.043
        alpha=fall
    if s.fx in ('blame','plane'):
        write=step(t,s.start+fraction*.31-.014,s.start+fraction*.31+.18)
    return (l.x+dx,l.y+dy,fg,alpha,write)

def draw(frame,index):
    s=at(index)
    if s is None:
        return
    assert frame.shape==(H,W,3) and frame.dtype==np.uint8
    t=(index+.5)/FPS
    box=layout(s)
    pal=PALETTE[s.ink]
    embellish(frame,s,box,pal,t,index)
    for l in box.chars:
        x,y,fg,alpha,write=motion(s,l,box,t)
        if alpha<.003 or write<=.0: continue
        mat=glyph(l.ch,l.size,s.hand,s.vertical,l.bold)
        stamp(frame,mat,x,y,fg,pal,alpha,write)
