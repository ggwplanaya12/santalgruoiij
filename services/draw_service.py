from __future__ import annotations

import secrets
from typing import Sequence


_rng = secrets.SystemRandom()


def count_repeated_pairs(
    pairs: Sequence[tuple[int, int]],
    forbidden_pairs: set[tuple[int, int]],
) -> int:
    if not forbidden_pairs:
        return 0
    return sum(1 for pair in pairs if pair in forbidden_pairs)


def _random_derangement(ids: list[int]) -> list[tuple[int, int]]:
    """
    Генерирует случайную беспорядочную перестановку (derangement) без неподвижных точек.
    Для N >= 3 вероятность получения валидного derangement за один shuffle ~ 1/e (~36.8%).
    """
    n = len(ids)
    receivers = ids.copy()
    for _ in range(100):
        _rng.shuffle(receivers)
        if all(g != r for g, r in zip(ids, receivers)):
            return list(zip(ids, receivers))

    # Гарантированный алгоритм Саттоло (случайный одиночный цикл длины N)
    receivers = ids.copy()
    for i in range(n - 1, 0, -1):
        j = _rng.randrange(0, i)
        receivers[i], receivers[j] = receivers[j], receivers[i]
    return list(zip(ids, receivers))


def _find_zero_repeat_derangement(
    ids: list[int],
    forbidden_pairs: set[tuple[int, int]],
    *,
    max_nodes: int = 20_000,
) -> list[tuple[int, int]] | None:
    """
    Пытается найти случайный derangement, не содержащий ни одной пары из forbidden_pairs.
    Сначала пробует быстрые случайные перестановки, затем рандомизированный backtracking с MRV.
    """
    n = len(ids)

    # Быстрая проверка: у каждого дарителя должен быть хотя бы 1 допустимый получатель,
    # и у каждого получателя должен быть хотя бы 1 допустимый даритель.
    allowed_for_giver: dict[int, list[int]] = {}
    allowed_for_receiver_count: dict[int, int] = {uid: 0 for uid in ids}

    for g in ids:
        candidates = [r for r in ids if r != g and (g, r) not in forbidden_pairs]
        if not candidates:
            return None
        allowed_for_giver[g] = candidates
        for r in candidates:
            allowed_for_receiver_count[r] += 1

    if any(cnt == 0 for cnt in allowed_for_receiver_count.values()):
        return None

    # Этап 1: быстрые случайные попытки (для пустой или разреженной истории срабатывает мгновенно)
    quick_attempts = 150 if n <= 50 else 50
    for _ in range(quick_attempts):
        candidate = _random_derangement(ids)
        if count_repeated_pairs(candidate, forbidden_pairs) == 0:
            return candidate

    # Этап 2: рандомизированный backtracking с эвристикой MRV (Minimum Remaining Values)
    used_receivers: set[int] = set()
    assigned: dict[int, int] = {}
    unassigned_givers: set[int] = set(ids)
    nodes_visited = 0

    def backtrack() -> bool:
        nonlocal nodes_visited
        if not unassigned_givers:
            return True
        if nodes_visited >= max_nodes:
            return False
        nodes_visited += 1

        # Выбираем дарителя с минимальным количеством оставшихся допустимых получателей
        best_giver: int | None = None
        best_options: list[int] | None = None
        best_len = n + 1

        # Лёгкая рандомизация при равенстве числа вариантов
        givers_snapshot = list(unassigned_givers)
        _rng.shuffle(givers_snapshot)

        for g in givers_snapshot:
            options = [r for r in allowed_for_giver[g] if r not in used_receivers]
            opt_len = len(options)
            if opt_len == 0:
                return False
            if opt_len < best_len:
                best_len = opt_len
                best_giver = g
                best_options = options
                if best_len == 1:
                    break

        assert best_giver is not None and best_options is not None
        _rng.shuffle(best_options)
        unassigned_givers.remove(best_giver)

        for r in best_options:
            used_receivers.add(r)
            assigned[best_giver] = r
            if backtrack():
                return True
            del assigned[best_giver]
            used_receivers.remove(r)

        unassigned_givers.add(best_giver)
        return False

    if backtrack():
        return [(g, assigned[g]) for g in ids]
    return None


def _minimize_repeats_local_search(
    pairs: list[tuple[int, int]],
    forbidden_pairs: set[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Улучшает derangement 2-opt обменами, снижая число повторений пар из прошлых игр."""
    result = list(pairs)
    n = len(result)
    improved = True
    while improved:
        improved = False
        indices = list(range(n))
        _rng.shuffle(indices)
        for idx_i in range(n):
            i = indices[idx_i]
            g1, r1 = result[i]
            for idx_j in range(idx_i + 1, n):
                j = indices[idx_j]
                g2, r2 = result[j]
                if g1 == r2 or g2 == r1:
                    continue
                before = int((g1, r1) in forbidden_pairs) + int((g2, r2) in forbidden_pairs)
                after = int((g1, r2) in forbidden_pairs) + int((g2, r1) in forbidden_pairs)
                if after < before:
                    result[i] = (g1, r2)
                    result[j] = (g2, r1)
                    g1, r1 = result[i]
                    improved = True
    return result


def generate_draw(
    participant_ids: Sequence[int],
    forbidden_pairs: set[tuple[int, int]] | None = None,
) -> list[tuple[int, int]]:
    """
    Генерирует случайное распределение Тайного Санты:
    - минимум 3 уникальных участника;
    - никто не дарит подарок самому себе;
    - каждый дарит ровно одному и получает ровно от одного (биекция без неподвижных точек);
    - по возможности исключает повторения пар из предыдущих игр (forbidden_pairs).
    """
    ids = list(participant_ids)
    if len(ids) < 3:
        raise ValueError("Для жеребьёвки необходимо минимум 3 участника.")
    if len(set(ids)) != len(ids):
        raise ValueError("Список участников содержит дубликаты.")

    history = forbidden_pairs or set()

    if not history:
        result = _random_derangement(ids)
    else:
        zero_repeat = _find_zero_repeat_derangement(ids, history)
        if zero_repeat is not None:
            result = zero_repeat
        else:
            # Если полностью избежать повторений невозможно, ищем случайный вариант с минимумом повторов
            best_result: list[tuple[int, int]] | None = None
            best_repeats = len(ids) + 1
            for _ in range(40):
                candidate = _minimize_repeats_local_search(_random_derangement(ids), history)
                repeats = count_repeated_pairs(candidate, history)
                if repeats < best_repeats:
                    best_repeats = repeats
                    best_result = candidate
                    if best_repeats == 0:
                        break
            assert best_result is not None
            result = best_result

    # Финальная строгая валидация инвариантов
    givers = [g for g, _ in result]
    receivers = [r for _, r in result]
    if set(givers) != set(ids) or set(receivers) != set(ids) or len(result) != len(ids):
        raise RuntimeError("Внутренняя ошибка распределения: нарушена биекция участников.")
    if any(g == r for g, r in result):
        raise RuntimeError("Внутренняя ошибка распределения: участник назначен сам себе.")

    return result
