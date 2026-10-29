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


_LINEAR_ORDER = list(Stage)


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
