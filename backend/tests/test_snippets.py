from snippets import FUZZY_THRESHOLD, check_citation, check_in_text, fuzzy_best, normalize
from textsource import SourceText

HINDI_LINE = "मैंने अपनी दुकान रात 9:30 बजे बंद की। जब मैं शटर गिरा रहा था, तब दुकान के"


def test_normalize_unifies_quotes_dashes_spaces_case():
    assert normalize("  “Shop’s”   shutter — OPEN\u200b ") == "\"shop's\" shutter - open"


def test_exact_match_after_normalisation():
    r = check_in_text("I locked the  steering lock", "I locked the steering lock before leaving.")
    assert r.status == "verified" and r.method == "exact"


def test_hindi_snippet_exact():
    r = check_in_text("रात 9:30 बजे बंद की।", HINDI_LINE)
    assert r.status == "verified" and r.method == "exact"


def test_hindi_snippet_with_small_differences_is_fuzzy_verified():
    # missing danda and comma, one extra space
    r = check_in_text("मैंने अपनी दुकान रात 9:30 बजे बंद की  जब मैं शटर गिरा रहा था तब", HINDI_LINE)
    assert r.status == "verified" and r.method == "fuzzy" and r.score >= FUZZY_THRESHOLD


def test_punctuation_differences_are_fuzzy_verified():
    src = "The lock fragments show fresh tool marks, consistent with forced breaking."
    r = check_in_text("The lock fragments show fresh tool-marks consistent with forced breaking", src)
    assert r.status == "verified" and r.method == "fuzzy"


def test_wrong_snippet_fails():
    r = check_in_text("The bike was taken at 11 PM by two men", "I locked the steering lock before leaving.")
    assert r.status == "failed"
    hindi = check_in_text("मैंने एक लाल जैकेट वाले आदमी को देखा", HINDI_LINE)
    assert hindi.status == "failed"


def test_fuzzy_uses_windows_not_whole_document():
    snippet = "no usable fingerprints were found on the lock"
    long_text = ("Unrelated paragraph about exhibits and seals. " * 40) + "No usable fingerprints were found on the lock fragments." + (" Other text." * 40)
    # Against the whole document the ratio would be tiny; the sliding window finds the passage.
    assert fuzzy_best(normalize(snippet.replace("were", "was")), normalize(long_text)) >= FUZZY_THRESHOLD


def test_check_citation_wrong_lines_reports_real_location():
    src = SourceText(pages=[["line one", "", "At around 9:10 PM I saw a man", "in a red jacket near the bike"]])
    ok = check_citation("At around 9:10 PM I saw a man in a red jacket", src, 1, 3, 4)
    assert ok.status == "verified"
    bad = check_citation("At around 9:10 PM I saw a man", src, 1, 1, 1)
    assert bad.status == "failed" and "p1 L3" in bad.note
    missing = check_citation("x", src, 2, 1, 1)
    assert missing.status == "failed" and "does not exist" in missing.note


def test_scanned_source_is_unverified_not_failed():
    src = SourceText(pages=[[]], has_text_layer=False, method="pdf_scanned")
    assert check_citation("anything", src, 1, 0, 0).status == "unverified"
