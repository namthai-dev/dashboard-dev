from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class Stage(StrEnum):
    """The ASIC design stages a project's flow can contain."""

    RTL = "RTL"
    DV = "DV"
    SYNTHESIS = "SYNTHESIS"
    DFT = "DFT"
    STA = "STA"
    PNR = "PNR"
    SIGNOFF = "SIGNOFF"


class StageStatus(StrEnum):
    """Derived state of one stage in a project's flow."""

    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCEEDED = "SUCCEEDED"
    BLOCKED = "BLOCKED"


_LINEAR_ORDER = list(Stage)

KIND_STAGES: dict[str, Stage] = {
    "RTL_REVISION": Stage.RTL,
    "HDL_REVISION": Stage.RTL,
    "DV_RESULT": Stage.DV,
    "SYNTHESIS_RESULT": Stage.SYNTHESIS,
    "DFT_RESULT": Stage.DFT,
    "STA_RESULT": Stage.STA,
    "PNR_RESULT": Stage.PNR,
}

# Evidence sections each producing stage must publish with its deliverable.
REQUIRED_EVIDENCE: dict[Stage, tuple[str, ...]] = {
    Stage.RTL: ("policy", "revision", "jobs", "artifacts"),
    Stage.DV: ("policy", "run", "counts", "tests"),
    Stage.SYNTHESIS: ("policy", "run", "metrics", "artifacts"),
    Stage.DFT: ("policy", "run", "summary", "artifacts"),
    Stage.STA: ("policy", "run", "metrics", "artifacts"),
    Stage.PNR: ("policy", "run", "metrics", "artifacts"),
}


@dataclass(frozen=True)
class FlowStage:
    """One configured stage and the stages that must complete before it."""

    stage: Stage
    requires: list[Stage]


@dataclass(frozen=True)
class Flow:
    """A project's configured stage flow."""

    project_id: UUID
    stages: list[FlowStage]
    version: int
    created_at: datetime | None
    updated_at: datetime | None


def default_stages() -> list[FlowStage]:
    """Return the linear RTL-to-signoff flow used when a project has no configuration."""
    return [
        FlowStage(stage=stage, requires=[_LINEAR_ORDER[index - 1]] if index else [])
        for index, stage in enumerate(_LINEAR_ORDER)
    ]


def _entry_problems(index: int, entry) -> list[str]:
    if not isinstance(entry, dict):
        return [f"stage {index} must be an object"]
    if not isinstance(entry.get("stage"), str):
        return [f"stage {index} has no name"]
    requires = entry.get("requires", [])
    if not isinstance(requires, list) or any(
        not isinstance(item, str) for item in requires
    ):
        return [f"stage {entry['stage']} requires a list of stage names"]
    return []


def validate_stages(entries: list) -> list[str]:
    """Return the structural problems with an ordered stage configuration."""
    problems: list[str] = []
    for index, entry in enumerate(entries):
        problems.extend(_entry_problems(index, entry))
    if problems:
        return problems

    names = [entry["stage"] for entry in entries]
    known = {stage.value for stage in Stage}

    seen: set[str] = set()
    for name in names:
        if name not in known:
            problems.append(f"unknown stage {name}")
        elif name in seen:
            problems.append(f"stage {name} appears more than once")
        seen.add(name)

    graph: dict[str, list[str]] = {}
    for entry in entries:
        name = entry["stage"]
        requires = entry.get("requires", [])
        if name in requires:
            problems.append(f"stage {name} cannot require itself")
        for dependency in requires:
            if dependency not in known:
                problems.append(f"unknown stage {dependency}")
        graph.setdefault(name, []).extend(
            dependency for dependency in requires if dependency in known
        )

    if not problems and _has_cycle(graph):
        problems.append("flow contains a cycle")
    return problems


def _has_cycle(graph: dict[str, list[str]]) -> bool:
    """Return whether the requires-graph has a cycle."""
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dependency in graph.get(node, []):
            if visit(dependency):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return any(visit(node) for node in graph)


def parse_stages(entries: list) -> list[FlowStage]:
    """Convert validated stage entries into domain objects."""
    return [
        FlowStage(
            stage=Stage(entry["stage"]),
            requires=[Stage(name) for name in entry.get("requires", [])],
        )
        for entry in entries
    ]


def stage_entries(stages: list[FlowStage]) -> list[dict]:
    """Serialize stages back into their stored JSON shape."""
    return [
        {"stage": item.stage.value, "requires": [name.value for name in item.requires]}
        for item in stages
    ]


def gate_problems(
    flow: list[FlowStage],
    kind: str,
    stage: Stage | None,
    deliverable: dict,
) -> list[str]:
    """Return why a handoff violates the project's flow, or an empty list."""
    if stage is None:
        return ["target stage is required"]

    source = KIND_STAGES[kind]
    configured = {item.stage: item for item in flow}
    problems = []
    if source not in configured:
        problems.append(f"stage {source.value} is not part of the project flow")
    if stage not in configured:
        return [*problems, f"stage {stage.value} is not part of the project flow"]
    if source in configured and source not in configured[stage].requires:
        problems.append(f"{stage.value} does not depend on {source.value}")

    evidence = deliverable.get("evidence") if isinstance(deliverable, dict) else None
    if kind == "RTL_REVISION":
        # RTL revisions are externally recorded metadata with no evidence bundle.
        return problems
    if not isinstance(evidence, dict) or not evidence.get("policy"):
        problems.append("deliverable is not published")
        return problems
    for key in REQUIRED_EVIDENCE[source]:
        if key not in evidence:
            problems.append(f"{source.value} evidence is missing {key}")
    return problems


@dataclass(frozen=True)
class StageState:
    """A stage's derived status, blockers, and most recent handoff."""

    stage: Stage
    status: StageStatus
    blockers: list[str]
    handoff_id: UUID | None


def flow_status(
    flow: list[FlowStage],
    handoffs: list,
    *,
    signoff_approved: bool = False,
) -> list[StageState]:
    """Derive each stage's status from the handoffs recorded for the project.

    SIGNOFF has no deliverable and no handoff. It succeeds only when an approval
    has been recorded and its configured dependencies are already accepted.
    """
    accepted = {
        KIND_STAGES[handoff.deliverable_kind.value]
        for handoff in handoffs
        if handoff.status.value == "ACCEPTED"
    }
    active = {
        KIND_STAGES[handoff.deliverable_kind.value]
        for handoff in handoffs
        if handoff.status.value in ("DRAFT", "SUBMITTED")
    }
    latest: dict[Stage, UUID] = {}
    for handoff in sorted(handoffs, key=lambda item: item.updated_at):
        latest[KIND_STAGES[handoff.deliverable_kind.value]] = handoff.id

    results = []
    for item in flow:
        blockers = [
            f"{dependency.value} has no accepted handoff"
            for dependency in item.requires
            if dependency not in accepted
        ]
        approved = (
            item.stage is Stage.SIGNOFF and signoff_approved and not blockers
        )
        if item.stage in accepted or approved:
            status = StageStatus.SUCCEEDED
        elif item.stage in active:
            status = StageStatus.IN_PROGRESS
        elif blockers:
            status = StageStatus.BLOCKED
        else:
            status = StageStatus.NOT_STARTED
        results.append(
            StageState(
                stage=item.stage,
                status=status,
                blockers=blockers if status is StageStatus.BLOCKED else [],
                handoff_id=latest.get(item.stage),
            )
        )
    return results
