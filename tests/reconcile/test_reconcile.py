from datetime import date, datetime

from reconcile.reconcile import compare, first_differing_layer

DAY1, DAY2 = date(2026, 1, 2), date(2026, 1, 3)
CLEAN = {DAY1: (2, 1_200, 99), DAY2: (1, 500, 42)}
AT = datetime(2026, 11, 6)


def _layers(**overrides):
    layers = {"source": dict(CLEAN), "silver": dict(CLEAN), "mart": dict(CLEAN)}
    layers.update(overrides)
    return layers


def test_clean_layers_match_on_every_date_and_pair():
    rows = compare(_layers(), "run", AT)
    assert len(rows) == 4  # two pairs x two dates
    assert all(r.matches for r in rows)
    assert first_differing_layer(rows) is None


def test_one_cent_in_the_mart_is_caught_and_named():
    mart = {DAY1: (2, 1_201, 99), DAY2: (1, 500, 42)}
    rows = compare(_layers(mart=mart), "run", AT)
    failed = [r for r in rows if not r.matches]
    assert [(r.left_layer, r.right_layer, r.business_date) for r in failed] == [("silver", "mart", DAY1)]
    assert first_differing_layer(rows) == "mart"


def test_first_differing_layer_is_the_earliest_in_the_pipeline():
    broken = {DAY1: (2, 1_200, 98), DAY2: (1, 500, 42)}  # checksum only: same count and amount
    rows = compare(_layers(silver=broken, mart=broken), "run", AT)
    assert first_differing_layer(rows) == "silver"


def test_date_missing_from_a_layer_is_a_mismatch():
    rows = compare(_layers(mart={DAY1: CLEAN[DAY1]}), "run", AT)
    missing = [r for r in rows if not r.matches]
    assert [(r.right_layer, r.business_date, r.right) for r in missing] == [("mart", DAY2, None)]
