"""Every row of Tables A and B that concerns one NDA, plus edge cases. All made up.

A0, A15, A16 and M1 are in test_lookup.py.
"""

from datetime import date
from pathlib import Path

import pytest

from clearance.models import NDA, AgreementEvent, ReviewStatus, load_event, load_nda
from clearance.rules import evaluate

FIXTURES = Path(__file__).parent.parent / "fixtures"
TODAY = date(2026, 12, 22)
ONE_WAY = "One-way NDA: it protects what they share with us, not what we share with them"
NO_DIRECTION = "Direction not recorded: this NDA may not protect what we share with them"

FIXED = {"nda_type": "Fixed", "effective_date": date(2023, 1, 1), "term_months": 24}  # 2024-12-31
AUTO = {
    "nda_type": "AutoRenew",
    "effective_date": date(2020, 1, 1),
    "term_months": 12,
    "renewal_term_months": 12,
    "nonrenewal_notice_days": 60,
}
ENGAGEMENT = {"nda_type": "Engagement", "effective_date": date(2025, 6, 1)}


def make_nda(**values):
    base = {
        "nda_id": "N1",
        "counterparty_id": "C1",
        "counterparty": "Made Up Inc.",
        "source_url": "https://example.com/n1.pdf",
        "sha256": "0" * 64,
        "nda_type": "Evergreen",
        "direction": "Mutual",
        "effective_date": date(2020, 1, 1),
        "signed_status": "Fully",
        "review_status": "Verified",
        "survival_basis": "From end",
        "survival_months": 36,
    }
    return NDA(**(base | values))


def make_event(event_type, event_id="E1", **values):
    base = {
        "event_id": event_id,
        "nda_id": "N1",
        "event_type": event_type,
        "on_file": True,
        "signed_status": "Fully",
        "confidence": dict.fromkeys(
            ("signed_status", "effective_date", "notice_received_date", "new_value"), 0.95
        ),
    }
    return AgreementEvent(**(base | values))


def amend(changed_field, new_value, effective, event_id="E1", event_type="Amendment", **values):
    return make_event(
        event_type,
        event_id,
        effective_date=effective,
        changed_field=changed_field,
        new_value=new_value,
        **values,
    )


def engagement(end_date=None, confirmed=False, name="Project Falcon"):
    return {
        "id": name,
        "name": name,
        "counterparty_id": "C1",
        "end_date": end_date,
        "end_date_confirmed": confirmed,
        "end_date_source": "attorney" if end_date else None,
    }


def outcome(result):
    return result.sharing_status, result.protection_status, result.rule_fired


REVIEW_A1 = ("Needs Review", "Needs Review", "A1 / B6")
REVIEW_A14 = ("Needs Review", "Needs Review", "A14 / B6")


# ---------- the plan's sample NDAs, loaded from files ----------


@pytest.mark.parametrize(
    ("nda_file", "event_file", "expected", "end", "survival_end"),
    [
        ("N1-acme", None, ("Active", "Protected", "A5 / B1"), None, None),
        (
            "N2-globex",
            "E1-globex-amendment",
            ("Expired", "Depends on disclosure date", "A7 / B3"),
            date(2025, 1, 14),
            None,
        ),
        (
            "N3-initech",
            None,
            ("Expired", "Protected", "A12 / B2"),
            date(2025, 5, 31),
            date(2027, 5, 31),
        ),
        ("N4-hooli", None, ("Active", "Protected", "A8 / B1"), date(2026, 12, 31), None),
        (
            "N5-vandelay",
            "E2-vandelay-termination",
            ("Terminated", "Needs Review", "A3 / B5"),
            date(2026, 10, 31),
            None,
        ),
    ],
)
def test_sample_files(nda_file, event_file, expected, end, survival_end):
    nda, _ = load_nda(FIXTURES / f"ndas/{nda_file}.md")
    events = [load_event(FIXTURES / f"events/{event_file}.md")[0]] if event_file else []
    result = evaluate(nda, events, TODAY)
    assert outcome(result) == expected
    assert (result.computed_end_date, result.survival_end_date) == (end, survival_end)
    assert result.dates_used["effective_date"] == nda.effective_date
    assert result.status_reason and result.protection_reason


