"""Optional opponent-move prediction utilities for training and post-game review.

The baseline is intentionally small and deterministic so it can run without a
neural-network runtime. Probabilities are emitted only after validation data
has established acceptable calibration metrics.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable

import chess


@dataclass(frozen=True)
class CalibrationReport:
    brier_score: float
    ece: float
    sample_count: int
    calibrated: bool
    top1_accuracy: float = 0.0
    top3_accuracy: float = 0.0
    top5_accuracy: float = 0.0


class MoveFrequencyModel:
    def __init__(self, min_samples: int = 20, max_ece: float = 0.10, max_brier: float = 0.25):
        self.counts = defaultdict(Counter)
        self.total = Counter()
        self.min_samples = min_samples
        self.max_ece = max_ece
        self.max_brier = max_brier
        self.report = None

    @staticmethod
    def key(board: chess.Board) -> str:
        return board.board_fen() + " " + ("w" if board.turn else "b")

    def fit(self, games: Iterable[Iterable[str]]) -> None:
        for game in games:
            board = chess.Board()
            for uci in game:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    raise ValueError("illegal move in training PGN sequence: " + uci)
                key = self.key(board)
                self.counts[key][uci] += 1
                self.total[key] += 1
                board.push(move)

    def predict(self, board: chess.Board, top_k: int = 5) -> list[dict]:
        legal = list(board.legal_moves)
        if not legal:
            return []
        counts = self.counts.get(self.key(board), Counter())
        masked = [(move, counts.get(move.uci(), 0)) for move in legal]
        denominator = sum(value for _, value in masked)
        if denominator == 0:
            probability = 1.0 / len(masked)
            ranked = [(move, probability) for move, _ in masked]
        else:
            ranked = [(move, value / denominator) for move, value in masked]
            ranked.sort(key=lambda item: (-item[1], item[0].uci()))
        return [
            {"uci": move.uci(), "san": board.san(move), "probability": probability}
            for move, probability in ranked[:top_k]
        ]

    def evaluate(self, games: Iterable[Iterable[str]], bins: int = 10) -> CalibrationReport:
        brier_total = 0.0
        samples = 0
        top1 = top3 = top5 = 0
        calibration = [[] for _ in range(bins)]
        for game in games:
            board = chess.Board()
            for uci in game:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    raise ValueError("illegal move in evaluation sequence: " + uci)
                predictions = self.predict(board, top_k=board.legal_moves.count())
                ranked = [item["uci"] for item in predictions]
                probability = next((item["probability"] for item in predictions if item["uci"] == uci), 0.0)
                brier_total += (probability - 1.0) ** 2 + sum(
                    item["probability"] ** 2 for item in predictions if item["uci"] != uci
                )
                samples += 1
                top1 += int(uci in ranked[:1])
                top3 += int(uci in ranked[:3])
                top5 += int(uci in ranked[:5])
                bucket = min(bins - 1, int(predictions[0]["probability"] * bins))
                calibration[bucket].append((predictions[0]["probability"], float(uci == predictions[0]["uci"])))
                board.push(move)
        if samples == 0:
            return CalibrationReport(0.0, 0.0, 0, False)
        ece = 0.0
        for bucket in calibration:
            if not bucket:
                continue
            confidence = sum(value for value, _ in bucket) / len(bucket)
            accuracy = sum(actual for _, actual in bucket) / len(bucket)
            ece += abs(confidence - accuracy) * len(bucket) / samples
        brier = brier_total / samples
        calibrated = samples >= self.min_samples and brier <= self.max_brier and ece <= self.max_ece
        self.report = CalibrationReport(
            brier, ece, samples, calibrated,
            top1 / samples, top3 / samples, top5 / samples,
        )
        return self.report


def split_games(games: list[list[str]], train_ratio=.8, validation_ratio=.1):
    if not 0 < train_ratio < 1 or not 0 <= validation_ratio < 1 or train_ratio + validation_ratio >= 1:
        raise ValueError("invalid game split")
    end_train = int(len(games) * train_ratio)
    end_validation = end_train + int(len(games) * validation_ratio)
    return games[:end_train], games[end_train:end_validation], games[end_validation:]


def legal_probability_sum(predictions: Iterable[dict]) -> float:
    return sum(float(item["probability"]) for item in predictions)
