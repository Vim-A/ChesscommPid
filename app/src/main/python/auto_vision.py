"""Local screenshot-to-board tracker for a full-screen Chess.com bot/analysis board.

Requires a screenshot of the *starting position* to learn the active piece theme.
It subsequently follows positions by comparing visible occupancy/color against legal
moves. No screenshot is written to disk. This is heuristic, not a trained vision model.
"""
from __future__ import annotations

import io
import statistics
from dataclasses import dataclass

from PIL import Image
import chess

SAMPLE_WIDTH = 360


def rgbdist(a, b):
    return (sum((int(x)-int(y)) ** 2 for x, y in zip(a, b))) ** .5


def median_rgb(values):
    return tuple(int(statistics.median(v[i] for v in values)) for i in range(3))


def square_color(img, x, y, size, col, row):
    """Sample a bare corner of one square, away from centered piece sprites."""
    p = img.load()
    cell = size / 8
    sx = int(x + (col + .13) * cell)
    sy = int(y + (row + .12) * cell)
    return p[sx, sy][:3]


def checker_score(img, x, y, size):
    if x < 0 or y < 0 or x + size > img.width or y + size > img.height:
        return -100
    pair = [[], []]
    for r in range(8):
        for c in range(8):
            pair[(r+c)&1].append(square_color(img, x, y, size, c, r))
    a, b = (median_rgb(colors) for colors in pair)
    separation = rgbdist(a, b)
    if separation < 33:
        return -100
    within = [rgbdist(v, a if parity == 0 else b) for parity, group in enumerate(pair) for v in group]
    within.sort()
    good = sum(d < 34 for d in within)
    # Trim 10 noisy squares from highlights, rank labels, and animated sprites.
    # Snap to real tile boundaries, not an arbitrary offset within the grid.
    # Rows and columns below avoid the center of pieces and coordinate labels.
    p=img.load(); edge_total=0.; edge_n=0
    cell=size/8
    for r in range(8):
        cy=int(y+(r+.15)*cell)
        for c in range(1,8):
            cx=x+int(c*cell)
            edge_total += min(1.,rgbdist(p[cx-2,cy],p[cx+2,cy])/70.)
            edge_n+=1
    for c in range(8):
        cx=int(x+(c+.15)*cell)
        for r in range(1,8):
            cy=y+int(r*cell)
            edge_total += min(1.,rgbdist(p[cx,cy-2],p[cx,cy+2])/70.)
            edge_n+=1
    return (good/64 + min(separation,150)/450
            - sum(within[:54])/(54*160) + .75*edge_total/edge_n)


def locate_board(image):
    """Scan common near-full-width mobile board layouts without asking for coordinates."""
    original_w, original_h = image.size
    factor = min(1., SAMPLE_WIDTH/original_w)
    small = image.resize((round(original_w*factor), round(original_h*factor)), Image.Resampling.BILINEAR)
    w, h = small.size
    winner = (-100, None)
    for ratio in (1., .975, .95, .925, .9, .865, .83, .8, .77):
        size = int(w*ratio)
        # Chess.com app normally centers its board horizontally.
        center = (w-size)//2
        xs = sorted(set(max(0, min(w-size, center+delta)) for delta in (-12,-6,0,6,12)))
        for x in xs:
            for y in range(15, max(16,h-size-4), max(3,int(size/64))):
                score = checker_score(small,x,y,size)
                if score > winner[0]:
                    winner = (score,(x,y,size))
    if winner[1] is None or winner[0] < .78:
        return None
    x,y,size = winner[1]
    # Improve vertical precision so the overlay aligns to square edges.
    for yy in range(max(0,y-8),min(h-size,y+9)):
        score = checker_score(small,x,yy,size)
        if score > winner[0]:
            winner = (score,(x,yy,size))
    x,y,size=winner[1]
    return (int(x/factor),int(y/factor),int(size/factor))


def luminance(rgb):
    return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2]


def features(img, rect):
    """Per-square piece coverage and contrast against that square's own background."""
    x,y,size=rect
    p=img.convert('RGB').load()
    cell=size/8
    feat=[]
    for r in range(8):
        for c in range(8):
            # Corner average is robust to JPEG artifacts and thin coordinate text.
            bg=[]
            for dx,dy in ((.12,.13),(.17,.13),(.12,.18),(.17,.18)):
                bg.append(p[int(x+(c+dx)*cell),int(y+(r+dy)*cell)])
            base=median_rgb(bg); base_y=luminance(base)
            occupied=0; signal=0.; total=0
            for dy in (v/20 for v in range(5,16)):
                for dx in (v/20 for v in range(5,16)):
                    px=p[int(x+(c+dx)*cell),int(y+(r+dy)*cell)]
                    contrast=luminance(px)-base_y
                    if rgbdist(px,base)>47:
                        occupied+=1
                        signal+=contrast
                    total+=1
            feat.append((occupied/total,signal/total))
    return feat


def sq_for_index(i, black_bottom):
    r,c=divmod(i,8)
    # screen top-to-bottom / left-to-right -> chess square number
    return chess.square(7-c if black_bottom else c, r if black_bottom else 7-r)


def color_map(board,black_bottom):
    result=[]
    for i in range(64):
        piece=board.piece_at(sq_for_index(i,black_bottom))
        result.append(0 if piece is None else 1 if piece.color == chess.WHITE else -1)
    return result


