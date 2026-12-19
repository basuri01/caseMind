from types import SimpleNamespace

from agents.common import EntityGroup, EntityResolution
from agents.entity import Candidate, deterministic_keys, group_candidates, phone_key, plate_key


def cand(cid, etype, name, ids=(), appearance=False, name_en=None, visual=False):
    return Candidate(cid=cid, finding=SimpleNamespace(id=f"f{cid}", extra={}, citations=[]), entity_type=etype,
                     name=name, name_en=name_en or name, identifiers=list(ids), appearance_only=appearance,
                     filename="x", location="p1 L1", snippet="", visual=visual)


def test_phone_and_plate_normalisation():
    assert phone_key("+91 98756 43210") == phone_key("098756-43210") == "9875643210"
    assert phone_key("12345") is None
    assert plate_key("Registration No.: UP16 AB 4521") == plate_key("up-16-ab-4521") == "UP16AB4521"
    assert plate_key("black motorcycle") is None


def test_deterministic_merges_without_model():
    cs = [cand("C1", "phone", "+91 98756 43210"), cand("C2", "phone", "98756 43210"),
          cand("C3", "vehicle", "Hero Splendor", ["UP16 AB 4521"]), cand("C4", "vehicle", "bike UP16AB4521"),
          cand("C5", "person", "Rahul Verma"), cand("C6", "person", "rahul  verma"),
          cand("C7", "person", "Amit Sharma")]
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, None)}
    assert {frozenset({"C1", "C2"}), frozenset({"C3", "C4"}), frozenset({"C5", "C6"}), frozenset({"C7"})} == groups


def test_model_cannot_merge_appearance_only_with_named_person():
    cs = [cand("C1", "person", "Rahul Verma"), cand("C2", "person", "man in red jacket", appearance=True),
          cand("C3", "person", "person in red jacket", appearance=True)]
    res = EntityResolution(groups=[EntityGroup(canonical_name="Rahul Verma", entity_type="person",
                                               member_ids=["C1", "C2", "C3"], aliases=[], description="",
                                               certainty="inferred")], relations=[])
    out = group_candidates(cs, res)
    groups = {frozenset(c.cid for c in m): g for m, g in out}
    assert set(groups) == {frozenset({"C1"}), frozenset({"C2", "C3"})}
    # The split groups must not take the model's name ("Rahul Verma") for the appearance-only person.
    assert groups[frozenset({"C2", "C3"})] is None


def test_unknown_ids_ignored_and_unmatched_become_singletons():
    cs = [cand("C1", "place", "Sharma General Store"), cand("C2", "place", "शर्मा जनरल स्टोर"),
          cand("C3", "object", "lock")]
    res = EntityResolution(groups=[EntityGroup(canonical_name="Sharma General Store", entity_type="place",
                                               member_ids=["C1", "C2", "C99"], aliases=[], description="d",
                                               certainty="direct")], relations=[])
    out = group_candidates(cs, res)
    groups = {frozenset(c.cid for c in m): g for m, g in out}
    assert groups[frozenset({"C1", "C2"})].canonical_name == "Sharma General Store"
    assert groups[frozenset({"C3"})] is None


def test_named_person_keys_skip_appearance_only():
    assert deterministic_keys(cand("C1", "person", "man in red jacket", appearance=True)) == set()


def test_place_key_merges_prefixed_and_suffixed_variants():
    from agents.entity import place_key

    assert place_key("Outside Sharma General Store, Market Road, Sector 18, Noida") == "sharma general store"
    assert place_key("Sharma General Store") == "sharma general store"
    assert place_key("Noida") is None
    cs = [cand("C1", "place", "Outside Sharma General Store, Market Road, Sector 18, Noida"),
          cand("C2", "place", "Sharma General Store"), cand("C3", "place", "Market Road, Sector 18, Noida")]
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, None)}
    assert groups == {frozenset({"C1", "C2"}), frozenset({"C3"})}


def test_model_cannot_merge_unidentified_vehicle_with_plated_vehicle():
    cs = [cand("C1", "vehicle", "Hero Splendor", ["UP16 AB 4521"]), cand("C2", "vehicle", "black motorcycle"),
          cand("C3", "vehicle", "काली मोटरसाइकिल", name_en="black motorcycle"),
          cand("C4", "vehicle", "bike UP16AB4521")]
    res = EntityResolution(groups=[EntityGroup(canonical_name="Hero Splendor UP16 AB 4521", entity_type="vehicle",
                                               member_ids=["C1", "C2", "C3", "C4"], aliases=[], description="",
                                               certainty="paraphrase")], relations=[])
    out = group_candidates(cs, res)
    groups = {frozenset(c.cid for c in m): g for m, g in out}
    assert set(groups) == {frozenset({"C1", "C4"}), frozenset({"C2"}), frozenset({"C3"})}
    # The plated pair keeps the model's name; the unidentified ones keep their own.
    assert groups[frozenset({"C1", "C4"})].canonical_name == "Hero Splendor UP16 AB 4521"
    assert groups[frozenset({"C2"})] is None


def test_model_cannot_merge_object_seen_in_photo_with_document_object():
    # Owner's photo shows a red cloth on the handlebar; the inspection report has red fabric (Exhibit B).
    # "Possibly the same" is for the officer to approve (Phase 4 correlation), never an automatic merge.
    cs = [cand("C1", "object", "Red synthetic fabric piece (Exhibit B)"),
          cand("C2", "object", "red cloth tied to the handlebar", visual=True),
          cand("C3", "object", "red fabric")]
    res = EntityResolution(groups=[EntityGroup(canonical_name="Red fabric", entity_type="object",
                                               member_ids=["C1", "C2", "C3"], aliases=[], description="",
                                               certainty="inferred")], relations=[])
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, res)}
    assert groups == {frozenset({"C1", "C3"}), frozenset({"C2"})}


def test_vehicle_seen_in_photo_merges_only_by_plate():
    cs = [cand("C1", "vehicle", "Hero Splendor", ["UP16 AB 4521"]),
          cand("C2", "vehicle", "black motorcycle", visual=True),
          cand("C3", "vehicle", "motorcycle with plate UP16 AB 4521", ["UP16 AB 4521"], visual=True)]
    res = EntityResolution(groups=[EntityGroup(canonical_name="Hero Splendor", entity_type="vehicle",
                                               member_ids=["C1", "C2", "C3"], aliases=[], description="",
                                               certainty="paraphrase")], relations=[])
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, res)}
    assert groups == {frozenset({"C1", "C3"}), frozenset({"C2"})}
