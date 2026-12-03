"""State-machine regressions for terminal games and obstructed captures."""
import sys
from pathlib import Path

import chess
from PIL import Image,ImageDraw


PYTHON_DIR = Path(__file__).resolve().parents[1] / 'app' / 'src' / 'main' / 'python'
sys.path.insert(0, str(PYTHON_DIR))
import auto_vision as vision


def signature(board, black_bottom=False):
    pixels={symbol:(index*20,)*32
            for index,symbol in enumerate('PNBRQKpnbrqk',1)}
    result=[]
    for index in range(64):
        piece=board.piece_at(vision.sq_for_index(index,black_bottom))
        result.append((0,)*32 if piece is None else pixels[piece.symbol()])
    return result


def features_for(tracker, board, black_bottom=False):
    return [tracker.prototypes[value]
            for value in vision.color_map(board,black_bottom)]


mate=chess.Board()
for uci in ('f2f3','e7e5','g2g4','d8h4'):
    mate.push_uci(uci)
assert mate.is_checkmate()
terminal=vision.BoardTracker()
terminal.board=mate
terminal.rect=(0,315,480)
terminal.latest_image_size=(480,1050)
terminal.last_verified_fen=mate.fen()
status=terminal._finish_if_terminal('move_d8h4')
assert status=='game_finished_checkmate'
assert terminal.tracking_state==vision.GAME_FINISHED
assert terminal.game_result=='0-1'
assert terminal.final_verified_fen==mate.fen()
assert terminal.final_move_history==['f2f3','e7e5','g2g4','d8h4']

hidden=terminal.observe(Image.new('RGB',(480,1050),(20,20,20)))
assert hidden.status=='waiting_new_game_ui_obscured'
assert hidden.fen==mate.fen()
assert terminal.tracking_state==vision.WAITING_NEW_GAME
assert terminal.board.fen()==mate.fen()
print('PASS checkmate is preserved when the result screen hides the board')


stalemate=vision.BoardTracker()
stalemate.board=chess.Board('7k/5K2/6Q1/8/8/8/8/8 b - - 0 1')
stalemate.last_verified_fen=stalemate.board.fen()
assert stalemate.board.is_stalemate()
assert stalemate._finish_if_terminal('tracking')=='game_finished_stalemate'
assert stalemate.game_result=='1/2-1/2'
print('PASS stalemate enters GAME_FINISHED')


active=vision.BoardTracker()
active.board=chess.Board()
active.board.push_uci('e2e4')
active.rect=(0,315,480)
active.latest_image_size=(480,1050)
active.last_verified_fen=active.board.fen()
before=active.board.fen()
obscured=active.observe(Image.new('RGB',(480,1050),(12,12,12)))
assert obscured.status=='ui_obscured_board_not_visible'
assert obscured.fen==before
assert active.board.fen()==before
assert active.tracking_state==vision.UI_OBSCURED
assert active.out_of_sync==0
print('PASS advertisement obstruction preserves the active session')

resized=active.observe(Image.new('RGB',(400,900),(12,12,12)))
assert resized.status=='ui_obscured_capture_resized'
assert active.board.fen()==before
assert 'out_of_sync' not in resized.status
print('PASS capture resize preserves the active board')


checker=Image.new('RGB',(480,480))
pixels=checker.load()
for row in range(8):
    for col in range(8):
        color=(237,218,188) if (row+col)%2==0 else (181,136,99)
        for y in range(row*60,(row+1)*60):
            for x in range(col*60,(col+1)*60):
                pixels[x,y]=color


def screen_piece_map(board, black_bottom=False):
    result=[]
    for index in range(64):
        piece=board.piece_at(vision.sq_for_index(index,black_bottom))
        result.append('.' if piece is None else piece.symbol())
    return result


