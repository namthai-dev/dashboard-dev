from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ChecklistStatus(StrEnum):
    """Lifecycle state of a project's signoff checklist."""

    OPEN = "OPEN"
    READY = "READY"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ItemState(StrEnum):
    """Outcome of one signoff checklist item."""

    PENDING = "PENDING"
    PASS = "PASS"
    FAIL = "FAIL"
    WAIVED = "WAIVED"


DEFAULT_ITEMS: tuple[tuple[str, str], ...] = (
    ("DV_REGRESSION", "DV regression passes"),
    ("SYNTHESIS", "Synthesis succeeded"),
    ("DFT_EVIDENCE", "DFT evidence recorded"),
    ("STA_TIMING", "STA timing clean"),
    ("PNR_DRC", "PnR DRC clean"),
    ("FINAL_REVIEW", "Final review complete"),
)


@dataclass(frozen=True)
class SignoffChecklist:
    """A project's tapeout checklist and approval state."""

    id: UUID
    project_id: UUID
    status: ChecklistStatus
    evidence: dict | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SignoffItem:
    """One checklist item with its state and supporting evidence."""

    id: UUID
    checklist_id: UUID
    key: str
    label: str
    state: ItemState
    evidence: dict | None
    comment: str | None
    updated_by_user_id: UUID
    updated_at: datetime


def item_problems(items: list[SignoffItem]) -> list[str]:
    """Return why the checklist is not ready for tapeout approval."""
    problems = []
    for item in items:
        if item.state is ItemState.WAIVED and not (item.comment or "").strip():
            problems.append(f"{item.key} is waived without a comment")
        elif item.state in (ItemState.PENDING, ItemState.FAIL):
            problems.append(f"{item.key} is {item.state.value.lower()}")
    return problems


def tapeout_problems(deliverable: dict) -> list[str]:
    """Return why an accepted PnR envelope cannot gate tapeout."""
    if deliverable.get("deliverable_kind") != "PNR_RESULT":
        return ["deliverable must be a PNR_RESULT"]
    evidence = deliverable.get("evidence")
    if not isinstance(evidence, dict):
        return ["deliverable evidence is required"]
    metrics = evidence.get("metrics")
    if not isinstance(metrics, dict):
        return ["deliverable metrics are required"]
    problems = []
    drc = metrics.get("drc_violations")
    if drc != 0:
        problems.append(f"DRC violations must be 0, got {drc}")
    wns = metrics.get("wns")
    if not isinstance(wns, (int, float)) or wns < 0:
        problems.append(f"WNS must be non-negative, got {wns}")
    if not evidence.get("artifacts"):
        problems.append("deliverable has no artifacts")
    bundle = deliverable.get("bundle")
    if not isinstance(bundle, dict) or not bundle.get("sha256"):
        problems.append("deliverable bundle is required")
    return problems
