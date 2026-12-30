"""Phase 8 CLI for auditing and idempotently reconciling master data and historical snapshots.

Defaults to --dry-run (read-only). Pass --apply only against an authorized or isolated DB.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

async def _run(institution_id: int, apply: bool) -> dict:
    from app.core.database import AsyncSessionLocal
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
    from app.services.master_data_reconciliation_service import (
        MasterDataReconciliationService,
    )

    dry_run = not apply
    token = set_current_institution_id(institution_id)
    try:
        async with AsyncSessionLocal() as db:
            audit = await MasterDataReconciliationService.audit_master_data(db, institution_id)
            mfa_result = await MasterDataReconciliationService.reconcile_multi_faculty_assignments(
                db, institution_id, dry_run=dry_run
            )
            snap_result = await MasterDataReconciliationService.backfill_historical_snapshots(
                db, institution_id, dry_run=dry_run
            )
            if apply:
                await db.commit()
            else:
                await db.rollback()
            return {
                "mode": "apply" if apply else "dry_run",
                "audit": audit,
                "multi_faculty_reconciliation": mfa_result,
                "historical_snapshot_backfill": snap_result,
            }
    finally:
        reset_current_institution_id(token)


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 8 Master Data Reconciliation CLI")
    parser.add_argument("--institution-id", type=int, default=1)
    parser.add_argument("--apply", action="store_true", help="Commit changes (default is dry-run)")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    report = asyncio.run(_run(args.institution_id, args.apply))
    rendered = json.dumps(report, indent=2, default=str)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
