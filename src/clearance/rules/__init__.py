"""Decides sharing and protection status (Tables A and B). No AI."""

from .lookup import Answer, lookup
from .status import evaluate

__all__ = ["Answer", "evaluate", "lookup"]
