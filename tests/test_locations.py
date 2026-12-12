from jobs import JobQuery, matching_location
from locations import PLACES, matches_place, suggest


def test_city_suggestions_distinguish_same_name_and_accept_aliases():
    austin = suggest("Austin")
    assert {item["label"] for item in austin[:2]} == {
        "Austin, Texas, United States", "Austin, Minnesota, United States",
    }
    assert suggest("Bangalore")[0]["label"] == "Bengaluru, Karnataka, India"
    assert suggest("Texas")[0]["kind"] == "region"


def test_selected_city_filters_region_before_search_counts():
    place = PLACES["4671654"]
    query = JobQuery(country="us", title="Engineer", location=place.label,
                     max_age_days=30, page=1, page_size=30)
    assert matching_location({"location": "Austin, TX"}, query, place) == "Austin, TX"
    assert matching_location({"location": "Austin, Minnesota"}, query, place) is None
    assert matching_location({"location": "Austin"}, query, place) is None
    assert matching_location({
        "location": "Chicago, IL",
        "secondaryLocations": [{"location": "Austin", "address": {
            "addressRegion": "Texas", "addressCountry": "USA",
        }}],
    }, query, place) == "Austin"
    assert not matches_place(place, "Austin, TX", {"addressCountry": "India"})


def test_bengaluru_matches_local_alias_without_requiring_full_address():
    bengaluru = PLACES["1277333"]
    assert matches_place(bengaluru, "IN-Bangalore-MSO", {})
    assert not matches_place(bengaluru, "Bangalore, Maharashtra", {})
