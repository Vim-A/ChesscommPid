"""Local screenshot-to-board reader for a full-screen Chess.com board.

Requires a screenshot of the *starting position* to learn the active piece theme.
It learns all piece sprites, reads complete 64-square snapshots, and validates recovery
against legal moves. No screenshot is written to disk. This is not a trained vision model.
"""
from __future__ import annotations

import io
import hashlib
import statistics
from dataclasses import dataclass

from PIL import Image
import chess

SAMPLE_WIDTH = 360
CONFIRMATION_TIMEOUT_FRAMES = 6
# An impossible piece placement must be read on this many consecutive
# stable frames, while occupancy also disagrees with the verified FEN,
# before it is reported as position_mismatch_invalid_board.
INVALID_BOARD_STABLE_FRAMES = 3
PIECE_MAP_UNKNOWN = 'unknown'
PIECE_MAP_LEGAL = 'legal'
PIECE_MAP_ILLEGAL = 'illegal'
TRACKING = 'TRACKING'
CONFIRMING_MOVE = 'CONFIRMING_MOVE'
RECOVERING = 'RECOVERING'
UI_OBSCURED = 'UI_OBSCURED'
VERIFYING_POSITION = 'VERIFYING_POSITION'
GAME_FINISHED = 'GAME_FINISHED'
WAITING_NEW_GAME = 'WAITING_NEW_GAME'
# Statuses where move-by-move tracking has lost the position. On these the
# tracker re-reads the whole board from the screen instead of guessing moves.
STUCK_STATUSES = frozenset((
    'syncing_position', 'recovery_unresolved', 'visual_position_mismatch',
    'candidate_occupancy_mismatch', 'ambiguous_two_move_candidates',
    'position_mismatch_recovering', 'position_mismatch_invalid_board',
    'recovering_after_confirmation_timeout',
    'move_confirmation_timeout', 'two_move_confirmation_timeout',
))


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


