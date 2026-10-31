class HandoffNotFound(Exception):
    """Raised when a handoff does not exist or is invisible to the caller."""


class HandoffForbidden(Exception):
    """Raised when a party lacks the role required for an action."""


class HandoffActorNotAllowed(Exception):
    """Raised when a handoff party attempts an action reserved for the other role."""


class InvalidHandoffTransition(Exception):
    """Raised when the requested action is not legal from the current status."""


class SelfHandoff(Exception):
    """Raised when a user tries to hand off to themselves."""


class CommentRequired(Exception):
    """Raised when a transition requires a non-empty comment."""


class InvalidDeliverable(Exception):
    """Raised when a deliverable envelope is structurally malformed.

    ``problems`` names the missing or invalid parts so the caller can report them.
    """

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class IncompleteDeliverable(Exception):
    """Raised when a stored envelope is incomplete for submission or acceptance."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class InvalidFlow(Exception):
    """Raised when a project's stage configuration is invalid."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class InvalidHandoffGate(Exception):
    """Raised when a handoff violates the project flow at creation."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class HandoffGateBlocked(Exception):
    """Raised when a stored handoff no longer satisfies the flow's gates."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class InvalidSignoffApproval(Exception):
    """Raised when a signoff approval envelope is structurally invalid."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


class SignoffApprovalBlocked(Exception):
    """Raised when a signoff approval cannot complete the flow yet."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems
