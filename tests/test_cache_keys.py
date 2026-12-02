from app.cache import build_review_cache_key, build_subject_cache_key

ORG = "11111111-1111-1111-1111-111111111111"
SITE = "22222222-2222-2222-2222-222222222222"


def test_same_input_same_key():
    a = build_subject_cache_key(ORG, SITE, "search", "v1", "m-small", {"q": "x"})
    b = build_subject_cache_key(ORG, SITE, "search", "v1", "m-small", {"q": "x"})
    assert a == b


def test_key_is_32_hex_chars():
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m-small", {"q": "x"})
    assert len(key) == 32
    int(key, 16)  # raises if not hex


def test_key_is_order_insensitive_for_input_dict():
    a = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"a": 1, "b": 2})
    b = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"b": 2, "a": 1})
    assert a == b


def test_different_prompt_version_differs():
    a = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "x"})
    b = build_subject_cache_key(ORG, SITE, "search", "v2", "m", {"q": "x"})
    assert a != b


def test_different_model_profile_differs():
    a = build_subject_cache_key(ORG, SITE, "search", "v1", "m-small", {"q": "x"})
    b = build_subject_cache_key(ORG, SITE, "search", "v1", "m-large", {"q": "x"})
    assert a != b


def test_different_org_differs():
    a = build_subject_cache_key("org-1", SITE, "search", "v1", "m", {"q": "x"})
    b = build_subject_cache_key("org-2", SITE, "search", "v1", "m", {"q": "x"})
    assert a != b


def test_different_tool_differs():
    a = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "x"})
    b = build_subject_cache_key(ORG, SITE, "summarize", "v1", "m", {"q": "x"})
    assert a != b


def test_review_key_changes_with_any_component():
    base_key = build_review_cache_key(ORG, SITE, "rev-v1", "points", "output")
    assert base_key != build_review_cache_key(ORG, SITE, "rev-v2", "points", "output")
    assert base_key != build_review_cache_key(ORG, SITE, "rev-v1", "points2", "output")
    assert base_key != build_review_cache_key(ORG, SITE, "rev-v1", "points", "output2")
    assert base_key == build_review_cache_key(ORG, SITE, "rev-v1", "points", "output")
