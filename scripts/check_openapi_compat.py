"""OpenAPI breaking-change checker against an approved baseline schema.

Detects:
- removed endpoints or HTTP methods,
- newly required request-body fields or parameters,
- incompatible request/response field types,
- narrowed enum values,
- removed response properties,
- changed authentication (`security`) requirements,
while allowing backward-compatible additions (new routes, optional fields, expanded enums).
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})


def _load_schema(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"OpenAPI baseline/target not found: {path}")
    if path.suffix.lower() == ".csv":
        paths: dict[str, dict[str, Any]] = {}
        with path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                m = str(r.get("method") or "").strip().lower()
                p = str(r.get("path") or "").strip()
                if m in HTTP_METHODS and p:
                    paths.setdefault(p, {})[m] = {}
        return {"paths": paths, "components": {"schemas": {}}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("paths"), dict):
        raise ValueError(f"Unsupported OpenAPI format in {path}")
    return data


def _resolve_ref(schema: dict[str, Any], node: Any) -> dict[str, Any]:
    if not isinstance(node, dict):
        return {}
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
        name = ref.rsplit("/", 1)[-1]
        return (schema.get("components") or {}).get("schemas", {}).get(name) or {}
    return node


def _extract_json_schema(spec: dict[str, Any], content: Any) -> dict[str, Any]:
    if not isinstance(content, dict):
        return {}
    app_json = content.get("application/json") or {}
    return _resolve_ref(spec, app_json.get("schema"))


def _extract_ops(spec: dict[str, Any]) -> set[tuple[str, str]]:
    ops: set[tuple[str, str]] = set()
    for path, methods in (spec.get("paths") or {}).items():
        if isinstance(methods, dict):
            for m in methods:
                if m.lower() in HTTP_METHODS:
                    ops.add((m.upper(), path))
    return ops


def compare_operations(baseline: set[tuple[str, str]], current: set[tuple[str, str]]) -> dict[str, Any]:
    removed = sorted(f"{m} {p}" for m, p in (baseline - current))
    added = sorted(f"{m} {p}" for m, p in (current - baseline))
    return {
        "baseline_count": len(baseline),
        "current_count": len(current),
        "removed_breaking": removed,
        "added_non_breaking": added,
        "compatible": len(removed) == 0,
    }


def _check_obj_compat(
    op_label: str,
    direction: str,
    base_spec: dict[str, Any],
    curr_spec: dict[str, Any],
    base_s: dict[str, Any],
    curr_s: dict[str, Any],
    breaking: list[str],
) -> None:
    bs = _resolve_ref(base_spec, base_s)
    cs = _resolve_ref(curr_spec, curr_s)
    if not bs or not cs:
        return
    bt, ct = bs.get("type"), cs.get("type")
    if bt and ct and bt != ct:
        breaking.append(f"{op_label} [{direction}]: type changed {bt} -> {ct}")
        return
    be, ce = bs.get("enum"), cs.get("enum")
    if isinstance(be, list) and isinstance(ce, list):
        narrowed = [v for v in be if v not in ce]
        if narrowed:
            breaking.append(f"{op_label} [{direction}]: enum narrowed (removed {narrowed})")

    b_props = bs.get("properties") if isinstance(bs.get("properties"), dict) else {}
    c_props = cs.get("properties") if isinstance(cs.get("properties"), dict) else {}
    b_req = set(bs.get("required") or [])
    c_req = set(cs.get("required") or [])

    if direction == "request":
        new_req = sorted(c_req - b_req)
        if new_req:
            breaking.append(f"{op_label} [request]: newly required field(s) {new_req}")
    elif direction.startswith("response"):
        removed_props = sorted(set(b_props.keys()) - set(c_props.keys()))
        if removed_props:
            breaking.append(f"{op_label} [response]: removed property(ies) {removed_props}")

    for pname in set(b_props.keys()) & set(c_props.keys()):
        bp = _resolve_ref(base_spec, b_props[pname])
        cp = _resolve_ref(curr_spec, c_props[pname])
        pt_b, pt_c = bp.get("type"), cp.get("type")
        if pt_b and pt_c and pt_b != pt_c:
            breaking.append(f"{op_label} [{direction}.{pname}]: type changed {pt_b} -> {pt_c}")
        if isinstance(bp.get("enum"), list) and isinstance(cp.get("enum"), list):
            removed_vals = [v for v in bp["enum"] if v not in cp["enum"]]
            if removed_vals:
                breaking.append(f"{op_label} [{direction}.{pname}]: enum narrowed (removed {removed_vals})")


def compare_specs(
    base_spec: dict[str, Any],
    curr_spec: dict[str, Any],
    runtime_routes: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    base_ops = _extract_ops(base_spec)
    curr_ops = _extract_ops(curr_spec)
    removed_all = sorted(base_ops - curr_ops)
    removed_breaking_pairs: list[tuple[str, str]] = []
    removed_hidden_live: list[str] = []
    for m, p in removed_all:
        if runtime_routes is not None and (m, p) in runtime_routes:
            removed_hidden_live.append(f"{m} {p}")
        else:
            removed_breaking_pairs.append((m, p))
    removed = [f"{m} {p}" for m, p in removed_breaking_pairs]
    added = sorted(f"{m} {p}" for m, p in (curr_ops - base_ops))
    breaking: list[str] = [f"Removed operation: {op}" for op in removed]

    for method, path in sorted(base_ops & curr_ops):
        ml = method.lower()
        bo = (base_spec["paths"][path] or {}).get(ml) or {}
        co = (curr_spec["paths"][path] or {}).get(ml) or {}
        op_label = f"{method} {path}"

        # Auth change
        b_sec = bo.get("security")
        c_sec = co.get("security")
        if b_sec is not None and c_sec is not None and b_sec != c_sec:
            breaking.append(f"{op_label} [auth]: security requirement changed")

        # Newly required query/path/header parameter
        b_params = {(p.get("in"), p.get("name")): bool(p.get("required")) for p in (bo.get("parameters") or []) if isinstance(p, dict)}
        for p in (co.get("parameters") or []):
            if not isinstance(p, dict):
                continue
            key = (p.get("in"), p.get("name"))
            if bool(p.get("required")) and not b_params.get(key, False):
                breaking.append(f"{op_label} [param:{key[0]}.{key[1]}]: newly required parameter")

        # Request body schema
        b_req_s = _extract_json_schema(base_spec, (bo.get("requestBody") or {}).get("content"))
        c_req_s = _extract_json_schema(curr_spec, (co.get("requestBody") or {}).get("content"))
        if b_req_s and c_req_s:
            _check_obj_compat(op_label, "request", base_spec, curr_spec, b_req_s, c_req_s, breaking)

        # 200/201 response schema
        for code in ("200", "201"):
            b_res_s = _extract_json_schema(base_spec, ((bo.get("responses") or {}).get(code) or {}).get("content"))
            c_res_s = _extract_json_schema(curr_spec, ((co.get("responses") or {}).get(code) or {}).get("content"))
            if b_res_s and c_res_s:
                _check_obj_compat(op_label, f"response.{code}", base_spec, curr_spec, b_res_s, c_res_s, breaking)

    return {
        "baseline_count": len(base_ops),
        "current_count": len(curr_ops),
        "removed_breaking": removed,
        "removed_from_schema_but_live": removed_hidden_live,
        "added_non_breaking": added,
        "breaking_changes": breaking,
        "compatible": len(breaking) == 0,
    }


def _load_runtime_routes(path: Path) -> set[tuple[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    routes: set[tuple[str, str]] = set()
    if isinstance(data, list):
        for item in data:
            if isinstance(item, list) and len(item) == 2:
                routes.add((str(item[0]).upper(), str(item[1])))
            elif isinstance(item, dict) and item.get("method") and item.get("path"):
                routes.add((str(item["method"]).upper(), str(item["path"])))
    return routes


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    runtime_routes: set[tuple[str, str]] | None = None
    if "--runtime-routes" in args:
        idx = args.index("--runtime-routes")
        if idx + 1 >= len(args):
            print("Usage: python scripts/check_openapi_compat.py <baseline.json|csv> <current.json|csv> [--runtime-routes <routes.json>]")
            return 2
        runtime_routes = _load_runtime_routes(Path(args[idx + 1]))
        del args[idx : idx + 2]
    if len(args) < 2:
        print("Usage: python scripts/check_openapi_compat.py <baseline.json|csv> <current.json|csv> [--runtime-routes <routes.json>]")
        return 2
    base_spec = _load_schema(Path(args[0]))
    curr_spec = _load_schema(Path(args[1]))
    report = compare_specs(base_spec, curr_spec, runtime_routes=runtime_routes)
    print(json.dumps(report, indent=2))
    return 0 if report["compatible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
