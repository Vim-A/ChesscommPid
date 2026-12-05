"""Standalone Android screenshot tracker and Stockfish analysis.

This module runs inside Chaquopy, with no HTTP server, Termux or cloud API.
Screenshots remain in app RAM and are never written to disk.
"""
import json
import os
import threading
import time
import uuid
from typing import Optional

import chess
import chess.engine
from auto_vision import BoardTracker, read_image

_lock = threading.RLock()
_tracker = BoardTracker()
_engine: Optional[chess.engine.SimpleEngine] = None
_engine_path: Optional[str] = None
_cached_fen = None
_cached_key = None
_cached_lines = []
_last_opponent_move = None
_last_timings = {}
_session_id = uuid.uuid4().hex
_visual_model_path = ''
_saved_visual_model = ''
_last_frame_timestamp = 0
_out_of_order_frames = 0


def _resolved_player_color(player_color, snap):
    normalized = str(player_color or '').strip().lower()
    if snap.trusted and _tracker.board is not None:
        return 'black' if snap.black_bottom else 'white'
    return normalized if normalized in ('white', 'black') else ''


def _load_visual_model():
    global _saved_visual_model
    if not _visual_model_path or not os.path.isfile(_visual_model_path):
        return False
    try:
        with open(_visual_model_path,'r',encoding='utf-8') as handle:
            raw=handle.read()
        model=json.loads(raw)
        if _tracker.import_visual_model(model):
            _saved_visual_model=json.dumps(model,sort_keys=True,separators=(',',':'))
            return True
    except (OSError,ValueError,TypeError):
        pass
    return False


def _persist_visual_model():
    global _saved_visual_model
    if not _visual_model_path:
        return
    model=_tracker.export_visual_model()
    if model is None:return
    raw=json.dumps(model,sort_keys=True,separators=(',',':'))
    if raw==_saved_visual_model:
        return
    temporary=_visual_model_path+'.tmp'
    try:
        with open(temporary,'w',encoding='utf-8') as handle:
            handle.write(raw)
        os.replace(temporary,_visual_model_path)
        _saved_visual_model=raw
    except OSError:
        try:
            if os.path.exists(temporary):os.remove(temporary)
        except OSError:
            pass


def _tracking_diagnostics(frame_timestamp=0):
    history = (_tracker.final_move_history if _tracker.game_over_detected
               else [move.uci() for move in getattr(_tracker.board,'move_stack',())]
               if _tracker.board is not None else [])
    last_unobstructed=getattr(_tracker,'last_unobstructed_timestamp',0)
    elapsed=(max(0,int(frame_timestamp)-last_unobstructed)
             if frame_timestamp and last_unobstructed else 0)
    state_entered=getattr(_tracker,'state_entered_timestamp',0)
    time_in_state=(max(0,int(frame_timestamp)-state_entered)
                   if frame_timestamp and state_entered else 0)
    outcome=getattr(_tracker,'detection_outcome','BOARD_NOT_FOUND')
    obstruction=getattr(_tracker,'obstruction_reason','')
    ratio=getattr(_tracker,'board_visibility_ratio',0.)
    obstructed=getattr(_tracker,'obstructed_square_count',64)
    unknown=getattr(_tracker,'unknown_square_count',64)
    debug=(f'{outcome}: {obstruction or "no obstruction"}; '
           f'visible={ratio:.0%}, obstructed={obstructed}, unknown={unknown}')
    return {
        'trackingState': _tracker.tracking_state,
        'detectionOutcome': outcome,
        'obstructionReason': obstruction,
        'boardVisibilityRatio': round(ratio,3),
        'obstructedSquareCount': obstructed,
        'unknownSquareCount': unknown,
        'stableFrameCount': _tracker.consecutive_stable_frames,
        'lastVerifiedFEN': _tracker.last_verified_fen,
        'pendingMove': getattr(_tracker,'pending',None) or '',
        'lastConfirmedMove': _tracker.last_confirmed_move,
        'sessionId': _session_id,
        'confirmationFailureReason': getattr(
            _tracker,'confirmation_failure_reason',''),
        'moveHistoryLength': len(history),
        'verifiedMoveHistory': history,
        'consecutiveStableFrames': _tracker.consecutive_stable_frames,
        'frameTimestamp': int(frame_timestamp or 0),
        'lastFrameTimestamp': int(frame_timestamp or 0),
        'lastObservedBoardSignature': getattr(
            _tracker,'last_observed_board_signature',''),
        'boardGeometryConfidence': round(
            getattr(_tracker,'board_geometry_confidence',0.),3),
        'detectedOccluderLocation': getattr(
            _tracker,'occluder_location',''),
        'timeSinceLastUnobstructedMs': elapsed,
        'lastStateTransition': getattr(_tracker,'last_state_transition',''),
        'lastTransitionReason': getattr(
            _tracker,'last_transition_reason',''),
        'stateTransitionCount': getattr(
            _tracker,'state_transition_count',0),
        'timeInCurrentStateMs': time_in_state,
        'debugStatus': debug,
        'processedFrameCount': _tracker.frames,
        'skippedFrameCount': _out_of_order_frames,
        'twoMoveCandidatesCount': _tracker.two_move_candidates_count,
        'missingMoveCount': _tracker.missing_move_count,
        'recoveryAttemptCount': _tracker.recovery_attempt_count,
        'absoluteResyncCount': getattr(_tracker,'absolute_resync_count',0),
        'gameOverDetected': _tracker.game_over_detected,
        'gameResult': _tracker.game_result,
        'terminationReason': _tracker.termination_reason,
        'uiObstructed': _tracker.ui_obstructed,
        'syncFailureReason': _tracker.sync_failure_reason,
        'visualNoiseSquares': sorted(_tracker.noisy_squares),
        'fullBoardKnownSquares': _tracker.full_board_known_squares,
        'fullBoardMismatchSquares': _tracker.full_board_mismatch_squares,
        'pieceMapLegality': getattr(_tracker,'piece_map_legality','unknown'),
        'illegalBoardFrames': getattr(_tracker,'illegal_board_frames',0),
        'visualModelLoaded': _tracker.visual_model_loaded,
        'midgameBootstrapCandidates': len(_tracker.bootstrap_candidates),
    }


