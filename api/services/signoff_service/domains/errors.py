class ChecklistNotFound(Exception):
    """Raised when a project has no signoff checklist."""


class ItemNotFound(Exception):
    """Raised when a signoff item does not exist."""


class ChecklistLocked(Exception):
    """Raised when an approved checklist can no longer change."""


class WaiverCommentRequired(Exception):
    """Raised when an item is waived without an explanation."""


class ApprovalBlocked(Exception):
    """Raised when checklist items do not permit tapeout approval."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class TapeoutEvidenceRejected(Exception):
    """Raised when the accepted deliverable does not meet tapeout thresholds."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class ChecklistVersionConflict(Exception):
    """Raised when an update loses the optimistic version check."""
