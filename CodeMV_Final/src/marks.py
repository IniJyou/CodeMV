"""Vector motifs. All motion is a function of the frame and the lyric score."""
from math import sin,cos,pi
import numpy as np
from ink import (W,H,WHITE,AMBER,MINT,DUSK,mix,step,smooth,ease,sat,path,dot,star,curve)

# Coordinates measured in the 4K redraw. The line stays attached to the finger
# until the cut at frame 1251. Then its shorter horizontal segment remains.
TIP=[
    (1217,.3974,.9505),(1220,.4122,.9046),(1223,.4266,.9116),
    (1226,.4398,.8801),(1229,.4570,.8481),(1232,.4570,.8093),
    (1235,.4635,.7921),(1238,.4661,.7778),(1241,.4740,.7692),
    (1244,.4740,.7611),(1247,.4711,.7583),(1250,.4664,.7532)]
X,Y,Z=np.array(TIP).T

def thread(dst,s,box,pal,t,idx,alpha):
    x,y=s.x,s.y
    center=.694*W
    y+=137
    start=(center-391,y)
    if 1219<=idx<1251:
        f=step(idx,1219,1246)
        px=np.interp(idx,X,Y)*W+6
        py=np.interp(idx,X,Z)*H
        a=(px,py); b=(px+320,py+18); c=(start[0]-364,start[1]+57)
        trail=curve(a,b,c,start,f)
        op=step(idx,1219,1225)
        path(dst,trail,mix(pal.mark,WHITE,.25),.27*op,7)
        path(dst,trail,WHITE,.95*op,4)
        star(dst,*trail[-1],22,WHITE,op)
        dot(dst,px,py,6,WHITE,op*.86)
    if idx>=1246:
        f=smooth((idx-1246)/21.)
        w=782*f
        opening=(idx<=1266)
        if s.first:
            # Writing the lyric draws the line a second time with a warm nib.
            growth=step(t,53.37,55.36)
            w=782+276*growth
            start=(center-w/2,y)
        end=(start[0]+w,y)
        opacity=step(idx,1246,1249)*step(55.93-t,0.,.35)
        path(dst,[start,end],WHITE,.48*opacity,6)
        path(dst,[start,end],pal.mark,.80*opacity,2)
        dot(dst,*start,6,pal.mark,.72*opacity,2)
        dot(dst,*end,8,AMBER,.96*opacity)
        if opening:star(dst,*end,17,WHITE,.89*opacity)
        if s.first:
            p=step(t,54.08,54.99)
            g=(start[0]+w*p,y)
            path(dst,[start,g],AMBER,.80*opacity,3)
            star(dst,*g,19,WHITE,opacity*step(t,54.06,54.21)*(1-step(t,54.89,55.24)))

def plane(dst,s,box,pal,t,a):
    # An outlined fold follows the turn of the paper without crossing the hand.
    f=step(t,s.start+.08,s.end-.12)
    lo=max(0,f-.65)
    y=box.bottom+65
    x=box.left+40
    curve1=curve((x,y),(x+276,y+133),(box.right-300,y+80),(box.right+54,y-31),f,lo)
    path(dst,curve1,pal.mark,.62*a,2)
    ox,oy=curve1[-1]
    def rel(u,v):
        return ox+u,oy+v
    arrow=[rel(-98,-7),rel(35,-20),rel(-47,48),rel(-51,17)]
    path(dst,arrow,pal.mark,.85*a,3,True)
    path(dst,[arrow[1],arrow[3],rel(-61,52),arrow[2]],pal.mark,.83*a,2)
    dot(dst,x,y,5,AMBER,.77*a)

def water(dst,s,box,pal,t,a):
    f=(t-s.start)/(s.end-s.start)
    if s.cue<=46:
        # Small moving reflections outside the letter shapes. No random respawn.
        for k,(du,dv,rad) in enumerate(((-.07,.00,13),(-.032,-.14,6),(.95,.13,8),(1.07,.0,19),(1.11,.12,6))):
            x=box.left+(box.right-box.left)*du+20*sin(3.14*f+1.3*k+s.cue)
            y=s.y+(dv+.097-.19*f)*H+18*cos(2*f+k)
            r=rad*(.70+.4*f)
            opacity=a*(.42+.31*sin(pi*f))
            dot(dst,x,y,r,pal.mark,opacity,2)
            dot(dst,x-.32*r,y-.41*r,r*.19,WHITE,opacity)
        return
    x=box.right+40
    n=s.cue-47
    travel=step(f,0.,.68)
    if s.cue==49:
        # The repeated question finally stands still against pure white.
        path(dst,[(x,box.top),(x,box.top+(box.bottom-box.top)*travel)],pal.mark,.63*a,2)
        dot(dst,x,box.top,7,pal.mark,.77*a,2)
        dot(dst,x,box.top+(box.bottom-box.top)*travel,7,AMBER,.85*a)
    else:
        y=box.bottom-(box.bottom-box.top)*travel-20
        for i in range(3):
            dx=sin(f*4+i*1.6)*11
            dot(dst,x+dx,y+53*i,12-i*3+n,pal.mark,a*(.82-i*.20),2)
            dot(dst,x+dx-4,y+53*i-4,2,WHITE,a*.72)