# ---------- A1: missing or unsure data ----------


@pytest.mark.parametrize(
    ("values", "named"),
    [
        ({"effective_date": None}, "effective_date"),
        ({"nda_type": None}, "nda_type"),
        (FIXED | {"term_months": None}, "term_months"),
        (AUTO | {"term_months": None}, "term_months"),
        (AUTO | {"renewal_term_months": None}, "renewal_term_months"),
        ({"signed_status": "Partially"}, "Partially"),
        ({"signed_status": "Unsigned"}, "Unsigned"),
    ],
)
def test_a1_missing_field(values, named):
    result = evaluate(make_nda(**values), [], TODAY)
    assert outcome(result) == REVIEW_A1
    assert named in result.status_reason


GOOD = dict.fromkeys(("effective_date", "nda_type", "signed_status"), 0.95)


@pytest.mark.parametrize(
    ("values", "weak"),
    [
        ({}, "effective_date"),
        ({}, "nda_type"),
        ({}, "signed_status"),
        (FIXED, "term_months"),
        (AUTO, "term_months"),
        (AUTO, "renewal_term_months"),
        (ENGAGEMENT | {"outer_limit_months": 12}, "outer_limit_months"),
    ],
)
def test_a1_unsure_field_is_named_unless_checked(values, weak):
    scores = GOOD | dict.fromkeys(values, 0.95)

    def check(confidence, review_status="Unreviewed"):
        nda = make_nda(**values, confidence=confidence, review_status=review_status)
        return evaluate(nda, [], TODAY)

    assert not check(scores).rule_fired.startswith("A1 ")
    assert not check(scores | {weak: 0.90}).rule_fired.startswith("A1 ")
    low = check(scores | {weak: 0.89})
    assert outcome(low) == REVIEW_A1
    assert f"{weak} is not checked (confidence 0.89)" in low.status_reason
    unscored = check({k: v for k, v in scores.items() if k != weak})
    assert outcome(unscored) == REVIEW_A1
    assert f"{weak} has no confidence score" in unscored.status_reason
    assert not check({weak: 0.1}, "Verified").rule_fired.startswith("A1 ")


@pytest.mark.parametrize("event_type", ["Termination", "Non-renewal"])
def test_a1_notice_with_only_a_sent_date(event_type):
    values = AUTO | {"termination_notice_days": 30}
    event = make_event(event_type, notice_sent_date=date(2026, 10, 1))
    result = evaluate(make_nda(**values), [event], TODAY)
    assert outcome(result) == REVIEW_A1
    assert "no received date" in result.status_reason


@pytest.mark.parametrize(
    ("event_type", "field"),
    [("Termination", "termination_notice_days"), ("Non-renewal", "nonrenewal_notice_days")],
)
def test_a1_notice_period_missing_or_unsure_is_never_zero_days(event_type, field):
    event = make_event(event_type, notice_received_date=date(2026, 10, 1))
    missing = evaluate(make_nda(**(AUTO | {field: None})), [event], TODAY)
    assert outcome(missing) == REVIEW_A1
    assert f"{field} is missing" in missing.status_reason

    values = AUTO | {field: 30}
    scores = GOOD | dict.fromkeys(values, 0.95) | {field: 0.5}
    nda = make_nda(**values, confidence=scores, review_status="Unreviewed")
    assert outcome(evaluate(nda, [event], TODAY)) == REVIEW_A1
    assert evaluate(nda, [], TODAY).sharing_status == "Active"  # not needed without a notice


def test_a1_unsure_business_days():
    values = {"termination_notice_days": 10, "day_basis": "business"}
    scores = GOOD | {"termination_notice_days": 0.95, "day_basis": 0.5}
    nda = make_nda(**values, confidence=scores, review_status="Unreviewed")
    event = make_event("Termination", notice_received_date=date(2026, 10, 1))
    assert "day_basis" in evaluate(nda, [event], TODAY).status_reason