def recovery_tracker(black_bottom=False):
    tracker=vision.BoardTracker()
    tracker.board=chess.Board()
    tracker.black_bottom=black_bottom
    tracker.rect=(0,0,480)
    tracker.latest_image_size=(480,480)
    tracker.last_verified_fen=tracker.board.fen()
    tracker.reference_signature=tracker._signature(checker,tracker.rect)
    tracker.last_observed_signature=tracker.reference_signature
    tracker.visual_model_loaded=True
    tracker.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
    observed=[chess.Board()]

    def classify(_features, _signature):
        tracker.full_board_known_squares=64
        return screen_piece_map(observed[0],black_bottom)

    tracker._classify_full_board=classify
    tracker._set_state(vision.TRACKING,'test_initialized')
    return tracker,observed


volume_overlay=checker.copy()
ImageDraw.Draw(volume_overlay).rectangle((408,55,479,425),fill=(91,76,52))

for black_bottom in (False,True):
    partial,observed=recovery_tracker(black_bottom)
    blocked=partial.observe(volume_overlay,100)
    assert blocked.status=='ui_obscured_partial_board_right',blocked
    assert partial.detection_outcome=='BOARD_PARTIALLY_OCCLUDED'
    assert partial.board_visibility_ratio<.94
    first_clear=partial.observe(checker,500)
    recovered=partial.observe(checker,900)
    assert first_clear.status=='verifying_position_after_obstruction',first_clear
    assert recovered.status=='tracking_recovered',recovered
    assert partial.tracking_state==vision.TRACKING
    assert partial.detection_outcome=='BOARD_VISIBLE'
print('PASS volume overlay clears automatically in both orientations')


highlighted=checker.copy()
highlight_draw=ImageDraw.Draw(highlighted)
highlight_draw.rectangle((240,180,299,239),fill=(190,205,70))
highlight_draw.rectangle((240,240,299,299),fill=(215,225,90))
ratio,obstructed,_confidence,_location=vision.board_visibility(
    highlighted,(0,0,480))
assert len(obstructed)<=2 and ratio>=.94
print('PASS ordinary highlighted squares are not classified as an overlay')


for line in (('e2e4',),('e2e4','d7d5','e4d5')):
    recovering,observed=recovery_tracker(False)
    recovering.observe(volume_overlay,100)
    target=chess.Board()
    for uci in line:target.push_uci(uci)
    observed[0]=target
    recovering.observe(checker,500)
    pending=recovering.observe(checker,900)
    synced=recovering.observe(checker,1300)
    assert pending.status=='confirming_full_position',(line,pending)
    assert synced.trusted and recovering.board.fen()==target.fen(),(line,synced)
print('PASS unique one-move and multi-move recovery after obstruction')


uncertain,observed=recovery_tracker(False)
uncertain.observe(volume_overlay,100)
ambiguous_target=chess.Board()
for uci in ('e2e4','e7e5','g1f3'):
    ambiguous_target.push_uci(uci)
observed[0]=ambiguous_target
uncertain.observe(checker,500)
ambiguous_snap=uncertain.observe(checker,900)
assert ambiguous_snap.status=='position_mismatch_recovering'
assert uncertain.tracking_state==vision.RECOVERING
assert uncertain.board.fen()==chess.Board().fen()
assert uncertain.detection_outcome=='POSITION_MISMATCH'
print('PASS ambiguous recovery preserves the last verified FEN')


rematch=vision.BoardTracker()
rematch.board=chess.Board()
rematch.black_bottom=False
rematch.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
rematch._learn_piece_templates(signature(rematch.board))
rematch.visual_model_loaded=True
rematch.board=mate.copy(stack=True)
rematch.last_verified_fen=rematch.board.fen()
rematch._finish_if_terminal('move_d8h4')
opening=chess.Board()
opening_features=features_for(rematch,opening)
opening_signature=signature(opening)
first=rematch._observe_finished(
    opening_features,opening_signature,(0,315,480),
    rematch._classify_full_board(opening_features,opening_signature))
second=rematch._observe_finished(
    opening_features,opening_signature,(0,315,480),
    rematch._classify_full_board(opening_features,opening_signature))
