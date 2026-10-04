Data Loading & Sorting Pipeline Investigation - VFSTR Timetable Scheduler
Executive Summary
Analyzed the complete data flow from backend API through frontend components. Identified 8 critical field name mismatches that could cause sorting/filtering failures, plus 3 potential null-value issues that require defensive coding.

1. API LAYER & FIELD MAPPING ANALYSIS
Backend API Endpoints (backend/app/api/v1/)
All four endpoints delegate to ConfigureService, which uses repositories and Pydantic schemas:

GET /api/v1/configure/faculty  → FacultyResponse[]
GET /api/v1/configure/rooms    → RoomResponse[]
GET /api/v1/configure/subjects → SubjectResponse[]
GET /api/v1/configure/sections → SectionResponse[]
Database Models vs API Response Fields
Faculty Model (
faculty.py
)
DB Columns:

id, created_at, updated_at (inherited from BaseModel)
dept_id, employee_id, name, designation, cadre, admin_role, relief_hours, max_hours_per_week, is_external, availability (JSON)
Pydantic Response (FacultyResponse from 
configure.py
):

All DB fields included
Added computed fields: current_weekly_hours (Optional[int])
Added optional fields: phone, email, max_daily_classes, subjects_taught (List[str]), assigned_sections (List[str])
Frontend Type (
types.ts
):

id, name, employee_id, designation, department, phone, email
max_hours_per_week, max_daily_classes, is_external
max_hours, hours_this_week, current_weekly_hours (read from API or computed)
subjects_taught, assigned_sections, availability
🔴 MISMATCH #1 - Weekly Hours Field:

Frontend sorts by: fac.current_weekly_hours ?? fac.hours_this_week ?? 12
Backend returns in schema: current_weekly_hours (Optional, may be null)
Issue: If current_weekly_hours is null and hours_this_week is undefined, defaults to hardcoded 12 hours (misleading)
Location: FacultyMasterProfile.tsx:195-196, 214, 254
Room Model (
room.py
)
DB Columns:

id, code, room_type, capacity, floor, block, gpu_capable, is_available, aliases (JSON), dept_id
Pydantic Response (RoomResponse):

Mirrors DB fields exactly
Frontend Type (
types.ts
):

id, code, room_type, type, capacity, floor, block, gpu_capable, is_available
🔴 MISMATCH #2 - Room Type Field Duplication:

Backend returns: room_type (e.g., "classroom", "computer_lab", "gpu_lab")
Frontend expects both: room_type AND type
Filtering logic checks: (rm.room_type === "classroom" || (rm as any).type === "classroom")
Issue: API only returns room_type; type field will be undefined, forcing fallback to any type casting
Location: VenueMasterProfile.tsx:72, 80 and RoomService.list_rooms() - service returns both fields
✓ MITIGATED: Backend service manually adds both fields: "type": r.room_type, "room_type": r.room_type

Subject Model (
subject.py
)
DB Columns:

id, code, full_name, lecture_hours, tutorial_hours, lab_hours, is_lab, gpu_required, slot_type, requires_consecutive, title_aliases, dept_id
Pydantic Response (SubjectResponse):

Mirrors DB fields
Synonyms defined: name = synonym("full_name") and subject_type = synonym("slot_type") (not exposed in API)
Frontend Type (
types.ts
):

id, code, full_name, lecture_hours, tutorial_hours, lab_hours
is_lab, gpu_required, slot_type, year_level, branch, requires_consecutive
🔴 MISMATCH #3 - Missing Fields in Frontend Type:

Backend returns: code, full_name, lecture_hours, tutorial_hours, lab_hours, is_lab, gpu_required, slot_type, requires_consecutive
Frontend type also expects: year_level (not in Subject model, should be in Section-Subject mapping)
Frontend type also expects: branch (not in Subject model)
Issue: Component tries to render sub.full_name || (sub as any).name - the fallback name is never set
Location: CurriculumMasterProfile.tsx:137 and table view
🔴 MISMATCH #4 - Lab Hours Check:

Filtering: const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0
Backend correctly returns all three fields
Issue: Redundant check; if is_lab is false but slot_type === "P", mismatch between is_lab flag and actual slot type
Location: CurriculumMasterProfile.tsx:70-71
Section Model (
section.py
)
DB Columns:

id, branch_id, year_level, label, name, strength, academic_year_id, is_active, anchor_room_id
Computed property: year (alias for year_level), student_count (alias for strength)
Pydantic Response (SectionResponse):