@pytest.mark.parametrize(
    "event",
    [
        amend("term_months", 36, None),
        amend("term_months", None, date(2024, 1, 1)),
        amend(None, 36, date(2024, 1, 1)),
        amend("nda_type", "Evergreen", date(2024, 1, 1)),
        amend("not_a_field", 36, date(2024, 1, 1)),
        amend("term_months", "thirty-six", date(2024, 1, 1)),
        amend("term_months", True, date(2024, 1, 1)),
        amend("term_months", 36, date(2024, 1, 1), confidence={}),
        amend("term_months", 36, None, event_type="Renewal"),
    ],
)
def test_a1_unusable_amendment_is_never_ignored(event):
    assert outcome(evaluate(make_nda(**FIXED), [event], TODAY)) == REVIEW_A1


def test_a1_unsure_event_is_not_covered_by_a_check_of_the_nda():
    event = amend("term_months", 60, date(2024, 1, 1), confidence={"signed_status": 0.95})
    nda = make_nda(**FIXED, review_status="Verified")
    result = evaluate(nda, [event], TODAY)
    assert outcome(result) == REVIEW_A1
    assert "Amendment E1: effective_date has no confidence score" in result.status_reason


@pytest.mark.parametrize("nda_status", ["Verified", "Unreviewed"])
def test_a_checked_amendment_counts_despite_its_low_score(nda_status):
    scores = dict.fromkeys(("signed_status", "effective_date", "new_value"), 0.5)
    event = amend("term_months", 60, date(2024, 1, 1), confidence=scores)
    checked = event.model_copy(update={"review_status": ReviewStatus.VERIFIED})
    nda = make_nda(**FIXED, review_status=nda_status, confidence=GOOD | {"term_months": 0.95})
    assert outcome(evaluate(nda, [event], TODAY)) == REVIEW_A1
    result = evaluate(nda, [checked], TODAY)
    assert (result.rule_fired, result.computed_end_date) == ("A6 / B1", date(2027, 12, 31))


def test_a_checked_notice_counts_but_still_needs_its_received_date():
    checked = {"review_status": "Verified", "confidence": {}}
    nda = make_nda(termination_notice_days=30)
    notice = make_event("Termination", notice_received_date=date(2026, 10, 1), **checked)
    assert evaluate(nda, [notice], TODAY).rule_fired == "A3 / B2"
    undated = make_event("Termination", notice_sent_date=date(2026, 10, 1), **checked)
    assert outcome(evaluate(nda, [undated], TODAY)) == REVIEW_A1


def test_a1_two_changes_on_one_day_disagree():
    events = [
        amend("term_months", 36, date(2024, 1, 1), "E1"),
        amend("term_months", 48, date(2024, 1, 1), "E2"),
    ]
    assert outcome(evaluate(make_nda(**FIXED), events, TODAY)) == REVIEW_A1


@pytest.mark.parametrize(
    "values",
    [
        {"term_months": 24},
        FIXED | {"renewal_term_months": 12},
        AUTO | {"outer_limit_months": 60},
        ENGAGEMENT | {"term_months": 24},
    ],
)
def test_a1_type_contradicts_another_field(values):
    assert outcome(evaluate(make_nda(**values), [], TODAY)) == REVIEW_A1


def test_a1_amendment_that_contradicts_the_type():
    event = amend("term_months", 24, date(2024, 1, 1))
    result = evaluate(make_nda(), [event], TODAY)
    assert outcome(result) == REVIEW_A1
    assert "After amendments" in result.status_reason


def test_a1_non_renewal_notice_on_an_nda_that_does_not_renew():
    event = make_event("Non-renewal", notice_received_date=date(2026, 10, 1))
    assert outcome(evaluate(make_nda(), [event], TODAY)) == REVIEW_A1


# ---------- A14: missing or unsigned documents ----------


