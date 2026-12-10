import datetime as dt

from lib.prospecting import default_start, find_candidates, schedule, size_band, tax_season_hold

HOME = (26.30, -80.20)
D = dt.date


def fake_places():
    # Synthetic search results (not real businesses)
    return {
        "title company": [
            dict(place_id="p1", name="Alpha Title", lat=26.31, lon=-80.21, phone="954-555-0101",
                 website="https://alphatitle.example", review_count=200, town="Parkland", address="1 A St"),
            dict(place_id="p2", name="First American Title Insurance Company", lat=26.30, lon=-80.20,
                 phone="954-555-0102", review_count=50, town="Coral Springs", address="2 B St"),
            dict(place_id="p3", name="Far Away Title", lat=26.70, lon=-80.20, phone="561-555-0103",
                 review_count=10, town="Jupiter", address="3 C St"),
        ],
        "estate planning attorney": [
            dict(place_id="p1", name="Alpha Title", lat=26.31, lon=-80.21, phone="954-555-0101",
                 review_count=200, town="Parkland", address="1 A St"),  # duplicate place
            dict(place_id="p4", name="Beta Law Group", lat=26.28, lon=-80.22, phone="(954) 555-0104",
                 website="betalaw.example", review_count=40, town="Coral Springs", address="4 D St"),
            dict(place_id="p5", name="Beta Law Group - Second Listing", lat=26.28, lon=-80.22,
                 phone="954.555.0104", review_count=3, town="Coral Springs", address="4 D St"),  # same phone
        ],
        "CPA firm": [
            dict(place_id="p6", name="Gamma CPA", lat=26.29, lon=-80.19, phone="954-555-0106",
                 review_count=700, town="Coral Springs", address="6 F St"),
        ],
    }


def search(text, lat, lon, radius_m):
    q = text.split(" in ")[0]
    return fake_places().get(q, [])


SEARCHES = [("title company", "Title and escrow"), ("estate planning attorney", "Estate planning law"),
            ("CPA firm", "CPA and bookkeeping")]


def test_find_filters_radius_chains_and_duplicates():
    df = find_candidates(search, SEARCHES, ["Parkland", "Coral Springs"], HOME, 10,
                         exclude_keywords=["First American"])
    assert sorted(df["name"]) == ["Alpha Title", "Beta Law Group", "Gamma CPA"]
    a = df.set_index("name").loc["Alpha Title"]
    assert a["segment"] == "Title and escrow"  # first search wins
    assert a["staff_size"] == "11-25"


def test_find_skips_firms_already_known():
    known = {"names": {"gamma cpa"}, "phones": {"9545550104"}}
    df = find_candidates(search, SEARCHES, ["Parkland"], HOME, 10, ["First American"], known=known)
    assert list(df["name"]) == ["Alpha Title"]


def test_schedule_batches_holds_and_clients():
    df = find_candidates(search, SEARCHES, ["Parkland"], HOME, 10, ["First American"])
    fit = {"Title and escrow": 3, "Estate planning law": 3, "CPA and bookkeeping": 2}
    value = {"1-3": 1500, "4-10": 6000, "11-25": 10000, "26-50": 15000}
    out = schedule(df, fit, value, D(2027, 1, 5), per_week=1,
                   existing_clients=["beta law"]).set_index("name")
    assert out.at["Alpha Title", "next_action_date"] == D(2027, 1, 5)
    assert out.at["Beta Law Group", "stage"] == "Won" and out.at["Beta Law Group", "next_action_date"] is None
    assert out.at["Gamma CPA", "next_action_date"] == D(2027, 4, 20)


def test_dates_and_bands():
    assert default_start(D(2026, 12, 10)) == D(2027, 1, 5)   # holiday lull skipped
    assert default_start(D(2027, 2, 3)) == D(2027, 2, 9)
    assert tax_season_hold(D(2026, 12, 15)) is None
    assert tax_season_hold(D(2027, 1, 10)) == D(2027, 4, 20)
    assert tax_season_hold(D(2027, 5, 4)) is None
    assert size_band(0) == "1-3" and size_band(149) == "4-10" and size_band(5000) == "26-50"


def test_quota_returns_partial_results_and_cache_resumes():
    from lib.places import QuotaExceeded
    calls = []

    def limited(text, lat, lon, radius_m):
        calls.append(text)
        if len(calls) > 2:
            raise QuotaExceeded("daily limit")
        return search(text, lat, lon, radius_m)

    cache = {}
    df = find_candidates(limited, SEARCHES, ["Parkland"], HOME, 10, ["First American"], cache=cache)
    assert df.attrs["stopped"] == {"done": 2, "total": 3, "at": "CPA firm in Parkland, FL"}
    assert sorted(df["name"]) == ["Alpha Title", "Beta Law Group"]

    calls.clear()
    df2 = find_candidates(search_logged := (lambda t, a, b, r: calls.append(t) or search(t, a, b, r)),
                          SEARCHES, ["Parkland"], HOME, 10, ["First American"], cache=cache)
    assert calls == ["CPA firm in Parkland, FL"]  # only the unfinished search hits Google
    assert df2.attrs["stopped"] is None and "Gamma CPA" in set(df2["name"])
