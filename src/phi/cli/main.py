"""Command-line entry point for phi: TUI, backends, auth, and single-shot run."""

import argparse
import getpass
import json
import sys

from pydantic import JsonValue

from phi.backends.auth import RotationResult
from phi.backends.cli import CliBackend
from phi.backends.registry import BackendRegistry
from phi.core.errors import PhiError
from phi.core.models import EFFORT_LEVELS, Effort, Invocation, Prices
from phi.hooks.base import BudgetPool, ProgressHook, RecursionLimit, TraceHook
from phi.runtime.engine import Runtime, scope
from phi.tui.app import TuiApp, TuiConfig
from phi.tui.session import SessionStore

EFFORT_CHOICES = tuple(str(level) for level in EFFORT_LEVELS)


AUTH_COMMANDS_HELP: tuple[tuple[str, str], ...] = (
    ("phi auth status [--json]", "Show exhaustive auth source, masked key / <unset>, rotations."),
    (
        "phi auth set <provider> [--stdin]",
        "Store or update an API key in ~/.config/phi/credentials.json.",
    ),
    ("phi auth rotate <provider> [--stdin]", "Rotate an API key (refuses an identical secret)."),
    ("phi auth login <provider> [--stdin]", "Run official vendor CLI login or store an API key."),
    ("phi auth remove <provider>", "Remove a stored API key from the local credential store."),
)


def _add_auth_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    providers_hint = ", ".join(BackendRegistry().providers())
    auth_cmd = sub.add_parser(
        "auth",
        help="Authenticate providers, list all options, and rotate stored credentials.",
        description=f"Manage provider authentication. Providers: {providers_hint}.",
    )
    auth_sub = auth_cmd.add_subparsers(dest="auth_command", required=False)

    status_cmd = auth_sub.add_parser("status", help="Show auth source and rotation metadata.")
    status_cmd.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON.")

    for action, help_text in (
        ("set", "Store or update an API key for a provider."),
        ("rotate", "Rotate an existing API key (refuses an identical secret)."),
        ("login", "Run vendor CLI login or store an API key for a provider."),
    ):
        cmd = auth_sub.add_parser(action, help=help_text)
        cmd.add_argument(
            "provider",
            nargs="?",
            default="",
            metavar="<provider>",
            help=f"Provider name ({providers_hint}). Omit to list options.",
        )
        cmd.add_argument(
            "--stdin",
            action="store_true",
            dest="from_stdin",
            help="Read the API key from stdin (for password-manager piping).",
        )

    remove_cmd = auth_sub.add_parser("remove", help="Remove a stored API key for a provider.")
    remove_cmd.add_argument(
        "provider",
        nargs="?",
        default="",
        metavar="<provider>",
        help=f"Provider name to remove ({providers_hint}). Omit to list options.",
    )


def _add_shared_runtime_flags(
    parser: argparse.ArgumentParser,
    *,
    suppress: bool = False,
) -> None:
    parser.add_argument(
        "--backend",
        default=argparse.SUPPRESS if suppress else "",
        help="Backend spec `provider[:model]` (defaults to PHI_BACKEND or first ready provider).",
    )
    parser.add_argument(
        "--effort",
        choices=EFFORT_CHOICES,
        default=argparse.SUPPRESS if suppress else None,
        help="Reasoning effort level forwarded to supporting backends.",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=argparse.SUPPRESS if suppress else 120,
        help="Max REPL turns per invoke.",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=argparse.SUPPRESS if suppress else 5,
        help="Max recursion depth.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=argparse.SUPPRESS if suppress else 300.0,
        help="Per-turn REPL timeout (s).",
    )
    parser.add_argument(
        "--max-usd",
        type=float,
        default=argparse.SUPPRESS if suppress else 0.0,
        help="Shared USD cost budget across the invocation tree (0 = unlimited).",
    )
    parser.add_argument(
        "--progress",
        action="store_true",
        default=argparse.SUPPRESS if suppress else False,
        help="Emit one JSON progress line per model turn to stderr.",
    )
    parser.add_argument(
        "--progress-file",
        default=argparse.SUPPRESS if suppress else "",
        help="Append one JSON progress line per model turn to this file (tail -f friendly).",
    )


