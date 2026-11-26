# Provisional ACSE policy profile — review only

`profile.json` is a versioned, verification-only reconstruction of selected
historical evidence. It is **not** a University approval, a current-semester
policy, a production import file, or an input to the timetable solver.

The profile scope is deliberately `UNSET`. All 13 topics now have a
configurable draft scenario entry: where the source supports a narrow
parameter candidate it is recorded; where evidence conflicts or required
identities/units are missing, the profile lists named alternatives and a
blocking placeholder. Eleven topics remain `UNSET` at the exact P02 parameter
level. `LAB_SPAN` and `MINORS` contain narrowly bounded `DRAFT/UNAPPROVED`
candidate parameters based on repeated historical observations. They still
have explicit conflicts and open owner decisions. Their presence does not
resolve policy applicability, section scope or exceptions. P02 parameter
schema checks only verify representability; they do not establish validity or
approval.

To prepare a later owner review, edit a new version of `profile.json`, preserve
the source references and conflicts, and record authorized decisions through
the normal authenticated P02 workflow. Do not change a status to `APPROVED` in
this file. There is no profile importer and no path from this JSON to
`ApprovedAcademicPolicySnapshot`.

Validate the artifact with:

```powershell
conda run --no-capture-output -n heart python -m pytest backend/tests/test_provisional_acse_policy_profile.py -v --tb=short
```

The validator checks the review artifact's structure, provenance links,
fail-closed status, alternatives and fixture-only fallbacks. Its explicit
`build_synthetic_scenario()` interface requires a `synthetic-` ID and a choice
for every P02 topic (`profile_candidate`, a named alternative,
`synthetic_test_fallback`, or `UNSET`). Scenario values can only be read with
`for_test()` for isolated simulation code. The resulting type is not a mapping
or `ApprovedAcademicPolicySnapshot`; it permanently reports unapproved and
nonpublishable, and both promotion methods raise. This interface does not
approve, import, dispatch or publish policy. Synthetic fallback references
point to `backend/tests/wizard_persistence_support.py`; they are test
arrangements, not proposed institutional policy.