@pytest.mark.parametrize("event_type", ["Amendment", "Renewal", "Termination"])
def test_a14_referenced_but_not_on_file(event_type):
    event = make_event(event_type, on_file=False, reference="page 3")
    result = evaluate(make_nda(), [event], TODAY)
    assert outcome(result) == REVIEW_A14
    assert result.status_reason == f"{event_type} referenced on page 3, not on file"


@pytest.mark.parametrize("signed_status", ["Partially", "Unsigned"])
def test_a14_not_fully_signed(signed_status):
    event = amend("term_months", 60, date(2024, 1, 1), signed_status=signed_status)
    assert outcome(evaluate(make_nda(**FIXED), [event], TODAY)) == REVIEW_A14


def test_a14_listed_event_was_not_passed_in():
    result = evaluate(make_nda(events=("E7",)), [], TODAY)
    assert outcome(result) == REVIEW_A14
    assert "E7" in result.status_reason


def test_event_of_another_nda_is_an_error():
    event = make_event("Amendment", nda_id="N2")
    with pytest.raises(ValueError, match="E1 belongs to N2"):
        evaluate(make_nda(), [event], TODAY)


# ---------- A2: not started ----------


def test_a2_before_the_effective_date():
    nda = make_nda(effective_date=date(2027, 3, 1))
    result = evaluate(nda, [], TODAY)
    assert outcome(result) == ("Not Yet Effective", "Needs Review", "A2 / B7")
    assert result.status_reason == "Not yet effective until 2027-03-01"
    assert result.protection_reason == "Not yet effective until 2027-03-01"
    assert evaluate(nda, [], date(2027, 2, 28)).sharing_status == "Not Yet Effective"
    assert evaluate(nda, [], date(2027, 3, 1)).sharing_status == "Active"


def test_a1_comes_before_a2():
    nda = make_nda(effective_date=date(2027, 3, 1), signed_status="Unsigned")
    assert outcome(evaluate(nda, [], TODAY)) == REVIEW_A1


# ---------- A3 and A4: termination ----------


def test_a3_notice_plus_period():
    event = make_event("Termination", notice_received_date=date(2026, 10, 1))
    result = evaluate(make_nda(termination_notice_days=30), [event], TODAY)
    assert outcome(result) == ("Terminated", "Protected", "A3 / B2")
    assert result.computed_end_date == date(2026, 10, 31)
    assert result.survival_end_date == date(2029, 10, 31)
    assert "2026-10-01 plus 30 calendar days is 2026-10-31" in result.status_reason
    assert result.dates_used == {
        "effective_date": date(2020, 1, 1),
        "notice_received_date": date(2026, 10, 1),
        "termination_date": date(2026, 10, 31),
        "survival_end_date": date(2029, 10, 31),
    }


def test_a4_future_termination_warns_and_the_last_day_is_still_active():
    event = make_event("Termination", notice_received_date=date(2026, 12, 15))
    nda = make_nda(termination_notice_days=30)
    for day in (TODAY, date(2027, 1, 14)):
        result = evaluate(nda, [event], day)
        assert outcome(result) == ("Active", "Protected", "A4 / B1")
        assert result.warning == "Terminating on 2027-01-14"
        assert "no termination on file" not in result.status_reason
    assert evaluate(nda, [event], date(2027, 1, 15)).rule_fired == "A3 / B2"


def test_a3_stated_date_needs_no_notice_period():
    event = make_event("Termination", effective_date=date(2026, 12, 1))
    result = evaluate(make_nda(), [event], TODAY)
    assert (result.sharing_status, result.computed_end_date) == ("Terminated", date(2026, 12, 1))


def test_a3_stated_date_wins_over_received_plus_period():
    event = make_event(
        "Termination",
        notice_received_date=date(2026, 10, 1),
        effective_date=date(2026, 12, 1),
    )
    result = evaluate(make_nda(termination_notice_days=30), [event], TODAY)
    assert result.computed_end_date == date(2026, 12, 1)
    assert "notice received 2026-10-01, stated termination date 2026-12-01" in result.status_reason


