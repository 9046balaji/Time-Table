# Course overlap does not authorize combined teaching

Status: implemented safety correction, 20 November 2026.

Combined-cohort solver groups use only the directive's subject code/title.
The locally hardcoded cross-course equivalence registry had no tenant,
semester, approval identity, effective dates, or provenance and is removed.
Normalized exact code/title and established legacy subject-name synonyms
remain supported. Substring matching cannot authorize different subjects.

The read-only reconciler may return sorted shared-course candidates for
academic review. It never chooses one as equivalent to a missing target and
does not inject candidates into solver input. Its former aligned count is
retained as zero for compatibility; review_required_count describes the
actual outcome. Empty/single-member directives cannot pass parity.

No new approval mechanism is invented here. A future cross-course mapping
must use the policy authority boundary and exact member/component bindings
before it can affect synchronization or conflict exemptions. The caller's
institution must remain explicit; these diagnostics do not change session
tenant settings or write data.
