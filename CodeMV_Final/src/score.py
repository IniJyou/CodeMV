"""The score for 24 fps. Positions are normalized to the whole frame.
The text itself is read from the user's Japanese column, in cues.json.
For each shot, reserve a fixed block and let the marks move inside it.
"""
from dataclasses import dataclass
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'subs'
if not (DIR/'cues.json').is_file():
    raise FileNotFoundError("缺少字幕时间轴。先在仓库根目录运行 python CodeMV_Final/subs/cues.py --placeholder，或提供本地歌词。")
CUES = {c['id']:c for c in json.loads((DIR/'cues.json').read_text('utf8'))}
FPS,W,H = 24,3840,2160

@dataclass(frozen=True)
class Shot:
    cue: int
    first: int
    stop: int
    start: float
    end: float
    x: float
    y: float
    size: int
    fx: str
    ink: str
    split: int
    vertical: bool
    hand: bool
    spacing: float
    late: bool
    hard: bool

SCORE=[]
def place(n, x,y, size, fx='ink', ink='sky', *, first=0, stop=None, start=None, end=None,
          split=0, v=False, hand=False, spacing=.115, late=False, hard=False):
    c=CUES[n]
    parts=c['parts']
    stop=stop or len(parts)
    if start is None: start=parts[first]['start']
    if end is None: end=parts[stop]['start'] if stop<len(parts) else c['end']
    assert 0<=first<stop<=len(parts) and start<end
    assert not split or first<split<stop
    assert not SCORE or start>=SCORE[-1].end-1e-6,(n,start,SCORE[-1])
    SCORE.append(Shot(n, first, stop, start,end, x*W,y*H, size,fx,ink,split,
                      v,hand,spacing,late,hard))

# 01. The line in the station sign returns in the empty station at dusk.
place(1, .456,.514, 88,'station',spacing=.086)
place(2, .456,.514, 92,'station',spacing=.102)
place(3, .687,.445, 117,'wind',stop=1,end=193/24)
place(3, .270,.480, 109,'wind',first=1,start=193/24)
place(4, .425,.396, 112,'write',hand=True,spacing=.062)
place(5, .358,.410, 111)
place(6, .685,.442, 122,'sight',stop=1,end=373/24)
place(6, .274,.456, 122,'sight',first=1,stop=2,start=373/24,end=396/24)
place(6, .535,.477, 104,'spine',first=2,start=396/24,v=True,spacing=.158)

# 02. Piano taps, a fingertip in the sky and the first refrain.
place(7, .505,.344, 114,'station')
place(8, .505,.344, 114,'station')
place(9, .739,.364, 114,'keys',split=1,spacing=.065)
place(10,.596,.354, 114,'orbit',hand=True,spacing=.082)
place(11,.601,.354, 113,'orbit')
place(12,.421,.471, 111,'spine','deep',v=True)
place(13,.695,.346, 148,'thread',stop=2,spacing=.22,late=True)
place(13,.692,.346, 129,'thread',first=2,spacing=.18,late=True)
place(14,.639,.615, 109,'trace',spacing=.076)
place(15,.324,.45,  119,'trace')
place(16,.309,.333, 135,'write',stop=2,hand=True,end=1484/24)
place(16,.177,.494, 111,'spine','deep',first=2,start=1484/24,v=True)
place(17,.781,.474, 118,'cut','paper',hard=True,spacing=.09)
place(18,.183,.43,  113,'ink','paper',hard=True,spacing=.086)
place(19,.183,.43,  117,'ink','paper',hard=True,spacing=.084)
place(20,.643,.230, 112,'list','paper',stop=5,split=3,spacing=.075,late=True)
place(20,.669,.157, 105,'cut','paper',first=5,hard=True,spacing=.072)
place(21,.678,.164, 110,'answer','paper',stop=2,split=1,spacing=.08,late=True)
place(21,.300,.298, 142,'guard','paper',first=2)
place(22,.316,.297, 119)
place(23,.415,.408, 131,'blame',hand=True,spacing=.17)

