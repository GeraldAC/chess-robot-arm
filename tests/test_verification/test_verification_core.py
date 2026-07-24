"""Tests de chess_verification.verification_core. Ver M9_SPEC.md §8.1."""

from unittest.mock import patch

import pytest

from chess_brain.brain_types import VisionInput
from chess_verification.verification_core import diff_matrices, verify_move
from chess_verification.verification_types import (
    PhysicalStateMismatchError,
    SquareMismatch,
    VerificationCaptureError,
    VerificationConfig,
    VerificationStatus,
)
from chess_vision.vision_types import BoardNotFoundError, LowConfidenceDetectionError

from .fixtures.fake_pipeline import FakeVisionSequence

STANDARD_START = [
    ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
    ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
    [None, None, None, None, None, None, None, None],
    [None, None, None, None, None, None, None, None],
    [None, None, None, None, None, None, None, None],
    [None, None, None, None, None, None, None, None],
    ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
    ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"],
]


def _mutate(matrix, row, col, value):
    new = [r[:] for r in matrix]
    new[row][col] = value
    return new


def _make_vision_input(matrix, side_to_move="b"):
    return VisionInput(board_matrix=matrix, side_to_move=side_to_move)


def _dummy_frame_provider():
    return object()  # process_frame está mockeado; el frame real no se usa


class TestDiffMatrices:
    def test_no_mismatches(self):
        assert diff_matrices(STANDARD_START, STANDARD_START) == []

    def test_multiple_mismatches(self):
        actual = _mutate(STANDARD_START, 4, 4, "wP")  # e4 con un peón blanco de más
        actual = _mutate(actual, 6, 4, None)  # e2 vacía (el peón "se movió")
        mismatches = diff_matrices(STANDARD_START, actual)
        assert SquareMismatch(square="e4", expected=None, actual="wP") in mismatches
        assert SquareMismatch(square="e2", expected="wP", actual=None) in mismatches
        assert len(mismatches) == 2

    def test_empty_expected_vs_piece_actual(self):
        actual = _mutate(STANDARD_START, 3, 3, "bQ")  # d5 con una dama negra inesperada
        mismatches = diff_matrices(STANDARD_START, actual)
        assert mismatches == [SquareMismatch(square="d5", expected=None, actual="bQ")]


class TestVerifyMove:
    def test_match_on_first_attempt(self):
        vision_input = _make_vision_input(STANDARD_START)
        fake = FakeVisionSequence([vision_input])
        with patch("chess_verification.verification_core.process_frame", fake):
            result = verify_move(
                expected_matrix=STANDARD_START,
                frame_provider=_dummy_frame_provider,
                piece_model=None,
                orientation="identity",
                side_to_move="b",
                config=VerificationConfig(),
            )
        assert result.status == VerificationStatus.MATCH
        assert result.capture_attempts == 1
        assert result.mismatch_attempts == 0
        assert result.mismatches == []

    def test_transient_capture_failure_then_success(self):
        vision_input = _make_vision_input(STANDARD_START)
        fake = FakeVisionSequence(
            [
                BoardNotFoundError("sin tablero"),
                LowConfidenceDetectionError([(0, 0)]),
                vision_input,
            ]
        )
        with (
            patch("chess_verification.verification_core.process_frame", fake),
            patch("chess_verification.verification_core.time.sleep"),
        ):
            result = verify_move(
                expected_matrix=STANDARD_START,
                frame_provider=_dummy_frame_provider,
                piece_model=None,
                orientation="identity",
                side_to_move="b",
                config=VerificationConfig(max_capture_retries=3),
            )
        assert result.status == VerificationStatus.MATCH
        assert result.capture_attempts == 3
        assert fake.call_count == 3

    def test_persistent_capture_failure_raises(self):
        fake = FakeVisionSequence(
            [
                BoardNotFoundError("sin tablero"),
                BoardNotFoundError("sin tablero"),
                BoardNotFoundError("sin tablero"),
            ]
        )
        with (  # noqa: SIM117
            patch("chess_verification.verification_core.process_frame", fake),
            patch("chess_verification.verification_core.time.sleep"),
        ):
            with pytest.raises(VerificationCaptureError):
                verify_move(
                    expected_matrix=STANDARD_START,
                    frame_provider=_dummy_frame_provider,
                    piece_model=None,
                    orientation="identity",
                    side_to_move="b",
                    config=VerificationConfig(max_capture_retries=3),
                )
        assert fake.call_count == 3

    def test_transient_mismatch_then_match(self):
        wrong = _mutate(STANDARD_START, 4, 4, "wP")
        fake = FakeVisionSequence(
            [
                _make_vision_input(wrong),
                _make_vision_input(STANDARD_START),
            ]
        )
        with (
            patch("chess_verification.verification_core.process_frame", fake),
            patch("chess_verification.verification_core.time.sleep"),
        ):
            result = verify_move(
                expected_matrix=STANDARD_START,
                frame_provider=_dummy_frame_provider,
                piece_model=None,
                orientation="identity",
                side_to_move="b",
                config=VerificationConfig(max_mismatch_retries=1),
            )
        assert result.status == VerificationStatus.MATCH
        assert result.mismatch_attempts == 1
        assert result.capture_attempts == 2

    def test_persistent_mismatch_raises_with_details(self):
        wrong = _mutate(STANDARD_START, 4, 4, "wP")
        fake = FakeVisionSequence(
            [
                _make_vision_input(wrong),
                _make_vision_input(wrong),
            ]
        )
        with (  # noqa: SIM117
            patch("chess_verification.verification_core.process_frame", fake),
            patch("chess_verification.verification_core.time.sleep"),
        ):
            with pytest.raises(PhysicalStateMismatchError) as exc_info:
                verify_move(
                    expected_matrix=STANDARD_START,
                    frame_provider=_dummy_frame_provider,
                    piece_model=None,
                    orientation="identity",
                    side_to_move="b",
                    config=VerificationConfig(max_mismatch_retries=1),
                )
        result = exc_info.value.result
        assert result.status == VerificationStatus.MISMATCH
        assert result.mismatch_attempts == 1
        assert result.capture_attempts == 2
        assert result.mismatches == [
            SquareMismatch(square="e4", expected=None, actual="wP")
        ]

    def test_zero_mismatch_retries_escalates_immediately(self):
        wrong = _make_vision_input(_mutate(STANDARD_START, 4, 4, "wP"))
        fake = FakeVisionSequence([wrong])
        with (  # noqa: SIM117
            patch("chess_verification.verification_core.process_frame", fake),
            patch("chess_verification.verification_core.time.sleep"),
        ):
            with pytest.raises(PhysicalStateMismatchError) as exc_info:
                verify_move(
                    expected_matrix=STANDARD_START,
                    frame_provider=_dummy_frame_provider,
                    piece_model=None,
                    orientation="identity",
                    side_to_move="b",
                    config=VerificationConfig(max_mismatch_retries=0),
                )
        assert exc_info.value.result.mismatch_attempts == 0
        assert fake.call_count == 1