def test_a3_business_days():
    event = make_event("Termination", notice_received_date=date(2026, 12, 4))  # a Friday
    nda = make_nda(termination_notice_days=10, day_basis="business")
    assert evaluate(nda, [event], TODAY).computed_end_date == date(2026, 12, 18)


def test_a3_earliest_termination_wins():
    events = [
        make_event("Termination", "E1", effective_date=date(2026, 12, 1)),
        make_event("Termination", "E2", effective_date=date(2026, 11, 1)),
    ]
    assert evaluate(make_nda(), events, TODAY).computed_end_date == date(2026, 11, 1)


def test_termination_uses_the_notice_period_in_force_when_received():
    events = [
        make_event("Termination", "E1", notice_received_date=date(2026, 10, 1)),
        amend("termination_notice_days", 180, date(2026, 10, 15), "E2"),
    ]
    result = evaluate(make_nda(termination_notice_days=30), events, TODAY)
    assert result.computed_end_date == date(2026, 10, 31)


@pytest.mark.parametrize(
    ("terminated", "rule", "end"),
    [
        (date(2024, 6, 1), "A3 / B2", date(2024, 6, 1)),
        (date(2025, 3, 1), "A7 / B2", date(2024, 12, 31)),  # it had already expired
    ],
)
def test_termination_before_or_after_a_fixed_term_ends(terminated, rule, end):
    event = make_event("Termination", effective_date=terminated)
    result = evaluate(make_nda(**FIXED), [event], TODAY)
    assert (result.rule_fired, result.computed_end_date) == (rule, end)


def test_a4_termination_after_the_current_renewal_period_still_warns():
    event = make_event("Termination", effective_date=date(2027, 2, 1))
    result = evaluate(make_nda(**AUTO), [event], TODAY)
    assert (result.rule_fired, result.warning) == ("A4 / B1", "Terminating on 2027-02-01")
    assert evaluate(make_nda(**AUTO), [event], date(2027, 2, 2)).sharing_status == "Terminated"


# ---------- A5 to A7: evergreen and fixed ----------


def test_a5_evergreen():
    result = evaluate(make_nda(), [], TODAY)
    assert outcome(result) == ("Active", "Protected", "A5 / B1")
    assert result.status_reason == "Evergreen since 2020-01-01, no termination on file"
    assert result.protection_reason == "NDA in force"


def test_a6_a7_end_date_counts_as_its_own_day():
    nda = make_nda(**FIXED)
    last_day = evaluate(nda, [], date(2024, 12, 31))
    assert outcome(last_day) == ("Active", "Protected", "A6 / B1")
    assert "2023-01-01 plus 24 months ends 2024-12-31" in last_day.status_reason
    next_day = evaluate(nda, [], date(2025, 1, 1))
    assert outcome(next_day) == ("Expired", "Protected", "A7 / B2")


def test_amendment_counts_only_from_its_effective_date():
    event = amend("term_months", 36, date(2024, 6, 1))
    before = evaluate(make_nda(**FIXED), [event], date(2024, 5, 31))
    after = evaluate(make_nda(**FIXED), [event], date(2024, 6, 1))
    assert before.computed_end_date == date(2024, 12, 31)
    assert after.computed_end_date == date(2025, 12, 31)
    assert "Amendment E1 effective 2024-06-01 set term_months to 36" in after.status_reason
    assert after.dates_used["E1_effective_date"] == date(2024, 6, 1)


def test_renewal_chain_is_applied_oldest_first():
    chain = [
        amend("term_months", 60, date(2025, 12, 1), "E3", "Renewal"),
        amend("term_months", 36, date(2024, 12, 1), "E1", "Renewal"),
        amend("term_months", 48, date(2025, 6, 1), "E2"),
    ]
    nda = make_nda(**FIXED)
    ends = [
        evaluate(nda, chain, day).computed_end_date
        for day in (date(2024, 11, 30), date(2024, 12, 1), date(2025, 6, 1), TODAY)
    ]
    assert ends == [date(2024, 12, 31), date(2025, 12, 31), date(2026, 12, 31), date(2027, 12, 31)]


