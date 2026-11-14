"""FHIR feed CLI (local virtual hospital only).

    python -m app.integrations.fhir.cli check            # server reachable? (metadata)
    python -m app.integrations.fhir.cli sync             # one polling run
    python -m app.integrations.fhir.cli poll --interval 15 --runs 20
    python -m app.integrations.fhir.cli status           # ledger / feed summary

Output is aggregate only: counts, outcomes and reasons, never resource contents.
"""

import argparse
import json
import sys
import time

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.integrations.fhir.errors import FhirError
from app.integrations.fhir.status import feed_status
from app.integrations.fhir.sync import FhirSync, SyncConfig, SyncResult, build_client
from app.models.enums import FhirSyncStatus


def _print_result(result: SyncResult) -> None:
    print(
        f"sync {result.status.value}: {result.resources_received} resource(s) in "
        f"{result.pages} page(s); outcomes {dict(sorted(result.outcomes.items()))}"
        + (f"; error: {result.error}" if result.error else "")
    )


def run_sync() -> SyncResult:
    settings = get_settings()
    with get_sessionmaker()() as session:
        return FhirSync(session, build_client(settings), SyncConfig.from_settings(settings)).run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.integrations.fhir.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="check that the FHIR server answers /metadata")
    sub.add_parser("sync", help="run one polling sync")
    poll = sub.add_parser("poll", help="poll repeatedly (finite)")
    poll.add_argument("--interval", type=float, default=15.0, help="seconds between runs")
    poll.add_argument("--runs", type=int, default=20, help="number of runs (finite)")
    sub.add_parser("status", help="print feed status as JSON")
    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "check":
        try:
            meta = build_client(settings).metadata()
        except FhirError as exc:
            print(f"FHIR server not reachable: {exc}", file=sys.stderr)
            return 1
        print(f"FHIR server OK (fhirVersion {meta.get('fhirVersion', '?')})")
        return 0
    if args.command == "sync":
        result = run_sync()
        _print_result(result)
        return 0 if result.status == FhirSyncStatus.SUCCEEDED else 1
    if args.command == "poll":
        failures = 0
        for i in range(max(args.runs, 1)):
            result = run_sync()
            _print_result(result)
            failures += result.status != FhirSyncStatus.SUCCEEDED
            if i + 1 < args.runs:
                time.sleep(max(args.interval, 1.0))
        return 0 if failures == 0 else 1
    with get_sessionmaker()() as session:
        status = feed_status(session, settings.fhir_source_system)
    print(json.dumps(status.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
