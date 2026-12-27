"""Allowed values. The text on the right is exactly what appears in files and answers."""

from enum import StrEnum


class SharingStatus(StrEnum):
    """Can we share new information? Decided only by the rules engine (Table A)."""

    ACTIVE = "Active"
    EXPIRED = "Expired"
    TERMINATED = "Terminated"
    NOT_YET_EFFECTIVE = "Not Yet Effective"
    UNKNOWN = "Unknown"
    NEEDS_REVIEW = "Needs Review"


class ProtectionStatus(StrEnum):
    """Is shared information still protected? Decided only by the rules engine (Table B)."""

    PROTECTED = "Protected"
    LAPSED = "Lapsed"
    DEPENDS_ON_DISCLOSURE_DATE = "Depends on disclosure date"
    NEEDS_REVIEW = "Needs Review"


class NdaType(StrEnum):
    EVERGREEN = "Evergreen"
    FIXED = "Fixed"
    AUTO_RENEW = "AutoRenew"
    ENGAGEMENT = "Engagement"


class Direction(StrEnum):
    MUTUAL = "Mutual"
    WE_DISCLOSE = "One-way (we disclose)"
    THEY_DISCLOSE = "One-way (they disclose)"


class DayBasis(StrEnum):
    CALENDAR = "calendar"
    BUSINESS = "business"


class SurvivalBasis(StrEnum):
    """NONE means "looked and found no clause". A missing value means "not extracted"."""

    FROM_END = "From end"
    FROM_DISCLOSURE = "From disclosure"
    PERPETUAL = "Perpetual"
    NONE = "None"


class AffiliateCoverage(StrEnum):
    """YES and NO need a quote. If the NDA says nothing about affiliates, use UNCLEAR."""

    YES = "Yes"
    NO = "No"
    UNCLEAR = "Unclear"


class SignedStatus(StrEnum):
    FULLY = "Fully"
    PARTIALLY = "Partially"
    UNSIGNED = "Unsigned"


class ReviewStatus(StrEnum):
    UNREVIEWED = "Unreviewed"
    VERIFIED = "Verified"
    NEEDS_REVIEW = "Needs Review"


class RelationshipStatus(StrEnum):
    CONFIRMED = "Confirmed"
    UNKNOWN = "Unknown"


class CorpStatus(StrEnum):
    ACTIVE = "Active"
    RENAMED = "Renamed"
    ACQUIRED = "Acquired"
    DISSOLVED = "Dissolved"


class AliasType(StrEnum):
    FORMER_NAME = "Former name"
    DBA = "DBA"
    SPELLING = "Spelling"
    ACQUIRED_ENTITY = "Acquired entity"


class EventType(StrEnum):
    AMENDMENT = "Amendment"
    RENEWAL = "Renewal"
    TERMINATION = "Termination"
    NON_RENEWAL = "Non-renewal"


class EndDateSource(StrEnum):
    NDA_TEXT = "NDA text"
    ATTORNEY = "attorney"
    OTHER_SYSTEM = "other system"


class Party(StrEnum):
    US = "Us"
    THEM = "Them"


class ExtractionMethod(StrEnum):
    RULE = "Rule"
    LLM = "LLM"
    MANUAL = "Manual"


class TaskStatus(StrEnum):
    OPEN = "Open"
    RESOLVED = "Resolved"
