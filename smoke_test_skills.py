"""Structural checks for skills/ (tools/validate_skills.py). They verify format, links and hygiene, not agent behaviour."""
import importlib.util
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("validate_skills", ROOT / "tools" / "validate_skills.py")
vs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vs)

problems = vs.check_repo(ROOT)
assert problems == [], problems

GOOD = ("---\nname: sample-skill\ndescription: Does a thing.\n---\n# S\n" +
        "".join(f"## {s}\nx\n" for s in vs.REQUIRED))
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "skills" / "sample-skill").mkdir(parents=True)
    (root / "skills" / "README.md").write_text("sample-skill", encoding="utf-8")
    for label, text, expected in [
            ("good", GOOD, None),
            ("amount", GOOD + "\nlimit 250.00 EUR\n", "currency amount"),
            ("secret", GOOD + "\nAKIAABCDEFGHIJKLMNOP\n", "secret"),
            ("broken link", GOOD + "\n[x](missing.md)\n", "does not exist"),
            ("no section", GOOD.replace("## Boundaries\nx\n", ""), "missing section")]:
        (root / "skills" / "sample-skill" / "SKILL.md").write_text(text, encoding="utf-8")
        found = "\n".join(vs.check_repo(root))
        assert (expected is None and found == "") or (expected and expected in found), (label, found)
print("smoke_test_skills: OK")
