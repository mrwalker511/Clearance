"""The shared records. NDA and AgreementEvent are also the front matter of their files.

Missing values are allowed: the rules engine turns them into Needs Review. Defaults never
favor us, for example a copy counts as Unsigned until something shows it is signed.
"""

import re
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .enums import (
    AffiliateCoverage,
    AliasType,
    CorpStatus,
    DayBasis,
    Direction,
    EndDateSource,
    EventType,
    ExtractionMethod,
    NdaType,
    Party,
    ProtectionStatus,
    RelationshipStatus,
    ReviewStatus,
    SharingStatus,
    SignedStatus,
    SurvivalBasis,
    TaskStatus,
)

# Read-only once built. Unexpected fields are errors, so computed status can't enter a file.
STRICT = ConfigDict(frozen=True, extra="forbid")

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Confidence = Annotated[float, Field(ge=0, le=1)]
Page = Annotated[int, Field(ge=1)]
Months = Annotated[int, Field(ge=1)]
Days = Annotated[int, Field(ge=0)]

SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "co", "company", "plc", "gmbh", "lp", "llp", "the",
}  # fmt: skip


def normalize_name(name: str) -> str:
    """Name used for matching: "ACME Corp." and "Acme, L.L.C." both become "acme"."""
    words = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace(".", "")).split()
    return " ".join(w for w in words if w not in SUFFIXES)


class Counterparty(BaseModel):
    model_config = STRICT

    id: Text
    legal_name: Text
    parent_id: Text | None = None
    relationship_status: RelationshipStatus = RelationshipStatus.UNKNOWN
    corp_status: CorpStatus = CorpStatus.ACTIVE

    @property
    def normalized_name(self) -> str:
        return normalize_name(self.legal_name)


class Alias(BaseModel):
    model_config = STRICT

    counterparty_id: Text
    alias: Text
    alias_type: AliasType
    valid_from: date | None = None
    valid_to: date | None = None
    source: Text | None = None

    @property
    def normalized_alias(self) -> str:
        return normalize_name(self.alias)


class Evidence(BaseModel):
    """The page and exact quote behind a value."""

    model_config = STRICT

    page: Page
    quote: Text
    # A named attorney read handwriting that the page text can't match.
    handwriting_confirmed_by: Text | None = None


class ExtractedField(BaseModel):
    """One value proposed by extraction. It never decides a status."""

    model_config = STRICT

    nda_id: Text
    field_name: Text
    value: bool | int | date | Text
    page: Page
    quote: Text
    confidence: Confidence
    method: ExtractionMethod
    reviewed_by: Text | None = None
    reviewed_at: datetime | None = None


class Engagement(BaseModel):
    model_config = STRICT

    id: Text
    name: Text
    counterparty_id: Text
    start_date: date | None = None
    end_date: date | None = None
    end_date_confirmed: bool = False
    end_date_source: EndDateSource | None = None
    end_date_evidence: Evidence | None = None  # required when the source is the NDA text


class Signatory(BaseModel):
    model_config = STRICT

    nda_id: Text
    party: Party
    name: Text
    title: Text | None = None
    signed_date: date | None = None
    evidence: Evidence


class NDA(BaseModel):
    """One agreement, and the front matter schema of its Markdown file."""

    model_config = STRICT

    nda_id: Text
    counterparty_id: Text
    counterparty: Text
    aliases: tuple[Text, ...] = ()
    parent: Text | None = None
    our_entity: Text | None = None
    supersedes_nda_id: Text | None = None

    nda_type: NdaType | None = None
    direction: Direction | None = None
    effective_date: date | None = None
    term_months: Months | None = None
    outer_limit_months: Months | None = None
    renewal_term_months: Months | None = None
    nonrenewal_notice_days: Days | None = None
    termination_notice_days: Days | None = None
    day_basis: DayBasis = DayBasis.CALENDAR

    survival_basis: SurvivalBasis | None = None
    survival_months: Months | None = None
    trade_secret_carveout: bool = False

    affiliate_coverage: AffiliateCoverage = AffiliateCoverage.UNCLEAR
    affiliate_confirmed_by: Text | None = None
    purpose_scope: Text | None = None
    governing_law: Text | None = None

    signed_status: SignedStatus = SignedStatus.UNSIGNED
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    owner: Text | None = None

    template_id: Text | None = None
    source_url: Text
    sha256: Sha256
    events: tuple[Text, ...] = ()  # event ids; each event has its own file
    engagements: tuple[Engagement, ...] = ()
    signatories: tuple[Signatory, ...] = ()
    confidence: dict[str, Confidence] = {}
    evidence: dict[str, Evidence] = {}

    @field_validator("affiliate_coverage", mode="before")
    @classmethod
    def _yaml_yes_no(cls, value: object) -> object:
        """YAML reads an unquoted Yes or No as true or false. Turn it back."""
        return {True: "Yes", False: "No"}[value] if isinstance(value, bool) else value


class AgreementEvent(BaseModel):
    """An amendment, renewal, termination or non-renewal, and its file's front matter."""

    model_config = STRICT

    event_id: Text
    nda_id: Text
    event_type: EventType
    effective_date: date | None = None
    notice_sent_date: date | None = None
    notice_received_date: date | None = None
    changed_field: Text | None = None  # for example "term_months"
    new_value: bool | int | date | Text | None = None
    on_file: bool  # False: the NDA mentions it, but we have no document
    signed_status: SignedStatus = SignedStatus.UNSIGNED
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    reference: Text | None = None  # where it is mentioned, for example "page 3"
    source_url: Text | None = None
    sha256: Sha256 | None = None
    confidence: dict[str, Confidence] = {}
    evidence: dict[str, Evidence] = {}


class ReviewTask(BaseModel):
    model_config = STRICT

    id: Text
    nda_id: Text
    field_name: Text | None = None
    reason: Text
    assigned_to: Text | None = None
    status: TaskStatus = TaskStatus.OPEN
    resolution: Text | None = None


class StatusResult(BaseModel):
    """The answer for one NDA on one date. Only the rules engine creates these."""

    model_config = STRICT

    nda_id: Text | None  # None when no NDA was found
    as_of: date
    sharing_status: SharingStatus
    protection_status: ProtectionStatus
    rule_fired: Text  # for example "A7 / B3"
    status_reason: Text
    protection_reason: Text
    dates_used: dict[str, date]  # for example {"effective_date": ...}
    computed_end_date: date | None = None
    survival_end_date: date | None = None
    protected_if_disclosed_on_or_after: date | None = None
    warning: Text | None = None
    via_parent: bool = False
    computed_at: datetime | None = None  # set when written to the index
