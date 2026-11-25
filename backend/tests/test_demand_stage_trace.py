from backend.solver.demand_stage_trace import build_demand_stage_trace


def _component(periods=2):
    return {
        "section_id": "II A",
        "section_record_id": 17,
        "section_subject_record_id": 99,
        "subject_record_id": 12,
        "subject_code": "CS101",
        "activity_type": "L",
        "subject_type": "L",
        "slots_needed": periods,
        "total_slots_needed": periods,
    }


def test_trace_records_distinct_demand_stage_totals_and_exact_identity_delta():
    source = [_component(2)]
    wizard = [_component(3)]
    solver_report = {
        "total_normalized_demand": 3,
        "section_details": [{"section_name": "II A", "items": [{
            "section_subject_record_id": 99,
            "subject_code": "CS101",
            "activity_type": "L",
            "normalized_required_periods": 3,
        }]}],
    }
    acceptance_report = {
        "total_normalized_demand": 3,
        "section_details": [{"section_name": "II A", "items": [{
            "section_subject_record_id": 99,
            "subject_code": "CS101",
            "activity_type": "L",
            "normalized_required_periods": 3,
        }]}],
    }

    trace = build_demand_stage_trace(
        source_components=source,
        wizard_components=wizard,
        solver_demand_report=solver_report,
        acceptance_demand_report=acceptance_report,
        profile="TEST",
    )

    assert [item["periods"] for item in trace["stages"]] == [2, 3, 3, 3]
    assert [item["period_delta"] for item in trace["stage_deltas"]] == [1, 0, 0]
    assert trace["source_to_wizard_component_deltas"] == [{
        "identity": "source:99:L",
        "source_periods": 2,
        "wizard_periods": 3,
        "delta_periods": 1,
    }]
    assert all(len(item["snapshot_sha256"]) == 64 for item in trace["stages"])


def test_trace_is_observational_and_flags_components_without_exact_identity():
    source = [_component(2)]
    wizard = [{"section_id": "II A", "subject_code": "CUSTOM", "subject_type": "L",
               "total_slots_needed": 4}]

    trace = build_demand_stage_trace(
        source_components=source,
        wizard_components=wizard,
        solver_demand_report=None,
        acceptance_demand_report={"total_normalized_demand": 4, "section_details": []},
        profile="PROVISIONAL_CLASS_COVERAGE_ONLY",
    )

    assert [item["periods"] for item in trace["stages"]] == [2, 4, 4]
    assert trace["stage_deltas"][0]["period_delta"] == 2
    assert trace["source_to_wizard_component_deltas"] == []
    assert trace["unmatched_source_component_count"] == 1
    assert trace["unmatched_wizard_component_count"] == 1