assert first.status=='confirming_new_game'
assert second.status=='new_game'
assert rematch.board.fen()==chess.Board().fen()
assert not rematch.game_over_detected
assert rematch.final_move_history==[]
print('PASS rematch requires two opening frames and clears old game state')


ambiguous=vision.BoardTracker()
ambiguous.board=chess.Board()
ambiguous.latest_piece_map=['.']*64
for square in chess.SQUARES:
    piece=ambiguous.board.piece_at(square)
    if piece is not None:
        ambiguous.latest_piece_map[ambiguous._screen_index(square)]=piece.symbol()


def ambiguous_score(board, _piece_map=None, _black_bottom=None):
    return (0,[]) if len(board.move_stack)==2 else (1,[0])


ambiguous._full_board_score=ambiguous_score
assert ambiguous._find_full_board_recovery(max_plies=2) is None
assert ambiguous.two_move_candidates_count>1
assert ambiguous.sync_failure_reason=='ambiguous_legal_recovery'
print('PASS ambiguous two-ply observations do not select the first line')


bounded=vision.BoardTracker()
result=0
for frame in range(1,8):
    bounded.frames=frame
    result=bounded._confirm_key('candidate_'+str(frame))
assert result==-1
assert bounded.pending is None
assert bounded.tracking_state==vision.RECOVERING
assert bounded.sync_failure_reason=='move_confirmation_timeout'
print('PASS changing animation candidates cannot confirm indefinitely')


animation=vision.BoardTracker()
for frame in range(1,4):
    animation.frames=frame
    animation.consecutive_stable_frames=1
    assert animation._confirm_key('d2d4')==1
animation.frames=4
animation.consecutive_stable_frames=2
assert animation._confirm_key('d2d4')==2
assert animation.tracking_state==vision.CONFIRMING_MOVE
print('PASS slow animation waits for a repeated stable frame')


timeout_recovery,observed=recovery_tracker(False)
timeout_recovery.consecutive_stable_frames=2
timeout_recovery.latest_piece_map=screen_piece_map(timeout_recovery.board)
timeout_recovery.full_board_known_squares=64
same=timeout_recovery._recover_confirmation_timeout(
    features_for(timeout_recovery,timeout_recovery.board),
    timeout_recovery.reference_signature,timeout_recovery.rect,
    'move_confirmation_timeout')
assert same.status=='tracking_after_confirmation_timeout',same
assert same.trusted and timeout_recovery.tracking_state==vision.TRACKING

ambiguous_timeout,observed=recovery_tracker(False)
ambiguous_position=chess.Board()
for uci in ('e2e4','e7e5','g1f3'):
    ambiguous_position.push_uci(uci)
ambiguous_timeout.latest_piece_map=screen_piece_map(ambiguous_position)
ambiguous_timeout.full_board_known_squares=64
ambiguous_timeout.consecutive_stable_frames=2
unchanged=ambiguous_timeout.board.fen()
failed=ambiguous_timeout._recover_confirmation_timeout(
    features_for(ambiguous_timeout,ambiguous_position),
    signature(ambiguous_position),ambiguous_timeout.rect,
    'move_confirmation_timeout')
assert failed.status=='recovering_after_confirmation_timeout',failed
assert ambiguous_timeout.board.fen()==unchanged
assert ambiguous_timeout.tracking_state==vision.RECOVERING
assert ambiguous_timeout.confirmation_failure_reason=='ambiguous_legal_recovery'
print('PASS confirmation timeout rechecks stable evidence without forcing a move')