def _out_of_order_result(mode, player_color, frame_timestamp):
    color = str(player_color or '').strip().lower()
    if color not in ('white','black'):
        color = ''
    side = ''
    if _tracker.board is not None:
        side = 'white' if _tracker.board.turn == chess.WHITE else 'black'
    return {
        'ok': True,
        'analysisId': '',
        'status': 'frame_out_of_order',
        'fen': _tracker.last_verified_fen,
        'playerColor': color,
        'sideToMove': side,
        'sessionId': _session_id,
        'gameMode': 'ONLINE' if mode == 'online' else 'PLAY_BOTS',
        'mode': mode,
        'diagnostics': _tracking_diagnostics(frame_timestamp),
        'blackBottom': _tracker.black_bottom,
        'boardOrientation': ('BLACK_BOTTOM' if _tracker.black_bottom
                             else 'WHITE_BOTTOM'),
        'rect': {'x': 0, 'y': 0, 'size': 0},
        'moves': [],
        'trusted': False,
    }


def initialize(path: str, visual_model_path: str = ''):
    """Called once from Android's background executor."""
    global _engine_path,_visual_model_path
    with _lock:
        if not os.path.isfile(path):
            raise FileNotFoundError('Stockfish belum dibundel: ' + path)
        _engine_path = path
        _visual_model_path = visual_model_path or ''
        _load_visual_model()
    return 'Engine ada: ' + path


def _reset_engine():
    global _engine
    if _engine is not None:
        try:
            _engine.quit()
        except Exception:
            pass
        _engine = None


def _get_engine():
    global _engine
    if _engine is None:
        if _engine_path is None:
            raise RuntimeError('Engine belum disiapkan')
        _engine = chess.engine.SimpleEngine.popen_uci(_engine_path, timeout=15)
        cfg = {}
        if 'Threads' in _engine.options: cfg['Threads'] = max(1, min(2, os.cpu_count() or 1))
        if 'Hash' in _engine.options: cfg['Hash'] = 32
        if cfg: _engine.configure(cfg)
    return _engine


def _validated_pv(board, pv, max_plies=5):
    probe = board.copy(stack=True)
    result = []
    for move in list(pv)[:max_plies]:
        if move not in probe.legal_moves:
            return None
        result.append({
            'uci': move.uci(),
            'san': probe.san(move),
        })
        probe.push(move)
    return result


