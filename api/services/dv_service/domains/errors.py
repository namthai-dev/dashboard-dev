class DvRunNotFound(Exception):
    """Raised when a DV run does not exist."""


class DvRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""


class DvRunNotPreparable(Exception):
    """Raised when a run already left the queue and cannot take a bundle."""


class DeliverableRejected(Exception):
    """Raised when a request's deliverable envelope is malformed or mismatched."""


class BundleIntegrityError(Exception):
    """Raised when a bundle is missing, oversized, or fails its checksum."""


class UnsafeArchive(Exception):
    """Raised when an archive entry would escape the work directory."""


class DiscoveryFailed(Exception):
    """Raised when a bundle contains no testcases to run."""


class QueueUnavailable(Exception):
    """Raised when the job queue cannot accept a run."""


class ToolTimeout(Exception):
    """Raised when a DV tool exceeds its wall-clock limit."""


class InvalidWaveform(Exception):
    """Raised when artifact content is not a supported VCD waveform."""


class RunNotPublishable(Exception):
    """Raised when a run has no successful results to publish."""
