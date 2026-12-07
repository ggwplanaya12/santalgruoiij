from __future__ import annotations

import pytest

from services.draw_service import count_repeated_pairs, generate_draw


def test_draw_requires_at_least_three_participants() -> None:
    with pytest.raises(ValueError):
        generate_draw([])
    with pytest.raises(ValueError):
        generate_draw([1])
    with pytest.raises(ValueError):
        generate_draw([1, 2])


def test_draw_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError):
        generate_draw([1, 2, 2])


@pytest.mark.parametrize("size", [3, 4, 5, 10, 35])
def test_draw_valid_derangement(size: int) -> None:
    ids = list(range(100, 100 + size))
    for _ in range(25):
        pairs = generate_draw(ids)
        assert len(pairs) == size
        givers = [g for g, _ in pairs]
        receivers = [r for _, r in pairs]
        assert set(givers) == set(ids)
        assert set(receivers) == set(ids)
        assert all(g != r for g, r in pairs)


def test_draw_avoids_previous_game_pairs_for_three_players() -> None:
    ids = [1, 2, 3]
    # Для 3 участников есть ровно 2 допустимых derangement:
    # (1->2, 2->3, 3->1) и (1->3, 3->2, 2->1)
    first_game = {(1, 2), (2, 3), (3, 1)}
    for _ in range(20):
        second_game = generate_draw(ids, forbidden_pairs=first_game)
        assert count_repeated_pairs(second_game, first_game) == 0
        assert set(second_game) == {(1, 3), (3, 2), (2, 1)}


def test_draw_avoids_history_for_larger_group() -> None:
    ids = list(range(1, 13))
    history = {(ids[i], ids[(i + 1) % len(ids)]) for i in range(len(ids))}
    history |= {(ids[i], ids[(i + 2) % len(ids)]) for i in range(len(ids))}

    pairs = generate_draw(ids, forbidden_pairs=history)
    assert count_repeated_pairs(pairs, history) == 0
    assert all(g != r for g, r in pairs)
    assert {g for g, _ in pairs} == set(ids)
    assert {r for _, r in pairs} == set(ids)


def test_draw_graceful_fallback_when_zero_repeats_impossible() -> None:
    ids = [1, 2, 3]
    # Оба возможных цикла уже использованы в прошлых играх
    all_possible = {(1, 2), (2, 3), (3, 1), (1, 3), (3, 2), (2, 1)}
    pairs = generate_draw(ids, forbidden_pairs=all_possible)
    assert len(pairs) == 3
    assert all(g != r for g, r in pairs)
    assert {g for g, _ in pairs} == set(ids)
    assert {r for _, r in pairs} == set(ids)
