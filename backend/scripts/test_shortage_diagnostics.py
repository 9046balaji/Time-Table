import asyncio
from app.core.database import async_session_factory
from app.services.faculty_shortage_diagnostics import FacultyShortageDiagnostics

async def run():
    async with async_session_factory() as db:
        res = await FacultyShortageDiagnostics.diagnose_all_missing_mappings(db, institution_id=1)
        print("Total unstaffed components:", res["total_unstaffed_components"])
        print("Category summary:", res["category_summary"])
        print("Rejection reason summary:", res["rejection_reason_summary"])
        print("\nSample Academic Diagnostics:")
        academic_samples = [d for d in res["diagnostics"] if d["category"] == "ACADEMIC_DEPARTMENTAL"][:5]
        for s in academic_samples:
            print(f"- {s['section_name']:<12} | {s['subject_code']:<8} | {s['primary_rejection_reason']:<25} | Notes: {s['notes']}")
            if s["rejections"]:
                for r in s["rejections"][:2]:
                    print(f"    * {r['faculty_name']}: {r['reason']} ({r['detail'][:60]}...)")

if __name__ == "__main__":
    asyncio.run(run())
