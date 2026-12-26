from scripts.eval_models import agreement, jaccard, json_validity, recommend
from scripts.pricing_calc import recommend as price_recommend


def test_metric_helpers():
    assert json_validity(['{"a":1}', "nope"]) == 0.5
    assert agreement([1, 0, 1], [1, 1, 1]) == 2 / 3
    assert jaccard({"a", "b"}, {"b", "c"}) == 1 / 3


def test_decision_rule():
    rec = recommend(
        {
            "is_opportunity_agreement": 0.96,
            "age_exact": 0.93,
            "deadline_exact": 0.91,
            "json_validity": 0.995,
            "rank_overlap": 0.9,
        }
    )
    assert rec == {"extract": "haiku", "rank": "haiku"}


def test_pricing_formula_deterministic():
    a = price_recommend(
        extract_per_1000=1.0,
        posts_per_month=1000,
        rank_per_digest=0.01,
        digests_per_user=10,
        translation_share=0.0,
        hosting=10,
        paying=20,
        free=10,
        trial=15,
        margin=0.4,
    )
    b = price_recommend(
        extract_per_1000=1.0,
        posts_per_month=1000,
        rank_per_digest=0.01,
        digests_per_user=10,
        translation_share=0.0,
        hosting=10,
        paying=20,
        free=10,
        trial=15,
        margin=0.4,
    )
    assert a == b
    assert a["stars_nice"] in {49, 99, 129, 149, 199, 249, 299, 349, 399, 499}