def med(xs):
    return statistics.median(xs) if xs else 0.


def initial_setup(feat):
    expected=[f[0] for i,f in enumerate(feat) if i//8 in (0,1,6,7)]
    empty=[f[0] for i,f in enumerate(feat) if i//8 in (2,3,4,5)]
    cut=(med(expected)+med(empty))/2
    return (med(expected)-med(empty) > .065 and
            sum(v>cut for v in expected)>=28 and sum(v<cut for v in empty)>=28)


@dataclass
class Snapshot:
    fen: str
    rect: tuple[int,int,int]
    black_bottom: bool
    status: str
    changed: bool


class BoardTracker:
    def __init__(self):
        self.board=None
        self.rect=None
        self.black_bottom=False
        self.prototypes=None
        self.pending=None
        self.confirmations=0
        self.latest_image_size=None
        self.frames=0
        self.reset_confirmations=0

    def _init_board(self, feat, rect):
        # White pieces are typically lighter than black pieces, across the
        # standard Chess.com piece themes. Strongly themed sets may fail.
        top = med([f[1] for f in feat[:16]])
        bottom = med([f[1] for f in feat[48:]])
        if abs(top-bottom)<2.5:
            return False
        self.black_bottom = top>bottom
        self.board=chess.Board()
        self.rect=rect
        classes=color_map(self.board,self.black_bottom)
        self.prototypes={
            k: (med([f[0] for f,c in zip(feat,classes) if c==k]),
                med([f[1] for f,c in zip(feat,classes) if c==k]))
            for k in (-1,0,1)
        }
        # If white/black piece colors aren't distinguishable, don't guess.
        if abs(self.prototypes[1][1]-self.prototypes[-1][1])<3:
            self.board=None
            return False
        self.pending=None; self.confirmations=0; self.reset_confirmations=0
        return True

    def _cost(self, feat, classes):
        a,b=self.prototypes[0],self.prototypes[1]
        d=self.prototypes[-1]
        ink_scale=max(.07,(max(b[0],d[0])-a[0])*.62)
        light_scale=max(5,abs(b[1]-d[1])*.48)
        # Lower is better, with strong emphasis on correct occupancy.
        return sum(min(5,((f[0]-self.prototypes[c][0])/ink_scale)**2)*1.5+
                   min(4,((f[1]-self.prototypes[c][1])/light_scale)**2)*.55
                   for f,c in zip(feat,classes))

    def observe(self, img):
        self.frames+=1
        if img.mode != 'RGB': img=img.convert('RGB')
        if self.latest_image_size!=img.size:
            self.latest_image_size=img.size; self.rect=None; self.board=None
        rect=self.rect
        if rect is not None and (checker_score(img,*rect) < .70):
            rect=None
        if rect is None:
            rect=locate_board(img)
        if rect is None:
            return Snapshot('',(0,0,0),False,'board_not_found',False)
        feat=features(img,rect)
        if self.board is None:
            if not initial_setup(feat) or not self._init_board(feat,rect):
                return Snapshot('',rect,False,'need_start_position',False)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'tracking_started',True)
        self.rect=rect
        baseline=self._cost(feat,color_map(self.board,self.black_bottom))
        # Do not confuse an ordinary opening (30+ pieces still on their home
        # rows) with a brand-new game. Compare the *full* starting layout.
        if (self.board.fullmove_number > 1 or not self.board.turn) and initial_setup(feat):
            initial_cost=self._cost(feat,color_map(chess.Board(),self.black_bottom))
            if initial_cost + 3.0 < baseline:
                self.reset_confirmations+=1
                if self.reset_confirmations>=2:
                    self._init_board(feat,rect)
                    return Snapshot(self.board.fen(),rect,self.black_bottom,'new_game',True)
            else:self.reset_confirmations=0
        else:self.reset_confirmations=0
        ranked=[]
        for move in self.board.legal_moves:
            nxt=self.board.copy(stack=False)
            nxt.push(move)
            score=self._cost(feat,color_map(nxt,self.black_bottom))
            ranked.append((score,move.uci()))
        ranked.sort()
        if not ranked:
            return Snapshot(self.board.fen(),rect,self.black_bottom,'game_finished',False)
        best,uci=ranked[0]
        second=ranked[1][0] if len(ranked)>1 else baseline+10
        # Require two consecutive stationary observations of the same legal
        # transition, and a large enough improvement over the current state.
        good=(baseline-best>1.25 and second-best>.70)
        if good:
            if uci == self.pending:self.confirmations+=1
            else:self.pending=uci;self.confirmations=1
            if self.confirmations>=2:
                self.board.push_uci(uci)
                self.pending=None;self.confirmations=0
                return Snapshot(self.board.fen(),rect,self.black_bottom,'move_'+uci,True)
        else:
            self.pending=None;self.confirmations=0
        return Snapshot(self.board.fen(),rect,self.black_bottom,'tracking',False)


def read_image(raw: bytes):
    if len(raw)>1_600_000:
        raise ValueError('Screenshot terlalu besar')
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        if img.width>1200 or img.height>2500:
            raise ValueError('Resolusi screenshot tidak sesuai')
        return img.convert('RGB')