def board_visibility(img, rect):
    x,y,size=rect
    if x<0 or y<0 or x+size>img.width or y+size>img.height:
        return 0.,list(range(64)),0.,'outside_frame'
    rgb=img.convert('RGB');p=rgb.load();cell=size/8
    samples=[]
    for row in range(8):
        for col in range(8):
            colors=[]
            for dx,dy in ((.10,.10),(.18,.10),(.10,.18),(.18,.18)):
                colors.append(p[int(x+(col+dx)*cell),int(y+(row+dy)*cell)][:3])
            samples.append(median_rgb(colors))
    centers=[]
    for parity in (0,1):
        centers.append(median_rgb([
            color for index,color in enumerate(samples)
            if ((index//8)+(index%8))%2==parity
        ]))
    obstructed=[]
    for index,color in enumerate(samples):
        parity=((index//8)+(index%8))%2
        if rgbdist(color,centers[parity])>52:
            obstructed.append(index)
    raw_geometry=checker_score(img,*rect)
    confidence=max(0.,min(1.,(raw_geometry-.55)/.45))
    if not obstructed:
        location=''
    else:
        rows=[index//8 for index in obstructed]
        cols=[index%8 for index in obstructed]
        if min(cols)>=6:location='right'
        elif max(cols)<=1:location='left'
        elif min(rows)>=6:location='bottom'
        elif max(rows)<=1:location='top'
        else:location='center'
    return (64-len(obstructed))/64,obstructed,confidence,location


def last_move_highlights(img, rect, threshold=30):
    """Screen indices whose square background differs from the board theme.

    Chess.com tints the from/to squares of the last move. Eight edge samples
    per square keep rank/file labels and piece sprites from dominating.
    """
    x,y,size=rect
    if x<0 or y<0 or x+size>img.width or y+size>img.height:
        return []
    p=img.load();cell=size/8
    points=((.06,.06),(.94,.06),(.06,.94),(.94,.94),
            (.5,.04),(.04,.5),(.96,.5),(.5,.96))
    samples=[]
    for row in range(8):
        for col in range(8):
            colors=[p[min(img.width-1,int(x+(col+dx)*cell)),
                      min(img.height-1,int(y+(row+dy)*cell))][:3]
                    for dx,dy in points]
            samples.append(median_rgb(colors))
    centers=[median_rgb([color for index,color in enumerate(samples)
                         if ((index//8)+(index%8))%2==parity])
             for parity in (0,1)]
    return [index for index,color in enumerate(samples)
            if rgbdist(color,centers[((index//8)+(index%8))%2])>threshold]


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
            occupied=0; signal=0.; total=0; variation=0.
            for dy in (v/20 for v in range(5,16)):
                for dx in (v/20 for v in range(5,16)):
                    px=p[int(x+(c+dx)*cell),int(y+(r+dy)*cell)]
                    contrast=luminance(px)-base_y
                    distance = rgbdist(px, base)
                    if distance > 47:
                        occupied += 1
                        signal += contrast
                    variation += distance
                    total += 1

            coverage = occupied / total
            mean_variation = variation / total
            if mean_variation < 18 and abs(signal / total) < 35:
                coverage *= 0.35
            feat.append((coverage, signal / total))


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
    trusted: bool = False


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
        self.reference_signature=None
        self.out_of_sync=0
        self.opening_confirmations=0
        self.generation=0
        self.latest_features=None
        self.last_verified_fen=''
        self.last_confirmed_move=''
        self.missing_move_count=0
        self.recovery_attempt_count=0
        self.sync_failure_reason=''
        self.noisy_squares=set()
        self.piece_templates={}
        self.piece_variants={}
        self.piece_template_limits={}
        self.latest_piece_map=None
        self.full_board_known_squares=0
        self.full_board_mismatch_squares=[]
        self.bootstrap_candidates=[]
        self.visual_model_loaded=False
        self.tracking_state=WAITING_NEW_GAME
        self.consecutive_stable_frames=0
        self.last_observed_signature=None
        self.confirmation_started_frame=0
        self.recovery_window_frames=0
        self.recovery_paused_signature=None
        self.two_move_candidates_count=0
        self.game_over_detected=False
        self.game_result=''
        self.termination_reason=''
        self.ui_obstructed=False
        self.final_verified_fen=''
        self.final_move_history=[]
        self.detection_outcome='BOARD_NOT_FOUND'
        self.obstruction_reason=''
        self.board_visibility_ratio=0.
        self.obstructed_square_count=64
        self.unknown_square_count=64
        self.occluder_location=''
        self.board_geometry_confidence=0.
        self.last_unobstructed_timestamp=0
        self.last_frame_timestamp=0
        self.last_observed_board_signature=''
        self.last_state_transition=''
        self.last_transition_reason='initialized'
        self.state_entered_timestamp=0
        self.state_transition_count=0
        self.confirmation_failure_reason=''
        self.confirmation_timeout_frames=CONFIRMATION_TIMEOUT_FRAMES
        self.piece_map_legality=PIECE_MAP_UNKNOWN
        self.illegal_board_frames=0
        self.latest_frame=None
        self.latest_signature=None
        self.absolute_pending_fen=None
        self.absolute_confirmations=0
        self.absolute_resync_count=0
        self.force_absolute_resync=False

    def _set_state(self, state, reason):
        if self.tracking_state!=state:
            self.last_state_transition=self.tracking_state+'->'+state
            self.state_entered_timestamp=(self.last_frame_timestamp or
                                          self.frames*400)
            self.state_transition_count+=1
        elif not self.state_entered_timestamp:
            self.state_entered_timestamp=(self.last_frame_timestamp or
                                          self.frames*400)
        self.tracking_state=state
        self.last_transition_reason=reason

    @staticmethod
    def _signature_digest(signature):
        digest=hashlib.blake2s(digest_size=8)
        for square in signature:
            for value in square:
                digest.update(int(value).to_bytes(2,'little',signed=True))
        return digest.hexdigest()

    def _set_visibility(self, img, rect):
        ratio,obstructed,confidence,location=board_visibility(img,rect)
        self.board_visibility_ratio=ratio
        self.obstructed_square_count=len(obstructed)
        self.board_geometry_confidence=confidence
        self.occluder_location=location
        partial=len(obstructed)>=4 and ratio<.94
        if partial:self.unknown_square_count=len(obstructed)
        return partial

    def _clear_confirmation(self):
        self.pending=None
        self.confirmations=0
        self.confirmation_started_frame=0
        self.confirmation_failure_reason=''

    def _confirm_key(self, key, timeout_frames=None):
        timeout_frames=(self.confirmation_timeout_frames
                        if timeout_frames is None else timeout_frames)
        if not self.confirmation_started_frame:
            self.confirmation_started_frame=self.frames
        if self.frames-self.confirmation_started_frame>=timeout_frames:
            self._clear_confirmation()
            self._set_state(RECOVERING,'move_confirmation_timeout')
            self.sync_failure_reason='move_confirmation_timeout'
            self.confirmation_failure_reason='confirmation_timeout'
            return -1
        if self.consecutive_stable_frames<2:
            self.pending=key
            self.confirmations=1
            self.confirmation_failure_reason='waiting_for_stable_frame'
            self._set_state(CONFIRMING_MOVE,'waiting_for_stable_frame')
            return self.confirmations
        self.confirmation_failure_reason=''
        if key==self.pending:
            self.confirmations+=1
        else:
            self.pending=key
            self.confirmations=1
            self.confirmation_failure_reason='pending_candidate_changed'
        if self.confirmations<2 and not self.confirmation_failure_reason:
            self.confirmation_failure_reason='waiting_for_second_confirmation'
        self._set_state(CONFIRMING_MOVE,'stable_move_confirmation')
        return self.confirmations

    def _update_stability(self, signature):
        if (self.last_observed_signature is not None and
                max(self._diff(self.last_observed_signature,signature),default=100.)<2.5):
            self.consecutive_stable_frames+=1
        else:
            self.consecutive_stable_frames=1
        self.last_observed_signature=signature

    def _move_history(self):
        if self.board is None:
            return []
        return [move.uci() for move in getattr(self.board,'move_stack',())]

    def _finish_if_terminal(self, normal_status):
        outcome_fn=getattr(self.board,'outcome',None)
        outcome=outcome_fn(claim_draw=False) if outcome_fn is not None else None
        if outcome is None:
            self._set_state(TRACKING,'verified_legal_position')
            return normal_status
        termination=getattr(outcome,'termination',None)
        reason=getattr(termination,'name',str(termination or 'game_over')).lower()
        self.game_over_detected=True
        self.game_result=outcome.result()
        self.termination_reason=reason
        self.final_verified_fen=self.board.fen()
        self.final_move_history=self._move_history()
        self._set_state(GAME_FINISHED,'verified_'+reason)
        self.ui_obstructed=False
        self._clear_confirmation()
        return 'game_finished_'+reason

    def _obscured_snapshot(self, status='ui_obscured'):
        self.ui_obstructed=True
        self.consecutive_stable_frames=0
        self.last_observed_signature=None
        self._clear_confirmation()
        if self.game_over_detected:
            self._set_state(WAITING_NEW_GAME,status)
            fen=self.final_verified_fen
        else:
            self._set_state(UI_OBSCURED,status)
            fen=self.last_verified_fen or (self.board.fen() if self.board is not None else '')
        self.obstruction_reason=status
        return Snapshot(fen,self.rect or (0,0,0),self.black_bottom,status,False,False)

    def export_visual_model(self):
        if len(self.piece_templates)!=12 or self.prototypes is None:
            return None
        return {
            'version':1,
            'prototypes':{str(key):list(value)
                          for key,value in self.prototypes.items()},
            'pieceTemplates':{key:list(value)
                              for key,value in self.piece_templates.items()},
            'pieceVariants':{
                key:{str(parity):list(vec) for parity,vec in variants.items()}
                for key,variants in self.piece_variants.items()
            },
            'pieceTemplateLimits':self.piece_template_limits,
        }

    def import_visual_model(self, model):
        try:
            prototypes={int(key):tuple(float(value) for value in values)
                        for key,values in model['prototypes'].items()}
            templates={key:tuple(float(value) for value in values)
                       for key,values in model['pieceTemplates'].items()}
            limits={key:float(value)
                    for key,value in model['pieceTemplateLimits'].items()}
        except (KeyError,TypeError,ValueError):
            return False
        if (model.get('version')!=1 or set(prototypes)!={-1,0,1}
                or set(templates)!=set('PNBRQKpnbrqk')
                or set(limits)!=set(templates)):
            return False
        lengths={len(value) for value in templates.values()}
        if len(lengths)!=1 or not lengths or next(iter(lengths))==0:
            return False
        expected_len=next(iter(lengths))
        variants={}
        raw_variants=model.get('pieceVariants')
        if isinstance(raw_variants,dict):
            for key,entries in raw_variants.items():
                if key not in templates or not isinstance(entries,dict):
                    continue
                parsed={}
                for parity_key,vec in entries.items():
                    try:
                        parity=int(parity_key)
                        values=tuple(float(v) for v in vec)
                    except (TypeError,ValueError):
                        continue
                    if parity in (0,1) and len(values)==expected_len:
                        parsed[parity]=values
                if parsed:
                    variants[key]=parsed
        self.prototypes=prototypes
        self.piece_templates=templates
        self.piece_variants=variants
        self.piece_template_limits=limits
        self.visual_model_loaded=True
        return True

    def _init_board(self, feat, rect, signature=None):
        board = chess.Board()
        top = med([f[1] for f in feat[:16]])
        bottom = med([f[1] for f in feat[48:]])
        if abs(top - bottom) < 2.5:
            return False
        self.black_bottom = top > bottom
        self.board = board
        self.rect = rect
        classes = color_map(board, self.black_bottom)
        self.prototypes = {
            k: (med([f[0] for f,c in zip(feat,classes) if c==k]),
                med([f[1] for f,c in zip(feat,classes) if c==k]))
            for k in (-1,0,1)
        }
        if abs(self.prototypes[1][1] - self.prototypes[-1][1]) < 3:
            self.board = None
            return False
        if self._screen_conflicts(feat, self.board) and not self._recover_opening_history(feat):
            self.board = None
            self.prototypes = None
            return False
        self._clear_confirmation(); self.reset_confirmations=0
        self.out_of_sync=0
        self.opening_confirmations=0
        self.reference_signature=None
        self.noisy_squares=set()
        if signature is not None:
            self._learn_piece_templates(signature)
            self.latest_piece_map=self._classify_full_board(feat,signature)
            self.unknown_square_count=(64 if self.latest_piece_map is None else
                                       sum(value is None
                                           for value in self.latest_piece_map))
            _score,self.full_board_mismatch_squares=self._full_board_score(self.board)
            self.visual_model_loaded=len(self.piece_templates)==12
        self.last_verified_fen=self.board.fen()
        self.recovery_window_frames=0
        self.recovery_paused_signature=None
        self.two_move_candidates_count=0
        self.game_over_detected=False
        self.game_result=''
        self.termination_reason=''
        self.ui_obstructed=False
        self.final_verified_fen=''
        self.final_move_history=[]
        self._set_state(TRACKING,'board_initialized')
        self.generation+=1
        return True

    def _screen_occupancy(self, feat):
        """Conservative screenshot occupancy classification, learned at game start.

        Values: 1 = definitely occupied, 0 = definitely empty,
        None = uncertain. Never infer piece identity from one image.
        """
        if self.prototypes is None or feat is None:
            return [None] * 64
        empty = self.prototypes[0][0]
        minimum_piece = min(self.prototypes[1][0], self.prototypes[-1][0])
        gap = minimum_piece - empty
        if gap < .055:
            return [None] * 64
        empty_limit = empty + .27 * gap
        occupied_limit = empty + .68 * gap
        return [0 if f[0] <= empty_limit else 1 if f[0] >= occupied_limit else None
                for f in feat]

    def _has_move_history(self):
        if self.board is None:
            return False
        moves = getattr(self.board, 'move_stack', None)
        if moves is None:
            moves = getattr(self.board, 'history', ())
        return bool(moves)

    def _screen_index(self, square):
        r, c = divmod(square, 8)
        return (r if self.black_bottom else 7-r) * 8 + (7-c if self.black_bottom else c)

    def verify_observed_position(self, feat=None, board=None, ignore_known_noise=True):
        """Return a complete occupancy audit before engine analysis.

        Screenshot heuristics cannot identify piece type reliably, so this audit
        reports square-level occupancy agreement and leaves type validation to
        legal transition reconstruction.
        """
        feat = self.latest_features if feat is None else feat
        board = self.board if board is None else board
        if feat is None or board is None:
            return {'verified': False, 'reason': 'missing_observation', 'conflicts': list(range(64))}
        observed = self._screen_occupancy(feat)
        model = color_map(board, self.black_bottom)
        raw_conflicts = [
            {'screen_index': index, 'expected_occupied': bool(model[index]), 'observed': seen}
            for index, seen in enumerate(observed)
            if seen is not None and bool(seen) != bool(model[index])
        ]
        ignored = ([item for item in raw_conflicts
                    if item['screen_index'] in self.noisy_squares]
                   if ignore_known_noise and board is self.board else [])
        ignored_indices = {item['screen_index'] for item in ignored}
        conflicts = [item for item in raw_conflicts
                     if item['screen_index'] not in ignored_indices]
        return {
            'verified': not conflicts,
            'orientation_black_bottom': self.black_bottom,
            'squares_checked': 64,
            'conflicts': conflicts,
            'ignored_conflicts': ignored,
            'fen': board.fen() if hasattr(board, 'fen') else '',
        }

    def _screen_conflicts(self, feat, board, ignore_known_noise=True):
        """Detect positions whose visual occupancy disagrees with legal board."""
        audit=self.verify_observed_position(feat,board,ignore_known_noise)
        return [item['screen_index'] for item in audit['conflicts']]

    def _candidate_visual_ok(self, feat, candidate, affected):
        affected=set(affected)
        if self.latest_piece_map is not None and self.full_board_known_squares>=48:
            full_score,mismatches=self._full_board_score(candidate)
            if full_score==0:
                self.noisy_squares.clear()
                return True
            # Piece-type templates can misclassify a piece standing on a
            # highlighted capture/destination square or a different tile color.
            # Fall back to occupancy checks when mismatches are only piece-type
            # disagreements on occupied squares or on the moved squares.
            occupancy_mismatch=False
            for index in mismatches:
                observed=self.latest_piece_map[index]
                piece=candidate.piece_at(sq_for_index(index,self.black_bottom))
                expected_occupied=piece is not None
                observed_occupied=observed not in (None,'.')
                if observed_occupied!=expected_occupied and index not in affected:
                    occupancy_mismatch=True
                    break
            if occupancy_mismatch or full_score>4:
                return False
        before=set(self._screen_conflicts(feat,self.board,False))
        after=set(self._screen_conflicts(feat,candidate,False))
        if not after:
            self.noisy_squares.clear()
            return True
        move_noise=len(after)<=2 and after.issubset(affected)
        old_noise=(len(after)<=2 and len(after)<len(before)
                   and after.issubset(before|affected))
        if not move_noise and not old_noise:
            return False
        self.noisy_squares=after
        return True

    def visually_allows(self, move):
        """Final screenshot cross-check for an engine candidate.

        `board.legal_moves` knows all rules, but can still be based on stale FEN.
        Reject a sliding-piece move if a screen-visible blocker is in its path.
        """
        if self.board is None or self.latest_features is None or move not in self.board.legal_moves:
            return False
        visual = self._screen_occupancy(self.latest_features)
        for index in self.noisy_squares:
            visual[index]=None
        origin = self._screen_index(move.from_square)
        if visual[origin] == 0:
            return False
        piece = self.board.piece_at(move.from_square)
        if piece is None:
            return False
        if piece.piece_type in (chess.ROOK, chess.BISHOP, chess.QUEEN):
            sf = chess.square_file(move.from_square)
            sr = chess.square_rank(move.from_square)
            tf = chess.square_file(move.to_square)
            tr = chess.square_rank(move.to_square)
            dx = (tf > sf) - (tf < sf)
            dy = (tr > sr) - (tr < sr)
            ff, rr = sf + dx, sr + dy
            while (ff, rr) != (tf, tr):
                intermediate = chess.square(ff, rr)
                if visual[self._screen_index(intermediate)] == 1:
                    return False
                ff += dx
                rr += dy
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

    @staticmethod
    def _template_distance(a,b):
        return sum(abs(x-y) for x,y in zip(a,b))/(len(a) or 1)

    def _symbol_distance(self, visual, symbol):
        base=self.piece_templates.get(symbol)
        best=self._template_distance(visual,base) if base is not None else 1e9
        for variant in self.piece_variants.get(symbol,()).values() if isinstance(self.piece_variants.get(symbol),dict) else ():
            dist=self._template_distance(visual,variant)
            if dist<best:
                best=dist
        return best

    def _learn_piece_templates(self, signature):
        groups={}
        by_parity={}
        for index,visual in enumerate(signature):
            piece=self.board.piece_at(sq_for_index(index,self.black_bottom))
            if piece is not None and hasattr(piece,'symbol'):
                symbol=piece.symbol()
                groups.setdefault(symbol,[]).append(visual)
                parity=((index//8)+(index%8))&1
                by_parity.setdefault(symbol,{}).setdefault(parity,[]).append(visual)
        templates={}
        variants={}
        limits={}
        for symbol,samples in groups.items():
            template=tuple(statistics.median(values)
                           for values in zip(*samples))
            spread=max((self._template_distance(sample,template)
                        for sample in samples),default=0.)
            templates[symbol]=template
            limits[symbol]=max(12.,spread*2.5+5.)
            variants[symbol]={
                parity:tuple(statistics.median(values) for values in zip(*psamples))
                for parity,psamples in by_parity.get(symbol,{}).items()
            }
        if len(templates)==12:
            self.piece_templates=templates
            self.piece_variants=variants
            self.piece_template_limits=limits

    def _adapt_piece_templates(self, signature, excluded=()):
        """Learn opposite-tile-color variants for verified pieces on clean squares."""
        if len(self.piece_templates)!=12 or self.board is None or signature is None:
            return
        excluded_set=set(excluded)
        if self.latest_frame is not None and self.rect is not None:
            excluded_set.update(last_move_highlights(self.latest_frame,self.rect))
        for index,visual in enumerate(signature):
            if index in excluded_set or index in self.noisy_squares:
                continue
            piece=self.board.piece_at(sq_for_index(index,self.black_bottom))
            if piece is None or not hasattr(piece,'symbol'):
                continue
            symbol=piece.symbol()
            parity=((index//8)+(index%8))&1
            slot=self.piece_variants.setdefault(symbol,{})
            if parity not in slot:
                slot[parity]=visual

    def _classify_full_board(self, feat, signature):
        if len(self.piece_templates)!=12:
            self.full_board_known_squares=0
            return None
        occupancy=self._screen_occupancy(feat)
        result=[]
        for index,(seen,visual) in enumerate(zip(occupancy,signature)):
            if seen==0:
                result.append('.')
                continue
            if seen is None:
                result.append(None)
                continue
            ranked=sorted(
                (self._symbol_distance(visual,symbol),symbol)
                for symbol in self.piece_templates
            )
            best_distance,symbol=ranked[0]
            second_distance=ranked[1][0] if len(ranked)>1 else 1e9
            limit=self.piece_template_limits.get(symbol,12.)
            result.append(symbol if (best_distance<=limit and
                                      second_distance-best_distance>=1.5)
                          else None)
        self.full_board_known_squares=sum(value is not None for value in result)
        return result

    def _full_board_score(self, board, piece_map=None, black_bottom=None):
        piece_map=self.latest_piece_map if piece_map is None else piece_map
        if piece_map is None:
            return 64,[]
        orientation=self.black_bottom if black_bottom is None else black_bottom
        mismatches=[]
        for index,observed in enumerate(piece_map):
            if observed is None:
                continue
            piece=board.piece_at(sq_for_index(index,orientation))
            expected='.' if piece is None else piece.symbol()
            if observed!=expected:
                mismatches.append(index)
        return len(mismatches),mismatches

    def _find_full_board_recovery(self, max_plies=4, beam_width=72):
        self.two_move_candidates_count=0
        piece_map=self.latest_piece_map
        if self.board is None or piece_map is None:
            return None
        known=sum(value is not None for value in piece_map)
        occupied=sum(value not in (None,'.') for value in piece_map)
        if known<48 or occupied<2:
            return None
        frontier=[(self._full_board_score(self.board,piece_map)[0],self.board,())]
        for _depth in range(1,max_plies+1):
            expanded={}
            for _score,board,line in frontier:
                for move in board.legal_moves:
                    candidate=board.copy(stack=True);candidate.push(move)
                    moves=line+(move,)
                    score,_mismatches=self._full_board_score(candidate,piece_map)
                    key=(candidate.fen(),tuple(item.uci() for item in moves))
                    previous=expanded.get(key)
                    if previous is None or score<previous[0]:
                        expanded[key]=(score,candidate,moves)
            exact=[item for item in expanded.values() if item[0]==0]
            if exact:
                unique_lines={tuple(move.uci() for move in item[2]):item
                              for item in exact}
                if _depth==2:
                    self.two_move_candidates_count=len(unique_lines)
                if len(unique_lines)==1:
                    return next(iter(unique_lines.values()))[2]
                self.sync_failure_reason='ambiguous_legal_recovery'
                return None
            frontier=sorted(expanded.values(),key=lambda item:item[0])[:beam_width]
            if not frontier:
                break
        return None

    def _commit_full_board_recovery(self, moves, signature):
        for move in moves:
            self.board.push(move)
        _score,self.full_board_mismatch_squares=self._full_board_score(self.board)
        self.last_verified_fen=self.board.fen()
        self.last_confirmed_move=moves[-1].uci()
        self.missing_move_count+=max(0,len(moves)-1)
        self.recovery_attempt_count+=1
        self.sync_failure_reason=''
        self.reference_signature=signature
        self._clear_confirmation();self.out_of_sync=0
        self.recovery_window_frames=0
        self.recovery_paused_signature=None
        self.ui_obstructed=False
        self.noisy_squares.clear()
        status='moves_screen_resync_'+'_'.join(move.uci() for move in moves)
        return self._finish_if_terminal(status),True

    def _confirm_full_board_recovery(self, moves, signature):
        if not moves:
            return None
        key='full|'+'|'.join(move.uci() for move in moves)
        confirmation=self._confirm_key(key)
        if confirmation<0:
            if self.consecutive_stable_frames>=2:
                return self._commit_full_board_recovery(moves,signature)
            self.confirmation_failure_reason='latest_observation_unstable'
            return 'recovery_confirmation_timeout',False
        if confirmation<2:
            return 'confirming_full_position',False
        return self._commit_full_board_recovery(moves,signature)

    def _find_undo_recovery(self, feat, max_plies=4):
        """Detect takeback/undo (1..4 plies back in verified move history)."""
        stack=getattr(self.board,'move_stack',None)
        if not stack:
            return 0
        limit=min(max_plies,len(stack))
        probe=self.board.copy(stack=True)
        matches=[]
        full_known=(self.latest_piece_map is not None and
                    self.full_board_known_squares>=48)
        current_conflicts=len(self._screen_conflicts(feat,self.board,False))
        current_cost=self._cost(feat,color_map(self.board,self.black_bottom))
        current_full=(self._full_board_score(self.board)[0]
                      if full_known else 64)
        for plies in range(1,limit+1):
            probe.pop()
            conflicts=self._screen_conflicts(feat,probe,False)
            if len(conflicts)>2:
                continue
            cost=self._cost(feat,color_map(probe,self.black_bottom))
            if full_known:
                score,mismatches=self._full_board_score(probe)
                occupancy_bad=0
                for index in mismatches:
                    observed=self.latest_piece_map[index]
                    piece=probe.piece_at(sq_for_index(index,self.black_bottom))
                    if (observed not in (None,'.'))!=(piece is not None):
                        occupancy_bad+=1
                if occupancy_bad>2 or score>4:
                    continue
                improved=(score<current_full or len(conflicts)<current_conflicts
                          or cost<current_cost-2.0)
                if not improved:
                    continue
                matches.append((score,len(conflicts),cost,plies))
            else:
                improved=(len(conflicts)<current_conflicts
                          or cost<current_cost-2.0)
                if not improved:
                    continue
                matches.append((len(conflicts),0,cost,plies))
        if len(matches)==1:
            return matches[0][3]
        if len(matches)>1:
            matches.sort(key=lambda item:(item[0],item[1],item[2]))
            best,second=matches[0],matches[1]
            if (second[0]>best[0] or second[1]>best[1]
                    or second[2]-best[2]>=2.0):
                return best[3]
        return 0

    def _commit_undo_recovery(self, plies, signature, feat=None):
        for _ in range(plies):
            self.board.pop()
        _score,self.full_board_mismatch_squares=self._full_board_score(self.board)
        self.last_verified_fen=self.board.fen()
        stack=getattr(self.board,'move_stack',())
        self.last_confirmed_move=stack[-1].uci() if stack else ''
        self.recovery_attempt_count+=1
        self.sync_failure_reason=''
        self.reference_signature=signature
        self._clear_confirmation();self.out_of_sync=0
        self.recovery_window_frames=0
        self.recovery_paused_signature=None
        self.ui_obstructed=False
        self.noisy_squares.clear()
        if feat is not None:
            residual=set(self._screen_conflicts(feat,self.board,False))
            if len(residual)<=2:
                self.noisy_squares=residual
        self.detection_outcome='BOARD_VISIBLE'
        self._set_state(TRACKING,'undo_verified')
        return f'undo_{plies}_ply',True

    def _confirm_undo_recovery(self, plies, signature, feat=None):
        if plies<=0:
            return None
        key=f'undo|{plies}'
        confirmation=self._confirm_key(key)
        if confirmation<0:
            if self.consecutive_stable_frames>=2:
                return self._commit_undo_recovery(plies,signature,feat)
            self.confirmation_failure_reason='latest_observation_unstable'
            return 'undo_confirmation_timeout',False
        if confirmation<2:
            return 'confirming_undo',False
        return self._commit_undo_recovery(plies,signature,feat)

    def _recover_confirmation_timeout(self, feat, signature, rect, reason):
        self.detection_outcome='POSITION_MISMATCH'
        self._set_state(RECOVERING,reason)
        if self.consecutive_stable_frames<2:
            self.confirmation_failure_reason='latest_observation_unstable'
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            reason,False,False)
        full_known=(self.latest_piece_map is not None and
                    self.full_board_known_squares>=48)
        if full_known and self._full_board_score(self.board)[0]==0:
            self.reference_signature=signature
            self._clear_confirmation()
            self.detection_outcome='BOARD_VISIBLE'
            self._set_state(TRACKING,'timeout_observation_matches_verified_fen')
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            'tracking_after_confirmation_timeout',False,True)
        occupancy=self._screen_occupancy(feat)
        if (not full_known and
                sum(value is not None for value in occupancy)>=48 and
                not self._screen_conflicts(feat,self.board)):
            self.reference_signature=signature
            self._clear_confirmation()
            self.detection_outcome='BOARD_VISIBLE'
            self._set_state(TRACKING,'timeout_occupancy_matches_verified_fen')
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            'tracking_after_confirmation_timeout',False,True)
        moves=self._find_full_board_recovery(max_plies=4) if full_known else None
        if moves:
            status,confirmed=self._commit_full_board_recovery(moves,signature)
            self.detection_outcome='BOARD_VISIBLE'
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            status,confirmed,confirmed)
        self.confirmation_failure_reason=(self.sync_failure_reason or
                                          'no_unique_legal_recovery')
        self.sync_failure_reason=self.confirmation_failure_reason
        return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                        'recovering_after_confirmation_timeout',False,False)

    def _board_from_piece_map(self, piece_map, turn):
        if piece_map is None or any(value is None for value in piece_map):
            return None
        board=chess.Board(None)
        for index,symbol in enumerate(piece_map):
            if symbol!='.':
                board.set_piece_at(sq_for_index(index,self.black_bottom),
                                   chess.Piece.from_symbol(symbol))
        board.turn=turn
        board.castling_rights=chess.BB_EMPTY
        board.ep_square=None
        board.halfmove_clock=0
        board.fullmove_number=1
        return board if board.is_valid() else None

    def _start_midgame_bootstrap(self, feat, signature, rect):
        if not self.visual_model_loaded or self.prototypes is None:
            return False
        piece_map=self._classify_full_board(feat,signature)
        candidates=[]
        for orientation in (False,True):
            self.black_bottom=orientation
            for turn in (chess.WHITE,chess.BLACK):
                board=self._board_from_piece_map(piece_map,turn)
                if board is not None:candidates.append((orientation,board))
        if not candidates:
            return False
        self.bootstrap_candidates=candidates
        self.black_bottom=candidates[0][0]
        self.rect=rect
        self.reference_signature=signature
        self.latest_piece_map=piece_map
        self._clear_confirmation()
        return True

    def _midgame_bootstrap_transition(self, piece_map, max_plies=2):
        exact=[]
        frontier=[(orientation,board,())
                  for orientation,board in self.bootstrap_candidates]
        for _depth in range(max_plies):
            following=[]
            for orientation,board,line in frontier:
                for move in board.legal_moves:
                    candidate=board.copy(stack=True);candidate.push(move)
                    moves=line+(move,)
                    following.append((orientation,candidate,moves))
                    if self._full_board_score(
                            candidate,piece_map,orientation)[0]==0:
                        exact.append((orientation,candidate,moves))
            if exact:break
            frontier=following
        equivalent={}
        for orientation,board,moves in exact:
            key=(orientation,tuple(move.uci() for move in moves))
            equivalent.setdefault(key,(orientation,board,moves))
        self.two_move_candidates_count=sum(len(moves)==2
                                           for _orientation,_board,moves in exact)
        return next(iter(equivalent.values())) if len(equivalent)==1 else None

    def _observe_midgame_bootstrap(self, feat, signature, rect):
        if rect!=self.rect:
            self.bootstrap_candidates=[]
            return Snapshot('',rect,self.black_bottom,
                            'midgame_board_repositioned',False,False)
        piece_map=self._classify_full_board(feat,signature)
        transition=self._midgame_bootstrap_transition(piece_map)
        if transition is None:
            self._clear_confirmation()
            self._set_state(RECOVERING,'midgame_transition_not_unique')
            return Snapshot('',rect,self.black_bottom,
                            'midgame_waiting_for_next_move',False,False)
        orientation,candidate,moves=transition
        key='bootstrap|'+'|'.join(move.uci() for move in moves)
        confirmation=self._confirm_key(key)
        if confirmation<0:
            return Snapshot('',rect,self.black_bottom,
                            'midgame_confirmation_timeout',False,False)
        if confirmation<2:
            return Snapshot('',rect,self.black_bottom,
                            'confirming_midgame_position',False,False)
        self.board=candidate
        self.black_bottom=orientation
        self.bootstrap_candidates=[]
        self.reference_signature=signature
        self.latest_piece_map=piece_map
        self.last_verified_fen=candidate.fen()
        self.last_confirmed_move=moves[-1].uci()
        self._clear_confirmation();self.out_of_sync=0
        self.ui_obstructed=False
        _score,self.full_board_mismatch_squares=self._full_board_score(candidate)
        status=self._finish_if_terminal(
            'midgame_screen_synced_after_'+moves[-1].uci())
        return Snapshot(candidate.fen(),rect,self.black_bottom,status,True,True)

    def _recover_opening_history(self, feat, max_plies=2):
        frontier=[(self.board, ())]
        exact=[]
        for _depth in range(max_plies):
            following=[]
            for board,line in frontier:
                for move in board.legal_moves:
                    candidate=board.copy(stack=True)
                    candidate.push(move)
                    moves=line+(move,)
                    following.append((candidate,moves))
                    if not self._screen_conflicts(feat,candidate):
                        cost=self._cost(feat,color_map(candidate,self.black_bottom))
                        exact.append((cost,candidate,moves))
            frontier=following
        if not exact:
            return False
        exact.sort(key=lambda item:item[0])
        if len(exact)>1 and exact[1][0]-exact[0][0]<2.5:
            return False
        _cost,candidate,moves=exact[0]
        self.board=candidate
        self.last_verified_fen=candidate.fen()
        self.last_confirmed_move=moves[-1].uci()
        return True

    @staticmethod
    def _signature(img, rect):
        """Background-normalized piece images, robust to board theme and highlights.

        Pixels are sampled relative to the local square background, so a new
        checkerboard highlight produces much less difference than a moved piece.
        """
        x,y,size=rect
        p=img.load()
        cell=size/8
        out=[]
        for r in range(8):
            for c in range(8):
                bg=[]
                for dx,dy in ((.10,.10),(.16,.10),(.10,.16),(.16,.16)):
                    bg.append(p[int(x+(c+dx)*cell),int(y+(r+dy)*cell)][:3])
                base=median_rgb(bg)
                pixels=[]
                for v in range(7):
                    for u in range(7):
                        px=p[int(x+(c+.20+.10*u)*cell),int(y+(r+.20+.10*v)*cell)][:3]
                        pixels.extend((int(px[k])-base[k]) for k in range(3))
                out.append(tuple(pixels))
        return out

    @staticmethod
    def _diff(a,b):
        return [sum(abs(u-v) for u,v in zip(v1,v2))/(len(v1) or 1)
                for v1,v2 in zip(a,b)]

    def _affected(self, move, board=None):
        """Square indices that visibly change after a legal move."""
        def idx(s):
            f=chess.square_file(s); rank=chess.square_rank(s)
            return (rank if self.black_bottom else 7-rank)*8 + (7-f if self.black_bottom else f)
        if board is None:board=self.board
        result={idx(move.from_square),idx(move.to_square)}
        if board.is_castling(move):
            f=chess.square_file(move.to_square)
            rank=chess.square_rank(move.from_square)
            home=chess.square(7 if f==6 else 0,rank)
            dest=chess.square(5 if f==6 else 3,rank)
            result.update((idx(home),idx(dest)))
        if board.is_en_passant(move):
            result.add(idx(move.to_square+(-8 if board.turn==chess.WHITE else 8)))
        return result

    def _rank_one_move(self, feat, delta):
        """Find a move supported by changed squares AND plausible occupancy."""
        cost_now=self._cost(feat,color_map(self.board,self.black_bottom))
        ranked=[]
        for move in self.board.legal_moves:
            cells=self._affected(move)
            if not cells: continue
            # A moved piece normally affects its source and destination.
            visible=sorted((delta[i] for i in cells),reverse=True)
            if len(visible)<2 or visible[1]<7: continue
            unwanted=sum(max(0.,v-7) for i,v in enumerate(delta) if i not in cells)
            nxt=self.board.copy(stack=False); nxt.push(move)
            cost=self._cost(feat,color_map(nxt,self.black_bottom))
            evidence=sum(delta[i] for i in cells)-unwanted*1.30
            improvement=cost_now-cost
            score=evidence+.15*improvement
            ranked.append((score,move,cost,improvement))
        ranked.sort(key=lambda z:z[0],reverse=True)
        return ranked

    def _rank_two_moves(self, feat, delta, cost_now):
        """Recover one missed player+bot exchange between screen captures.

        A strict margin and occupancy check avoid inventing two moves from
        animation or highlights. This is intentionally limited to two plies.
        """
        if sum(v>9 for v in delta)<3:
            return []
        scored=[]
        for first in self.board.legal_moves:
            cells1=self._affected(first)
            if sum(delta[i] for i in cells1)<16:continue
            once=self.board.copy(stack=False);once.push(first)
            for second in once.legal_moves:
                cells=cells1|self._affected(second,once)
                if sum(v>9 for i,v in enumerate(delta) if i in cells)<3:continue
                if sum(delta[i] for i in cells)<32:continue
                unwanted=sum(max(0.,v-7) for i,v in enumerate(delta) if i not in cells)
                twice=once.copy(stack=False);twice.push(second)
                cost=self._cost(feat,color_map(twice,self.black_bottom))
                improvement=cost_now-cost
                if improvement<4:continue
                score=sum(delta[i] for i in cells)-1.4*unwanted+.15*improvement
                scored.append((score,(first,second),cost,improvement))
        scored.sort(key=lambda z:z[0],reverse=True)
        return scored

    def _opening_orientation(self, feat, piece_map):
        if not initial_setup(feat):
            return None
        initial=chess.Board()
        if piece_map is not None and self.full_board_known_squares>=56:
            for orientation in (False,True):
                if self._full_board_score(initial,piece_map,orientation)[0]==0:
                    return orientation
            return None
        return self.black_bottom if not self._screen_conflicts(feat,initial) else None

    def _piece_map_legality(self, piece_map):
        """Tri-state check: an incomplete map is UNKNOWN, never ILLEGAL."""
        if piece_map is None or any(value is None for value in piece_map):
            return PIECE_MAP_UNKNOWN
        original=self.black_bottom
        try:
            for turn in (chess.WHITE,chess.BLACK):
                if self._board_from_piece_map(piece_map,turn) is not None:
                    return PIECE_MAP_LEGAL
        finally:
            self.black_bottom=original
        return PIECE_MAP_ILLEGAL

    def _piece_map_is_legal_placement(self, piece_map):
        return self._piece_map_legality(piece_map)==PIECE_MAP_LEGAL

    def _update_piece_map_legality(self, feat, full_score):
        legality=self._piece_map_legality(self.latest_piece_map)
        self.piece_map_legality=legality
        if legality!=PIECE_MAP_ILLEGAL:
            self.illegal_board_frames=0
            return False
        # An impossible placement can only come from misclassified squares, so
        # it is never used as full-board evidence for move recovery.
        self.latest_piece_map=None
        self.full_board_known_squares=0
        if self.consecutive_stable_frames<2:
            # Animation or a changed frame: wait for a repeated frame.
            self.illegal_board_frames=0
            return False
        if full_score<=12 or not self._screen_conflicts(feat,self.board):
            # Occupancy still agrees with the verified FEN: the piece-type
            # classifier is wrong, not the tracked position.
            self.illegal_board_frames=0
            return False
        self.illegal_board_frames+=1
        return self.illegal_board_frames>=INVALID_BOARD_STABLE_FRAMES

    def _observe_finished(self, feat, signature, rect, piece_map):
        orientation=self._opening_orientation(feat,piece_map)
        if orientation is not None:
            self.opening_confirmations+=1
            if self.opening_confirmations>=2:
                self.black_bottom=orientation
                if self._init_board(feat,rect,signature):
                    self.reference_signature=signature
                    self.last_observed_signature=signature
                    self.consecutive_stable_frames=1
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'new_game',True,True)
            self._set_state(WAITING_NEW_GAME,'confirming_new_game')
            return Snapshot(self.final_verified_fen,rect,self.black_bottom,
                            'confirming_new_game',False,False)
        self.opening_confirmations=0
        self.ui_obstructed=False
        status='waiting_new_game'
        self._set_state(WAITING_NEW_GAME,status)
        return Snapshot(self.final_verified_fen,rect,self.black_bottom,
                        status,False,False)

    def _verify_after_obstruction(self, feat, signature, rect):
        self.ui_obstructed=False
        self.obstruction_reason=''
        self._set_state(VERIFYING_POSITION,'fresh_board_visible')
        if self.consecutive_stable_frames<2:
            self.detection_outcome='FRAME_UNSTABLE'
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'verifying_position_after_obstruction',False,False)
        full_known=(self.latest_piece_map is not None and
                    self.full_board_known_squares>=48)
        if full_known and self._full_board_score(self.board)[0]==0:
            self.reference_signature=signature
            self._clear_confirmation()
            self.recovery_window_frames=0
            self.recovery_paused_signature=None
            self.sync_failure_reason=''
            self.detection_outcome='BOARD_VISIBLE'
            self._set_state(TRACKING,'last_verified_position_visible')
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            'tracking_recovered',False,True)
        occupancy=self._screen_occupancy(feat)
        occupancy_known=sum(value is not None for value in occupancy)
        if (not full_known and occupancy_known>=48 and
                not self._screen_conflicts(feat,self.board)):
            self.reference_signature=signature
            self._clear_confirmation()
            self.detection_outcome='BOARD_VISIBLE'
            self._set_state(TRACKING,'last_verified_occupancy_visible')
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            'tracking_recovered',False,True)
        self.detection_outcome='POSITION_MISMATCH'
        self._set_state(RECOVERING,'visible_position_differs_from_verified_fen')
        moves=self._find_full_board_recovery(max_plies=4) if full_known else None
        recovery=self._confirm_full_board_recovery(moves,signature)
        if recovery is not None:
            status,confirmed=recovery
            if confirmed:
                self.detection_outcome='BOARD_VISIBLE'
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            status,confirmed,confirmed)
        reason=(self.sync_failure_reason or
                'insufficient_unique_position_evidence')
        self.sync_failure_reason=reason
        return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                        'position_mismatch_recovering',False,False)

    def force_resync(self):
        """User-requested manual resync from the overlay button."""
        self._clear_confirmation()
        self._reset_absolute_resync()
        self.recovery_paused_signature=None
        self.recovery_window_frames=0
        self.out_of_sync=0
        self.sync_failure_reason=''
        self.force_absolute_resync=True

    def observe(self, img, frame_timestamp=0):
        """Track one frame; fall back to reading the whole board when stuck."""
        self.latest_frame=None
        self.latest_signature=None
        snap=self._observe_frame(img,frame_timestamp)
        if self.force_absolute_resync:
            if (self.board is not None and not self.game_over_detected and
                    self.latest_features is not None and self.latest_signature is not None and
                    len(self.piece_templates)==12):
                # Give user-triggered resync immediate priority on the next stable frame.
                self.force_absolute_resync=False
                self.consecutive_stable_frames=max(2,self.consecutive_stable_frames)
                self.absolute_confirmations=1
                piece_map=self._relaxed_piece_map(self.latest_features,self.latest_signature)
                board,_src=(None,'') if piece_map is None else self._absolute_board(piece_map)
                if board is not None:
                    self.absolute_pending_fen=board.fen()
                resynced=self._try_absolute_resync(snap.rect)
                if resynced is not None:
                    return resynced
            elif snap.trusted:
                self.force_absolute_resync=False
        if snap.trusted:
            self._reset_absolute_resync()
            return snap
        if snap.status not in STUCK_STATUSES:
            # Move confirmation often alternates with a stuck status when the
            # same wrong candidate is retried every other frame. Keep the
            # pending full-board reading so the two cannot cancel each other.
            if not snap.status.startswith('confirming_'):
                self._reset_absolute_resync()
            return snap
        resynced=self._try_absolute_resync(snap.rect)
        return resynced or snap

    def _reset_absolute_resync(self):
        self.absolute_pending_fen=None
        self.absolute_confirmations=0

    def _best_symbol_matching(self, visual, candidates):
        return min(
            (self._symbol_distance(visual,symbol),symbol)
            for symbol in candidates if symbol in self.piece_templates)[1]

    def _repair_piece_map(self, piece_map, signature):
        """Fix impossible classifier glitches (back-rank pawns, missing/extra kings)."""
        if piece_map is None or len(self.piece_templates)!=12:
            return piece_map
        repaired=list(piece_map)
        # Pawns cannot stand on rank 1 or rank 8.
        for index,symbol in enumerate(repaired):
            if symbol in ('P','p'):
                rank=chess.square_rank(sq_for_index(index,self.black_bottom))
                if rank in (0,7):
                    pool='NBRQ' if symbol=='P' else 'nbrq'
                    repaired[index]=self._best_symbol_matching(signature[index],pool)
        # Enforce exactly one king per side using closest king template distance.
        for king,non_king in (('K','PNBRQ'),('k','pnbrq')):
            kings=[i for i,s in enumerate(repaired) if s==king]
            if len(kings)==0:
                same_color=[i for i,s in enumerate(repaired)
                            if s not in (None,'.') and s.isupper()==king.isupper()]
                if not same_color:
                    return None
                best_idx=min(
                    same_color,
                    key=lambda i: self._symbol_distance(signature[i],king))
                repaired[best_idx]=king
            elif len(kings)>1:
                keep=min(
                    kings,
                    key=lambda i: self._symbol_distance(signature[i],king))
                for idx in kings:
                    if idx==keep:
                        continue
                    rank=chess.square_rank(sq_for_index(idx,self.black_bottom))
                    pool=non_king.replace('P','').replace('p','') if rank in (0,7) else non_king
                    repaired[idx]=self._best_symbol_matching(signature[idx],pool)
        return repaired

    def _relaxed_piece_map(self, feat, signature, max_unknown=20):
        """Full piece map where uncertain squares are resolved by nearest template.

        Squares the strict classifier could not decide (highlighted squares,
        pieces on opposite tile colors, animation remnants) are filled using
        the closest learned sprite, with the last tracked position as a tie-breaker.
        """
        strict=self._classify_full_board(feat,signature)
        if strict is None:
            return None
        unknown=[index for index,value in enumerate(strict) if value is None]
        if len(unknown)>max_unknown:
            return None
        occupancy=self._screen_occupancy(feat)
        result=list(strict)
        for index in unknown:
            if occupancy[index]==0:
                result[index]='.'
                continue
            visual=signature[index]
            empty_distance=sum(abs(value) for value in visual)/(len(visual) or 1)
            best_distance,best_symbol=min(
                (self._symbol_distance(visual,symbol),symbol)
                for symbol in self.piece_templates)
            if occupancy[index] is None and empty_distance<best_distance:
                result[index]='.'
                continue
            hint=(self.board.piece_at(sq_for_index(index,self.black_bottom))
                  if self.board is not None else None)
            if hint is not None:
                hint_distance=self._symbol_distance(visual,hint.symbol())
                if hint_distance<=best_distance*1.25+2.:
                    result[index]=hint.symbol()
                    continue
            result[index]=best_symbol
        return self._repair_piece_map(result,signature)

    def _turn_from_highlights(self, piece_map):
        """Side to move from Chess.com's last-move highlight, if unambiguous."""
        if self.latest_frame is None or self.rect is None:
            return None
        highlighted=last_move_highlights(self.latest_frame,self.rect)
        if len(highlighted)!=2:
            return None
        occupied=[index for index in highlighted
                  if piece_map[index] not in (None,'.')]
        if len(occupied)!=1:
            return None
        mover_is_white=piece_map[occupied[0]].isupper()
        return chess.BLACK if mover_is_white else chess.WHITE

    def _absolute_board(self, piece_map):
        candidates={}
        for turn in (chess.WHITE,chess.BLACK):
            board=self._board_from_piece_map(piece_map,turn)
            if board is not None:
                candidates[turn]=board
        if not candidates:
            return None,''
        highlight_turn=self._turn_from_highlights(piece_map)
        if highlight_turn in candidates:
            turn,source=highlight_turn,'highlight'
        elif len(candidates)==1:
            turn,source=next(iter(candidates)),'check'
        else:
            # In Play Bots the bot answers almost instantly, so a stable board
            # is nearly always waiting for the bottom player.
            turn=chess.BLACK if self.black_bottom else chess.WHITE
            source='player_turn'
        board=candidates[turn]
        if self.board is not None:
            board.castling_rights=self.board.castling_rights
            board.castling_rights=board.clean_castling_rights()
            board.fullmove_number=max(1,self.board.fullmove_number)
            if not board.is_valid():
                board.castling_rights=chess.BB_EMPTY
        return board,source

    def _try_absolute_resync(self, rect):
        """Rebuild the position from the full screen when move tracking is lost."""
        if (self.board is None or self.game_over_detected or
                self.consecutive_stable_frames<2 or
                self.latest_features is None or self.latest_signature is None or
                len(self.piece_templates)!=12):
            self._reset_absolute_resync()
            return None
        piece_map=self._relaxed_piece_map(self.latest_features,self.latest_signature)
        board,source=(None,'') if piece_map is None else self._absolute_board(piece_map)
        if (board is None or
                len(self._screen_conflicts(self.latest_features,board,False))>2):
            self._reset_absolute_resync()
            return None
        key=board.fen()
        if key==self.absolute_pending_fen:
            self.absolute_confirmations+=1
        else:
            self.absolute_pending_fen=key
            self.absolute_confirmations=1
        if self.absolute_confirmations<2:
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'confirming_absolute_position',False,False)
        self.board=board
        self.latest_piece_map=piece_map
        _score,self.full_board_mismatch_squares=self._full_board_score(board)
        self.last_verified_fen=board.fen()
        self.last_confirmed_move=''
        self.reference_signature=self.latest_signature
        self._clear_confirmation();self.out_of_sync=0
        self.recovery_window_frames=0
        self.recovery_paused_signature=None
        self.sync_failure_reason=''
        self.ui_obstructed=False
        residual=set(self._screen_conflicts(self.latest_features,board,False))
        self.noisy_squares=residual if len(residual)<=2 else set()
        self.detection_outcome='BOARD_VISIBLE'
        self.absolute_resync_count+=1
        self._reset_absolute_resync()
        status=self._finish_if_terminal('absolute_resync_'+source)
        if not self.game_over_detected:
            self._set_state(TRACKING,'absolute_board_resync')
        return Snapshot(board.fen(),rect,self.black_bottom,status,True,True)

    def _observe_frame(self, img, frame_timestamp=0):
        self.frames+=1
        self.last_frame_timestamp=int(frame_timestamp or 0)
        self.latest_features=None
        recovering_from_obstruction=self.tracking_state in (
            UI_OBSCURED,VERIFYING_POSITION)
        if img.mode != 'RGB': img=img.convert('RGB')
        size_changed=(self.latest_image_size is not None and
                      self.latest_image_size!=img.size)
        self.latest_image_size=img.size
        if size_changed and self.board is not None:
            self.rect=None
            self.detection_outcome='FRAME_UNSTABLE'
            self.board_visibility_ratio=0.
            self.obstructed_square_count=64
            self.unknown_square_count=64
            self.board_geometry_confidence=0.
            return self._obscured_snapshot('ui_obscured_capture_resized')
        rect=self.rect
        measured_rect=None
        if rect is not None:
            partial=self._set_visibility(img,rect)
            measured_rect=rect
            if partial:
                self.detection_outcome='BOARD_PARTIALLY_OCCLUDED'
                location=self.occluder_location or 'unknown'
                return self._obscured_snapshot(
                    'ui_obscured_partial_board_'+location)
            if checker_score(img,*rect)<.70:
                rect=locate_board(img)
        if rect is None: rect=locate_board(img)
        if rect is None:
            self.detection_outcome='BOARD_NOT_FOUND'
            self.board_visibility_ratio=0.
            self.obstructed_square_count=64
            self.unknown_square_count=64
            self.board_geometry_confidence=0.
            self.occluder_location=''
            if self.board is not None:
                status=('waiting_new_game_ui_obscured' if self.game_over_detected
                        else 'ui_obscured_board_not_visible')
                return self._obscured_snapshot(status)
            self._set_state(WAITING_NEW_GAME,'board_not_found')
            return Snapshot('',(0,0,0),False,'board_not_found',False,False)
        if measured_rect!=rect:
            partial=self._set_visibility(img,rect)
            if partial:
                self.detection_outcome='BOARD_PARTIALLY_OCCLUDED'
                location=self.occluder_location or 'unknown'
                return self._obscured_snapshot(
                    'ui_obscured_partial_board_'+location)
        self.detection_outcome='BOARD_VISIBLE'
        self.obstruction_reason=''
        self.last_unobstructed_timestamp=(self.last_frame_timestamp or self.frames)
        feat=features(img,rect)
        self.latest_features=feat
        frame_signature=self._signature(img,rect)
        self.latest_frame=img
        self.latest_signature=frame_signature
        self.last_observed_board_signature=self._signature_digest(frame_signature)
        self._update_stability(frame_signature)
        if self.board is None:
            if self.bootstrap_candidates:
                return self._observe_midgame_bootstrap(feat,frame_signature,rect)
            saved_model=self.export_visual_model()
            starting_position=initial_setup(feat)
            if starting_position and self.consecutive_stable_frames<2:
                self._set_state(
                    VERIFYING_POSITION,'waiting_for_stable_starting_board')
                return Snapshot('',rect,False,
                                'confirming_tracking_initialization',False,False)
            if starting_position and self._init_board(feat,rect,frame_signature):
                self.reference_signature=frame_signature
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                'tracking_started',True,True)
            if saved_model is not None:self.import_visual_model(saved_model)
            if self._start_midgame_bootstrap(feat,frame_signature,rect):
                self._set_state(RECOVERING,'midgame_position_needs_turn_confirmation')
                return Snapshot('',rect,self.black_bottom,
                                'midgame_board_detected_waiting_for_move',False,False)
            self._set_state(WAITING_NEW_GAME,'position_not_initialized')
            return Snapshot('',rect,False,'need_start_position_or_saved_theme',False,False)

        if self.noisy_squares:
            raw=set(self._screen_conflicts(feat,self.board,False))
            self.noisy_squares.intersection_update(raw)

        new_signature=frame_signature
        self.latest_piece_map=self._classify_full_board(feat,new_signature)
        self.unknown_square_count=(64 if self.latest_piece_map is None else
                                   sum(value is None
                                       for value in self.latest_piece_map))
        _full_score,self.full_board_mismatch_squares=self._full_board_score(self.board)
        verified_invalid_board=self._update_piece_map_legality(feat,_full_score)
        opening_orientation=self._opening_orientation(feat,self.latest_piece_map)

        if self.game_over_detected:
            return self._observe_finished(
                feat,new_signature,rect,self.latest_piece_map)

        if opening_orientation is not None and self._has_move_history():
            self.opening_confirmations+=1
            if self.opening_confirmations>=2:
                self.black_bottom=opening_orientation
                if self._init_board(feat,rect,new_signature):
                    self.reference_signature=new_signature
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'new_game',True,True)
            self._set_state(RECOVERING,'confirming_new_game')
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'confirming_new_game',False,False)
        self.opening_confirmations=0

        if recovering_from_obstruction:
            if self.rect!=rect:self.rect=rect
            return self._verify_after_obstruction(
                feat,new_signature,rect)

        if verified_invalid_board:
            self.detection_outcome='POSITION_MISMATCH'
            self.sync_failure_reason='visible_piece_map_is_not_legal'
            self._set_state(RECOVERING,'visible_piece_map_is_not_legal')
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'position_mismatch_invalid_board',False,False)

        if self.rect!=rect:
            self.rect=rect
            self.reference_signature=frame_signature
            self._clear_confirmation()
            self._set_state(RECOVERING,'board_bounds_changed')
            self.ui_obstructed=False
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            'board_repositioned',False,False)

        self.ui_obstructed=False
        if (self.recovery_paused_signature is not None and
                max(self._diff(self.recovery_paused_signature,new_signature),default=0.)<2.5):
            self.detection_outcome='POSITION_MISMATCH'
            self._set_state(RECOVERING,'same_unresolved_position')
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'recovery_unresolved',False,False)
        if self.recovery_paused_signature is not None:
            self.recovery_paused_signature=None
            self.recovery_window_frames=0

        delta=self._diff(self.reference_signature,new_signature)
        peaks=sorted(delta,reverse=True)
        peak2=peaks[1]
        baseline=self._cost(feat,color_map(self.board,self.black_bottom))

        if peak2<7.0:
            if self._screen_conflicts(feat,self.board):
                moves=self._find_full_board_recovery()
                recovery=self._confirm_full_board_recovery(moves,new_signature)
                if recovery is not None:
                    status,confirmed=recovery
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    status,confirmed,confirmed)
                undo_plies=self._find_undo_recovery(feat)
                undo_recovery=self._confirm_undo_recovery(undo_plies,new_signature,feat)
                if undo_recovery is not None:
                    status,confirmed=undo_recovery
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    status,confirmed,confirmed)
                self._clear_confirmation()
                self.out_of_sync+=1
                self.recovery_window_frames+=1
                self.detection_outcome='POSITION_MISMATCH'
                self._set_state(RECOVERING,'stable_board_mismatch')
                self.sync_failure_reason=(self.sync_failure_reason or
                                          'stable_board_mismatch')
                if self.recovery_window_frames>=8:
                    self.recovery_paused_signature=new_signature
                    return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                                    'recovery_unresolved',False,False)
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                'visual_position_mismatch',False,False)
            self._clear_confirmation()
            self.out_of_sync=0
            self.recovery_window_frames=0
            self.recovery_paused_signature=None
            self.sync_failure_reason=''
            self.detection_outcome='BOARD_VISIBLE'
            self._set_state(TRACKING,'verified_board_stable')
            return Snapshot(self.board.fen(),rect,self.black_bottom,'tracking',False,True)

        if isinstance(self.pending,str) and self.pending.startswith('full|'):
            moves=self._find_full_board_recovery()
            recovery=self._confirm_full_board_recovery(moves,new_signature)
            if recovery is not None:
                status,confirmed=recovery
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                status,confirmed,confirmed)

        if isinstance(self.pending,str) and self.pending.startswith('undo|'):
            undo_plies=self._find_undo_recovery(feat)
            undo_recovery=self._confirm_undo_recovery(undo_plies,new_signature,feat)
            if undo_recovery is not None:
                status,confirmed=undo_recovery
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                status,confirmed,confirmed)

        ranked=self._rank_one_move(feat,delta)
        winner=ranked[0] if ranked else None
        runner_up=ranked[1][0] if len(ranked)>1 else -1e6
        enough=(winner is not None and winner[0]>16
                and winner[0]-runner_up>3.0
                and winner[3]>-16)
        if enough:
            uci=winner[1].uci()
            confirmation=self._confirm_key(uci)
            if confirmation<0:
                return self._recover_confirmation_timeout(
                    feat,new_signature,rect,'move_confirmation_timeout')
            if confirmation>=2:
                candidate=self.board.copy(stack=False)
                candidate.push(winner[1])
                if not self._candidate_visual_ok(
                        feat,candidate,self._affected(winner[1])):
                    moves=self._find_full_board_recovery()
                    recovery=self._confirm_full_board_recovery(moves,new_signature)
                    if recovery is not None:
                        status,confirmed=recovery
                        return Snapshot(self.board.fen(),rect,self.black_bottom,
                                        status,confirmed,confirmed)
                    self._clear_confirmation()
                    self.detection_outcome='POSITION_MISMATCH'
                    self.confirmation_failure_reason='candidate_occupancy_mismatch'
                    self._set_state(RECOVERING,'candidate_occupancy_mismatch')
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'candidate_occupancy_mismatch',False,False)
                affected_move=self._affected(winner[1])
                self.board.push(winner[1])
                self._adapt_piece_templates(new_signature,affected_move)
                _score,self.full_board_mismatch_squares=self._full_board_score(self.board)
                self.last_verified_fen=self.board.fen()
                self.last_confirmed_move=uci
                self.sync_failure_reason=''
                self.reference_signature=new_signature
                self._clear_confirmation();self.out_of_sync=0
                self.recovery_window_frames=0
                status=self._finish_if_terminal('move_'+uci)
                return Snapshot(self.board.fen(),rect,self.black_bottom,status,True,True)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'confirming_move',False,False)

        full_board_authoritative=(self.latest_piece_map is not None and
                                  self.full_board_known_squares>=48)
        if full_board_authoritative:
            moves=self._find_full_board_recovery(max_plies=2)
            recovery=self._confirm_full_board_recovery(moves,new_signature)
            if recovery is not None:
                status,confirmed=recovery
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                status,confirmed,confirmed)
            if self.two_move_candidates_count>1:
                self._clear_confirmation()
                self.detection_outcome='POSITION_MISMATCH'
                self._set_state(RECOVERING,'ambiguous_two_move_candidates')
                self.sync_failure_reason='ambiguous_two_move_candidates'
                self.confirmation_failure_reason='ambiguous_two_move_candidates'
                return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                                'ambiguous_two_move_candidates',False,False)

        pairs=self._rank_two_moves(feat,delta,baseline)
        matching=[]
        for item in pairs:
            first,second=item[1]
            once=self.board.copy(stack=False);once.push(first)
            twice=once.copy(stack=False);twice.push(second)
            if not self._screen_conflicts(feat,twice,False):
                matching.append(item)
        self.two_move_candidates_count=len(matching)
        pair=matching[0] if len(matching)==1 else None
        if pair is not None and pair[0]>36:
            first,second=pair[1]
            candidate=first.uci()+"|"+second.uci()
            confirmation=self._confirm_key(candidate)
            if confirmation<0:
                return self._recover_confirmation_timeout(
                    feat,new_signature,rect,'two_move_confirmation_timeout')
            if confirmation>=2:
                once=self.board.copy(stack=False);once.push(first)
                candidate=once.copy(stack=False);candidate.push(second)
                affected=self._affected(first)|self._affected(second,once)
                if not self._candidate_visual_ok(feat,candidate,affected):
                    moves=self._find_full_board_recovery()
                    recovery=self._confirm_full_board_recovery(moves,new_signature)
                    if recovery is not None:
                        status,confirmed=recovery
                        return Snapshot(self.board.fen(),rect,self.black_bottom,
                                        status,confirmed,confirmed)
                    self._clear_confirmation()
                    self.detection_outcome='POSITION_MISMATCH'
                    self.confirmation_failure_reason='candidate_occupancy_mismatch'
                    self._set_state(RECOVERING,'candidate_occupancy_mismatch')
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'candidate_occupancy_mismatch',False,False)
                self.board.push(first);self.board.push(second)
                self._adapt_piece_templates(new_signature,affected)
                _score,self.full_board_mismatch_squares=self._full_board_score(self.board)
                self.last_verified_fen=self.board.fen()
                self.last_confirmed_move=second.uci()
                self.missing_move_count += 1
                self.sync_failure_reason=''
                self.reference_signature=new_signature
                self._clear_confirmation();self.out_of_sync=0
                self.recovery_window_frames=0
                status=self._finish_if_terminal(
                    'moves_'+first.uci()+'_'+second.uci())
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                status,True,True)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'confirming_two_moves',False,False)

        moves=self._find_full_board_recovery()
        recovery=self._confirm_full_board_recovery(moves,new_signature)
        if recovery is not None:
            status,confirmed=recovery
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            status,confirmed,confirmed)
        undo_plies=self._find_undo_recovery(feat)
        undo_recovery=self._confirm_undo_recovery(undo_plies,new_signature,feat)
        if undo_recovery is not None:
            status,confirmed=undo_recovery
            return Snapshot(self.board.fen(),rect,self.black_bottom,
                            status,confirmed,confirmed)
        self._clear_confirmation()
        self.out_of_sync+=1
        self.recovery_attempt_count += 1
        self.sync_failure_reason = 'incomplete_or_ambiguous_move_history'
        self.confirmation_failure_reason=self.sync_failure_reason
        self.recovery_window_frames+=1
        self.detection_outcome='POSITION_MISMATCH'
        self._set_state(RECOVERING,'incomplete_or_ambiguous_move_history')
        if self.recovery_window_frames>=8:
            self.recovery_paused_signature=new_signature
            return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                            'recovery_unresolved',False,False)
        return Snapshot(self.last_verified_fen,rect,self.black_bottom,
                        'syncing_position',False,False)


def read_image(raw: bytes):
    if len(raw)>1_600_000:
        raise ValueError('Screenshot terlalu besar')
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        if img.width>1200 or img.height>2500:
            raise ValueError('Resolusi screenshot tidak sesuai')
        return img.convert('RGB')
