import importlib.util
import sys
import time
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'move_prediction', ROOT / 'app' / 'src' / 'main' / 'python' / 'move_prediction.py'
)
module = importlib.util.module_from_spec(spec)
sys.modules['move_prediction'] = module
spec.loader.exec_module(module)


def test_prediction_metrics():
    games = [
        ['e2e4', 'e7e5', 'g1f3'],
        ['e2e4', 'e7e5', 'b1c3'],
        ['d2d4', 'd7d5', 'c2c4'],
        ['d2d4', 'g8f6', 'c2c4'],
        ['c2c4', 'e7e5', 'b1c3'],
        ['g1f3', 'd7d5', 'd2d4'],
        ['b1c3', 'e7e5', 'g1f3'],
        ['e2e3', 'd7d5', 'd2d4'],
        ['c2c3', 'd7d5', 'd2d4'],
        ['f2f4', 'e7e5', 'g1f3'],
    ]
    train, validation, test = module.split_games(games, .6, .2)
    assert len(train) == 6 and len(validation) == 2 and len(test) == 2
    assert not set(map(tuple, train)) & set(map(tuple, validation))
    assert not set(map(tuple, train)) & set(map(tuple, test))
    model = module.MoveFrequencyModel()
    model.fit(train)
    board = chess.Board()
    start = time.perf_counter()
    for k in (1, 3, 5):
        predictions = model.predict(board, k)
        assert len(predictions) == k
        assert all(chess.Move.from_uci(item['uci']) in board.legal_moves for item in predictions)
    elapsed_ms = (time.perf_counter() - start) * 1000
    all_predictions = model.predict(board, board.legal_moves.count())
    assert abs(module.legal_probability_sum(all_predictions) - 1.0) < 1e-9
    unseen = model.predict(chess.Board('8/8/8/8/8/8/8/K6k w - - 0 1'), 5)
    assert unseen and abs(module.legal_probability_sum(unseen) - 1.0) < 1e-9
    assert model.predict(chess.Board('8/8/8/8/8/8/8/8 w - - 0 1'), 5) == []
    report = model.evaluate(test)
    assert report.sample_count > 0
    assert 0 <= report.brier_score <= 2 and 0 <= report.ece <= 1
    print('PREDICTION PASS', report, 'latency_ms=', round(elapsed_ms, 3))


def test_invalid_data():
    model = module.MoveFrequencyModel()
    try:
        model.fit([['e2e5']])
    except ValueError:
        pass
    else:
        raise AssertionError('illegal training move accepted')
    try:
        chess.Board('invalid fen')
    except ValueError:
        pass
    else:
        raise AssertionError('invalid FEN accepted')


test_prediction_metrics()
test_invalid_data()
print('PHASE2 ML TESTS PASS')
