from uuid import UUID

from services.pnr_service.apps.bundle import BundleRef
from services.pnr_service.apps.errors import (
    DeliverableRejected,
    PnrRunNotFound,
    PnrRunNotPreparable,
)
from services.pnr_service.apps.ports import PnrRunRepository, RunQueue


def _bundle_ref(deliverable: dict, deliverable_id: UUID) -> BundleRef:
    """Validate an STA_RESULT envelope and return its bundle reference."""
    if deliverable.get("deliverable_kind") != "STA_RESULT":
        raise DeliverableRejected("Deliverable must be an STA_RESULT")
    if deliverable.get("deliverable_id") != str(deliverable_id):
        raise DeliverableRejected("Deliverable does not match this run")

    bundle = deliverable.get("bundle")
    if not isinstance(bundle, dict):
        raise DeliverableRejected("Deliverable bundle is required")
    object_key = bundle.get("object_key")
    sha256 = bundle.get("sha256")
    size_bytes = bundle.get("size_bytes")
    if not isinstance(object_key, str) or not object_key:
        raise DeliverableRejected("Bundle object key is required")
    if not isinstance(sha256, str) or len(sha256) != 64:
        raise DeliverableRejected("Bundle SHA-256 must be 64 hexadecimal characters")
    if not isinstance(size_bytes, int) or size_bytes <= 0:
        raise DeliverableRejected("Bundle size must be positive")
    return BundleRef(object_key, sha256, size_bytes)


async def prepare_run(
    repository: PnrRunRepository,
    queue: RunQueue,
    run_id: UUID,
    deliverable: dict,
) -> None:
    """Store a run's upstream bundle reference and queue it for execution."""
    run = await repository.get(run_id)
    if run is None:
        raise PnrRunNotFound

    if run.bundle_key is not None:
        if run.can_prepare:
            await queue.enqueue(run_id)
        return

    if not run.can_prepare:
        raise PnrRunNotPreparable

    bundle = _bundle_ref(deliverable, run.deliverable_id)
    updated = await repository.record_prepared(
        run_id, bundle.object_key, bundle.sha256, bundle.size_bytes
    )
    if updated is None:
        raise PnrRunNotPreparable
    await queue.enqueue(run_id)
