"""One-second luma residuals, computed from the native 4K movies by measure.py."""
import argparse
import json
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
a=argparse.ArgumentParser(description=__doc__)
a.add_argument('input',type=Path,nargs='?',default=ROOT/'checks'/'whole.json')
a.add_argument('--output',type=Path,default=ROOT/'checks'/'全片波动.png')
a.add_argument('--font',type=Path,default=Path('C:/Windows/Fonts/msyh.ttc'))
a.add_argument('--bold',type=Path,default=Path('C:/Windows/Fonts/msyhbd.ttc'))
args=a.parse_args()
d=json.loads(args.input.read_text(encoding='utf8'))
S=2
bg,ink,mild,teal,old,rule='#0b1726','#eef6ff','#aac0d4','#73dedb','#ffbe81','#274050'
sheet=Image.new('RGB',(1680*S,892*S),bg)
draw=ImageDraw.Draw(sheet)
@lru_cache(None)
def face(sz,bold):
    return ImageFont.truetype(str(args.bold if bold else args.font),sz*S)

def label(x,y,text,sz,color=ink,bold=False,anchor='lm'):
    draw.text((x*S,y*S),text,font=face(sz,bold),fill=color,anchor=anchor)

def line(points,color,w=1):
    draw.line([(round(x*S),round(y*S)) for x,y in points],fill=color,width=w*S,joint='curve')

label(69,68,'全片亮度波动',47,ink,True)
label(72,126,'每个点汇总一秒内的近静止区域，曲线越低，画面越稳定。',24,mild)
for x,title,color in [(1290,'上一版',old),(1478,'稳定版',teal)]:
    line([(x,79),(x+41,79)],color,5)
    label(x+58,78,title,24,color,True)
x0,x1,y0,y1=130,1598,190,542
def xy(t,value):
    return x0+(x1-x0)*t/(d['frames']/24),y1-(y1-y0)*value/.90
for t in range(0,241,30):
    x,_=xy(t,0)
    line([(x,y0),(x,y1)],rule)
    label(x,y1+39,f'{t//60:02d}:{t%60:02d}',22,mild,anchor='mm')
for value in (0,.2,.4,.6,.8):
    _,y=xy(0,value)
    line([(x0,y),(x1,y)],rule)
    label(x0-22,y,f'{value:.1f}',21,mild,anchor='rm')
for key,color in [('old',old),('new',teal)]:
    points=[xy((r['first']+r['stop'])/48,r['metrics']['flicker'][key]) for r in d['seconds']]
    line(points,color,3)
for x,title,key,digits in [(72,'近静止处波动','flicker',1),(603,'近静止细线处波动','flicker_edge',1),
                           (1130,'4K 边缘梯度','sharp',3)]:
    m=d['metrics'][key]
    label(x,658,title,23,ink,True)
    label(x,721,f"{m['change']:+.{digits}f}%".replace('-','−'),44,teal,True)
    label(x+226,724,f"{m['old']:.4f}  →  {m['new']:.4f}",21,mild)
line([(70,789),(1608,789)],rule,2)
label(70,838,'全片数据按有效像素汇总。曲线纵轴为 8 位亮度的三帧残差均方根。边缘梯度变化越接近零，线条强度保持得越好。',21,mild)
args.output.parent.mkdir(parents=True,exist_ok=True)
sheet.resize((1680,892),Image.Resampling.LANCZOS).save(args.output)
