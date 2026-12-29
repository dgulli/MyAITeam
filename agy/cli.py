"""Command-line entry point for running MyAITeam on the Google Antigravity SDK."""

from __future__ import annotations

import argparse
import asyncio
import sys

from google.antigravity import Agent

from agy.loader import load_agent_specs
from agy.team import build_agent_config, build_team_config, run_parallel_audit


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", default=".", help="Target workspace directory (default: .)")
    parser.add_argument("--allow-shell", action="store_true", help="Enable shell command execution (filtered for auditors)")
    parser.add_argument("--vertex", action="store_true", help="Use Vertex AI / Gemini Enterprise endpoint")
    parser.add_argument("--project", default=None, help="GCP project ID for Vertex AI Standard Mode (ADC)")
    parser.add_argument("--location", default=None, help="GCP location for Vertex AI (e.g. us-central1)")
    parser.add_argument("--api-key", default=None, help="Gemini or Vertex Express API key (defaults to env vars)")
    parser.add_argument("--model", default=None, help="Override Gemini model name")


async def _run_single(args: argparse.Namespace) -> int:
    specs = load_agent_specs()
    if args.agent not in specs:
        print(f"Unknown agent '{args.agent}'. Run `myaiteam-agy list` to see available agents.", file=sys.stderr)
        return 2

    config = build_agent_config(
        specs[args.agent],
        workspace=args.workspace,
        allow_shell=args.allow_shell,
        vertex=args.vertex,
        project=args.project,
        location=args.location,
        api_key=args.api_key,
        model=args.model,
        verbose_hooks=args.verbose,
    )
    async with Agent(config) as agent:
        response = await agent.chat(args.prompt)
        async for token in response:
            sys.stdout.write(token)
            sys.stdout.flush()
        print()
    return 0


async def _run_team(args: argparse.Namespace) -> int:
    config = build_team_config(
        workspace=args.workspace,
        allow_shell=args.allow_shell,
        vertex=args.vertex,
        project=args.project,
        location=args.location,
        api_key=args.api_key,
        model=args.model,
        auditor_model=args.auditor_model,
        verbose_hooks=not args.quiet,
    )
    async with Agent(config) as agent:
        response = await agent.chat(args.prompt)
        async for token in response:
            sys.stdout.write(token)
            sys.stdout.flush()
        print()
    return 0


async def _run_audit(args: argparse.Namespace) -> int:
    result = await run_parallel_audit(
        workspace=args.workspace,
        goal=args.goal,
        allow_shell=args.allow_shell,
        vertex=args.vertex,
        project=args.project,
        location=args.location,
        api_key=args.api_key,
        model=args.model,
    )
    print(result.output.strip())
    return 1 if "FINAL_VERDICT=REJECTED" in result.output else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="myaiteam-agy",
        description="Run MyAITeam specialists and parallel QA audits on the Google Antigravity SDK.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List all loaded MyAITeam agents and their roles")

    p_run = sub.add_parser("run", help="Run a single specialist agent against a workspace")
    p_run.add_argument("agent", help="Agent name (e.g. gcp-cloud-architect, gcp-jenny)")
    p_run.add_argument("prompt", help="Prompt to send to the agent")
    p_run.add_argument("-v", "--verbose", action="store_true", help="Log tool calls via SDK hooks")
    _add_common_flags(p_run)

    p_team = sub.add_parser("team", help="Run the full multi-agent team orchestrated by product-owner")
    p_team.add_argument("prompt", help="Task for the orchestrated team")
    p_team.add_argument("--auditor-model", default=None, help="Optional separate model name for QA auditors")
    p_team.add_argument("-q", "--quiet", action="store_true", help="Suppress subagent hook logs")
    _add_common_flags(p_team)

    p_audit = sub.add_parser("audit", help="Run all 4 QA auditors in parallel with an APPROVED/REJECTED exit code")
    p_audit.add_argument("goal", help="Spec or quality goal to verify against the workspace")
    _add_common_flags(p_audit)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list":
        specs = load_agent_specs()
        for name, spec in specs.items():
            print(f"{name:28s} [{spec.role:7s}] {spec.source_path.name}")
        return 0
    if args.command == "run":
        return asyncio.run(_run_single(args))
    if args.command == "team":
        return asyncio.run(_run_team(args))
    if args.command == "audit":
        return asyncio.run(_run_audit(args))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
