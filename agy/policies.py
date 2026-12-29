"""Declarative Google Antigravity SDK tool policies for MyAITeam."""

from __future__ import annotations

import re

import pydantic
from google.antigravity import types
from google.antigravity.hooks import policy


class RunCommandArgs(pydantic.BaseModel):
    """Arguments accepted by Antigravity's built-in run_command tool."""

    command_line: str = pydantic.Field(
        validation_alias=pydantic.AliasChoices("command_line", "CommandLine")
    )


_MUTATING_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Shell redirection / in-place editing / file deletion or moves
    re.compile(r"(^|[^0-9])>>?\s*\S"),
    re.compile(r"\b(rm|rmdir|mv|cp|chmod|chown|touch|mkdir|truncate|dd|tee|install)\b"),
    re.compile(r"\bsed\s+[^\n]*-i\b"),
    re.compile(r"\bpython3?\s+[^\n]*-c\b"),
    # Mutating Infrastructure / Cloud / Git subcommands
    re.compile(r"\bterraform\s+(apply|destroy|import|taint|untaint|state\s+(rm|mv|push))\b"),
    re.compile(
        r"\bgcloud\s+[^\n]*\b(create|delete|deploy|update|set|remove|add-iam-policy-binding|remove-iam-policy-binding|stop|start|reset|import)\b"
    ),
    re.compile(r"\bkubectl\s+(apply|create|delete|patch|edit|replace|scale|rollout\s+restart|cordon|drain)\b"),
    re.compile(r"\bgit\s+(push|commit|reset|checkout|clean|rebase|merge|cherry-pick)\b"),
    re.compile(r"\b(curl|wget)\s+[^\n]*(-X\s*(POST|PUT|PATCH|DELETE)|--data|-d\b|-o\b|-O\b)"),
)


def is_mutating_command(command_line: str) -> bool:
    """Return True if a shell command matches known mutating or destructive patterns."""
    cmd = command_line.strip()
    if not cmd:
        return True
    return any(pattern.search(cmd) for pattern in _MUTATING_PATTERNS)


def _block_mutating_shell(args: RunCommandArgs) -> bool:
    return is_mutating_command(args.command_line)


def auditor_policies(*, allow_shell: bool = True) -> list[policy.Policy]:
    """Deny-by-default runtime policy for MyAITeam QA auditors.

    Auditors can inspect workspace files and (optionally) run non-mutating
    verification commands such as `gcloud ... list/describe`, `terraform plan`,
    `kubectl get`, or `pytest`. Mutating shell commands are denied at runtime.
    """
    rules: list[policy.Policy] = [
        policy.deny_all(),
        policy.allow(types.BuiltinTools.VIEW_FILE.value),
        policy.allow(types.BuiltinTools.LIST_DIR.value),
        policy.allow(types.BuiltinTools.FIND_FILE.value),
        policy.allow(types.BuiltinTools.SEARCH_DIR.value),
    ]
    if allow_shell:
        rules.extend(
            [
                policy.allow(types.BuiltinTools.RUN_COMMAND.value),
                policy.deny(
                    types.BuiltinTools.RUN_COMMAND.value,
                    when=_block_mutating_shell,
                    name="block-mutating-auditor-shell",
                ),
            ]
        )
    return rules


def _block_rm_rf(args: RunCommandArgs) -> bool:
    return bool(re.search(r"\brm\s+-[^\s]*r[^\s]*f\b", args.command_line))


def builder_policies(*, allow_shell: bool = False) -> list[policy.Policy]:
    """Default policy for MyAITeam builders.

    Allows workspace inspection and file edits. Shell execution stays denied
    by default unless explicitly enabled with `allow_shell=True` (still
    blocking catastrophic `rm -rf` deletions).
    """
    rules: list[policy.Policy] = [
        policy.deny_all(),
        policy.allow(types.BuiltinTools.VIEW_FILE.value),
        policy.allow(types.BuiltinTools.LIST_DIR.value),
        policy.allow(types.BuiltinTools.FIND_FILE.value),
        policy.allow(types.BuiltinTools.SEARCH_DIR.value),
        policy.allow(types.BuiltinTools.CREATE_FILE.value),
        policy.allow(types.BuiltinTools.EDIT_FILE.value),
        policy.allow(types.BuiltinTools.INVOKE_SUBAGENT.value),
        policy.allow(types.BuiltinTools.RUN_WORKFLOW.value),
    ]
    if allow_shell:
        rules.extend(
            [
                policy.allow(types.BuiltinTools.RUN_COMMAND.value),
                policy.deny(
                    types.BuiltinTools.RUN_COMMAND.value,
                    when=_block_rm_rf,
                    name="block-rm-rf",
                ),
            ]
        )
    return rules
