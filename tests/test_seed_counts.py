"""The kit count is spread over the kick families."""
from dorcula.curate import seed_counts


def test_default_is_a_few_per_cluster():
    assert seed_counts([4, 8, 13, 2], None) == [1, 2, 3, 1]


def test_requested_count_is_dealt_round_robin():
    assert seed_counts([4, 8, 7], 6) == [2, 2, 2]
    assert seed_counts([1, 8, 7], 6) == [1, 3, 2]


def test_never_more_kits_than_kicks():
    assert seed_counts([2, 1], 10) == [2, 1]
