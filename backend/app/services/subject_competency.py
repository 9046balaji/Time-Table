"""Evidence-based course matching; department membership alone is not competence."""
import re


def normalize_subject(value: str) -> str:
    value = re.sub(r"\((?:L|T|P|LAB|THEORY)\)\s*$", "", str(value), flags=re.I)
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


DOMAINS = (
    {"artificial intelligence", "machine learning", "deep learning", "neural", "generative ai", "computer vision", "natural language"},
    {"database", "data warehousing", "data mining", "big data", "data analytics"},
    {"programming", "data structures", "algorithms", "object oriented", "python", "java", " c "},
    {"network", "cyber", "security", "cryptography"},
    {"operating system", "computer architecture", "digital logic", "microprocessor"},
    {"mathematics", "statistics", "probability", "linear algebra", "calculus"},
    {"software engineering", "software testing", "devops", "cloud computing"},
    {"english", "communication", "technical writing"},
)


def match_subject(target: str, taught: set[str]) -> tuple[str, list[str]]:
    key = normalize_subject(target)
    exact = sorted(s for s in taught if key and normalize_subject(s) == key)
    if exact:
        return "EXACT", exact
    # Only named subject domains provide related evidence; short course codes
    # must first be resolved to their canonical titles by the caller.
    domains = [group for group in DOMAINS if any(t in f" {key} " for t in group)]
    related = sorted(s for s in taught if any(
        any(term in f" {normalize_subject(s)} " for term in group) for group in domains
    ))
    return ("RELATED", related) if related else ("NONE", [])
