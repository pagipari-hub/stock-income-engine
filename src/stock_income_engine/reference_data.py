"""Versioned, provenance-aware reference data for the paper-trading engine.

Values are stored as strings in JSON to avoid binary floating-point ambiguity.
This module deliberately does not fetch or infer exchange/broker values.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable


@dataclass(frozen=True)
class ReferenceRecord:
    key: str
    symbol: str
    value: str
    unit: str
    scope: str
    source_name: str
    source_url: str
    observed_at: datetime
    effective_from: date
    effective_to: date | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        for name in ("key", "symbol", "value", "unit", "scope", "source_name", "source_url"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} cannot be blank")
        if not self.source_url.startswith("https://"):
            raise ValueError("source_url must use HTTPS")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")

    def numeric_value(self) -> Decimal:
        try:
            return Decimal(self.value)
        except InvalidOperation as exc:
            raise ValueError(f"{self.key} for {self.symbol} is not numeric") from exc

    def is_valid_on(self, as_of: date) -> bool:
        return self.effective_from <= as_of and (
            self.effective_to is None or as_of <= self.effective_to
        )


def select_reference(
    records: Iterable[ReferenceRecord],
    *,
    key: str,
    symbol: str,
    scope: str,
    as_of: date,
    checked_at: datetime,
    max_age_days: int | None = None,
) -> ReferenceRecord:
    """Return the single applicable record; fail closed on gaps or ambiguity."""
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("checked_at must be timezone-aware")
    if max_age_days is not None and max_age_days < 0:
        raise ValueError("max_age_days cannot be negative")

    matches = [
        r for r in records
        if r.key == key and r.symbol == symbol and r.scope == scope and r.is_valid_on(as_of)
    ]
    if not matches:
        raise LookupError(f"No {key} reference for {symbol} in scope {scope} on {as_of}")
    if len(matches) != 1:
        raise LookupError(f"Ambiguous {key} reference for {symbol} in scope {scope} on {as_of}")

    record = matches[0]
    if record.observed_at > checked_at:
        raise LookupError("Reference record was observed after checked_at")
    if max_age_days is not None:
        age = checked_at - record.observed_at
        if age.total_seconds() > max_age_days * 86400:
            raise LookupError(f"Stale {key} reference for {symbol}: age exceeds {max_age_days} days")
    return record


def load_reference_records(payload: list[dict]) -> list[ReferenceRecord]:
    """Parse JSON-compatible dictionaries; malformed records fail loudly."""
    records: list[ReferenceRecord] = []
    for item in payload:
        observed_at = datetime.fromisoformat(item["observed_at"].replace("Z", "+00:00"))
        records.append(ReferenceRecord(
            key=item["key"],
            symbol=item["symbol"],
            value=str(item["value"]),
            unit=item["unit"],
            scope=item["scope"],
            source_name=item["source_name"],
            source_url=item["source_url"],
            observed_at=observed_at,
            effective_from=date.fromisoformat(item["effective_from"]),
            effective_to=date.fromisoformat(item["effective_to"]) if item.get("effective_to") else None,
            notes=item.get("notes", ""),
        ))
    return records
