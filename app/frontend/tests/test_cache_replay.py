"""Boundary tests for the published cache experiment, independent of raw downloads."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "public/static-data/experiments/cache-retention"))
from replay import score_chain


def test_five_day_results_match_frozen_prices_and_daily_totals():
    import json
    from validate_week import ROOT, DAYS, frozen_inputs
    result = json.loads((ROOT/"five-day-results.json").read_text())
    original = json.loads((ROOT/"results.json").read_text())
    assert result["frozen_hashes"] == frozen_inputs()
    assert result["prices"] == [p for p,_ in original["calibration_predictions"]]
    assert list(result["days"]) == DAYS
    assert [m["day"] for m in result["source"]] == DAYS
    for mode in ["main","maximum_credit"]:
        counts = [[0,0,0] for _ in result["prices"]]
        for date in DAYS:
            day = result["days"][date]
            assert day["audit"]["records"] == 1000
            credit = day[mode]["credited_tokens"]
            idle = day["idle_token_seconds"]
            for i,p in enumerate(result["prices"]):
                best = max(range(3), key=lambda j:credit[j]-idle[j]*p)
                assert result["ttls"][best] == day[mode]["winners"][i]
                counts[i][best] += 1
            for i,j in [(0,1),(1,2)]:
                pair = f"{result['ttls'][i]}-{result['ttls'][j]}"
                assert day[mode]["switches"][pair] == (credit[j]-credit[i])/(idle[j]-idle[i])
        assert result["summary"][mode]["win_counts"] == counts


def event(start, finish, state, cached=0):
    return start, finish, state, 0, cached


def test_serial_matches_original_credit_and_terminal_charge():
    score, extra, used, _ = score_chain([event(0, 10, 100), event(15, 25, 120, 80)], 40)
    assert score.tolist() == [[0, 0], [80, 2300], [80, 2300]]
    assert not extra.any()
    assert used == 2


def test_nested_work_has_no_interior_idle_and_no_assumed_lineage():
    score, extra, used, audit = score_chain(
        [event(0, 10, 100), event(2, 3, 500), event(6, 9, 400), event(15, 20, 110, 90)], 25)
    assert score.tolist() == [[0, 0], [0, 1050], [0, 1050]]
    assert extra.tolist() == [0, 90, 90]
    assert (used, audit["timing_only_calls"], audit["overlap_boundary_returns"]) == (2, 2, 1)


def test_ties_are_censored_and_unique_terminal_is_charged():
    events = [event(0, 5, 100), event(1, 5, 200), event(10, 12, 50), event(10, 14, 300)]
    score, extra, used, audit = score_chain(events, 15)
    assert score.tolist() == [[0, 0], [0, 300], [0, 300]]
    assert not extra.any()
    assert (used, audit["tied_boundaries_skipped"]) == (1, 1)


def test_gap_after_chained_overlap_uses_ttl_from_last_finish():
    events = [event(0, 5, 90), event(4, 8, 120), event(7, 10, 100), event(41, 42, 200, 80)]
    score, extra, used, _ = score_chain(events, 42)
    assert score.tolist() == [[0, 0], [0, 3000], [0, 3100]]
    assert extra.tolist() == [0, 0, 80]
    assert used == 2
