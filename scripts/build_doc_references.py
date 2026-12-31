"""Build offline site references from the checkout without starting the ASGI lifespan."""
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sys
import subprocess

import yaml

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root / "backend"))
os.environ.update(DATABASE_URL="sqlite+aiosqlite:///:memory:", ENVIRONMENT="development",
                  JWT_SECRET_KEY=secrets.token_hex(32))
import main  # noqa: E402
from app.models.base import Base  # noqa: E402

site = root / "docs/site/docs"
spec = main.app.openapi()
out = site / "generated"
out.mkdir(exist_ok=True)
(out / "contract.json").write_text(json.dumps(spec, indent=2, sort_keys=True)+"\n", encoding="utf8")
paths = spec["paths"]
for path, method in [("/auth/login","post"),("/auth/me","get"),("/auth/logout","post"),
                     ("/timetable/versions/{version_id}/publish","post")]:
    assert method in paths["/api/v1"+path], path
assert set(spec["components"]["schemas"]["LoginRequest"]["required"]) == {"username","password"}
assert "access_token" in spec["components"]["schemas"]["TokenResponse"]["properties"]


def write(name, lines):
    """Keep generated Markdown stable across workstations."""
    (site / (name+".md")).write_text("\n".join(lines).strip()+"\n",encoding="utf8")


def code(value):
    """Protect machine identifiers in Markdown cells."""
    return "`"+str(value).replace("|",r"\|")+"`"


def table(headers):
    """Start a reference table."""
    return ["", " | ".join(headers), " | ".join(["---"]*len(headers))]


tables = Base.metadata.tables
lines = ["# Data dictionary", "", f"Generated from {len(tables)} SQLAlchemy tables. A question mark permits null values. PK marks primary keys. Read composite constraints as a unit. Check migrations for database policies, triggers and additional constraints."]
for name,t in sorted(tables.items()):
    lines += ["","## "+code(name)] + table(["Column","Type","References"])
    for c in t.columns:
        lines.append(" | ".join([code(c.name),code(str(c.type)+("?" if c.nullable else "")+(" PK" if c.primary_key else "")),", ".join(sorted(code(f.target_fullname) for f in c.foreign_keys)) or "–"]))
    details = sorted({type(k).__name__+" ("+", ".join(c.name for c in k.columns)+")"+(" → "+", ".join(f.target_fullname for f in k.elements) if hasattr(k,"elements") else "")+(" "+str(k.sqltext) if hasattr(k,"sqltext") else "") for k in [*t.constraints,*t.indexes]})
    lines += [""]+["- "+code(d) for d in details]
write("dictionary", lines)
keys = set(re.findall(r"^([A-Z][A-Z0-9_]*)=",Path(".env.example").read_text(encoding="utf8"),re.M))
cls = next(c for c in ast.parse(Path("backend/app/core/config.py").read_text(encoding="utf8")).body if isinstance(c,ast.ClassDef) and c.name=="Settings")
types = {}
defaults = {}
sensitive_re = re.compile(r"(PASSWORD|SECRET|API_KEY|PRIVATE_KEY|WEBHOOK_KEY|HMAC|DATABASE_URL|(?<!ACCESS_)TOKEN(?!_EXPIRE))", re.I)
for stmt in cls.body:
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
        k = stmt.target.id
        types[k] = ast.unparse(stmt.annotation)
        if stmt.value is None:
            defaults[k] = "–"
        elif sensitive_re.search(k):
            defaults[k] = "redacted"
        else:
            raw = ast.unparse(stmt.value)
            defaults[k] = raw if len(raw) <= 48 else raw[:45] + "..."
lines = ["# Configuration keys","","Generated from `.env.example` and `backend/app/core/config.py` `Settings` annotations. Template presence does not imply a required value. Secret-bearing defaults are redacted. Inspect `docker-compose.yml` for service overrides. Keep secrets outside source control."]+table(["Key","Backend type","Default","Sensitive","In template"])
for k in sorted(keys|types.keys()):
    is_sens = "Yes" if sensitive_re.search(k) else "No"
    lines.append(f"{code(k)} | {code(types[k]) if k in types else '–'} | {code(defaults[k]) if k in defaults else '–'} | {is_sens} | {'Yes' if k in keys else '–'}")
write("configuration",lines)
lines=["# Workflow reference","","Generated from GitHub Actions. Check event filters and conditional steps in each linked file before treating a missing artifact as a failure. A job can block a merge only if repository rules require it."]
for file in map(Path, subprocess.check_output(["git","ls-files",".github/workflows/*.yml"], text=True).splitlines()):
    data=yaml.safe_load(file.read_text(encoding="utf8"))
    events=data.get(True,data.get("on"))
    lines+=["","## "+code(data["name"]),"",f"[{file.name}](https://github.com/9046balaji/Time-Table/blob/main/{file.as_posix()}) runs on "+code(", ".join(events) if not isinstance(events,str) else events)+"."]
    for job,j in data["jobs"].items():
        steps=j.get("steps",[])
        lines+=["","- "+code(job)+" — "+" → ".join(code(s.get("name",s.get("uses","shell"))) for s in steps)]
        for s in steps:
            if "upload-artifact" in s.get("uses",""):
                lines+=["  - Artifact "+code(s.get("with",{}).get("name","artifact"))]
write("workflows",lines)
print(len(paths),sum(m in {"get","put","post","patch","delete","options","head","trace"} for v in paths.values() for m in v),len(tables))

# Bind generated references to their owning files, including tracked workflow names.


patterns = ["backend/app/api/*.py", "backend/app/models/*.py",
            "backend/app/schemas/*.py", "backend/app/core/config.py", "backend/main.py",
            ".env.example", ".github/workflows/*.yml", "backend/solver/*.py"]
sources = subprocess.check_output(["git", "ls-files", *patterns], text=True).splitlines()
artifacts = ["docs/site/docs/"+name for name in
             ["dictionary.md", "configuration.md", "workflows.md", "generated/contract.json"]]
hashes = {name: sha256(Path(name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
          for name in sorted(set(sources+artifacts))}
Path("docs/architecture/evidence/reference-inputs.json").write_text(
    json.dumps({"patterns": patterns, "files": hashes}, indent=2)+"\n", encoding="utf8")