def sky_arc(dst,s,b,p,t,a):
    f=(t-s.start)/(s.end-s.start)
    y=b.bottom+44
    x1=b.left-73
    x2=b.right+76
    length=x2-x1
    if s.fx=='wind':
        x1-=103; x2+=103
        if s.first:x1,x2=x2,x1
        q=curve((x1,y+48),(.68*x1+.32*x2,y-77),(.38*x1+.62*x2,y+100),(x2,y-34),ease(f*1.1),smooth(f)*.32)
        path(dst,q,WHITE,a*.82,3)
        star(dst,*q[-1],13,WHITE,a*.94)
        path(dst,q[13:47]+(12,16),p.mark,a*.44,2)
    else:
        q=curve((x1,y-24),(x1+length*.37,y+58),(x1+length*.63,y+58),
                (x2,y-33),.1+.9*ease(f),.24*f)
        path(dst,q,WHITE,a*.86,3)
        dot(dst,*q[-1],6,p.mark,.8*a)
        star(dst,*q[int(54*f)],15,WHITE,a)

def ember(dst,s,box,pal,t,a):
    # Particle trajectories are fixed, so pausing and seeking is deterministic.
    if s.fx=='dust':
        ch=next(l for l in box.chars if l.part==1 and l.group==0)
        for k in range(26):
            begin=ch.hit-.05+(k%9)*.053
            q=sat((t-begin)/(s.end-begin))
            x=ch.x+((13*k)%29-14)*3+q*(68+53*(k%5))+sin(q*4+.6*k)*18
            y=ch.y-20-((17*k)%19-9)*3-(78+(k%7)*42)*q
            opacity=a*sin(pi*q)*.93
            dot(dst,x,y,1.6+(k%4)*.78,pal.glint,opacity)
    else:
        f=(t-s.start)/(s.end-s.start)
        x=box.right+33; y=box.top+13
        star(dst,x,y,26,pal.glint,a*step(f,0,.43))
        dot(dst,x+49,y-25,3,pal.glint,a*.76)
        dot(dst,x+82,y-81,4,pal.glint,a*.9)