def test_active_one_way_nda_that_does_not_protect_us_warns():
    theirs = make_nda(direction="One-way (they disclose)")
    result = evaluate(theirs, [], TODAY)
    assert outcome(result) == ("Active", "Protected", "A5 / B1")
    assert result.warning == ONE_WAY
    for direction in ("Mutual", "One-way (we disclose)"):
        assert evaluate(make_nda(direction=direction), [], TODAY).warning is None

    event = make_event("Termination", effective_date=date(2027, 1, 31))
    assert evaluate(theirs, [event], TODAY).warning == f"Terminating on 2027-01-31. {ONE_WAY}"
    assert evaluate(theirs, [event], date(2027, 2, 1)).warning is None


def test_active_nda_with_no_direction_warns():
    unknown = make_nda(direction=None)
    result = evaluate(unknown, [], TODAY)
    assert outcome(result) == ("Active", "Protected", "A5 / B1")
    assert result.warning == NO_DIRECTION
    event = make_event("Termination", effective_date=date(2027, 1, 31))
    pending = evaluate(unknown, [event], TODAY)
    assert pending.warning == f"Terminating on 2027-01-31. {NO_DIRECTION}"
    assert evaluate(unknown, [event], date(2027, 2, 1)).warning is None


def test_one_way_warning_follows_an_amended_direction():
    event = amend("direction", "One-way (they disclose)", date(2024, 1, 1))
    assert evaluate(make_nda(direction="Mutual"), [event], TODAY).warning == ONE_WAY


# ---------- A8 and A9: automatic renewal ----------


@pytest.mark.parametrize(
    ("as_of", "end"),
    [
        (date(2020, 6, 1), date(2020, 12, 31)),
        (date(2026, 12, 31), date(2026, 12, 31)),
        (date(2027, 1, 1), date(2027, 12, 31)),
    ],
)
def test_a8_current_period(as_of, end):
    result = evaluate(make_nda(**AUTO), [], as_of)
    assert outcome(result) == ("Active", "Protected", "A8 / B1")
    assert result.computed_end_date == end


def test_a8_changed_renewal_length_does_not_move_past_periods():
    # Periods: 2020, 2021, then 24 months from 2022, 2024 and 2026.
    event = amend("renewal_term_months", 24, date(2021, 6, 1))
    result = evaluate(make_nda(**AUTO), [event], TODAY)
    assert result.computed_end_date == date(2027, 12, 31)


@pytest.mark.parametrize(
    ("received", "final_end"),
    [
        (date(2026, 11, 1), date(2026, 12, 31)),  # exactly 60 days before
        (date(2026, 11, 2), date(2027, 12, 31)),  # one day late
    ],
)
def test_a9_non_renewal_notice(received, final_end):
    event = make_event("Non-renewal", notice_received_date=received)
    nda = make_nda(**AUTO)
    result = evaluate(nda, [event], TODAY)
    assert outcome(result) == ("Active", "Protected", "A9 / B1")
    assert result.computed_end_date == final_end
    assert result.warning == f"Ending on {final_end}"
    assert evaluate(nda, [event], final_end).sharing_status == "Active"
    after = evaluate(nda, [event], final_end.replace(year=final_end.year + 1))
    assert outcome(after) == ("Expired", "Protected", "A9 / B2")
    assert after.computed_end_date == final_end


# ---------- A10 to A13: engagements ----------


def test_a10_known_end():
    nda = make_nda(**ENGAGEMENT, engagements=[engagement(date(2026, 12, 22), True)])
    active = evaluate(nda, [], TODAY)
    assert outcome(active) == ("Active", "Protected", "A10 / B1")
    assert active.status_reason == "Project Falcon ends 2026-12-22 (source: attorney)"
    assert outcome(evaluate(nda, [], date(2026, 12, 23))) == ("Expired", "Protected", "A10 / B2")


