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

    def _init_board(self, feat, rect):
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
        self.pending=None; self.confirmations=0; self.reset_confirmations=0
        self.out_of_sync=0
        self.opening_confirmations=0
        self.reference_signature=None
        self.noisy_squares=set()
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
        before=set(self._screen_conflicts(feat,self.board,False))
        after=set(self._screen_conflicts(feat,candidate,False))
        if not after:
            self.noisy_squares.clear()
            return True
        affected=set(affected)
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

    def observe(self, img):
        self.frames+=1
        self.latest_features=None
        if img.mode != 'RGB': img=img.convert('RGB')
        if self.latest_image_size!=img.size:
            self.latest_image_size=img.size
            self.rect=None;self.board=None;self.reference_signature=None
        rect=self.rect
        if rect is not None and (checker_score(img,*rect) < .70):
            rect=None
        if rect is None: rect=locate_board(img)
        if rect is None:
            self.pending=None;self.confirmations=0
            return Snapshot('',(0,0,0),False,'board_not_found',False,False)
        feat=features(img,rect)
        self.latest_features=feat
        if self.board is None:
            if not initial_setup(feat) or not self._init_board(feat,rect):
                return Snapshot('',rect,False,'need_start_position',False,False)
            self.reference_signature=self._signature(img,rect)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'tracking_started',True,True)

        if self.noisy_squares:
            raw=set(self._screen_conflicts(feat,self.board,False))
            self.noisy_squares.intersection_update(raw)

        if self.rect!=rect:
            # Board movement or reflow: coordinates are not trustworthy until
            # the position is captured again. Relearn the visual reference.
            self.rect=rect
            self.reference_signature=self._signature(img,rect)
            self.pending=None;self.confirmations=0
            return Snapshot(self.board.fen(),rect,self.black_bottom,'board_repositioned',False,False)

        new_signature=self._signature(img,rect)
        delta=self._diff(self.reference_signature,new_signature)
        peaks=sorted(delta,reverse=True)
        peak2=peaks[1]
        baseline=self._cost(feat,color_map(self.board,self.black_bottom))

        opening_detected = initial_setup(feat)
        if opening_detected and self._has_move_history():
            initial_board=chess.Board()
            initial_cost=self._cost(feat,color_map(initial_board,self.black_bottom))
            initial_matches=not self._screen_conflicts(feat,initial_board)
            current_conflicts=bool(self._screen_conflicts(feat,self.board))
            if initial_matches and current_conflicts and initial_cost + 2 < baseline:
                self.opening_confirmations += 1
            else:
                self.opening_confirmations = 0
            if self.opening_confirmations >= 2:
                self.board = None
                self.pending = None
                self.confirmations = 0
                self.out_of_sync = 0
                self.reset_confirmations = 0
                self.reference_signature = None
                if self._init_board(feat, rect):
                    self.reference_signature = new_signature
                    return Snapshot(self.board.fen(), rect, self.black_bottom, 'new_game', True, True)
        else:
            self.opening_confirmations = 0
            self.reset_confirmations = 0

        # No changed pieces: analyze current *confirmed* position. Do not
        # mistake benign flicker/coordinate text for an opponent move.
        if peak2<7.0:
            self.pending=None;self.confirmations=0
            if self._screen_conflicts(feat,self.board):
                self.out_of_sync+=1
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                'visual_position_mismatch',False,False)
            self.out_of_sync=0
            return Snapshot(self.board.fen(),rect,self.black_bottom,'tracking',False,True)

        ranked=self._rank_one_move(feat,delta)
        winner=ranked[0] if ranked else None
        runner_up=ranked[1][0] if len(ranked)>1 else -1e6
        enough=(winner is not None and winner[0]>16
                and winner[0]-runner_up>3.0
                and winner[3]>-16)
        if enough:
            uci=winner[1].uci()
            if uci==self.pending:self.confirmations+=1
            else:self.pending=uci;self.confirmations=1
            if self.confirmations>=2:
                candidate=self.board.copy(stack=False)
                candidate.push(winner[1])
                if not self._candidate_visual_ok(
                        feat,candidate,self._affected(winner[1])):
                    self.pending=None;self.confirmations=0
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'candidate_occupancy_mismatch',False,False)
                self.board.push(winner[1])
                self.last_verified_fen=self.board.fen()
                self.last_confirmed_move=uci
                self.sync_failure_reason=''
                self.reference_signature=new_signature
                self.pending=None;self.confirmations=0;self.out_of_sync=0
                return Snapshot(self.board.fen(),rect,self.black_bottom,'move_'+uci,True,True)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'confirming_move',False,False)

        # The opponent may respond between two scans. Only accept a missed
        # two-ply exchange if several changed squares match one unique pair.
        pairs=self._rank_two_moves(feat,delta,baseline)
        pair=pairs[0] if pairs else None
        pair_second=pairs[1][0] if len(pairs)>1 else -1e6
        if (pair is not None and pair[0]>36 and pair[0]-pair_second>6):
            first,second=pair[1]
            candidate=first.uci()+"|"+second.uci()
            if candidate==self.pending:self.confirmations+=1
            else:self.pending=candidate;self.confirmations=1
            if self.confirmations>=2:
                once=self.board.copy(stack=False);once.push(first)
                candidate=once.copy(stack=False);candidate.push(second)
                affected=self._affected(first)|self._affected(second,once)
                if not self._candidate_visual_ok(feat,candidate,affected):
                    self.pending=None;self.confirmations=0
                    return Snapshot(self.board.fen(),rect,self.black_bottom,
                                    'candidate_occupancy_mismatch',False,False)
                self.board.push(first);self.board.push(second)
                self.last_verified_fen=self.board.fen()
                self.last_confirmed_move=second.uci()
                self.missing_move_count += 1
                self.sync_failure_reason=''
                self.reference_signature=new_signature
                self.pending=None;self.confirmations=0;self.out_of_sync=0
                return Snapshot(self.board.fen(),rect,self.black_bottom,
                                'moves_'+first.uci()+'_'+second.uci(),True,True)
            return Snapshot(self.board.fen(),rect,self.black_bottom,'confirming_two_moves',False,False)

        self.pending=None;self.confirmations=0
        self.out_of_sync+=1
        self.recovery_attempt_count += 1
        self.sync_failure_reason = 'incomplete_or_ambiguous_move_history'
        self.missing_move_count += 1
        if self.out_of_sync>=3:
            # This usually means more than one ply was skipped while the app
            # was inactive. Never display engine arrows for stale FEN.
            return Snapshot(self.board.fen(),rect,self.black_bottom,'out_of_sync_restart_at_opening',False,False)
        return Snapshot(self.board.fen(),rect,self.black_bottom,'syncing_position',False,False)


def read_image(raw: bytes):
    if len(raw)>1_600_000:
        raise ValueError('Screenshot terlalu besar')
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        if img.width>1200 or img.height>2500:
            raise ValueError('Resolusi screenshot tidak sesuai')
        return img.convert('RGB')
