from scour.analysis.changes import changes


def brief(ads=20, pay=("INR", "year", 15.0), skills=("Python", "SQL", "Excel", "Tableau", "Power BI"), window=30,
          location="Bengaluru", outlook="Competitive"):
    band = {"currency": pay[0], "interval": pay[1], "median": pay[2], "lower": pay[2] - 4, "upper": pay[2] + 4} if pay else None
    return {"matched_postings": ads, "pay_band": band, "skills": [{"label": label} for label in skills],
            "window_days": window, "location": location, "hiring_outlook": outlook}


def test_changes_compare_ads_pay_skills_and_outlook():
    found = changes("r1", 1, brief(), brief(ads=26, pay=("INR", "year", 17.0), outlook="Hard to fill",
                                           skills=("Python", "SQL", "dbt", "Excel", "Looker", "Tableau")))
    assert (found.ads_before, found.ads_after) == (20, 26)
    assert (found.pay.median_before, found.pay.median_after, found.pay.upper_after) == (15.0, 17.0, 21.0)
    assert found.pay_note is None and found.notes == []
    assert (found.outlook_before, found.outlook_after) == ("Competitive", "Hard to fill")
    assert found.skills_added == ["dbt", "Looker"] and found.skills_dropped == ["Tableau", "Power BI"]
    assert found.skills_kept == ["Python", "SQL", "Excel"]


def test_pay_is_only_compared_in_the_same_currency_and_period():
    other = changes("r1", 3, brief(), brief(pay=("USD", "year", 90.0)))
    assert other.pay is None and "not compared" in other.pay_note
    gone = changes("r1", 3, brief(), brief(pay=None))
    assert gone.pay is None and gone.pay_note == "This run has no pay band; run 3 had one."
    new = changes("r1", 3, brief(pay=None), brief())
    assert new.pay_note == "Run 3 had no pay band; this run has one."
    assert changes("r1", 3, brief(pay=None), brief(pay=None)).pay_note is None


def test_scope_changes_are_written_down():
    found = changes("r1", 1, brief(), brief(window=60, location="Pune"))
    assert found.notes == ["The search window changed from 30 to 60 days.", "The location changed from Bengaluru to Pune."]
