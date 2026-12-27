"""Turn what was found for one field into one value and a confidence from 0 to 1."""

from datetime import date

from clearance.models import normalize_name

from . import config

TERM_FIELDS = ("term_months", "outer_limit_months", "renewal_term_months")


def same(a: object, b: object) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return normalize_name(a) == normalize_name(b)
    return a == b


def score(
    field: str,
    value: object,
    rule_values: list,
    llm_values: list,
    poor_ocr: bool,
    unsure: str | None = None,  # why the text behind this value is in doubt
) -> tuple[float, list[str]]:
    """Score a value whose quote was already found. Also return the reasons it is not High."""
    reasons = []
    others = [v for v in rule_values + llm_values if not same(v, value)]
    if others:
        points = config.CONFLICT
        reasons.append(f"also found {', '.join(dict.fromkeys(map(str, others)))}")
    elif rule_values and llm_values:
        points = config.BOTH_AGREE
    elif rule_values:
        points = config.RULE_ALONE
        reasons.append("found by pattern only")
    else:
        points = config.LLM_ALONE
        reasons.append("found by the model only")
    if implausible(field, value):
        points -= config.IMPLAUSIBLE_PENALTY
        reasons.append("the value looks wrong")
    if poor_ocr:
        points -= config.POOR_OCR_PENALTY
        reasons.append("the page scanned badly")
    if unsure:
        points = min(points, config.WEAK_WORD_LIMIT)
        reasons.append(unsure)
    return round(max(points, 0), 2), reasons


def implausible(field: str, value: object) -> bool:
    if isinstance(value, date):
        return not config.EARLIEST_YEAR <= value.year <= config.LATEST_YEAR
    return field in TERM_FIELDS and value > config.LONGEST_TERM_MONTHS


def band(confidence: float) -> str:
    if confidence >= config.HIGH:
        return "High"
    return "Medium" if confidence >= config.MEDIUM else "Low"