def test_a10_outer_limit_applies_if_earlier():
    nda = make_nda(
        **ENGAGEMENT, outer_limit_months=12, engagements=[engagement(date(2027, 3, 31), True)]
    )
    result = evaluate(nda, [], TODAY)
    assert (result.sharing_status, result.computed_end_date) == ("Expired", date(2026, 5, 31))


def test_a10_last_of_several_engagements():
    both = [engagement(date(2026, 6, 30), True, "One"), engagement(date(2027, 6, 30), True, "Two")]
    result = evaluate(make_nda(**ENGAGEMENT, engagements=both), [], TODAY)
    assert (result.sharing_status, result.computed_end_date) == ("Active", date(2027, 6, 30))
    both[1] = engagement(None, False, "Two")
    assert evaluate(make_nda(**ENGAGEMENT, engagements=both), [], TODAY).rule_fired == "A11 / B6"


@pytest.mark.parametrize(
    ("engagements", "reason"),
    [
        ([], "Engagement end not recorded"),
        ([engagement()], "Engagement end not recorded"),
        (
            [engagement(date(2027, 3, 31), False)],
            "Engagement end not confirmed (Project Falcon 2027-03-31)",
        ),
    ],
)
def test_a11_end_unknown_and_no_outer_limit(engagements, reason):
    result = evaluate(make_nda(**ENGAGEMENT, engagements=engagements), [], TODAY)
    assert outcome(result) == ("Needs Review", "Needs Review", "A11 / B6")
    assert result.status_reason == result.protection_reason == reason


def test_a12_a13_outer_limit_with_unknown_end():
    nda = make_nda(**ENGAGEMENT, outer_limit_months=12)
    before = evaluate(nda, [], date(2026, 5, 31))
    assert outcome(before) == ("Needs Review", "Needs Review", "A13 / B6")
    assert "Ends no later than 2026-05-31" in before.status_reason
    after = evaluate(nda, [], date(2026, 6, 1))
    assert outcome(after) == ("Expired", "Protected", "A12 / B2")
    assert after.computed_end_date == date(2026, 5, 31)


@pytest.mark.parametrize(("outer", "rule"), [(None, "A11 / B6"), (24, "A13 / B6")])
def test_termination_decides_an_engagement_nda_with_an_unknown_end(outer, rule):
    nda = make_nda(**ENGAGEMENT, outer_limit_months=outer, termination_notice_days=30)
    event = make_event("Termination", notice_received_date=date(2026, 10, 1))
    last_day = evaluate(nda, [event], date(2026, 10, 31))
    assert (last_day.sharing_status, last_day.rule_fired) == ("Needs Review", rule)
    assert "is 2026-10-31" in last_day.status_reason
    after = evaluate(nda, [event], date(2026, 11, 1))
    assert outcome(after) == ("Terminated", "Protected", "A3 / B2")
    assert after.computed_end_date == date(2026, 10, 31)


@pytest.mark.parametrize(
    ("terminated", "rule", "end"),
    [
        (date(2026, 5, 1), "A3 / B2", date(2026, 5, 1)),
        (date(2026, 7, 1), "A12 / B2", date(2026, 5, 31)),  # the outer limit passed first
    ],
)
def test_termination_before_or_after_the_outer_limit(terminated, rule, end):
    nda = make_nda(**ENGAGEMENT, outer_limit_months=12)
    event = make_event("Termination", effective_date=terminated)
    result = evaluate(nda, [event], TODAY)
    assert (result.rule_fired, result.computed_end_date) == (rule, end)


def test_termination_of_an_engagement_nda_without_a_notice_period():
    event = make_event("Termination", notice_received_date=date(2026, 10, 1))
    assert outcome(evaluate(make_nda(**ENGAGEMENT), [event], TODAY)) == REVIEW_A1


# ---------- Table B ----------


