import re

from services.workflow_service.domains.handoff import DeliverableKind

_HEX_SHA256 = re.compile(r"[0-9a-f]{64}")


def _consistent(
    kind: DeliverableKind,
    deliverable_id,
    project_id,
    deliverable: dict,
) -> list[str]:
    """Check that a non-empty envelope restates the handoff's identifying fields."""
    problems = []
    if deliverable.get("deliverable_kind") not in (None, kind.value):
        problems.append("deliverable_kind does not match the envelope")
    if deliverable.get("deliverable_id") not in (None, str(deliverable_id)):
        problems.append("deliverable_id does not match the envelope")
    if deliverable.get("project_id") not in (None, str(project_id)):
        problems.append("project_id does not match the envelope")
    return problems


def _evidence_problems(evidence) -> list[str]:
    if not isinstance(evidence, dict) or not evidence:
        return ["evidence is required"]

    problems = []
    policy = evidence.get("policy")
    required = (
        policy.get("required_job_types") if isinstance(policy, dict) else None
    )
    if not required:
        problems.append("evidence.policy.required_job_types is required")
        return problems

    succeeded = {
        job.get("job_type")
        for job in evidence.get("jobs") or []
        if isinstance(job, dict) and job.get("status") == "SUCCEEDED"
    }
    for job_type in required:
        if job_type not in succeeded:
            problems.append(f"evidence is missing a SUCCEEDED {job_type} job")
    return problems


def _bundle_problems(bundle) -> list[str]:
    if not isinstance(bundle, dict):
        return ["bundle is required"]

    problems = []
    if not bundle.get("object_key"):
        problems.append("bundle.object_key is required")
    if not _HEX_SHA256.fullmatch(str(bundle.get("sha256", ""))):
        problems.append("bundle.sha256 must be 64 hexadecimal characters")
    size = bundle.get("size_bytes")
    if not isinstance(size, int) or size <= 0:
        problems.append("bundle.size_bytes must be positive")
    return problems


def _dv_evidence_problems(evidence) -> list[str]:
    if not isinstance(evidence, dict) or not evidence:
        return ["evidence is required"]

    problems = []
    if not isinstance(evidence.get("policy"), dict):
        problems.append("evidence.policy is required")

    tests = evidence.get("tests")
    if not isinstance(tests, list) or not tests:
        problems.append("evidence.tests is required")
        return problems

    for test in tests:
        name = test.get("name") if isinstance(test, dict) else None
        if not isinstance(test, dict) or test.get("status") != "PASS":
            problems.append(f"evidence test {name or 'unknown'} did not pass")
    return problems


def _result_evidence_problems(
    evidence, result_key: str = "metrics"
) -> list[str]:
    if not isinstance(evidence, dict) or not evidence:
        return ["evidence is required"]

    problems = []
    if not isinstance(evidence.get("policy"), dict):
        problems.append("evidence.policy is required")
    if not isinstance(evidence.get(result_key), dict):
        problems.append(f"evidence.{result_key} is required")
    if not isinstance(evidence.get("run"), dict):
        problems.append("evidence.run is required")
    return problems


def envelope_problems(
    kind: DeliverableKind,
    deliverable_id,
    project_id,
    deliverable: dict,
) -> list[str]:
    """Return the structural problems with a handoff's deliverable envelope.

    The service validates shape, not truth: it cannot prove the producer minted
    the envelope, and it does not need to until a stage worker verifies the bundle.
    """
    problems = []
    if project_id is None:
        problems.append("project_id is required")

    if kind is DeliverableKind.RTL_REVISION:
        if deliverable:
            problems.extend(
                _consistent(kind, deliverable_id, project_id, deliverable)
            )
        return problems

    if not deliverable:
        return [*problems, "deliverable is required"]

    problems.extend(_consistent(kind, deliverable_id, project_id, deliverable))
    if kind is DeliverableKind.DV_RESULT:
        problems.extend(_dv_evidence_problems(deliverable.get("evidence")))
    elif kind is DeliverableKind.SYNTHESIS_RESULT:
        problems.extend(_result_evidence_problems(deliverable.get("evidence")))
    elif kind is DeliverableKind.DFT_RESULT:
        problems.extend(
            _result_evidence_problems(
                deliverable.get("evidence"), result_key="summary"
            )
        )
    elif kind is DeliverableKind.STA_RESULT or kind is DeliverableKind.PNR_RESULT:
        problems.extend(_result_evidence_problems(deliverable.get("evidence")))
    else:
        problems.extend(_evidence_problems(deliverable.get("evidence")))
    problems.extend(_bundle_problems(deliverable.get("bundle")))
    return problems