# 03. Cross the beams, move up the ladder, unfold a paper plane.
place(24,.559,.207, 111,'bridge','arch',spacing=.101)
place(25,.559,.207, 111,'bridge','arch',spacing=.101)
place(26,.559,.207, 111,'bridge','arch',spacing=.101)
place(27,.559,.218, 108,'hollow','arch',spacing=.080)
place(28,.305,.367, 110,'orbit')
place(29,.491,.267, 114)
place(30,.470,.435, 122,'still',spacing=.2)
place(31,.433,.300, 124,'wind',stop=2,late=True,spacing=.184)
place(31,.433,.300, 124,'wind',first=2,late=True,spacing=.184)
place(32,.262,.442, 103,'ladder',split=1,v=True,spacing=.084)
place(33,.207,.470, 111,'ladder',split=1,v=True,spacing=.11,late=True)
place(34,.293,.602, 118,'trace',stop=2,late=True)
place(34,.682,.418, 150,'cut',first=2,spacing=.17)
place(35,.679,.418, 123,'cut','paper',hard=True)
place(36,.638,.416, 116,'sight',stop=2,end=3049/24)
place(36,.333,.420, 118,'sight',first=2,start=3049/24)
place(37,.223,.445, 102,'ladder',v=True,split=3,spacing=.065,late=True)
place(38,.223,.445, 113,'spine',v=True)
place(39,.331,.301, 107,'answer',stop=2,split=1,late=True)
place(39,.234,.346, 140,'guard',first=2)
place(40,.329,.423, 115)
place(41,.721,.340, 125,'plane',hand=True,spacing=.135)

# 04. Buoyancy. Three questions drift up, with successively less hesitation.
for n in range(42,47):
    place(n,.50,.328,120 if n!=46 else 126,'tide','deep',spacing=.151)
place(47,.700,.439, 110,'question','deep',v=True,spacing=.14)
place(48,.700,.439, 112,'question','arch',v=True,spacing=.14)
place(49,.758,.445, 116,'question','paper',v=True,spacing=.14)
place(50,.337,.416, 135,'cut','fire',split=1,late=True,spacing=.096,hard=True)
place(51,.337,.416, 129,'ink','fire',hard=True)
place(52,.336,.418, 120,'list','fire',split=3,spacing=.12,late=True)
place(53,.627,.399, 127,'ink','fire',hard=True)
place(54,.627,.399, 120,'answer','fire',split=1,stop=2,late=True)
place(54,.627,.399, 151,'guard','fire',first=2)
place(55,.584,.396, 124,'wind','fire')
place(56,.437,.399, 138,'blame','fire',hand=True,spacing=.19)

# 05. Pier, paper, station. The last line finds the point left in the opening.
place(57,.493,.352, 119,'star','dusk',spacing=.19)
place(58,.493,.352, 119,'dust','dusk',spacing=.19)
place(59,.362,.483, 132,'write','paper',hand=True,spacing=.10)
place(60,.686,.418, 114,'answer','vellum',split=1,spacing=.073,late=True)
place(61,.680,.421, 126,'write','dusk',stop=2,split=1,hand=True,end=5594/24,late=True)
place(61,.465,.544, 109,'station','fire',first=2,start=5594/24,spacing=.114)
place(62,.500,.699, 106,'still','deep',hand=True,spacing=.20)
place(63,.500,.298, 141,'finish','afterglow',spacing=.165,late=True)

for n,c in CUES.items():
    shots=[s for s in SCORE if s.cue==n]
    assert ''.join(p['text'] for s in shots for p in c['parts'][s.first:s.stop])==c['text']
    assert shots[0].start==c['start'] and shots[-1].end==c['end']
    assert all(s.end==r.start for s,r in zip(shots,shots[1:]))

# Index on frame centers, never on wall clock or decode speed.
def at(frame):
    return SLOT[frame]

SLOT=tuple(next((s for s in SCORE if s.start<=(i+.5)/FPS<s.end),None) for i in range(5908))
