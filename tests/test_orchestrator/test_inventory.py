import pytest

from chess_orchestrator.inventory import SpareQueenInventory, SpareQueenUnavailableError


def test_default_inventory_is_one_per_color():
    inv = SpareQueenInventory()
    assert inv.available("w") == 1
    assert inv.available("b") == 1


def test_consume_decrements():
    inv = SpareQueenInventory()
    inv.consume("w")
    assert inv.available("w") == 0
    assert inv.available("b") == 1


def test_consume_raises_when_empty():
    inv = SpareQueenInventory()
    inv.consume("w")
    with pytest.raises(SpareQueenUnavailableError):
        inv.consume("w")


def test_replenish_restores_availability():
    inv = SpareQueenInventory()
    inv.consume("w")
    inv.replenish("w")
    assert inv.available("w") == 1
    inv.consume("w")  # no debe lanzar