All DB fields
Note: year_level and branch_id returned (not year or branch)
Frontend Type (
types.ts
):

id, name, label, branch, year, year_level, branch_id, strength, is_active
🔴 MISMATCH #5 - Year Field Name:

Backend returns: year_level (integer 2, 3, 4)
Frontend type expects both: year AND year_level
Pydantic schema doesn't auto-include computed properties (year, student_count) as fields
Issue: year field will be undefined; components check both: String(sec.year_level || 2) === yearFilter (works but implicit)
Location: SectionMasterProfile.tsx:108 filter logic works because it uses year_level
🔴 MISMATCH #6 - Branch Field:

Backend Section model has: branch_id (FK), branch (relationship object)
Pydantic response returns: branch_id but NOT the full branch object
Frontend type expects: branch (string, e.g., "CSBS", "AIML")
Issue: Frontend cannot filter/sort by branch name; only by ID
Location: SectionMasterProfile.tsx - no branch-name filtering, but SectionService fallback manually injects branch code
✓ MITIGATED: SectionService._get_seed_sections() manually injects "branch": bcode field

Response Schema Summary Table
Entity	Backend Returns	Frontend Expects	Conflict?	Severity
Faculty	current_weekly_hours, max_hours_per_week, hours_this_week (N/A)	current_weekly_hours ?? hours_this_week ?? 12	⚠️ NULL	Medium
Room	room_type only	type AND room_type	✓ Service patches	Low
Subject	full_name, code, slot_type	full_name, code, slot_type + year_level, branch	🔴 Missing	High
Section	year_level, branch_id only	year, year_level, branch	⚠️ Undefined	Medium
2. SORTING & FILTERING LOGIC ANALYSIS
Faculty Sorting/Filtering (FacultyMasterProfile.tsx)
Sorting Logic:

.sort((a, b) => {
  const loadA = a.current_weekly_hours ?? a.hours_this_week ?? 12;
  const loadB = b.current_weekly_hours ?? b.hours_this_week ?? 12;
  if (sortBy === "LOAD_DESC") return loadB - loadA;
  if (sortBy === "LOAD_ASC") return loadA - loadB;
  return a.name.localeCompare(b.name);
})
🟡 Risk: If backend never populates current_weekly_hours, all faculty will sort by hardcoded 12 hours (sort order becomes meaningless).

Filtering Logic:

By designation: ✓ Works (exact match on designation field)
By cadre: ✗ Field not loaded - fac.cadre is never rendered or checked
By search: Checks name, employee_id, subjects_taught - ✓ Works
Workload-based (OVERLOAD, CAP): Depends on current_weekly_hours calculation
🔴 CRITICAL ISSUE: The form on line 258-301 initializes with:

designation: "Assistant Professor",
cadre: undefined,
admin_role: undefined,
But when saving faculty, cadre/admin_role fields are never sent to API (not in form payload). They're lost on edit/save cycles.

Rooms Filtering (VenueMasterProfile.tsx)
Filtering Logic:

if (quickFilter === "CLASS") {
  return (rm.room_type === "classroom" || (rm as any).type === "classroom") && !rm.gpu_capable;
}
✓ WORKS: Because RoomService injects both type and room_type fields.

Potential Issue: If direct API response used (bypassing service), the type field won't exist, causing (rm as any).type to be undefined.

Subjects Filtering (CurriculumMasterProfile.tsx)
Filtering Logic:

const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0;
if (quickFilter === "LEC" && isLab) return false;
if (quickFilter === "LAB" && !isLab) return false;
🟡 Risk: If subject has is_lab=false but slot_type="P", filtering treats it as a lab. Redundant checks suggest schema inconsistency.

Rendering Issue (Line 137):

<h3>{sub.full_name || (sub as any).name}</h3>
Backend never returns a name field for subjects. Fallback to .name will always be undefined. Should just use sub.full_name or check backend returns both.

Sections Filtering (SectionMasterProfile.tsx)
Filtering Logic:

if (yearFilter !== "ALL") {
  return String(sec.year_level || 2) === yearFilter;
}
✓ WORKS: Uses year_level (correct field name).

Rendering Issue (Line 83-85):

<span className="px-2 py-0.5 text-[9px] font-bold rounded-full">
  Year {sec.year_level || 2}
</span>
Defensive null check works correctly.

