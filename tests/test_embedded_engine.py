"""Regression checks for turn gating before and after board detection."""
import importlib
import json
from pathlib import Path
import sys

import chess


PYTHON_DIR = Path(__file__).resolve().parents[1] / 'app' / 'src' / 'main' / 'python'
sys.path.insert(0, str(PYTHON_DIR))
engine = importlib.import_module('embedded_engine')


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
assert explicit_white['playerColor'] == 'white'
print('PASS player color waits for trusted board orientation')