def _add_tui_session_flags(
    parser: argparse.ArgumentParser,
    *,
    suppress: bool = False,
) -> None:
    parser.add_argument(
        "--session",
        default=argparse.SUPPRESS if suppress else "",
        help="Resume a saved session by alias (`last`, `prev`, `-`, `#`) or ID/prefix/query.",
    )
    parser.add_argument(
        "-l",
        "--last",
        action="store_true",
        dest="resume_last",
        default=argparse.SUPPRESS if suppress else False,
        help="Resume the most recent saved session (`--session last`).",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phi",
        description="φ — minimal near-native recursive AI harness. Plain `phi` launches the TUI.",
    )
    _add_shared_runtime_flags(parser, suppress=True)
    _add_tui_session_flags(parser, suppress=True)
    sub = parser.add_subparsers(dest="command", required=False)

    tui_cmd = sub.add_parser("tui", help="Launch the interactive TUI (default when no subcommand).")
    _add_shared_runtime_flags(tui_cmd)
    _add_tui_session_flags(tui_cmd)

    backends_cmd = sub.add_parser("backends", help="List registered HTTP and CLI backends.")
    backends_cmd.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON.")

    run_cmd = sub.add_parser("run", help="Execute one recursive invoke task.")
    run_cmd.add_argument("task", help="Task prompt for the agent.")
    _add_shared_runtime_flags(run_cmd)
    run_cmd.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON result.")

    _add_auth_parser(sub)
    return parser


def _cmd_backends(registry: BackendRegistry, as_json: bool) -> int:
    statuses = registry.statuses()
    if as_json:
        print(json.dumps([s.model_dump(mode="json") for s in statuses], indent=2))
        return 0
    for item in statuses:
        state = "ready" if item.available else "missing"
        print(f"{item.provider:<12} {item.kind:<4} {state:<7} {item.detail}")
    return 0


