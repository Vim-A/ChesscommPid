"""State-machine regressions for terminal games and obstructed captures."""
import sys
from pathlib import Path

import chess
from PIL import Image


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


partial=vision.BoardTracker()
partial.board=chess.Board()
partial.rect=(0,0,480)
partial.latest_image_size=(480,480)
partial.last_verified_fen=partial.board.fen()
partial.reference_signature=[(0,)*147 for _ in range(64)]
partial.visual_model_loaded=True
partial.prototypes={0:(0.05,0.0),1:(0.4,10.0),-1:(0.4,-10.0)}
checker=Image.new('RGB',(480,480))
pixels=checker.load()
for row in range(8):
    for col in range(8):
        color=(237,218,188) if (row+col)%2==0 else (181,136,99)
        for y in range(row*60,(row+1)*60):
            for x in range(col*60,(col+1)*60):
                pixels[x,y]=color


def partial_map(_features, _signature):
    partial.full_board_known_squares=40
    return [None]*64


partial._classify_full_board=partial_map
partial_snap=partial.observe(checker)
assert partial_snap.status=='ui_obscured_partial_board'
assert partial.board.fen()==chess.Board().fen()
print('PASS partial result overlay is treated as UI_OBSCURED')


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
