class PnrRunNotFound(Exception):
    """Raised when a PnR run does not exist."""


class PnrRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""


class PnrRunNotPreparable(Exception):
    """Raised when a run left the queue and cannot take a bundle."""


class DeliverableRejected(Exception):
    """Raised when a deliverable envelope is malformed or mismatched."""


class BundleIntegrityError(Exception):
    """Raised when a bundle is missing, oversized, or fails its checksum."""


class UnsafeArchive(Exception):
    """Raised when an archive entry would escape the work directory."""


class QueueUnavailable(Exception):
    """Raised when the job queue cannot accept a run."""


class ToolTimeout(Exception):
    """Raised when a PnR tool exceeds its wall-clock limit."""


class StorageFailure(Exception):
    """Raised when object storage cannot complete an operation."""


class RunNotPublishable(Exception):
    """Raised when a run lacks the physical results publishing requires."""
