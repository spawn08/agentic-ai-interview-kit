from __future__ import annotations

import argparse
import asyncio
import signal

import redis.asyncio as aioredis
import yaml

from .actions import ActionLevel, ServiceConfig
from .audit import AuditLog
from .config import REDIS_URL, logger
from .intake import EventProcessor
from .switch import KillSwitch


def load_service_configs(config_path: str) -> list[ServiceConfig]:
    """Load service configurations from a YAML file.

    Example services.yaml:

        services:
          api-gateway:
            autonomy_level: 2    # SAFE_AUTO
            oncall_channel: "#api-oncall"
            max_replicas: 20
          payment-service:
            autonomy_level: 1    # SUGGEST only
            oncall_channel: "#payments-oncall"
            max_replicas: 10
          batch-processor:
            autonomy_level: 3    # FULL_AUTO (well-understood service)
            oncall_channel: "#batch-oncall"
            max_replicas: 50
    """
    with open(config_path) as f:
        raw = yaml.safe_load(f)

    configs = []
    for service_name, settings in raw.get("services", {}).items():
        configs.append(
            ServiceConfig(
                service=service_name,
                autonomy_level=ActionLevel(settings.get("autonomy_level", 1)),
                oncall_channel=settings.get("oncall_channel", "#oncall-general"),
                max_replicas=settings.get("max_replicas", 20),
                min_replicas=settings.get("min_replicas", 2),
            )
        )
    return configs


async def cmd_run(args: argparse.Namespace) -> None:
    """Start the event processing agent."""
    configs = load_service_configs(args.config)
    processor = EventProcessor()
    await processor.initialize(configs)

    task = asyncio.current_task()

    def handle_shutdown(sig, frame):
        logger.info("shutdown_signal", signal=sig)
        task.cancel()

    signal.signal(signal.SIGTERM, handle_shutdown)
    signal.signal(signal.SIGINT, handle_shutdown)

    try:
        await processor.run()
    except asyncio.CancelledError:
        logger.info("shutdown_requested")
    finally:
        await processor.stop()


async def cmd_status(args: argparse.Namespace) -> None:
    """Check agent and kill switch status."""
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    ks = KillSwitch(redis_client)

    if await ks.is_active():
        metadata = await ks.get_metadata()
        print("Kill switch: ACTIVE")
        if metadata:
            print(f"  Reason: {metadata.get('reason', 'unknown')}")
            print(f"  Activated by: {metadata.get('activated_by', 'unknown')}")
            print(f"  Activated at: {metadata.get('activated_at', 'unknown')}")
    else:
        print("Kill switch: INACTIVE")

    await redis_client.close()


async def cmd_kill_switch(args: argparse.Namespace) -> None:
    """Activate or deactivate the kill switch."""
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    ks = KillSwitch(redis_client)

    if args.action == "activate":
        await ks.activate(reason=args.reason, activated_by=args.user)
        print(f"Kill switch ACTIVATED: {args.reason}")
    elif args.action == "deactivate":
        await ks.deactivate(deactivated_by=args.user)
        print("Kill switch DEACTIVATED")

    await redis_client.close()


async def cmd_audit(args: argparse.Namespace) -> None:
    """Review recent agent decisions."""
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    audit = AuditLog(redis_client)

    decisions = await audit.get_recent_decisions(args.service, hours=args.hours)

    if not decisions:
        print(f"No decisions found for {args.service} in the last {args.hours}h")
        await redis_client.close()
        return

    print(f"Recent decisions for {args.service} ({len(decisions)} found):\n")
    for d in decisions:
        print(f"  [{d.get('timestamp', '?')}] {d.get('decision_id', '?')}")
        print(f"    Rules: {', '.join(d.get('rule_matches', []))}")
        print(f"    LLM confidence: {d.get('llm_confidence', 0):.2f}")
        print(f"    LLM summary: {d.get('llm_analysis_summary', 'N/A')}")
        print(f"    Actions: {', '.join(d.get('action_results', ['none']))}")
        print(f"    Latency: {d.get('total_latency_ms', 0):.1f}ms")
        print()

    await redis_client.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="event_agent",
        description="Real-time event-driven infrastructure agent",
    )
    sub = parser.add_subparsers(dest="command")

    # Run command
    run_parser = sub.add_parser("run", help="Start the event agent")
    run_parser.add_argument(
        "--config", "-c", required=True, help="Path to services.yaml config file"
    )

    # Status command
    sub.add_parser("status", help="Check agent status")

    # Kill switch command
    ks_parser = sub.add_parser("kill-switch", help="Manage kill switch")
    ks_parser.add_argument("action", choices=["activate", "deactivate"])
    ks_parser.add_argument("--reason", "-r", default="manual activation")
    ks_parser.add_argument("--user", "-u", default="operator")

    # Audit command
    audit_parser = sub.add_parser("audit", help="Review recent decisions")
    audit_parser.add_argument("--service", "-s", required=True)
    audit_parser.add_argument("--hours", type=int, default=24)

    args = parser.parse_args()

    if args.command == "run":
        asyncio.run(cmd_run(args))
    elif args.command == "status":
        asyncio.run(cmd_status(args))
    elif args.command == "kill-switch":
        asyncio.run(cmd_kill_switch(args))
    elif args.command == "audit":
        asyncio.run(cmd_audit(args))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
