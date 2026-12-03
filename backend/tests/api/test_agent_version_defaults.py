from types import SimpleNamespace
from importlib import import_module

import pytest
from fastapi import HTTPException

from app.api.v1 import agent as agent_api
from app.services.timetable_service import TimetableService


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("route_name", "module_path", "class_name", "method_name"),
    [
        ("evaluate_pareto_frontier", "app.services.pareto_optimizer", "ParetoOptimizer", "evaluate_timetable"),
        ("solve_hierarchically", "app.solver.hierarchical_decomposer", "HierarchicalDecomposer", "solve_hierarchically"),
    ],
)
async def test_solver_routes_do_not_fall_back_to_version_five(
    monkeypatch, route_name, module_path, class_name, method_name
):
    async def no_current_version(_db, _version_id):
        return None

    async def unexpected_solver_call(**_kwargs):
        raise AssertionError("solver must not run without a resolved tenant version")

    monkeypatch.setattr(TimetableService, "_resolve_version_id", no_current_version)
    solver_class = getattr(import_module(module_path), class_name)
    monkeypatch.setattr(solver_class, method_name, staticmethod(unexpected_solver_call))

    with pytest.raises(HTTPException) as error:
        await getattr(agent_api, route_name)(None, SimpleNamespace())

    assert error.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("route_name", "module_path", "class_name", "method_name"),
    [
        ("evaluate_pareto_frontier", "app.services.pareto_optimizer", "ParetoOptimizer", "evaluate_timetable"),
        ("solve_hierarchically", "app.solver.hierarchical_decomposer", "HierarchicalDecomposer", "solve_hierarchically"),
    ],
)
async def test_solver_routes_pass_through_resolved_version(
    monkeypatch, route_name, module_path, class_name, method_name
):
    async def resolve(_db, _version_id):
        return 73

    calls = []

    async def capture(**kwargs):
        calls.append(kwargs)
        return {"version_id": kwargs["version_id"]}

    monkeypatch.setattr(TimetableService, "_resolve_version_id", resolve)
    solver_class = getattr(import_module(module_path), class_name)
    monkeypatch.setattr(solver_class, method_name, staticmethod(capture))

    result = await getattr(agent_api, route_name)(None, SimpleNamespace())

    assert result["version_id"] == 73
    assert calls[0]["version_id"] == 73


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("route_name", "payload"),
    [
        ("publish_multi_agent_timetable", {"entries": [{"section": "II A"}]}),
        ("create_ephemeral_branch", {"branch_name": "dry-run"}),
        ("dispatch_timetable_pdfs", {}),
    ],
)
async def test_agent_data_routes_fail_closed_without_a_tenant_version(
    monkeypatch, route_name, payload
):
    async def no_current_version(_db, _version_id):
        return None

    async def unexpected_downstream(*_args, **_kwargs):
        raise AssertionError("operation must not run without a resolved version")

    monkeypatch.setattr(TimetableService, "_resolve_version_id", no_current_version)
    if route_name == "publish_multi_agent_timetable":
        monkeypatch.setattr(agent_api, "_validate_builder_candidate_coverage", unexpected_downstream)
    elif route_name == "create_ephemeral_branch":
        engine = import_module("app.services.ephemeral_branch_engine").EphemeralBranchEngine
        monkeypatch.setattr(engine, "create_ephemeral_branch", staticmethod(unexpected_downstream))
    else:
        notifier = import_module(
            "app.services.notifications.targeted_notification_agent"
        ).TargetedTimetableNotificationAgent
        monkeypatch.setattr(
            notifier, "dispatch_faculty_schedule_pdfs", staticmethod(unexpected_downstream)
        )

    with pytest.raises(HTTPException) as error:
        await getattr(agent_api, route_name)(payload, SimpleNamespace())

    assert error.value.status_code == 404
