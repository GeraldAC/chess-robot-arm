import pytest

from chess_orchestrator.home_pose import (
    HOME_POSE_KEY,
    derive_home_pose,
    inject_home_pose,
)


def test_derive_home_pose_extrapolates_beyond_edge(calibration_map):
    home = derive_home_pose(
        calibration_map, reference_edge="a1-h1", safe_view_margin_mm=50.0
    )
    # a1=(0,0), h1=(210,0), a8=(0,210), h8=(210,210) con square_size 30mm*7=210
    # centro=(105,105); arista a1-h1 midpoint=(105,0); dirección=(0,-1)
    assert home.x_mm == pytest.approx(105.0, abs=1e-6)
    assert home.y_mm == pytest.approx(-50.0, abs=1e-6)


def test_derive_home_pose_missing_corner_raises(calibration_map):
    del calibration_map["a1"]
    with pytest.raises(KeyError):
        derive_home_pose(calibration_map)


def test_derive_home_pose_different_edges_give_different_directions(calibration_map):
    home_bottom = derive_home_pose(
        calibration_map, reference_edge="a1-h1", safe_view_margin_mm=50.0
    )
    home_left = derive_home_pose(
        calibration_map, reference_edge="a1-a8", safe_view_margin_mm=50.0
    )
    assert home_bottom.x_mm != home_left.x_mm or home_bottom.y_mm != home_left.y_mm


def test_inject_home_pose_does_not_mutate_original(calibration_map):
    home = derive_home_pose(calibration_map)
    original_len = len(calibration_map)

    new_map = inject_home_pose(calibration_map, home)

    assert len(calibration_map) == original_len
    assert HOME_POSE_KEY not in calibration_map
    assert HOME_POSE_KEY in new_map
    assert new_map[HOME_POSE_KEY] is home
