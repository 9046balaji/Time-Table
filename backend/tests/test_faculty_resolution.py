import asyncio
import json
import re
from pathlib import Path
import pytest
from main import AsyncSessionLocal
from app.models.faculty import Faculty
from sqlalchemy import select

def normalize_tokens(name: str):
    n = re.sub(r'^(dr\.|dr|prof\.|prof|mr\.|mr|ms\.|ms|mrs\.|mrs)\s*', '', name.strip(), flags=re.I)
    n = re.sub(r'[^a-zA-Z\s]', ' ', n)
    tokens = [t.lower() for t in n.split() if t.strip()]
    return tokens

def match_faculty(v7_name: str, db_faculty: list):
    v7_tokens = normalize_tokens(v7_name)
    if not v7_tokens:
        return None, 0.0, "empty"
        
    v7_str = "".join(v7_tokens)
    
    # 1. Exact token match
    for f in db_faculty:
        db_tokens = normalize_tokens(f.name)
        if db_tokens == v7_tokens:
            return f, 1.0, "exact"
            
    # 2. Exact alphanumeric match (ignoring spaces)
    for f in db_faculty:
        db_tokens = normalize_tokens(f.name)
        if "".join(db_tokens) == v7_str:
            return f, 1.0, "alphanumeric"
            
    # 3. Substring / Initial expansion match
    best_match = None
    best_score = 0.0
    best_reason = ""
    
    for f in db_faculty:
        db_tokens = normalize_tokens(f.name)
        if not db_tokens: continue
        
        # Check if single token matches significant name token
        if len(v7_tokens) == 1 and len(v7_tokens[0]) >= 5:
            if v7_tokens[0] in db_tokens:
                score = 0.95
                if score > best_score:
                    best_match, best_score, best_reason = f, score, f"single-token-in-db: {v7_tokens[0]}"
                    
        # Check initial + main name match:
        if len(v7_tokens) == 2 and len(v7_tokens[0]) <= 2 and len(v7_tokens[1]) >= 4:
            initial = v7_tokens[0]
            core = v7_tokens[1]
            if core in db_tokens and any(t.startswith(initial) for t in db_tokens if t != core):
                score = 0.95
                if score > best_score:
                    best_match, best_score, best_reason = f, score, f"initial-expansion: {initial}* + {core}"
                    
        # Reverse initial match:
        if all(t in db_tokens for t in v7_tokens if len(t) >= 4):
            score = 0.90
            if score > best_score:
                best_match, best_score, best_reason = f, score, "core-tokens-subset"
                
    return (best_match, best_score, best_reason) if best_match else (None, 0.0, "no-match")

async def test_v7_faculty_resolution():
    candidates = [
        Path(__file__).resolve().parents[1] / "data" / "v7_all_raw_faculty_names.json",
        Path(__file__).resolve().parents[2] / "data" / "v7_all_raw_faculty_names.json",
        Path("/app/data/v7_all_raw_faculty_names.json"),
    ]
    faculty_names_path = next((p for p in candidates if p.exists()), None)
    if not faculty_names_path or not faculty_names_path.exists():
        pytest.skip("v7_all_raw_faculty_names.json data file not found")

    with faculty_names_path.open("r", encoding="utf-8") as f:
        v7_names = json.load(f)
        
    db_facs = []
    try:
        async with AsyncSessionLocal() as session:
            res = await session.execute(select(Faculty))
            db_facs = res.scalars().all()
    except Exception:
        pass
    if not db_facs:
        from app.core.seed_cache import get_seed_data
        db_facs = [type('Fac', (), f) for f in get_seed_data()['faculty']]
        
    print(f"Testing resolution of {len(v7_names)} V7 faculty names against {len(db_facs)} DB faculty records...")
    
    matched = 0
    aliased_matches = []
    unmatched = []
    
    for v_name in v7_names:
        f, score, reason = match_faculty(v_name, db_facs)
        if f:
            matched += 1
            if score < 1.0 or v_name.lower() != f.name.lower():
                aliased_matches.append((v_name, f.name, f.id, reason))
        else:
            unmatched.append(v_name)
            
    print(f"\nResolution Summary: Matched={matched}/{len(v7_names)} ({matched/len(v7_names)*100:.1f}%)")
    print(f"Total Aliased Matches Found: {len(aliased_matches)}")
    for v_name, db_name, fid, reason in aliased_matches[:25]:
        print(f"  [ALIASED] '{v_name}' -> '{db_name}' (id={fid}, reason={reason})")
    print(f"\nUnmatched Count (mostly dedicated Student TAs / external): {len(unmatched)}")
    for u in unmatched[:15]:
        print(f"  - Unmatched TA / Trainer: '{u}'")

    assert matched >= 70, f"Expected at least 70 matched faculty, got {matched}"

if __name__ == "__main__":
    asyncio.run(test_v7_faculty_resolution())
