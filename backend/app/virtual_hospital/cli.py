"""Virtual Hospital CLI (SIMULATED DATA, local FHIR server only).

    python -m app.virtual_hospital.cli publish          # publish everything due now
    python -m app.virtual_hospital.cli demo --minutes 10 --tick 15
                                                        # finite live demo: publish + sync
    python -m app.virtual_hospital.cli info             # scenario schedule
    python -m app.virtual_hospital.cli reset --yes      # remove the scenario everywhere

``demo`` is finite and restart-safe: interrupt it at any time and run it again; it
recovers the schedule from the FHIR server, re-publishes nothing that already exists and
the sync resumes from its cursor. Output is aggregate only.
"""

import argparse
import sys
import time
from datetime import UTC, datetime

from sqlalchemy import delete, func, select

from app.alert_engine.lifecycle import sync_live_alerts
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.integrations.fhir import codes
from app.integrations.fhir.cli import run_sync
from app.integrations.fhir.client import FhirClient
from app.integrations.fhir.errors import FhirError
from app.integrations.fhir.sync import build_client
from app.models import FhirResourceReceipt, FhirSyncRun, Patient
from app.models.enums import FhirSyncStatus, SourceDataset
from app.virtual_hospital import scenario
from app.virtual_hospital.publisher import Publisher

BANNER = "VIRTUAL HOSPITAL · SIMULATED DATA (local FHIR server; not real patients)"


def _publish(publisher: Publisher) -> str:
    anchor = publisher.anchor()
    result = publisher.publish_due(anchor)
    sent = dict(sorted(result.published.items())) or "nothing new"
    return f"sent {sent} (re-sent unchanged resources are no-ops)"


def cmd_demo(minutes: float, tick: float) -> int:
    settings = get_settings()
    publisher = Publisher(build_client(settings))
    deadline = time.monotonic() + minutes * 60
    failures = 0
    while True:
        now = datetime.now(UTC).strftime("%H:%M:%S")
        try:
            pub = _publish(publisher)
        except FhirError as exc:
            # The server may be restarting: report, keep the loop alive, retry next tick.
            pub = f"publish failed ({exc}); will retry"
            failures += 1
        result = run_sync()
        failures += result.status != FhirSyncStatus.SUCCEEDED
        with get_sessionmaker()() as session:
            alerts = sync_live_alerts(session)
        print(
            f"[{now} UTC] {pub}; sync {result.status.value} "
            f"({result.resources_received} received, {dict(sorted(result.outcomes.items()))})"
            + (f" error: {result.error}" if result.error else "")
            + f"; alerts +{alerts.created} new, {alerts.cleared} cleared",
            flush=True,
        )
        anchor = publisher.recover_anchor()
        if anchor is not None and datetime.now(UTC) > scenario.scenario_end(anchor):
            print("Scenario complete (no further rounds).")
            break
        if time.monotonic() + tick > deadline:
            break
        time.sleep(tick)
    print("Demo finished." + (f" {failures} step(s) failed; see above." if failures else ""))
    return 0 if failures == 0 else 1


def cmd_info() -> int:
    publisher = Publisher(build_client(get_settings()))
    anchor = publisher.recover_anchor()
    if anchor is None:
        print("No scenario on the server yet (run 'publish' or 'demo').")
        return 0
    now = datetime.now(UTC)
    print(f"anchor (round 0):       {anchor.isoformat()}")
    print(f"live phase starts:      {scenario.live_start(anchor).isoformat()}")
    print(f"scenario ends:          {scenario.scenario_end(anchor).isoformat()}")
    print(f"resources due now:      {len(scenario.due_resources(anchor, now))}")
    return 0


RESET_CHUNK = 100


def _delete_tagged(client: FhirClient, rtype: str, tag: str) -> None:
    """Delete tagged resources in chunks of ids. A single conditional delete of thousands
    of resources makes HAPI's embedded H2 database close itself, so it is never used."""
    ids: list[str] = []
    for page in client.search(
        rtype, {"_tag": tag, "_elements": "id", "_count": "500"}, max_pages=1000
    ):
        ids += [r["id"] for r in page.resources if isinstance(r.get("id"), str)]
    for i in range(0, len(ids), RESET_CHUNK):
        client.delete_matching(rtype, {"_id": ",".join(ids[i : i + RESET_CHUNK]), "_tag": tag})


def cmd_reset(confirmed: bool) -> int:
    if not confirmed:
        print("Refusing to reset without --yes.", file=sys.stderr)
        return 2
    settings = get_settings()
    client = build_client(settings)
    tag = f"{codes.SYNTHETIC_TAG_SYSTEM}|{codes.SYNTHETIC_TAG_CODE}"
    for rtype in ("Observation", "Encounter", "Patient"):
        # Only resources tagged as synthetic test data, only on the configured server.
        _delete_tagged(client, rtype, tag)
    with get_sessionmaker()() as session:
        n = session.scalar(
            select(func.count())
            .select_from(Patient)
            .where(Patient.source_dataset == SourceDataset.VIRTUAL_HOSPITAL)
        )
        # Cascades to the stays and observations of these patients only.
        session.execute(
            delete(Patient).where(Patient.source_dataset == SourceDataset.VIRTUAL_HOSPITAL)
        )
        source = settings.fhir_source_system
        session.execute(
            delete(FhirResourceReceipt).where(FhirResourceReceipt.source_system == source)
        )
        session.execute(delete(FhirSyncRun).where(FhirSyncRun.source_system == source))
        session.commit()
    print(
        f"Reset complete: synthetic FHIR resources deleted; {n} virtual-hospital patient(s) "
        "and the feed ledger removed from MedSignal. Other datasets were not touched."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.virtual_hospital.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("publish", help="publish every scenario resource that is due now")
    demo = sub.add_parser("demo", help="finite live demo: publish + sync every tick")
    demo.add_argument("--minutes", type=float, default=10.0, help="how long to run (default 10)")
    demo.add_argument("--tick", type=float, default=15.0, help="seconds between steps (min 2)")
    sub.add_parser("info", help="show the scenario schedule")
    reset = sub.add_parser("reset", help="delete the scenario from FHIR and MedSignal")
    reset.add_argument("--yes", action="store_true", help="confirm")
    args = parser.parse_args(argv)
    print(BANNER, flush=True)
    try:
        if args.command == "publish":
            print(_publish(Publisher(build_client(get_settings()))))
            return 0
        if args.command == "demo":
            return cmd_demo(max(args.minutes, 0.0), max(args.tick, 2.0))
        if args.command == "info":
            return cmd_info()
        return cmd_reset(args.yes)
    except FhirError as exc:
        print(f"FHIR server error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