def test_b2_runs_to_the_survival_end_date_inclusive_then_lapses():
    nda = make_nda(**FIXED)
    last_day = evaluate(nda, [], date(2027, 12, 31))
    assert outcome(last_day) == ("Expired", "Protected", "A7 / B2")
    assert last_day.survival_end_date == date(2027, 12, 31)
    assert outcome(evaluate(nda, [], date(2028, 1, 1))) == ("Expired", "Lapsed", "A7 / B2")


def test_survival_from_termination_and_from_disclosure_differ():
    event = make_event("Termination", effective_date=date(2024, 6, 30))
    from_end = evaluate(make_nda(survival_months=24), [event], TODAY)
    assert outcome(from_end) == ("Terminated", "Lapsed", "A3 / B2")
    assert from_end.survival_end_date == date(2026, 6, 30)

    nda = make_nda(survival_basis="From disclosure", survival_months=36)
    by_disclosure = evaluate(nda, [event], TODAY)
    assert outcome(by_disclosure) == ("Terminated", "Depends on disclosure date", "A3 / B3")
    assert by_disclosure.protected_if_disclosed_on_or_after == date(2023, 12, 22)
    assert by_disclosure.survival_end_date is None
    assert "shared on or after 2023-12-22 is still protected" in by_disclosure.protection_reason


def test_b3_says_when_everything_or_nothing_is_still_protected():
    nda = make_nda(**FIXED, survival_basis="From disclosure")
    everything = evaluate(nda, [], date(2025, 6, 1))
    assert "That is everything shared under this NDA" in everything.protection_reason
    nothing = evaluate(nda, [], date(2028, 6, 1))
    assert "has run out for everything" in nothing.protection_reason
    assert nothing.protected_if_disclosed_on_or_after is None


def test_b4_perpetual_quotes_the_clause_and_the_carveout():
    nda = make_nda(
        **FIXED,
        survival_basis="Perpetual",
        trade_secret_carveout=True,
        evidence={"survival_basis": {"page": 2, "quote": "survive indefinitely"}},
    )
    result = evaluate(nda, [], TODAY)
    assert outcome(result) == ("Expired", "Protected", "A7 / B4")
    assert '"survive indefinitely" (page 2)' in result.protection_reason
    assert "Trade secrets" in result.protection_reason


def test_b5_no_survival_clause():
    result = evaluate(make_nda(**FIXED, survival_basis="None", survival_months=None), [], TODAY)
    assert outcome(result) == ("Expired", "Needs Review", "A7 / B5")
    assert result.protection_reason == "No survival term found"


@pytest.mark.parametrize("weak", ["survival_basis", "survival_months"])
def test_b8_unsure_survival_field(weak):
    scores = GOOD | {"term_months": 0.95, "survival_basis": 0.95, "survival_months": 0.95}
    nda = make_nda(**FIXED, review_status="Unreviewed", confidence=scores | {weak: 0.74})
    result = evaluate(nda, [], TODAY)
    assert outcome(result) == ("Expired", "Needs Review", "A7 / B8")
    assert result.protection_reason == f"{weak} is not checked (confidence 0.74)"


@pytest.mark.parametrize("missing", ["survival_basis", "survival_months"])
def test_b8_survival_field_not_extracted(missing):
    result = evaluate(make_nda(**(FIXED | {missing: None})), [], TODAY)
    assert outcome(result) == ("Expired", "Needs Review", "A7 / B8")
    assert result.protection_reason == f"{missing} is missing"


def test_amended_survival_term_uses_the_amendments_value_score_and_quote():
    scores = GOOD | {"term_months": 0.95, "survival_basis": 0.4}
    nda = make_nda(**FIXED, review_status="Unreviewed", confidence=scores)
    quote = {"new_value": {"page": 1, "quote": "shall never expire"}}
    event = amend("survival_basis", "Perpetual", date(2024, 1, 1), evidence=quote)
    result = evaluate(nda, [event], TODAY)
    assert result.rule_fired == "A7 / B4"
    assert '"shall never expire" (page 1)' in result.protection_reason