def _analyze(board, multipv=2, max_plies=5, time_limit=0.30):
    if board is None or not board.is_valid():
        raise ValueError('Posisi FEN tidak valid')
    legal = list(board.legal_moves)
    if not legal:
        return []
    raw = _get_engine().analyse(
        board, chess.engine.Limit(time=time_limit), multipv=min(len(legal), multipv),
        info=chess.engine.INFO_SCORE | chess.engine.INFO_PV | chess.engine.INFO_BASIC,
    )
    lines = raw if isinstance(raw, list) else [raw]
    choices = []
    seen = set()
    for item in lines:
        pv = item.get('pv')
        score = item.get('score')
        if not pv or score is None:
            continue
        move = pv[0]
        if move not in board.legal_moves or move.uci() in seen:
            continue
        if not _tracker.visually_allows(move):
            continue
        continuation = _validated_pv(board, pv, max_plies)
        if not continuation:
            continue
        cp = score.pov(board.turn).score(mate_score=100000)
        if cp is None:
            continue
        choices.append({
            'uci': move.uci(),
            'san': board.san(move),
            'cp': cp,
            'mate': score.pov(board.turn).mate(),
            'pv': continuation,
            'depth': item.get('depth', 0),
        })
        seen.add(move.uci())
    choices.sort(key=lambda x: x['cp'], reverse=True)
    for index, choice in enumerate(choices):
        choice['label'] = 'BEST' if index == 0 else 'ALTERNATIVE'
        choice['delta_cp'] = choice['cp'] - choices[0]['cp']
    return choices


