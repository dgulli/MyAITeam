"""Unit tests for MyAITeam's Google Antigravity Python SDK integration."""

from __future__ import annotations

import pytest
from google.antigravity import LocalAgentConfig, types

from agy.loader import AUDITOR_NAMES, load_agent_specs
from agy.policies import is_mutating_command
from agy.team import (
    build_agent_config,
    build_audit_orchestrator_config,
    build_subagent_config,
    build_team_config,
)


def test_loads_all_15_root_agent_definitions() -> None:
    specs = load_agent_specs()
    assert len(specs) == 15
    assert AUDITOR_NAMES.issubset(specs.keys())
    assert "adk-python-engineer" in specs
    assert "product-owner" in specs
    assert "prompt-engineer" in specs
    for spec in specs.values():
        assert spec.description
        assert spec.system_instructions


def test_auditor_subagents_never_expose_write_tools() -> None:
    specs = load_agent_specs()
    for name in AUDITOR_NAMES:
        cfg = build_subagent_config(specs[name], allow_auditor_shell=True)
        assert cfg.capabilities is not None
        assert cfg.capabilities.enabled_tools is not None
        assert types.BuiltinTools.CREATE_FILE not in cfg.capabilities.enabled_tools
        assert types.BuiltinTools.EDIT_FILE not in cfg.capabilities.enabled_tools
        assert types.BuiltinTools.VIEW_FILE in cfg.capabilities.enabled_tools


def test_auditor_file_only_mode_strips_shell() -> None:
    specs = load_agent_specs()
    cfg = build_agent_config(specs["gcp-jenny"], workspace=".", allow_shell=False)
    assert isinstance(cfg, LocalAgentConfig)
    assert types.BuiltinTools.RUN_COMMAND not in (cfg.capabilities.enabled_tools or [])
    assert types.BuiltinTools.EDIT_FILE not in (cfg.capabilities.enabled_tools or [])


@pytest.mark.parametrize(
    "cmd",
    [
        "gcloud run services list --region=australia-southeast1",
        "gcloud run services get-iam-policy toolbox",
        "terraform plan -no-color",
        "terraform state list",
        "kubectl get pods -A",
        "git status",
        "git diff HEAD~1",
        "pytest tests/ -q",
    ],
)
def test_read_only_shell_policy_allows_inspection_commands(cmd: str) -> None:
    assert is_mutating_command(cmd) is False


@pytest.mark.parametrize(
    "cmd",
    [
        "terraform apply -auto-approve",
        "terraform destroy",
        "gcloud run deploy toolbox --image=foo",
        "gcloud run services add-iam-policy-binding toolbox",
        "kubectl delete pod foo",
        "rm -rf /tmp/test",
        "echo bad > main.tf",
        "sed -i 's/a/b/' file.py",
        "git push origin main",
        "curl -X POST https://example.com/api",
        "",
    ],
)
def test_read_only_shell_policy_blocks_mutating_commands(cmd: str) -> None:
    assert is_mutating_command(cmd) is True


def test_team_config_registers_14_subagents_under_orchestrator(tmp_path) -> None:
    cfg = build_team_config(workspace=tmp_path, allow_shell=False, vertex=True, project="demo-proj")
    assert isinstance(cfg, LocalAgentConfig)
    assert len(cfg.subagents) == 14
    names = {s.name for s in cfg.subagents}
    assert AUDITOR_NAMES.issubset(names)
    assert "gcp-cloud-architect" in names
    assert "adk-python-engineer" in names


def test_audit_orchestrator_registers_exactly_four_auditors(tmp_path) -> None:
    cfg = build_audit_orchestrator_config(workspace=tmp_path, allow_shell=False)
    assert isinstance(cfg, LocalAgentConfig)
    assert {s.name for s in cfg.subagents} == AUDITOR_NAMES
