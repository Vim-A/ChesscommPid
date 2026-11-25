"""Run with python tests/test_synthetic.py; no Stockfish or python-chess needed."""
import copy
import importlib.util
from pathlib import Path
import sys,types
from PIL import Image, ImageDraw, ImageFont


def load_test_font(size):
    candidates = [
        Path(__file__).resolve().parent / 'DejaVuSans.ttf',
        Path('C:/Windows/Fonts/seguisym.ttf'),
        Path('C:/Windows/Fonts/arial.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()

chess=types.ModuleType('chess')
chess.WHITE=True
chess.square=lambda col,rank: rank*8+col
chess.square_file=lambda s:s%8
chess.square_rank=lambda s:s//8
class Piece:
    def __init__(self,color):self.color=color
class Move:

    def __init__(self,uci):self.value=uci
    def uci(self):return self.value
    @property
    def from_square(self):return (int(self.value[1])-1)*8+'abcdefgh'.index(self.value[0])
    @property
    def to_square(self):return (int(self.value[3])-1)*8+'abcdefgh'.index(self.value[2])
class Board:
    def __init__(self):
        self.pieces={}
        for r in (0,1,6,7):
            for f in range(8):self.pieces[r*8+f]=Piece(r<=1)
        self.turn=True;self.fullmove_number=1;self.history=[]
    def copy(self,stack=False):return copy.deepcopy(self)
    def is_castling(self,m):return False
    def is_en_passant(self,m):return False
    @property
    def legal_moves(self):
        line=('e2e4','e7e5','g1f3','g8f6','b1c3','b8c6')
        return [Move(line[len(self.history)])] if len(self.history)<len(line) else []
    def push(self,move):
        t=move.uci();a=('abcdefgh'.index(t[0]),int(t[1])-1);b=('abcdefgh'.index(t[2]),int(t[3])-1)
        self.pieces[b[1]*8+b[0]]=self.pieces.pop(a[1]*8+a[0]);self.history.append(t)
        if self.turn==False:self.fullmove_number+=1
        self.turn=not self.turn
    def push_uci(self,uci):self.push(Move(uci))
    def piece_at(self,n):return self.pieces.get(n)
    def fen(self):return ','.join(self.history) or 'start'
chess.Board=Board
sys.modules['chess']=chess
spec=importlib.util.spec_from_file_location(
    'auto_vision',
    str(Path(__file__).resolve().parents[1] / 'app' / 'src' / 'main' / 'python' / 'auto_vision.py'),
)
v=importlib.util.module_from_spec(spec);sys.modules['auto_vision']=v;spec.loader.exec_module(v)
font=load_test_font(44)

def render(board,black_bottom=False):
    im=Image.new('RGB',(480,1050),(25,31,37));d=ImageDraw.Draw(im)
    origin_y=315;size=480;cell=60
    for r in range(8):
        for c in range(8):
            rgb=(237,218,188) if (r+c)%2==0 else (181,136,99)
            d.rectangle((c*cell,origin_y+r*cell,c*cell+cell-1,origin_y+(r+1)*cell-1),fill=rgb)
            idx=v.sq_for_index(r*8+c,black_bottom)
            piece=board.piece_at(idx)
            if piece is not None:
                # dark/white sprites have distinct signs against tile backgrounds
                if piece.color: fill=(246,241,224);stroke=(35,36,37)
                else:fill=(24,27,32);stroke=(240,240,210)
                d.text((c*cell+9,origin_y+r*cell+4),'♙' if idx//8 in (1,6) else '♜',font=font,
                       fill=fill,stroke_width=1,stroke_fill=stroke)
    return im

def initialize(tracker,image):
    pending=tracker.observe(image)
    assert pending.status=='confirming_tracking_initialization',pending
    return tracker.observe(image)

for flip in (False,True):
    board=Board();tracker=v.BoardTracker()
    start=render(board,flip)
    found=v.locate_board(start)
    assert found and abs(found[0])<=3 and abs(found[1]-315)<=3 and abs(found[2]-480)<=3,found
    snap=initialize(tracker,start)
    assert snap.fen=='start' and snap.black_bottom==flip,(snap,tracker.prototypes)
    board.push_uci('e2e4');shifted=render(board,flip)
    first=tracker.observe(shifted)
    second=tracker.observe(shifted)
    assert second.fen=='e2e4',(flip,first,second,tracker.prototypes)
    board.push_uci('e7e5');shifted=render(board,flip)
    tracker.observe(shifted)
    second_black=tracker.observe(shifted)
    assert second_black.fen=='e2e4,e7e5',(flip,second_black)
    stable=tracker.observe(shifted)
    assert stable.fen=='e2e4,e7e5' and stable.status=='tracking',(flip,stable)
    # Start a new bot game and ensure repeated starting frames reset state.
    reset=render(Board(),flip)
    tracker.observe(reset)
    restarted=tracker.observe(reset)
    assert restarted.status=='new_game' and restarted.fen=='start',(flip,restarted)
    assert tracker.out_of_sync == 0 and tracker.pending is None
    print('PASS',flip,'rect',found,'transitions',second.status,second_black.status,restarted.status)

for flip in (False,True):
    board=Board(); board.push_uci('e2e4')
    tracker=v.BoardTracker()
    image=render(board,flip)
    tracker.observe(image)
    recovered=tracker.observe(image)
    assert recovered.trusted and recovered.fen=='e2e4',(flip,recovered)
    assert tracker.last_confirmed_move=='e2e4'
    print('PASS bootstrap after missed first move',flip)

for flip in (False,True):
    board=Board(); board.push_uci('e2e4'); board.push_uci('e7e5')
    tracker=v.BoardTracker()
    image=render(board,flip)
    tracker.observe(image)
    recovered=tracker.observe(image)
    assert recovered.trusted and recovered.fen=='e2e4,e7e5',(flip,recovered)
    assert tracker.last_confirmed_move=='e7e5'
    print('PASS bootstrap after missed first exchange',flip)

# fullmove_number remains 1 after White's first move. A new opening must still
# be recognized instead of treating the returning pawn as an impossible move.
for flip in (False,True):
    board=Board(); tracker=v.BoardTracker()
    initialize(tracker,render(board,flip))
    board.push_uci('e2e4')
    moved=render(board,flip)
    tracker.observe(moved); tracker.observe(moved)
    assert tracker.board.history==['e2e4']
    opening=render(Board(),flip)
    tracker.observe(opening)
    restarted=tracker.observe(opening)
    assert restarted.status=='new_game' and restarted.fen=='start',(flip,restarted)
    assert tracker.board.history==[] and tracker.out_of_sync==0
    print('PASS opening reset after one ply',flip)

# Missed two moves: the scan saw the initial setup, then both sides moved.
for flip in (False,True):
    board=Board(); tracker=v.BoardTracker()
    initialize(tracker,render(board,flip))
    board.push_uci('e2e4'); board.push_uci('e7e5')
    position=render(board,flip)
    pending=tracker.observe(position)
    recovered=tracker.observe(position)
    assert recovered.fen=='e2e4,e7e5',(flip,pending,recovered)
    assert recovered.trusted, recovered
    print('PASS missed exchange',flip,recovered.status)

for flip in (False,True):
    board=Board(); tracker=v.BoardTracker()
    initialize(tracker,render(board,flip))
    line=('e2e4','e7e5','g1f3','g8f6','b1c3','b8c6')
    for ply,uci in enumerate(line,1):
        board.push_uci(uci)
        position=render(board,flip)
        tracker.observe(position)
        confirmed=tracker.observe(position)
        assert confirmed.fen==','.join(line[:ply]),(flip,ply,confirmed)
        assert confirmed.trusted,(flip,ply,confirmed)
    print('PASS continuous middlegame tracking',flip)

# Guard test: do not draw a queen arrow through a visually occupied square.
chess.ROOK, chess.BISHOP, chess.QUEEN = 4, 3, 5
class QueenPiece:
    color = chess.WHITE
    piece_type = chess.QUEEN
class QueenBoard:
    def __init__(self): self.legal_moves=[Move('d1d4')]
    def piece_at(self, sq): return QueenPiece() if sq==chess.square(3,0) else None
tracker=v.BoardTracker()
tracker.board=QueenBoard()
tracker.black_bottom=False
tracker.prototypes={0:(0.,0.),1:(.4,10.),-1:(.4,-10.)}
tracker.latest_features=[(0.,0.)]*64
origin=tracker._screen_index(chess.square(3,0))
blocker=tracker._screen_index(chess.square(3,1))
tracker.latest_features[origin]=(.4,10.)
tracker.latest_features[blocker]=(.4,10.)
move=tracker.board.legal_moves[0]
assert not tracker.visually_allows(move)
assert len(tracker._screen_conflicts(tracker.latest_features,tracker.board))==1
tracker.noisy_squares={blocker}
assert tracker.visually_allows(move)
tracker.noisy_squares.clear()
tracker.latest_features[blocker]=(0.,0.)
assert tracker.visually_allows(move)
assert tracker._screen_conflicts(tracker.latest_features,tracker.board)==[]
print('PASS queen path blocker visual guard')

for black_bottom in (False, True):
    for square in range(64):
        screen = v.BoardTracker()._screen_index
        tracker = v.BoardTracker()
        tracker.black_bottom = black_bottom
        row = square // 8
        col = square % 8
        screen_index = tracker._screen_index(square)
        expected_row = row if black_bottom else 7 - row
        expected_col = 7 - col if black_bottom else col
        assert screen_index == expected_row * 8 + expected_col
    print('PASS all square orientation mappings')

highlight_tracker = v.BoardTracker()
highlight_tracker.board = Board()
highlight_tracker.black_bottom = False
highlight_tracker.prototypes = {0: (0.05, 0.0), 1: (0.4, 10.0), -1: (0.4, -10.0)}
highlight_features = [
    (0.4, 10.0) if value else (0.05, 0.0)
    for value in v.color_map(highlight_tracker.board, False)
]
highlight_features[highlight_tracker._screen_index(chess.square(4, 3))] = (0.12, 1.0)
assert highlight_tracker.verify_observed_position(highlight_features)['verified']
print('PASS empty-square highlight does not create occupancy conflict')

noise_tracker=v.BoardTracker()
noise_tracker.board=Board()
noise_tracker.black_bottom=False
noise_tracker.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
move=noise_tracker.board.legal_moves[0]
candidate=noise_tracker.board.copy(stack=False);candidate.push(move)
candidate_features=[noise_tracker.prototypes[value]
                    for value in v.color_map(candidate,False)]
source=noise_tracker._screen_index(move.from_square)
candidate_features[source]=noise_tracker.prototypes[1]
assert noise_tracker._candidate_visual_ok(
    candidate_features,candidate,noise_tracker._affected(move))
noise_tracker.board=candidate
assert noise_tracker.verify_observed_position(candidate_features)['verified']
assert noise_tracker.verify_observed_position(candidate_features)['ignored_conflicts']
print('PASS one-square move highlight noise does not reject legal candidate')

bad_features=list(candidate_features)
noise_tracker.noisy_squares.clear()
for index in (0,1,2):
    expected=v.color_map(candidate,False)[index]
    bad_features[index]=noise_tracker.prototypes[0 if expected else 1]
assert not noise_tracker._candidate_visual_ok(
    bad_features,candidate,noise_tracker._affected(move))
print('PASS unrelated multi-square mismatch still rejects candidate')
