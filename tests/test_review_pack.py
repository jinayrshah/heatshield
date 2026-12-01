"""The doctor review pack must match the text the app shows today.

If this fails, safety wording changed: run `python -m scripts.review_pack`,
commit the new pack, and get the changed items reviewed again (roadmap R2, A5).
"""

from scripts import review_pack


def test_review_pack_is_up_to_date():
    assert review_pack.OUT.read_text() == review_pack.build()


def test_pack_covers_every_first_aid_result_and_level():
    text = review_pack.build()
    for step in review_pack.SYMPTOM_FLOW:
        assert step["result"]["title"] in text
        for s in step["result"]["steps"]:
            assert s in text
    for info in review_pack.LEVEL_INFO.values():
        assert info["advice"] in text and info["water"] in text
    assert "stop work" in text and "Stop this work for now." in text
