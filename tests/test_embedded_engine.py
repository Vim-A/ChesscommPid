"""Regression checks for turn gating before and after board detection."""
import importlib
import json
from pathlib import Path
import sys

import chess
from PIL import Image,ImageDraw,ImageFont


PYTHON_DIR = Path(__file__).resolve().parents[1] / 'app' / 'src' / 'main' / 'python'
sys.path.insert(0, str(PYTHON_DIR))
engine = importlib.import_module('embedded_engine')
vision = importlib.import_module('auto_vision')


for black_bottom in (False, True):
    tracker = vision.BoardTracker()
    tracker.board = chess.Board()
    tracker.black_bottom = black_bottom
    tracker.prototypes = {0: (0.05, 0.0), 1: (0.4, 10.0), -1: (0.4, -10.0)}
    observed = chess.Board()
    observed.push_uci('g1h3')
    features = [tracker.prototypes[value]
                for value in vision.color_map(observed, black_bottom)]
    assert tracker._recover_opening_history(features)
    assert tracker.board.fen() == observed.fen()
print('PASS reconstructs 1.Nh3 when the initial frame was missed')


symbols='PNBRQKpnbrqk'
template_pixels={symbol:(index*20,)*32
                 for index,symbol in enumerate(symbols,1)}


def full_signature(board,black_bottom):
    result=[]
    for index in range(64):
        piece=board.piece_at(vision.sq_for_index(index,black_bottom))
        result.append((0,)*32 if piece is None else template_pixels[piece.symbol()])
    return result


for black_bottom in (False,True):
    tracker=vision.BoardTracker()
    tracker.board=chess.Board()
    tracker.black_bottom=black_bottom
    tracker.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
    tracker._learn_piece_templates(full_signature(tracker.board,black_bottom))
    assert len(tracker.piece_templates)==12

    target=chess.Board()
    expected=('e2e4','d7d5','e4d5')
    for uci in expected:target.push_uci(uci)
    features=[tracker.prototypes[value]
              for value in vision.color_map(target,black_bottom)]
    signature=full_signature(target,black_bottom)
    tracker.latest_piece_map=tracker._classify_full_board(features,signature)
    tracker.consecutive_stable_frames=2
    assert tracker._full_board_score(target)[0]==0
    recovery=tracker._find_full_board_recovery(max_plies=3)
    assert recovery is not None and len(recovery)==3
    assert tracker._confirm_full_board_recovery(recovery,signature)[1] is False
    assert tracker._confirm_full_board_recovery(recovery,signature)[1] is True
    assert tracker.board.board_fen()==target.board_fen()
    assert tracker.board.turn==target.turn
    assert set(tracker.board.legal_moves)==set(target.legal_moves)
print('PASS full-board screen snapshot recovers three missed plies')


ambiguous=vision.BoardTracker()
ambiguous.board=chess.Board()
ambiguous.black_bottom=False
ambiguous.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
ambiguous._learn_piece_templates(full_signature(ambiguous.board,False))
ambiguous_target=chess.Board()
for uci in ('e2e4','e7e5','g1f3'):
    ambiguous_target.push_uci(uci)
ambiguous_features=[ambiguous.prototypes[value]
                    for value in vision.color_map(ambiguous_target,False)]
ambiguous.latest_piece_map=ambiguous._classify_full_board(
    ambiguous_features,full_signature(ambiguous_target,False))
assert ambiguous._find_full_board_recovery(max_plies=3) is None
assert ambiguous.sync_failure_reason=='ambiguous_legal_recovery'
print('PASS ambiguous legal move order is not fabricated')


