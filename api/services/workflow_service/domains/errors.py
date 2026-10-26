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