def observe(jpeg: bytes, mode: str = "training", player_color: str = "",
            frame_timestamp: int = 0) -> str:
    """Returns JSON text to Java. Serialized to avoid racing with engine I/O."""
    global _cached_fen, _cached_key, _cached_lines, _last_opponent_move
    global _last_timings, _session_id, _last_frame_timestamp, _out_of_order_frames
    with _lock:
        try:
            mode = "online" if mode == "online" else "training"
            timestamp=int(frame_timestamp or 0)
            if timestamp and timestamp<=_last_frame_timestamp:
                _out_of_order_frames+=1
                return json.dumps(
                    _out_of_order_result(mode,player_color,timestamp),
                    ensure_ascii=False)
            if timestamp:
                _last_frame_timestamp=timestamp
            started = time.perf_counter()
            raw = jpeg if isinstance(jpeg, bytes) else bytes((int(b) & 255) for b in jpeg)
            image_started = time.perf_counter()
            image = read_image(raw)
            snap = _tracker.observe(image,timestamp)
            _persist_visual_model()
            if snap.status == "new_game":
                _session_id = uuid.uuid4().hex
                _cached_fen = None
                _cached_key = None
                _cached_lines = []
                _last_opponent_move = None
                _last_timings = {}
            detection_ms = (time.perf_counter() - image_started) * 1000
            diagnostic = _tracker.verify_observed_position()
            player_color = _resolved_player_color(player_color, snap)
            side_to_move = ''
            if _tracker.board is not None:
                side_to_move = 'white' if _tracker.board.turn == chess.WHITE else 'black'
            result = {
                'ok': True, 'analysisId': snap.fen, 'status': snap.status, 'fen':snap.fen,
                'playerColor': player_color,
                'sideToMove': side_to_move,
                'diagnostic': diagnostic,
                'timings': {'detection_ms': round(detection_ms, 2)},
                'sessionId': _session_id,
                'diagnostics': _tracking_diagnostics(timestamp),
                'blackBottom':snap.black_bottom,
                'boardOrientation': 'BLACK_BOTTOM' if snap.black_bottom else 'WHITE_BOTTOM',
                'rect': {'x': snap.rect[0], 'y': snap.rect[1], 'size': snap.rect[2]},
                'moves': [],
                'trusted': snap.trusted,
            }
            # The board tracker is screen-based. No Chess.com account, game ID,
            # API session, or opponent identity is accessed.
            result['gameMode'] = 'ONLINE' if mode == 'online' else 'PLAY_BOTS'
            if snap.status == "new_game":
                _cached_fen = None
                _cached_lines = []
                _last_opponent_move = None
                result['analysisId'] = ''
                result['fen'] = ''
                result['trusted'] = False
                result['status'] = 'waiting_for_opening'
            elif snap.status == "tracking_started":
                _cached_fen = None
                _cached_lines = []
                _last_opponent_move = None
            # Infer the bottom player's color only after board orientation is trusted.
            my_color = chess.BLACK if player_color == 'black' else chess.WHITE
            my_turn = bool(player_color and _tracker.board is not None and
                           _tracker.board.turn == my_color)
            if (snap.trusted and my_turn and _tracker.board is not None and
                    (snap.status.startswith("move_") or snap.status.startswith("moves_"))):
                # The last confirmed move was made by the opposing color.
                if _tracker.board.move_stack:
                    _last_opponent_move = _tracker.board.move_stack[-1].uci()
            result["mode"] = mode
            result["lastOpponentMove"] = _last_opponent_move or ""
            result['gameResult'] = _tracker.game_result
            result['terminationReason'] = _tracker.termination_reason
            if _tracker.game_over_detected:
                _cached_fen = None
                _cached_key = None
                _cached_lines = []
                _last_opponent_move = None
                result['analysisId'] = ''
                result['moves'] = []
                result['trusted'] = False
                result['timings']['total_ms'] = round(
                    (time.perf_counter() - started) * 1000, 2)
                return json.dumps(result, ensure_ascii=False)
            # Reject analysis if the actual screen contradicts our internal FEN.
            visual_ok = bool(_tracker.board is not None and
                             _tracker.latest_features is not None and
                             not _tracker._screen_conflicts(_tracker.latest_features,
                                                            _tracker.board))
            if snap.trusted and not visual_ok:
                result['status'] = 'visual_position_mismatch'
                result['trusted'] = False
            if mode == 'online':
                _cached_fen = None
                _cached_key = None
                _cached_lines = []
                result['moves'] = []
                if snap.trusted and visual_ok:
                    result['status'] = 'tracking_online'
                result['timings']['total_ms'] = round(
                    (time.perf_counter() - started) * 1000, 2)
                return json.dumps(result, ensure_ascii=False)
            if not snap.trusted or not my_turn or not visual_ok:
                _cached_fen, _cached_lines = None, []
                if snap.trusted and snap.fen and not my_turn:
                    result['status']='waiting_opponent_move'
            elif snap.fen:
                if _tracker.board is None or not _tracker.board.is_valid():
                    result['status'] = 'invalid_position'
                    result['trusted'] = False
                    _cached_fen, _cached_lines = None, []
                    return json.dumps(result, ensure_ascii=False)
                analysis_key = (snap.fen, 2, 5, 0.30)
                if snap.changed or _cached_key != analysis_key:
                    _cached_fen, _cached_key, _cached_lines = snap.fen, None, []
                    analysis_started = time.perf_counter()
                    try:
                        _cached_lines = _analyze(_tracker.board, multipv=2, max_plies=5, time_limit=0.30)
                        _cached_key = analysis_key
                        _last_timings = {'engine_ms': round((time.perf_counter() - analysis_started) * 1000, 2)}
                    except Exception as e:
                        _reset_engine()
                        _last_timings = {'engine_ms': round((time.perf_counter() - analysis_started) * 1000, 2)}
                        result['engine_warning'] = f'{type(e).__name__}: {str(e)[:120]}'
                if _cached_lines:
                    # The engine has computed legal alternatives for verified FEN.
                    result['status']='ready_'+str(_tracker.board.fullmove_number)
                    if mode == "online" and _last_opponent_move:
                        result['status'] += '_after_' + _last_opponent_move
                result['moves'] = _cached_lines
            result['timings'].update(_last_timings)
            result['timings']['total_ms'] = round((time.perf_counter() - started) * 1000, 2)
            return json.dumps(result, ensure_ascii=False)
        except Exception as e:
            diagnostics=_tracking_diagnostics(frame_timestamp)
            diagnostics['detectionOutcome']='FRAME_CAPTURE_FAILED'
            diagnostics['lastTransitionReason']='frame_decode_or_processing_failed'
            return json.dumps({
                'ok':False,
                'status':'frame_capture_failed',
                'error':f'{type(e).__name__}: {str(e)[:180]}',
                'sessionId':_session_id,
                'diagnostics':diagnostics,
            },ensure_ascii=False)


def force_resync() -> str:
    global _cached_fen,_cached_key,_cached_lines
    with _lock:
        _tracker.force_resync()
        _cached_fen = None
        _cached_key = None
        _cached_lines = []
        return 'resyncing'


def reset() -> str:
    global _tracker,_cached_fen,_cached_key,_cached_lines,_last_opponent_move
    global _last_timings,_session_id,_last_frame_timestamp,_out_of_order_frames
    with _lock:
        visual_model=_tracker.export_visual_model()
        _tracker = BoardTracker()
        if visual_model is not None:
            _tracker.import_visual_model(visual_model)
        else:
            _load_visual_model()
        _cached_fen = None
        _cached_key = None
        _cached_lines = []
        _last_opponent_move = None
        _last_timings = {}
        _session_id = uuid.uuid4().hex
        _last_frame_timestamp = 0
        _out_of_order_frames = 0
        return 'reset'


def close() -> None:
    global _engine
    with _lock:
        if _engine is not None:
            try: _engine.quit()
            except Exception: pass
            _engine = None