source=vision.BoardTracker()
source.board=chess.Board()
source.black_bottom=False
source.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
source._learn_piece_templates(full_signature(source.board,False))
model=source.export_visual_model()
for black_bottom in (False,True):
    fresh=vision.BoardTracker()
    assert fresh.import_visual_model(model)
    midgame=chess.Board()
    for uci in ('e2e4','e7e5','g1f3','b8c6','f1b5','a7a6','b5a4','g8f6'):
        midgame.push_uci(uci)
    mid_features=[fresh.prototypes[value]
                  for value in vision.color_map(midgame,black_bottom)]
    mid_signature=full_signature(midgame,black_bottom)
    assert fresh._start_midgame_bootstrap(
        mid_features,mid_signature,(0,0,480))
    midgame.push_uci('d2d3')
    next_features=[fresh.prototypes[value]
                   for value in vision.color_map(midgame,black_bottom)]
    next_signature=full_signature(midgame,black_bottom)
    fresh.consecutive_stable_frames=2
    pending=fresh._observe_midgame_bootstrap(
        next_features,next_signature,(0,0,480))
    synced=fresh._observe_midgame_bootstrap(
        next_features,next_signature,(0,0,480))
    assert pending.status=='confirming_midgame_position',pending
    assert synced.trusted and fresh.board.board_fen()==midgame.board_fen(),synced
    assert fresh.board.turn==midgame.turn
    assert fresh.black_bottom==black_bottom
print('PASS saved piece templates bootstrap both midgame orientations')


