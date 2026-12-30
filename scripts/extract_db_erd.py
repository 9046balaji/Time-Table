#!/usr/bin/env python3
"""Extract real SQLAlchemy metadata ERD (Mermaid + summary JSON).

Reads backend.app.models.base.Base.metadata directly (never touches live DB).
Outputs:
  - docs/architecture/evidence/db_schema_summary.json (all 76 tables, 333 FKs)
  - docs/architecture/source/database_erd_core.mmd (readable core multi-tenant ERD)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.models.base import Base  # noqa: E402
import app.models  # noqa: F401,E402

OUT_JSON = REPO_ROOT / "docs" / "architecture" / "evidence" / "db_schema_summary.json"
OUT_MMD = REPO_ROOT / "docs" / "architecture" / "source" / "database_erd_core.mmd"

CORE_TABLES = [
    "institutions",
    "campuses",
    "departments",
    "programs",
    "academic_years",
    "branches",
    "sections",
    "subjects",
    "section_subjects",
    "faculty",
    "rooms",
    "time_slots",
    "timetable_versions",
    "timetable_entries",
    "timetable_entry_faculty",
    "users",
    "solve_jobs",
    "solver_runs",
    "self_service_submissions",
    "substitute_offers",
    "audit_logs",
]


def _clean_type(col_type: object) -> str:
    raw = str(col_type).split("(")[0].lower()
    mapping = {
        "integer": "int",
        "biginteger": "bigint",
        "varchar": "string",
        "character varying": "string",
        "text": "text",
        "boolean": "bool",
        "datetime": "datetime",
        "timestamp": "timestamp",
        "json": "json",
        "jsonb": "jsonb",
        "float": "float",
        "numeric": "numeric",
        "date": "date",
        "time": "time",
    }
    return mapping.get(raw, raw.replace(" ", "_"))


def main() -> int:
    tables = Base.metadata.tables
    if not tables:
        print("ERROR: Zero SQLAlchemy tables found in Base.metadata", file=sys.stderr)
        return 1

    tenant_scoped = sorted(name for name, t in tables.items() if "institution_id" in t.columns)
    all_fks = 0
    table_summaries: dict[str, object] = {}
    for name in sorted(tables):
        t = tables[name]
        fks = sorted({f"{fk.column.table.name}.{fk.column.name}" for fk in t.foreign_keys})
        all_fks += len(t.foreign_keys)
        table_summaries[name] = {
            "columns": len(t.columns),
            "primary_key": [c.name for c in t.primary_key.columns],
            "tenant_scoped": "institution_id" in t.columns,
            "foreign_keys": fks,
        }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(
        json.dumps(
            {
                "source": "backend.app.models.base.Base.metadata",
                "total_tables": len(tables),
                "tenant_scoped_tables": len(tenant_scoped),
                "non_tenant_tables": sorted(set(tables) - set(tenant_scoped)),
                "total_foreign_keys": all_fks,
                "core_erd_tables": [t for t in CORE_TABLES if t in tables],
                "tables": table_summaries,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    core_set = {t for t in CORE_TABLES if t in tables}
    lines = [
        "%% Auto-generated from backend.app.models.base.Base.metadata",
        f"%% Full schema: {len(tables)} tables ({len(tenant_scoped)} tenant-scoped with institution_id), {all_fks} foreign keys",
        "erDiagram",
    ]
    for name in CORE_TABLES:
        if name not in tables:
            continue
        t = tables[name]
        lines.append(f"    {name} {{")
        shown = 0
        for col in t.columns:
            key_tag = "PK" if col.primary_key else ("FK" if col.foreign_keys else "")
            if key_tag or col.name in ("name", "code", "email", "role", "status", "day", "period", "institution_id"):
                suffix = f" {key_tag}" if key_tag else ""
                lines.append(f"        {_clean_type(col.type)} {col.name}{suffix}")
                shown += 1
            if shown >= 10:
                break
        lines.append("    }")

    seen_edges: set[tuple[str, str, str]] = set()
    for name in CORE_TABLES:
        if name not in tables:
            continue
        t = tables[name]
        for fk in t.foreign_keys:
            target = fk.column.table.name
            if target in core_set and target != name:
                edge = (target, name, fk.parent.name)
                if edge not in seen_edges:
                    seen_edges.add(edge)
                    # Skip repetitive institution_id fanout from every box so core hierarchy stays readable
                    if fk.parent.name == "institution_id" and name not in ("campuses", "departments", "users", "academic_years", "timetable_versions"):
                        continue
                    lines.append(f"    {target} ||--o{{ {name} : \"{fk.parent.name}\"")

    OUT_MMD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MMD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON.relative_to(REPO_ROOT).as_posix()}: {len(tables)} tables, {len(tenant_scoped)} tenant-scoped, {all_fks} FKs")
    print(f"Wrote {OUT_MMD.relative_to(REPO_ROOT).as_posix()}: {len(core_set)} core tables, {len(seen_edges)} FK relations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
