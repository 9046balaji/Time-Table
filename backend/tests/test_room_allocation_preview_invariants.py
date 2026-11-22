"""Negative coverage for the optional read-only room preview."""
import pytest

from app.services.physical_room_allocator import PhysicalRoomAllocator, preview_room_allocation


def entry(eid, section=1, subject=1, period=1, kind="L", **kwargs):
    return dict(id=eid, section_id=section, subject_id=subject, day="MON", period=period,
                entry_type=kind, slot_type=kind, is_lab=kind == "P", gpu_required=False,
                student_count=20, subject_code="TEST", anchor_room_code=None, **kwargs)


def room(rid=1, kind="classroom", gpu=False, capacity=30):
    return dict(id=rid, code=str(rid), room_type=kind, gpu_capable=gpu, capacity=capacity)


def test_no_compatible_room_is_accounted_for():
    result = preview_room_allocation([entry(1)], [])
    assert result.allocated_count == 0
    assert result.unallocated_count == 1
    assert result.unallocated_entry_ids == [1]


def test_library_and_self_learning_are_excluded_not_assigned():
    result = preview_room_allocation([entry(1, kind="LIBRARY"), entry(2, section=2, kind="SL")], [room()])
    assert result.assignments == {}
    assert result.excluded_count == 2
    assert result.unallocated_count == 0


def test_required_gpu_cannot_fall_back_to_cpu_lab():
    e = entry(1, kind="P")
    e["gpu_required"] = True
    result = preview_room_allocation([e], [room(kind="computer_lab")])
    assert result.unallocated_count == 1


def test_exact_lab_pair_has_continuity_and_reserves_second_period():
    result = preview_room_allocation([entry(1, kind="P"), entry(2, period=2, kind="P"),
                                      entry(3, section=2, period=2, kind="P")], [room(kind="computer_lab")])
    assert result.assignments == {1: 1, 2: 1}
    assert result.unallocated_entry_ids == [3]


def test_three_period_practical_is_rejected():
    result = preview_room_allocation([entry(p, period=p, kind="P") for p in (1, 2, 3)], [room(kind="computer_lab")])
    assert result.unallocated_count == 3


def test_distinct_course_does_not_inherit_previous_room_suitability():
    second = entry(2, subject=2, period=2, kind="P")
    second["gpu_required"] = True
    result = preview_room_allocation([entry(1, kind="P"), second], [room(kind="computer_lab")])
    assert result.assignments == {1: 1}
    assert result.unallocated_entry_ids == [2]


def test_theory_component_of_lab_subject_needs_classroom():
    e = entry(1)
    e["is_lab"] = True
    result = preview_room_allocation([e], [room(kind="computer_lab")])
    assert result.unallocated_count == 1


def test_section_overlap_fails_closed():
    with pytest.raises(ValueError, match="Section overlap"):
        preview_room_allocation([entry(1), entry(2)], [room()])


@pytest.mark.asyncio
async def test_foreign_version_rejected_before_reading_entries():
    class Result:
        def scalar_one_or_none(self):
            return None
    class Session:
        calls = 0
        async def execute(self, *args, **kwargs):
            self.calls += 1
            return Result()
    session = Session()
    with pytest.raises(ValueError, match="unavailable"):
        await PhysicalRoomAllocator.allocate_rooms_for_version(session, 99, 2)
    assert session.calls == 1