def embellish(dst,s,b,p,t,index):
    elapsed=t-s.start
    left=s.end-t
    f=elapsed/(s.end-s.start)
    a=step(elapsed,0.,.184)*step(left,0.,.18)
    sweep=ease(elapsed/min(.71,(s.end-s.start)*.57))
    fx=s.fx
    cx=s.x
    y=b.bottom+33
    w=b.right-b.left
    if fx=='station' or fx=='finish':
        # A paired tick and an open point echo the ends of the platform bench.
        if fx=='finish':
            x0=b.left+14
            x1=b.right-14
            y+=32
            fill=.44*step(t,239.99,241.33)+.292*step(t,241.34,242.31)+.268*step(t,242.31,242.79)
            end=x0+(x1-x0)*fill
            a=step(elapsed,0.,.20)*step(left,0.,.24)
            path(dst,[(x0,y),(end,y)],p.mark,.89*a,3)
            dot(dst,x0,y,8,p.glint,a,2)
            dot(dst,end,y,9,p.glint,.95*a)
            dot(dst,end,y,10+20*step(t,242.72,243.09),p.mark,
                a*(1-step(t,242.79,243.16))*step(t,242.54,242.77),2)
        else:
            y-=6
            x0=cx-w*.37; x1=cx+w*.37
            end=x0+(x1-x0)*sweep
            path(dst,[(x0,y),(end,y)],p.mark,a*.70,2)
            for j in (0,10):
                path(dst,[(x0+j,y-6),(x0+j,y+6)],p.mark,a*.89,2)
            dot(dst,end,y,7,AMBER if s.ink!='fire' else DUSK,a)
            dot(dst,end,y,12,p.mark,a*.76,2)
    elif fx in ('wind','orbit'):
        sky_arc(dst,s,b,p,t,a)
    elif fx=='sight':
        front=s.first==0
        q=1 if front else -1
        x=b.left-33 if front else b.right+33
        path(dst,[(x-q*100,s.y),(x-q*100+q*91*sweep,s.y)],p.mark,a*.62,2)
        dot(dst,x,s.y,7,AMBER,a*sweep)
    elif fx=='keys':
        for l in b.chars:
            if l.ch=='、':continue
            moment=l.hit+(l.tail-l.hit)*(l.group+.1)/l.count*.78
            power=step(t,moment-.107,moment+.053)*(1-step(t,moment+.114,moment+.42))
            x=l.x
            h=l.y+l.size*.67
            path(dst,[(x-14,h),(x+14,h)],p.glint,a*(.3+.69*power),3)
            if power>0:
                path(dst,[(x,h+7),(x,h+8+power*26)],p.glint,a*power,3)
    elif fx in ('spine','ladder'):
        x=b.right+39
        y1=b.top+4
        y2=b.bottom-14
        end=y1+(y2-y1)*sweep
        path(dst,[(x,y1),(x,end)],p.mark,.69*a,2)
        dot(dst,x,end,7,p.mark,a,2)
        if fx=='ladder':
            for g in range(s.first,s.stop):
                top=next(l for l in b.chars if l.part==g)
                ty=top.y-9
                op=a*step(t,top.hit-.08,top.hit+.12)
                path(dst,[(x-9,ty),(x+12,ty)],p.mark,op*.7,2)
                dot(dst,x+19,ty,4,AMBER,op*.9)
    elif fx=='thread':
        thread(dst,s,b,p,t,index,a)
    elif fx=='trace':
        q=curve((b.left+64,y),(cx-130,y+7),(cx+65,y-14),(b.right-54,y),
                ease(f*1.58),smooth(f*.96)*.89)
        path(dst,q,p.mark,.75*a,3)
        dot(dst,*q[-1],5,AMBER,.83*a)
    elif fx=='cut':
        l=b.chars[0]
        x=l.x-l.size*.52
        base=l.y+l.size*.67
        path(dst,[(x,base),(x+l.size*2.17*sweep,base-6)],p.mark,a*.96,4)
        path(dst,[(x+24,base+10),(x+l.size*.97*sweep+24,base+11)],p.mark,a*.78,2)
    elif fx=='list':
        for l in b.chars:
            if l.group!=0:continue
            q=step(t,l.hit-.08,l.hit+.14)
            x=l.x-6
            top=l.y-l.size*.66
            dot(dst,x,top,5,p.mark,a*q)
            dot(dst,x,top,19-8*q,p.glint,(1.-step(t,l.hit+.10,l.hit+.36))*a*q,2)
    elif fx=='guard':
        # Brackets close around the four characters shared by the refrains.
        group=b.chars[:4]
        for sign,l in ((-1,group[0]),(1,group[-1])):
            x=l.x+sign*l.size*(.60+.22*(1.-sweep))
            for dy in (-1,1):
                yy=l.y+dy*l.size*.674
                path(dst,[(x-sign*32,yy),(x,yy),(x,yy-dy*45*sweep)],p.mark,.93*a,4)
    elif fx in ('blame','write'):
        if fx=='write' and s.cue!=59:return
        q=curve((b.left+41,y+7),(cx-116,y-24),(b.right-227,y+32),(b.right-30,y-4),ease(f*1.32),step(f,.59,1.)*.32)
        path(dst,q,p.mark,.66*a,3)
        dot(dst,*q[-1],6,AMBER if s.ink!='fire' else DUSK,a)
    elif fx in ('bridge','hollow'):
        for side,x in ((-1,b.left-45),(1,b.right+45)):
            path(dst,[(x,s.y-16),(x,s.y+16)],p.glint,a*.85,3)
            path(dst,[(x+side*14,s.y),(x+side*(14+51*sweep),s.y)],p.glint,a*.80,2)
        if fx=='hollow':
            l=next(l for l in b.chars if l.part==2)
            u=step(t,l.hit-.1,l.hit+.46)
            dot(dst,l.x,l.y,45+81*u,p.mark,a*.64*sin(u*pi),2)
    elif fx=='plane':
        plane(dst,s,b,p,t,a)
    elif fx in ('tide','question'):
        water(dst,s,b,p,t,a)
    elif fx in ('dust','star'):
        ember(dst,s,b,p,t,a)
