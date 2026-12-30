import pytest
from app.models.faculty import Faculty
from app.schemas.faculty import FacultyBase, FacultyCreate, FacultyUpdate, FacultyResponse
from backend.solver.constraints import ConstraintRules


class TestFacultyCadresAndReliefHours:
    """Verifies the 11 normalized cadres, relief credits, and workload formulation."""

    def test_cadre_limits_and_relief_constants_exist(self):
        assert hasattr(ConstraintRules, "FACULTY_CADRE_LIMITS")
        assert hasattr(ConstraintRules, "ADMINISTRATIVE_RELIEF_HOURS")
        assert len(ConstraintRules.FACULTY_CADRE_LIMITS) >= 11
        assert len(ConstraintRules.ADMINISTRATIVE_RELIEF_HOURS) >= 7

    def test_all_11_cadres_present(self):
        expected_keys = [
            "DEAN", "ERA", "HOD", "ACADEMIC_LEAD", "ASSOC_PROF",
            "ASST_PROF_SR_ADMIN", "ASST_PROF_SR", "ASST_PROF",
            "CONTRACT", "TEACHING_ASSOCIATE", "TA"
        ]
        for key in expected_keys:
            assert key in ConstraintRules.FACULTY_CADRE_LIMITS
            info = ConstraintRules.FACULTY_CADRE_LIMITS[key]
            assert "min" in info and "max" in info and "absolute_max" in info
            assert info["min"] <= info["max"] <= info["absolute_max"]

    def test_calculate_prescribed_workload_base(self):
        # Base workload without admin role or extra relief
        asst_prof_load = ConstraintRules.calculate_prescribed_workload(cadre="Assistant Professor")
        assert asst_prof_load == 18

        assoc_prof_load = ConstraintRules.calculate_prescribed_workload(cadre="Associate Professor")
        assert assoc_prof_load == 14

        dean_load = ConstraintRules.calculate_prescribed_workload(cadre="Dean")
        assert dean_load == 6

    def test_calculate_prescribed_workload_admin_relief(self):
        # Base 16h with Dean relief (R_admin = 12h) -> max 4h
        prescribed_dean = ConstraintRules.calculate_prescribed_workload(
            base_rank="Assistant Professor", admin_role="DEAN"
        )
        assert prescribed_dean == 4

        # Base 16h with HoD relief (R_admin = 8h) -> max 8h
        prescribed_hod = ConstraintRules.calculate_prescribed_workload(
            base_rank="Assistant Professor", admin_role="HOD"
        )
        assert prescribed_hod == 8

        # Base 16h with Academic Lead relief (R_admin = 4h) -> max 12h
        prescribed_lead = ConstraintRules.calculate_prescribed_workload(
            base_rank="Assistant Professor", admin_role="ACADEMIC_LEAD"
        )
        assert prescribed_lead == 12

    def test_calculate_prescribed_workload_custom_relief(self):
        # Base 16h with explicit relief_hours = 5 -> max 13h (from 18h asst prof)
        prescribed_custom = ConstraintRules.calculate_prescribed_workload(
            base_rank="Assistant Professor", relief_hours=5
        )
        assert prescribed_custom == 13

        # Minimum floor clamp (at least 2 hours)
        prescribed_floor = ConstraintRules.calculate_prescribed_workload(
            base_rank="Assistant Professor", admin_role="DEAN", relief_hours=10
        )
        assert prescribed_floor >= 2

    def test_faculty_model_attributes(self):
        f = Faculty(
            name="Dr. Test Faculty",
            designation="Professor",
            cadre="HOD",
            admin_role="Head of Department",
            relief_hours=8,
            max_hours_per_week=10,
        )
        assert f.cadre == "HOD"
        assert f.admin_role == "Head of Department"
        assert f.relief_hours == 8
        assert f.max_hours_per_week == 10

    def test_faculty_pydantic_schemas(self):
        create_payload = {
            "name": "Dr. Lead Faculty",
            "designation": "Associate Professor",
            "cadre": "ACADEMIC_LEAD",
            "admin_role": "CAP Lead",
            "relief_hours": 4,
            "max_hours_per_week": 14,
            "max_daily_classes": 6,
        }
        f_create = FacultyCreate(**create_payload)
        assert f_create.cadre == "ACADEMIC_LEAD"
        assert f_create.admin_role == "CAP Lead"
        assert f_create.relief_hours == 4

        update_payload = {"relief_hours": 6}
        f_update = FacultyUpdate(**update_payload)
        assert f_update.relief_hours == 6

        resp = FacultyResponse(id=1, **create_payload)
        assert resp.id == 1
        assert resp.cadre == "ACADEMIC_LEAD"
