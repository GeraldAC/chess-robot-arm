"""Tests de chess_verification.verification_main (CLI). Ver
M9_SPEC.md §8.2.

Mockea verify_move y la carga de modelo/imagen: este archivo prueba el
cableado del CLI (parseo de argumentos, códigos de salida, manejo de
excepciones), no la lógica de verify_move en sí (ya cubierta en
test_verification_core.py).
"""

from unittest.mock import MagicMock, patch

from chess_brain.brain_types import VisionInput
from chess_verification import verification_main
from chess_verification.verification_types import (
    PhysicalStateMismatchError,
    SquareMismatch,
    VerificationCaptureError,
    VerificationResult,
    VerificationStatus,
)

STANDARD_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

BASE_ARGV = [
    "--image",
    "fake.jpg",
    "--model",
    "fake-model.pt",
    "--expected-fen",
    STANDARD_FEN,
]


def _make_result(status, mismatches=None, capture_attempts=1, mismatch_attempts=0):
    return VerificationResult(
        status=status,
        mismatches=mismatches or [],
        capture_attempts=capture_attempts,
        mismatch_attempts=mismatch_attempts,
        vision_input=VisionInput(
            board_matrix=[[None] * 8 for _ in range(8)], side_to_move="w"
        ),
    )


class TestMain:
    def test_match_exits_zero(self, capsys):
        with (
            patch.object(
                verification_main, "_load_piece_model", return_value=MagicMock()
            ),
            patch.object(
                verification_main, "_make_frame_provider", return_value=lambda: object()
            ),
            patch.object(
                verification_main,
                "verify_move",
                return_value=_make_result(VerificationStatus.MATCH),
            ),
        ):
            exit_code = verification_main.main(BASE_ARGV)
        assert exit_code == 0
        assert "MATCH" in capsys.readouterr().out

    def test_mismatch_exits_nonzero_and_reports_squares(self, capsys):
        mismatch_result = _make_result(
            VerificationStatus.MISMATCH,
            mismatches=[SquareMismatch(square="e4", expected=None, actual="wP")],
            mismatch_attempts=1,
        )
        with (
            patch.object(
                verification_main, "_load_piece_model", return_value=MagicMock()
            ),
            patch.object(
                verification_main, "_make_frame_provider", return_value=lambda: object()
            ),
            patch.object(
                verification_main,
                "verify_move",
                side_effect=PhysicalStateMismatchError(mismatch_result),
            ),
        ):
            exit_code = verification_main.main(BASE_ARGV)
        assert exit_code == 1
        out = capsys.readouterr().out
        assert "e4" in out

    def test_capture_error_exits_nonzero(self, capsys):
        with (
            patch.object(
                verification_main, "_load_piece_model", return_value=MagicMock()
            ),
            patch.object(
                verification_main, "_make_frame_provider", return_value=lambda: object()
            ),
            patch.object(
                verification_main,
                "verify_move",
                side_effect=VerificationCaptureError("sin lectura válida"),
            ),
        ):
            exit_code = verification_main.main(BASE_ARGV)
        assert exit_code == 1

    def test_invalid_fen_exits_one_without_touching_model_or_image(self, capsys):
        argv = [
            "--image",
            "fake.jpg",
            "--model",
            "fake-model.pt",
            "--expected-fen",
            "esto-no-es-un-fen",
        ]
        with (
            patch.object(verification_main, "_load_piece_model") as load_model,
            patch.object(verification_main, "_make_frame_provider") as make_provider,
        ):
            exit_code = verification_main.main(argv)
        assert exit_code == 1
        load_model.assert_not_called()
        make_provider.assert_not_called()
