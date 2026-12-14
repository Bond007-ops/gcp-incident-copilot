"""The graph factory is shared by the live service and an offline deterministic run."""

from google.adk.workflow import START, JoinNode, Workflow


def build_workflow(extractor, specialists, synthesizer) -> Workflow:
    branches = tuple(specialists)
    if len(branches) != 5 or len({s.name for s in branches}) != 5:
        raise ValueError("Expected five distinct specialists")
    merge = JoinNode(name="merge_findings")
    return Workflow(
        name="code_assist_agent",
        description="Investigate an engineering incident and return one answer with sources.",
        edges=[(START, extractor), (extractor, branches), (branches, merge), (merge, synthesizer)],
    )