edge_cases=(
    ('double check','4k3/8/8/8/8/8/4B3/K3R3 w - - 0 1','e2b5'),
    ('queen capture','6k1/8/8/8/3q4/8/3Q4/6K1 w - - 0 1','d2d4'),
    ('rook capture','6k1/8/8/8/3r4/8/3R4/6K1 w - - 0 1','d2d4'),
    ('promotion','7k/P7/8/8/8/8/8/7K w - - 0 1','a7a8q'),
    ('castling','r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1','e1g1'),
    ('king move','8/8/8/8/8/4k3/8/4K3 w - - 0 1','e1f1'),
)
for name,fen,uci in edge_cases:
    tracker=vision.BoardTracker()
    tracker.board=chess.Board(fen)
    target=tracker.board.copy(stack=True)
    move=chess.Move.from_uci(uci)
    assert move in target.legal_moves,(name,uci)
    target.push(move)
    tracker.latest_piece_map=[]
    for index in range(64):
        piece=target.piece_at(vision.sq_for_index(index,False))
        tracker.latest_piece_map.append('.' if piece is None else piece.symbol())
    recovered=tracker._find_full_board_recovery(max_plies=1)
    assert recovered is not None and [item.uci() for item in recovered]==[uci],name
    if name=='double check':
        assert target.is_check()
        assert len(target.attackers(not target.turn,target.king(target.turn)))==2
print('PASS check, double-check, captures, castling, promotion and sparse endgames')


# Regression: position_mismatch_invalid_board must not come from incomplete
# or transient classifier output.
def classifier_tracker(piece_map):
    tracker,_observed=recovery_tracker(False)
    current=[piece_map]

    def classify(_features, _signature):
        tracker.full_board_known_squares=sum(
            value is not None for value in current[0])
        return list(current[0])

    tracker._classify_full_board=classify
    return tracker,current


incomplete=screen_piece_map(chess.Board())
for index in range(16,40):
    incomplete[index]=None
for index in range(16):
    incomplete[index]='.'
unknown_tracker,_current=classifier_tracker(incomplete)
start_fen=unknown_tracker.board.fen()
for timestamp in range(100,1300,100):
    snap=unknown_tracker.observe(checker,timestamp)
    assert snap.status!='position_mismatch_invalid_board',snap
    assert unknown_tracker.piece_map_legality==vision.PIECE_MAP_UNKNOWN
    assert unknown_tracker.board.fen()==start_fen
    assert not snap.changed
assert unknown_tracker.last_verified_fen==start_fen
assert unknown_tracker.tracking_state==vision.RECOVERING
print('PASS incomplete piece map is never reported as an invalid board')


impossible=['.']*64
impossible[0]='K';impossible[9]='K';impossible[63]='P'
for index in range(16,32):impossible[index]='Q'
assert unknown_tracker._piece_map_legality(impossible)==vision.PIECE_MAP_ILLEGAL
assert unknown_tracker._piece_map_legality(
    screen_piece_map(chess.Board()))==vision.PIECE_MAP_LEGAL

transient,current=classifier_tracker(impossible)
first=transient.observe(checker,100)
assert first.status!='position_mismatch_invalid_board',first
assert transient.latest_piece_map is None
current[0]=screen_piece_map(chess.Board())
second=transient.observe(checker,200)
assert second.status!='position_mismatch_invalid_board',second
assert transient.illegal_board_frames==0
print('PASS one illegal classifier frame is not a hard failure')


persistent,current=classifier_tracker(impossible)
statuses=[persistent.observe(checker,100*step).status for step in range(1,6)]
assert 'position_mismatch_invalid_board' not in statuses[:3],statuses
assert statuses[3]=='position_mismatch_invalid_board',statuses
assert persistent.tracking_state==vision.RECOVERING
assert persistent.board.fen()==chess.Board().fen()
assert persistent.last_verified_fen==chess.Board().fen()
print('PASS stable impossible placement is reported without resetting the FEN')


occupancy_ok,current=classifier_tracker(impossible)
occupancy_ok._screen_conflicts=lambda *_args,**_kwargs:[]
for step in range(1,6):
    snap=occupancy_ok.observe(checker,100*step)
    assert snap.status!='position_mismatch_invalid_board',snap
assert snap.status=='tracking' and snap.trusted,snap
print('PASS misclassified piece types do not override matching occupancy')