def _read_secret(provider: str, from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.read().strip()
    return getpass.getpass(f"API key for {provider}: ").strip()


def _print_rotation(result: RotationResult) -> None:
    if result.previous_masked:
        print(
            f"{result.provider}: rotated {result.previous_masked} -> {result.current_masked} "
            f"(rotations: {result.rotations}, updated: {result.updated_at})"
        )
    else:
        print(f"{result.provider}: stored {result.current_masked} (updated: {result.updated_at})")


def _cmd_auth_status(registry: BackendRegistry, as_json: bool) -> int:
    statuses = registry.auth_statuses()
    if as_json:
        print(json.dumps([s.model_dump(mode="json") for s in statuses], indent=2))
        return 0
    for item in statuses:
        mask = item.masked or ("<unset>" if not item.available else "-")
        rot = f"rot={item.rotations}" if item.updated_at else "-"
        print(f"{item.provider:<12} {item.source:<6} {mask:<11} {rot:<7} {item.detail}")
    return 0


def _cmd_auth_guide(registry: BackendRegistry) -> int:
    print("commands:")
    for usage, desc in AUTH_COMMANDS_HELP:
        print(f"  {usage:<38} {desc}")
    print("\nproviders (open-first; <unset> marks open slots):")
    _cmd_auth_status(registry, as_json=False)
    print("\nexample: phi auth set <provider>   # or pipe via --stdin")
    return 0


def _cmd_auth_secret(registry: BackendRegistry, args: argparse.Namespace) -> int:
    if args.auth_command == "login":
        target = registry.backend(args.provider)
        if isinstance(target, CliBackend):
            return target.login()
    registry.require_secret_provider(args.provider)
    secret = _read_secret(args.provider, args.from_stdin)
    result = registry.store.set_secret(
        args.provider,
        secret,
        require_change=(args.auth_command == "rotate"),
    )
    _print_rotation(result)
    return 0


def _cmd_auth(registry: BackendRegistry, args: argparse.Namespace) -> int:
    action = args.auth_command
    if not action:
        return _cmd_auth_guide(registry)
    if action == "status":
        return _cmd_auth_status(registry, args.as_json)
    if not getattr(args, "provider", ""):
        return _cmd_auth_guide(registry)
    if action == "remove":
        removed = registry.store.remove(args.provider)
        state = "removed" if removed else "not stored"
        print(f"{args.provider}: {state}")
        return 0
    return _cmd_auth_secret(registry, args)


def _run_payload(
    result: object,
    error: str,
    trace: TraceHook,
    prices: Prices,
    graph: dict[str, JsonValue] | None = None,
) -> dict[str, object]:
    """Build the `phi run --json` payload: result, error, usage, USD cost, graph, and trace."""
    usage = trace.usage()
    return {
        "result": result,
        "error": error,
        "usage": usage.model_dump(mode="json"),
        "cost_usd": round(prices.usd(usage), 6),
        "graph": graph or {},
        "trace": trace.summary(),
    }


def _cmd_run(registry: BackendRegistry, args: argparse.Namespace) -> int:
    trace = TraceHook()
    spec = args.backend or registry.default_spec()
    backend, resolved_model = registry.resolve(spec)
    canonical = BackendRegistry.canonical_spec(backend, resolved_model)
    effort = registry.validate_effort(canonical, Effort(args.effort) if args.effort else None)
    prices = registry.prices_for(canonical)
    progress = ProgressHook(
        prices=prices,
        sink=(lambda line: print(line, file=sys.stderr, flush=True)) if args.progress else None,
        path=args.progress_file,
    )
    hooks = (
        RecursionLimit(args.max_depth),
        trace,
        BudgetPool(max_turns=args.max_turns * 4, max_usd=args.max_usd, prices=prices),
        progress,
    )
    invocation = Invocation(
        task=args.task,
        model=spec,
        effort=effort,
        max_turns=args.max_turns,
        timeout_seconds=args.timeout,
    )
    error = ""
    result: object = None
    runtime = Runtime(registry=registry)
    try:
        with scope(registry=registry, hooks=hooks):
            result = runtime.run(invocation)
    except PhiError as exc:
        if not args.as_json:
            raise
        error = str(exc)
    if args.as_json:
        payload = _run_payload(result, error, trace, prices, runtime.last_graph)
        print(json.dumps(payload, indent=2))
    else:
        print(result)
    return 1 if error else 0


def _cmd_tui(
    registry: BackendRegistry,
    args: argparse.Namespace,
    session_store: SessionStore | None = None,
) -> int:
    session_id = getattr(args, "session", "")
    if not session_id and getattr(args, "resume_last", False):
        session_id = "last"
    config = TuiConfig(
        backend_spec=getattr(args, "backend", ""),
        effort=Effort(args.effort) if getattr(args, "effort", None) else None,
        session_id=session_id,
        max_turns=getattr(args, "max_turns", 120),
        max_depth=getattr(args, "max_depth", 5),
        timeout_seconds=getattr(args, "timeout", 300.0),
    )
    return TuiApp(config=config, registry=registry, store=session_store).run()


def main(
    argv: list[str] | None = None,
    registry: BackendRegistry | None = None,
    session_store: SessionStore | None = None,
) -> int:
    """Parse CLI arguments, dispatch to tui, backends, auth, or run, and return an exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    active_registry = registry or BackendRegistry()
    try:
        if args.command in (None, "tui"):
            return _cmd_tui(active_registry, args, session_store=session_store)
        if args.command == "backends":
            return _cmd_backends(active_registry, args.as_json)
        if args.command == "auth":
            return _cmd_auth(active_registry, args)
        return _cmd_run(active_registry, args)
    except PhiError as exc:
        print(f"phi error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