def test_font(size):
    candidates=(Path('C:/Windows/Fonts/seguisym.ttf'),
                Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    for candidate in candidates:
        if candidate.is_file():return ImageFont.truetype(str(candidate),size)
    return ImageFont.load_default()


glyphs={'P':'♙','N':'♘','B':'♗','R':'♖','Q':'♕','K':'♔',
        'p':'♟','n':'♞','b':'♝','r':'♜','q':'♛','k':'♚'}
font=test_font(44)


def render_full_board(board,black_bottom=False):
    image=Image.new('RGB',(480,1050),(25,31,37));draw=ImageDraw.Draw(image)
    top=315;cell=60
    for row in range(8):
        for col in range(8):
            color=(237,218,188) if (row+col)%2==0 else (181,136,99)
            draw.rectangle((col*cell,top+row*cell,(col+1)*cell-1,
                            top+(row+1)*cell-1),fill=color)
            piece=board.piece_at(vision.sq_for_index(row*8+col,black_bottom))
            if piece is None:continue
            fill=(246,241,224) if piece.color else (24,27,32)
            stroke=(35,36,37) if piece.color else (240,240,210)
            draw.text((col*cell+7,top+row*cell+3),glyphs[piece.symbol()],
                      font=font,fill=fill,stroke_width=1,stroke_fill=stroke)
    return image


for black_bottom in (False,True):
    visible=render_full_board(chess.Board(),black_bottom)
    ratio,obstructed,_confidence,_location=vision.board_visibility(
        visible,(0,315,480))
    assert ratio>=.94 and len(obstructed)<4,(black_bottom,ratio,obstructed)
    covered=visible.copy()
    ImageDraw.Draw(covered).rectangle((408,370,479,740),fill=(91,76,52))
    ratio,obstructed,_confidence,location=vision.board_visibility(
        covered,(0,315,480))
    assert ratio<.94 and len(obstructed)>=4 and location=='right'
print('PASS board geometry separates piece sprites from a right-side overlay')


tracker=vision.BoardTracker()
initial=render_full_board(chess.Board())
assert tracker.observe(initial).status=='confirming_tracking_initialization'
tracker.observe(initial)
assert len(tracker.piece_templates)==12
target=chess.Board()
for uci in ('e2e4','d7d5','e4d5'):target.push_uci(uci)
snapshots=[tracker.observe(render_full_board(target))]
assert tracker.full_board_known_squares>=48,tracker.full_board_known_squares
assert tracker._full_board_score(target)[0]==0,tracker._full_board_score(target)
snapshots.extend(tracker.observe(render_full_board(target)) for _ in range(3))
assert any(snap.status=='confirming_full_position' for snap in snapshots),snapshots
assert snapshots[-1].trusted and tracker.board.board_fen()==target.board_fen(),snapshots
print('PASS screenshot templates recover a complete board after three missed plies')


for black_bottom in (False,True):
    line_tracker=vision.BoardTracker()
    line_board=chess.Board()
    initial=render_full_board(line_board,black_bottom)
    waiting=line_tracker.observe(initial,100)
    started=line_tracker.observe(initial,500)
    assert waiting.status=='confirming_tracking_initialization',waiting
    assert started.trusted and line_tracker.black_bottom==black_bottom,started
    for index,uci in enumerate(('e2e3','d7d5','d2d4'),1):
        line_board.push_uci(uci)
        frame=render_full_board(line_board,black_bottom)
        pending=line_tracker.observe(frame,500+index*800-400)
        confirmed=line_tracker.observe(frame,500+index*800)
        assert pending.status.startswith('confirming_'),(black_bottom,uci,pending)
        assert confirmed.trusted,(black_bottom,uci,confirmed)
        assert line_tracker.board.fen()==line_board.fen(),(black_bottom,uci,confirmed)
    assert line_tracker.last_confirmed_move=='d2d4'
    assert line_tracker.tracking_state==vision.TRACKING
print('PASS 1.e3 d5 2.d4 exits confirmation in both orientations')


preview_tracker=vision.BoardTracker()
preview_board=chess.Board()
preview=render_full_board(preview_board)
preview_tracker.observe(preview,100)
preview_tracker.observe(preview,500)
ImageDraw.Draw(preview).rectangle((8,825,110,1015),fill=(52,52,52))
ratio,obstructed,_confidence,_location=vision.board_visibility(
    preview,(0,315,480))
assert ratio>=.94 and len(obstructed)<4,(ratio,obstructed)
preserved=preview_tracker.observe(preview,900)
assert preserved.trusted and preserved.status=='tracking',preserved
assert preview_tracker.board.fen()==chess.Board().fen()
print('PASS screenshot preview outside the board preserves tracking')


class FakeSnapshot:
    def __init__(self, trusted=False, black_bottom=False, status='board_not_found'):
        self.fen = ''
        self.rect = (0, 0, 0)
        self.black_bottom = black_bottom
        self.status = status
        self.changed = False
        self.trusted = trusted


class FakeTracker:
    def __init__(self):
        self.board = None
        self.black_bottom = False
        self.latest_features = None
        self.last_verified_fen = ''
        self.last_confirmed_move = ''
        self.missing_move_count = 0
        self.recovery_attempt_count = 0
        self.sync_failure_reason = ''
        self.noisy_squares = set()
        self.full_board_known_squares = 0
        self.full_board_mismatch_squares = []
        self.visual_model_loaded = False
        self.bootstrap_candidates = []
        self.tracking_state = vision.WAITING_NEW_GAME
        self.consecutive_stable_frames = 0
        self.frames = 0
        self.two_move_candidates_count = 0
        self.game_over_detected = False
        self.game_result = ''
        self.termination_reason = ''
        self.ui_obstructed = False
        self.final_move_history = []
        self.snapshot = FakeSnapshot()

    def observe(self, _image, _timestamp=0):
        self.frames += 1
        self.black_bottom = self.snapshot.black_bottom
        return self.snapshot

    def verify_observed_position(self):
        return {'verified': self.snapshot.trusted, 'conflicts': []}

    def _screen_conflicts(self, _features, _board):
        return []


tracker = FakeTracker()
engine._tracker = tracker
engine.read_image = lambda _raw: object()

before_board = json.loads(engine.observe(b'frame', 'training', ''))
assert before_board['playerColor'] == ''
assert before_board['sideToMove'] == ''

tracker.board = chess.Board()
tracker.latest_features = []
tracker.snapshot = FakeSnapshot(True, True, 'tracking_started')
black_board = json.loads(engine.observe(b'frame', 'training', ''))
assert black_board['playerColor'] == 'black'
assert black_board['sideToMove'] == 'white'

explicit_white = json.loads(engine.observe(b'frame', 'training', ' WHITE '))
assert explicit_white['playerColor'] == 'black'

tracker.snapshot = FakeSnapshot(True, False, 'tracking_started')
trusted_white = json.loads(engine.observe(b'frame', 'training', 'black'))
assert trusted_white['playerColor'] == 'white'
print('PASS player color waits for trusted board orientation')


engine._last_frame_timestamp=200
frames_before=tracker.frames
late=json.loads(engine.observe(b'old frame','training','',199))
assert late['status']=='frame_out_of_order'
assert tracker.frames==frames_before
assert late['diagnostics']['skippedFrameCount']>=1
duplicate=json.loads(engine.observe(b'duplicate frame','training','',200))
assert duplicate['status']=='frame_out_of_order'
assert tracker.frames==frames_before
print('PASS duplicate and out-of-order frames are rejected before image processing')


tracker.snapshot=FakeSnapshot(True,False,'tracking')
engine._last_frame_timestamp=200
original_analyze=engine._analyze
engine._analyze=lambda *_args,**_kwargs: (_ for _ in ()).throw(
    AssertionError('ONLINE must not run live analysis'))
online=json.loads(engine.observe(b'frame','online','',201))
engine._analyze=original_analyze
assert online['status']=='tracking_online'
assert online['moves']==[]
for field in ('trackingState','stableFrameCount','lastVerifiedFEN',
              'pendingMove','lastConfirmedMove','confirmationFailureReason',
              'sessionId','timeInCurrentStateMs'):
    assert field in online['diagnostics'],field
print('PASS ONLINE tracks the board without live engine recommendations')


tracker.snapshot=FakeSnapshot(True,False,'game_finished_checkmate')
tracker.snapshot.fen=tracker.board.fen()
tracker.tracking_state=vision.GAME_FINISHED
tracker.game_over_detected=True
tracker.game_result='0-1'
tracker.termination_reason='checkmate'
tracker.final_move_history=['f2f3','e7e5','g2g4','d8h4']
finished=json.loads(engine.observe(b'frame','training','',202))
assert not finished['trusted'] and finished['moves']==[]
assert finished['gameResult']=='0-1'
assert finished['diagnostics']['trackingState']=='GAME_FINISHED'
assert finished['diagnostics']['moveHistoryLength']==4
print('PASS GAME_FINISHED clears analysis and preserves final diagnostics')


old_session=engine._session_id
tracker.game_over_detected=False
tracker.game_result=''
tracker.termination_reason=''
tracker.final_move_history=[]
tracker.snapshot=FakeSnapshot(True,False,'new_game')
new_game=json.loads(engine.observe(b'frame','training','',203))
assert new_game['sessionId']!=old_session
assert new_game['status']=='waiting_for_opening'
print('PASS confirmed new game rotates the session id')


original_read_image=engine.read_image
engine.read_image=lambda _raw: (_ for _ in ()).throw(ValueError('bad capture'))
failed=json.loads(engine.observe(b'bad frame','training','',204))
engine.read_image=original_read_image
assert not failed['ok']
assert failed['status']=='frame_capture_failed'
assert failed['diagnostics']['detectionOutcome']=='FRAME_CAPTURE_FAILED'
print('PASS capture failure has a distinct diagnostic outcome')


# Regression: bot capture onto a highlighted square can misclassify the piece
# type in latest_piece_map while occupancy matches. Must not stall on
# candidate_occupancy_mismatch.
cap_tracker=vision.BoardTracker()
cap_board=chess.Board()
for uci in ('e2e4','d7d5','g1f3'):
    cap_board.push_uci(uci)
cap_tracker.board=cap_board
cap_tracker.black_bottom=False
cap_tracker.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
capture_move=chess.Move.from_uci('d5e4')
after_capture=cap_board.copy(stack=False)
after_capture.push(capture_move)
cap_features=[cap_tracker.prototypes[value]
              for value in vision.color_map(after_capture,False)]
cap_map=[]
for index in range(64):
    piece=after_capture.piece_at(vision.sq_for_index(index,False))
    cap_map.append('.' if piece is None else piece.symbol())
dest_index=cap_tracker._screen_index(capture_move.to_square)
cap_map[dest_index]='q'  # misclassified piece type on highlighted capture square
cap_tracker.latest_piece_map=cap_map
cap_tracker.full_board_known_squares=64
assert cap_tracker._candidate_visual_ok(
    cap_features,after_capture,cap_tracker._affected(capture_move))
# Unrelated occupancy mismatch in piece_map must still be rejected.
bad_map=list(cap_map)
bad_map[cap_tracker._screen_index(chess.A4)]='P'
cap_tracker.latest_piece_map=bad_map
assert not cap_tracker._candidate_visual_ok(
    cap_features,after_capture,cap_tracker._affected(capture_move))
print('PASS capture with highlighted piece-type misclassification is accepted')


# Regression: failed engine analysis must not poison _cached_key for retries.
tracker.board=chess.Board()
tracker.latest_features=[(0.4,10.0)]*64
tracker.game_over_detected=False
tracker.snapshot=FakeSnapshot(True,False,'tracking')
tracker.snapshot.fen=tracker.board.fen()
tracker.snapshot.rect=(0,315,480)
engine._cached_fen=None
engine._cached_key=None
engine._cached_lines=[]
attempts=[0]
original_analyze=engine._analyze
def flaky_analyze(board, multipv=3, max_plies=5, time_limit=0.35):
    attempts[0]+=1
    if attempts[0]==1:
        raise TimeoutError('cold start timeout')
    return [{'uci':'e2e4','san':'e4','cp':35,'mate':None,'pv':[{'uci':'e2e4','san':'e4'}],'depth':12,'label':'BEST','delta_cp':0}]
engine._analyze=flaky_analyze
try:
    first_try=json.loads(engine.observe(b'frame','training','white',205))
    second_try=json.loads(engine.observe(b'frame','training','white',206))
finally:
    engine._analyze=original_analyze
assert first_try['moves']==[] and 'engine_warning' in first_try
assert len(second_try['moves'])==1 and second_try['moves'][0]['uci']=='e2e4'
assert attempts[0]==2
print('PASS engine error does not cache empty moves and retries on next frame')


# Regression: takeback/undo (2 plies in Play Bots after a pawn capture, which
# cannot be reached by forward legal moves) must resync cleanly and allow
# playing a different move afterwards.
undo_tracker=vision.BoardTracker()
undo_board=chess.Board()
start_img=render_full_board(undo_board,False)
undo_tracker.observe(start_img,100)
undo_tracker.observe(start_img,500)
for idx,uci in enumerate(('e2e4','d7d5','e4d5','d8d5'),1):
    undo_board.push_uci(uci)
    frame=render_full_board(undo_board,False)
    undo_tracker.observe(frame,500+idx*800-400)
    snap=undo_tracker.observe(frame,500+idx*800)
    assert snap.trusted and undo_tracker.board.fen()==undo_board.fen(),(uci,snap)
# User clicks Undo in Play Bots (reverts 2 plies: d8d5 and e4d5).
undo_board.pop()
undo_board.pop()
undone_img=render_full_board(undo_board,False)
pending_undo=undo_tracker.observe(undone_img,4100)
synced_undo=undo_tracker.observe(undone_img,4500)
assert pending_undo.status=='confirming_undo',pending_undo
assert synced_undo.trusted and synced_undo.status=='undo_2_ply',synced_undo
assert undo_tracker.board.fen()==undo_board.fen()
# User now plays a different move (2.Nc3).
undo_board.push_uci('b1c3')
alt_img=render_full_board(undo_board,False)
undo_tracker.observe(alt_img,4900)
after_alt=undo_tracker.observe(alt_img,5300)
assert after_alt.trusted and undo_tracker.board.fen()==undo_board.fen(),after_alt
print('PASS 2-ply undo resyncs cleanly and tracks the new move afterwards')


# Regression: when move-by-move tracking is lost (position too far from the
# last verified FEN for any legal line or undo), the tracker re-reads the whole
# board from the screen instead of staying stuck on syncing_position.
def render_highlighted(board, squares, black_bottom=False):
    image=render_full_board(chess.Board(None),black_bottom)
    draw=ImageDraw.Draw(image);top=315;cell=60
    probe=vision.BoardTracker();probe.black_bottom=black_bottom
    highlighted={probe._screen_index(square) for square in squares}
    for row in range(8):
        for col in range(8):
            index=row*8+col
            if index in highlighted:
                color=(246,234,120) if (row+col)%2==0 else (218,195,75)
                draw.rectangle((col*cell,top+row*cell,(col+1)*cell-1,
                                top+(row+1)*cell-1),fill=color)
            piece=board.piece_at(vision.sq_for_index(index,black_bottom))
            if piece is None:continue
            fill=(246,241,224) if piece.color else (24,27,32)
            stroke=(35,36,37) if piece.color else (240,240,210)
            draw.text((col*cell+7,top+row*cell+3),glyphs[piece.symbol()],
                      font=font,fill=fill,stroke_width=1,stroke_fill=stroke)
    return image


def lost_tracker(black_bottom=False):
    lost=vision.BoardTracker()
    start=render_full_board(chess.Board(),black_bottom)
    lost.observe(start,100)
    assert lost.observe(start,500).trusted
    return lost


far_line=('e2e4','e7e5','g1f3','b8c6','f1c4','g8f6')
for black_bottom in (False,True):
    far=chess.Board()
    for uci in far_line:far.push_uci(uci)
    lost=lost_tracker(black_bottom)
    frame=render_full_board(far,black_bottom)
    snaps=[lost.observe(frame,900+i*400) for i in range(6)]
    synced=[snap for snap in snaps if snap.trusted]
    assert synced,(black_bottom,[snap.status for snap in snaps])
    assert synced[0].status.startswith('absolute_resync'),synced[0]
    assert lost.board.board_fen()==far.board_fen(),(black_bottom,lost.board.fen())
    assert lost.board.turn==(chess.BLACK if black_bottom else chess.WHITE)
    assert any(snap.status=='confirming_absolute_position' for snap in snaps)
    assert lost.absolute_resync_count==1
    # Tracking continues normally from the re-read position.
    next_move='d2d3' if not black_bottom else None
    if next_move:
        far.push_uci(next_move)
        moved=render_full_board(far,black_bottom)
        lost.observe(moved,4000)
        after=lost.observe(moved,4400)
        assert after.trusted and lost.board.board_fen()==far.board_fen(),after
print('PASS lost position is re-read from the whole screen in both orientations')


# The last-move highlight decides the side to move: White just played Bc4,
# so Black is to move even though White is at the bottom.
highlight_board=chess.Board()
for uci in far_line[:5]:highlight_board.push_uci(uci)
lost=lost_tracker(False)
frame=render_highlighted(highlight_board,(chess.F1,chess.C4))
assert sorted(vision.last_move_highlights(frame,(0,315,480)))==sorted(
    lost._screen_index(square) for square in (chess.F1,chess.C4))
snaps=[lost.observe(frame,900+i*400) for i in range(6)]
synced=[snap for snap in snaps if snap.trusted]
assert synced and synced[0].status=='absolute_resync_highlight',[s.status for s in snaps]
assert lost.board.board_fen()==highlight_board.board_fen()
assert lost.board.turn==chess.BLACK
print('PASS last-move highlight sets side to move after a full-board re-read')


# A board that cannot be read reliably must not replace the tracked position.
garbage=lost_tracker(False)
noisy=render_full_board(chess.Board(),False)
ImageDraw.Draw(noisy).rectangle((60,435,419,614),fill=(120,40,160))
for i in range(6):
    snap=garbage.observe(noisy,900+i*400)
    assert not snap.status.startswith('absolute_resync'),snap
assert garbage.absolute_resync_count==0
print('PASS unreadable board never triggers a full-board re-read')


# Regression: on device the tracker alternated confirming_move with
# candidate_occupancy_mismatch, and each confirming_move frame reset the
# full-board reading, so it showed confirming_absolute_position forever.
for black_bottom in (False,True):
    far=chess.Board()
    for uci in far_line:far.push_uci(uci)
    looping=lost_tracker(black_bottom)
    inner=looping._observe_frame
    calls=[0]
    def alternating(img,frame_timestamp=0,inner=inner,calls=calls):
        snap=inner(img,frame_timestamp)
        calls[0]+=1
        if not snap.trusted and calls[0]%2==0:
            snap.status='confirming_move'
        return snap
    looping._observe_frame=alternating
    frame=render_full_board(far,black_bottom)
    statuses=[]
    for i in range(10):
        snap=looping.observe(frame,900+i*400)
        statuses.append(snap.status)
        if snap.trusted:break
    assert snap.trusted and snap.status.startswith('absolute_resync'),statuses
    assert looping.board.board_fen()==far.board_fen(),statuses
print('PASS alternating confirming_move no longer blocks the full-board re-read')


# Regression: in late/hard games a moved king can be misclassified as another
# piece (or duplicated) by the template matcher, making board.is_valid() False
# and causing permanent recovery_unresolved. _repair_piece_map restores a valid
# single-king placement.
repair_tracker=vision.BoardTracker()
repair_tracker.board=chess.Board()
repair_tracker.black_bottom=False
repair_tracker.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
repair_tracker._learn_piece_templates(full_signature(repair_tracker.board,False))
endgame=chess.Board('6k1/5ppp/8/8/8/8/5PPP/5RK1 w - - 0 30')
endgame_sig=full_signature(endgame,False)
broken_map=['.']*64
for idx in range(64):
    pc=endgame.piece_at(vision.sq_for_index(idx,False))
    if pc is not None:
        broken_map[idx]=pc.symbol()
# Corrupt white king into a queen and add a back-rank white pawn glitch.
wk_idx=repair_tracker._screen_index(chess.G1)
wr_idx=repair_tracker._screen_index(chess.F1)
broken_map[wk_idx]='Q'
broken_map[wr_idx]='P'
repaired=repair_tracker._repair_piece_map(broken_map,endgame_sig)
assert repaired is not None
assert repaired[wk_idx]=='K'
assert repaired[wr_idx]=='R'
repaired_board=repair_tracker._board_from_piece_map(repaired,chess.WHITE)
assert repaired_board is not None and repaired_board.board_fen()==endgame.board_fen()
print('PASS endgame king/back-rank glitches are repaired for valid resync')


# Regression: a crashed/errored engine handle must be reset to None so the next
# frame spawns a fresh Stockfish process instead of failing forever.
class DeadEngine:
    def __init__(self): self.quit_called=False
    def quit(self): self.quit_called=True

dead=DeadEngine()
engine._engine=dead
tracker.board=chess.Board()
tracker.latest_features=[(0.4,10.0)]*64
tracker.game_over_detected=False
tracker.snapshot=FakeSnapshot(True,False,'tracking')
tracker.snapshot.fen=tracker.board.fen()
tracker.snapshot.rect=(0,315,480)
engine._cached_fen=None
engine._cached_key=None
engine._cached_lines=[]
orig_analyze=engine._analyze
engine._analyze=lambda *a,**kw: (_ for _ in ()).throw(RuntimeError('engine died'))
try:
    crashed=json.loads(engine.observe(b'frame','training','white',210))
finally:
    engine._analyze=orig_analyze
assert 'engine_warning' in crashed
assert dead.quit_called and engine._engine is None
print('PASS crashed engine handle is reset for automatic restart')


# Regression: adaptive piece templates learn opposite-tile-color variants and
# persist them through export/import_visual_model.
adapt=vision.BoardTracker()
adapt.board=chess.Board()
adapt.black_bottom=False
adapt.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
adapt._learn_piece_templates(full_signature(adapt.board,False))
# White king starts only on dark square e1 (parity 1).
assert set(adapt.piece_variants['K'].keys())=={1}
# Move white king to light square f1 and adapt on clean squares.
adapt.board.set_piece_at(chess.E1,None)
adapt.board.set_piece_at(chess.F1,chess.Piece.from_symbol('K'))
sig_after=full_signature(adapt.board,False)
alt_king_vec=tuple(v+3 for v in template_pixels['K'])
sig_after[adapt._screen_index(chess.F1)]=alt_king_vec
adapt._adapt_piece_templates(sig_after,excluded=())
assert 0 in adapt.piece_variants['K']
assert adapt._symbol_distance(alt_king_vec,'K')==0.0
exported=adapt.export_visual_model()
reloaded=vision.BoardTracker()
assert reloaded.import_visual_model(exported)
assert 0 in reloaded.piece_variants['K']
print('PASS adaptive piece templates learn and persist opposite tile variants')


# Regression: manual force_resync recovers a far position on the very next frame.
manual=lost_tracker(False)
manual_target=chess.Board()
for uci in far_line:manual_target.push_uci(uci)
manual_frame=render_full_board(manual_target,False)
manual.force_resync()
instant=manual.observe(manual_frame,1200)
assert instant.trusted and instant.status.startswith('absolute_resync'),instant
assert manual.board.board_fen()==manual_target.board_fen()
print('PASS manual force_resync rebuilds the board immediately')