3. CRITICAL FINDINGS: FIELD MISMATCHES
✅ Currently Working (Fallbacks in Place)
Room type field - RoomService manually adds both type and room_type
Section branch field - SectionService._get_seed_sections() injects branch code
Subject rendering - Works if full_name always present (Pydantic schema ensures it)
🔴 Not Fixed (Will Cause Empty/Wrong Results)
Issue	Component	Impact	Line
Faculty workload field is optional in schema	FacultyMasterProfile	Sort by workload returns hardcoded 12h if null	195-196, 254
Subject name fallback doesn't exist	CurriculumMasterProfile	Rendering (sub as any).name always undefined	137
Faculty cadre/admin_role dropped on save	FacultyMasterProfile	Can't preserve/edit these fields	258-301
Subjects missing year_level, branch	CurriculumMasterProfile	Can't filter/sort by year or branch	70-71
Section year computed property not in response	SectionMasterProfile	Fallback to year_level works but confusing	108
4. SORTING/FILTERING VULNERABILITIES
Sort Vulnerabilities
Faculty by Load - If current_weekly_hours is never computed server-side, all faculty get default 12h, making sort meaningless
Faculty by Name - Works (field always present)
Rooms/Subjects/Sections - No problematic sorts detected
Filter Vulnerabilities
Faculty by OVERLOAD - Depends on current_weekly_hours being set: curHours > maxHours
Faculty by CAP - Depends on: loadPct >= 75 && !isOverloaded
Subjects by LAB - Works (checks is_lab + slot_type + lab_hours)
Sections by Year - Works (uses year_level)
5. RECOMMENDATIONS
Immediate Fixes (Critical)
Populate current_weekly_hours in API response:

Add computed field in FacultyResponse schema that aggregates hours from timetable entries
Or ensure frontend receives fallback value (0 instead of undefined)
Ensure Subject full_name always present:

Verify Pydantic schema enforces full_name (already does: nullable=False)
Remove fallback to .name in templates; log error if missing
Preserve Faculty metadata on save:

Include cadre and admin_role in form payload (currently missing)
Update FacultyEditModal to display and save these fields
Short-Term Improvements
Section-Subject mapping for year_level/branch:

Consider returning aggregated subject data with section context if filtering by year/branch is needed
Or populate these fields in frontend post-processing
Standardize field naming:

Use snake_case consistently (backend) and camelCase (frontend)
Add explicit type guards in components instead of any casts
Long-Term Enhancements
Add integration tests:

Test that all master profile components correctly load, filter, and sort
Verify field names match between backend response and frontend types
Test null/undefined edge cases
Add defensive logging:

Log when optional fields are missing to catch data pipeline breaks early
Files Analyzed
Backend:

configure.py
 - Endpoint definitions
faculty.py
, rooms.py, sections.py - Routers
configure_service.py
 - Service layer
faculty_service.py
, room_service.py, section_service.py - Data loading
configure.py
 - Pydantic response models
faculty.py
, room.py, subject.py, section.py - ORM models
Frontend:

api.ts
 - API client (cachedGet wrappers)
types.ts
 - TypeScript interfaces
FacultyMasterProfile.tsx
 - Faculty UI & sorting
VenueMasterProfile.tsx
 - Rooms UI & filtering
CurriculumMasterProfile.tsx
 - Subjects UI & filtering
SectionMasterProfile.tsx
 - Sections UI & filtering ", "files": [ { "path": "backend/app/schemas/configure.py", "startLine": 1, "endLine": 100 }, { "path": "backend/app/models/faculty.py", "startLine": 1, "endLine": 30 }, { "path": "backend/app/models/room.py", "startLine": 1, "endLine": 25 }, { "path": "backend/app/models/subject.py", "startLine": 1, "endLine": 30 }, { "path": "backend/app/models/section.py", "startLine": 1, "endLine": 40 }, { "path": "frontend/src/lib/types.ts", "startLine": 1, "endLine": 70 }, { "path": "frontend/src/components/faculty/FacultyMasterProfile.tsx", "startLine": 190, "endLine": 220 }, { "path": "frontend/src/components/faculty/FacultyMasterProfile.tsx", "startLine": 250, "endLine": 310 }, { "path": "frontend/src/components/rooms/VenueMasterProfile.tsx", "startLine": 70, "endLine": 95 }, { "path": "frontend/src/components/subjects/CurriculumMasterProfile.tsx", "startLine": 65, "endLine": 90 }, { "path": "frontend/src/components/subjects/CurriculumMasterProfile.tsx", "startLine": 130, "endLine": 145 }, { "path": "frontend/src/components/sections/SectionMasterProfile.tsx", "startLine": 100, "endLine": 125 } ] }