"""Regression checks for turn gating before and after board detection."""
import importlib
import json
from pathlib import Path
import sys

import chess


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
        self.latest_features = None
        self.last_verified_fen = ''
        self.last_confirmed_move = ''
        self.missing_move_count = 0
        self.recovery_attempt_count = 0
        self.sync_failure_reason = ''
        self.noisy_squares = set()
        self.snapshot = FakeSnapshot()

    def observe(self, _image):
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
