"""Antigravity SDK agent builders, orchestrated team, and parallel QA workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from google.antigravity import Agent, LocalAgentConfig, beta, types
from google.antigravity.hooks import hooks, policy

from agy.loader import AUDITOR_NAMES, AgentSpec, load_agent_specs
from agy.policies import auditor_policies, builder_policies

workflows = beta.workflows

READ_TOOLS: list[types.BuiltinTools] = [
    types.BuiltinTools.VIEW_FILE,
    types.BuiltinTools.LIST_DIR,
    types.BuiltinTools.FIND_FILE,
    types.BuiltinTools.SEARCH_DIR,
]

WRITE_TOOLS: list[types.BuiltinTools] = [
    types.BuiltinTools.CREATE_FILE,
    types.BuiltinTools.EDIT_FILE,
]


@hooks.pre_tool_call_decide
async def log_pre_tool(data: types.ToolCall) -> types.HookResult:
    """Log subagent invocations and tool calls for terminal visibility."""
    if data.name == types.BuiltinTools.INVOKE_SUBAGENT.value:
        print(f"\n[AGY] Spawning subagent: {data.args}", flush=True)
    else:
        print(f"  -> [tool] {data.name}", flush=True)
    return types.HookResult(allow=True)


def build_subagent_config(
    spec: AgentSpec,
    *,
    allow_auditor_shell: bool = True,
    allow_builder_shell: bool = True,
    model: str | None = None,
) -> types.SubagentConfig:
    """Build a static Antigravity SubagentConfig from a MyAITeam AgentSpec."""
    if spec.role == "auditor":
        enabled = list(READ_TOOLS)
        if allow_auditor_shell:
            enabled.append(types.BuiltinTools.RUN_COMMAND)
    else:
        enabled = [*READ_TOOLS, *WRITE_TOOLS]
        if allow_builder_shell:
            enabled.append(types.BuiltinTools.RUN_COMMAND)

    return types.SubagentConfig(
        name=spec.name,
        description=spec.description,
        system_instructions=spec.system_instructions,
        capabilities=types.SubagentCapabilities(enabled_tools=enabled),
        model=model or spec.model,
    )


def _endpoint_kwargs(
    *,
    vertex: bool = False,
    project: str | None = None,
    location: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if vertex:
        kwargs["vertex"] = True
    if project:
        kwargs["project"] = project
    if location:
        kwargs["location"] = location
    if api_key:
        kwargs["api_key"] = api_key
    if model:
        kwargs["model"] = model
    return kwargs


def build_agent_config(
    spec: AgentSpec,
    *,
    workspace: str | Path,
    allow_shell: bool = False,
    vertex: bool = False,
    project: str | None = None,
    location: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    verbose_hooks: bool = False,
) -> LocalAgentConfig:
    """Build a LocalAgentConfig to run a single MyAITeam specialist on Antigravity SDK."""
    ws = str(Path(workspace).resolve())
    if spec.role == "auditor":
        enabled = list(READ_TOOLS)
        if allow_shell:
            enabled.append(types.BuiltinTools.RUN_COMMAND)
        policies = auditor_policies(allow_shell=allow_shell)
    else:
        enabled = [*READ_TOOLS, *WRITE_TOOLS]
        if allow_shell:
            enabled.append(types.BuiltinTools.RUN_COMMAND)
        policies = builder_policies(allow_shell=allow_shell)

    return LocalAgentConfig(
        workspaces=[ws],
        system_instructions=spec.system_instructions,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=False,
            enabled_tools=enabled,
        ),
        policies=policies,
        hooks=[log_pre_tool] if verbose_hooks else [],
        **_endpoint_kwargs(
            vertex=vertex,
            project=project,
            location=location,
            api_key=api_key,
            model=model,
        ),
    )


def build_team_config(
    *,
    workspace: str | Path,
    specs: dict[str, AgentSpec] | None = None,
    allow_shell: bool = False,
    vertex: bool = False,
    project: str | None = None,
    location: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    auditor_model: str | None = None,
    verbose_hooks: bool = True,
) -> LocalAgentConfig:
    """Build a multi-agent Antigravity config with all MyAITeam specialists registered."""
    all_specs = specs or load_agent_specs()
    ws = str(Path(workspace).resolve())

    orchestrator = all_specs.get("product-owner")
    subagents = [
        build_subagent_config(
            spec,
            allow_auditor_shell=allow_shell,
            allow_builder_shell=allow_shell,
            model=auditor_model if spec.role == "auditor" else None,
        )
        for name, spec in all_specs.items()
        if name != "product-owner"
    ]

    orchestrator_instructions = (
        (orchestrator.system_instructions if orchestrator else "")
        + "\n\n## Antigravity Multi-Agent Delegation Rules\n"
        "- Delegate architecture, Terraform, and SDK implementation to the specialist builder subagents.\n"
        "- Always follow implementation with independent verification from `gcp-jenny`, `gcp-task-validator`, `gcp-karen`, or `gcp-code-quality`.\n"
        "- Never mark work complete until an auditor verifies actual workspace files and checks.\n"
    ).strip()

    enabled = [*READ_TOOLS, *WRITE_TOOLS, types.BuiltinTools.INVOKE_SUBAGENT, types.BuiltinTools.RUN_WORKFLOW]
    if allow_shell:
        enabled.append(types.BuiltinTools.RUN_COMMAND)

    return LocalAgentConfig(
        workspaces=[ws],
        system_instructions=orchestrator_instructions,
        subagents=subagents,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            max_subagent_depth=2,
            enabled_tools=enabled,
        ),
        policies=builder_policies(allow_shell=allow_shell),
        hooks=[log_pre_tool] if verbose_hooks else [],
        **_endpoint_kwargs(
            vertex=vertex,
            project=project,
            location=location,
            api_key=api_key,
            model=model,
        ),
    )


@workflows.define
async def parallel_qa_audit_workflow() -> None:
    """Fan out a workspace review across all four MyAITeam QA auditors and enforce a structured verdict."""
    workflows.phase("Parallel Four-Auditor Review")
    goal = workflows.args["goal"]
    auditors = workflows.args["auditors"]

    async def run_auditor(auditor_name: str):
        return await workflows.agent(
            f"Audit the current workspace against this goal: {goal}\n"
            "Inspect actual files in the workspace. Return concrete, evidence-backed findings only.",
            schema={
                "type": "object",
                "properties": {
                    "auditor": {"type": "string"},
                    "status": {"type": "string", "enum": ["APPROVED", "REJECTED"]},
                    "findings": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["auditor", "status", "findings"],
            },
            role=f"Audit ({auditor_name})",
            type_name=auditor_name,
        )

    results = await workflows.parallel(auditors, run_auditor)

    workflows.phase("Enforce Final Gate Verdict")
    rejected = [r for r in results if isinstance(r, dict) and r.get("status") == "REJECTED"]
    verdict = "REJECTED" if rejected else "APPROVED"
    workflows.log(f"FINAL_VERDICT={verdict} (auditors={len(results)}, rejections={len(rejected)})")
    for res in results:
        if isinstance(res, dict):
            workflows.log(f"[{res.get('status')}] {res.get('auditor')}: {len(res.get('findings', []))} finding(s)")
            for item in res.get("findings", []):
                workflows.log(f"  - {item}")


def build_audit_orchestrator_config(
    *,
    workspace: str | Path,
    specs: dict[str, AgentSpec] | None = None,
    allow_shell: bool = False,
    vertex: bool = False,
    project: str | None = None,
    location: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> LocalAgentConfig:
    """Build a strictly read-only Antigravity workflow runner for parallel four-auditor QA."""
    all_specs = specs or load_agent_specs()
    ws = str(Path(workspace).resolve())

    auditor_subagents = [
        build_subagent_config(
            all_specs[name],
            allow_auditor_shell=allow_shell,
            allow_builder_shell=False,
        )
        for name in sorted(AUDITOR_NAMES)
        if name in all_specs
    ]

    policies = [
        *auditor_policies(allow_shell=allow_shell),
        policy.allow(types.BuiltinTools.INVOKE_SUBAGENT.value),
        policy.allow(types.BuiltinTools.RUN_WORKFLOW.value),
    ]

    enabled = [*READ_TOOLS, types.BuiltinTools.RUN_WORKFLOW, types.BuiltinTools.INVOKE_SUBAGENT]
    if allow_shell:
        enabled.append(types.BuiltinTools.RUN_COMMAND)

    return LocalAgentConfig(
        workspaces=[ws],
        subagents=auditor_subagents,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            max_subagent_depth=2,
            enabled_tools=enabled,
        ),
        policies=policies,
        **_endpoint_kwargs(
            vertex=vertex,
            project=project,
            location=location,
            api_key=api_key,
            model=model,
        ),
    )


async def run_parallel_audit(
    *,
    workspace: str | Path,
    goal: str,
    allow_shell: bool = False,
    vertex: bool = False,
    project: str | None = None,
    location: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> beta.WorkflowResult:
    """Execute the parallel four-auditor QA workflow against a workspace."""
    config = build_audit_orchestrator_config(
        workspace=workspace,
        allow_shell=allow_shell,
        vertex=vertex,
        project=project,
        location=location,
        api_key=api_key,
        model=model,
    )
    async with Agent(config) as agent:
        return await agent.beta.run_workflow(
            parallel_qa_audit_workflow,
            args={"goal": goal, "auditors": sorted(AUDITOR_NAMES)},
        )
