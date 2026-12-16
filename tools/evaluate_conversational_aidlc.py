"""Paired offline evaluation of an equivalent governed edit in disposable Git repositories."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import a2c_change as change
from a2c_interactive import EngineeringSession, RepositorySnapshot
from e2a import Identity
from e2a_managed.offline import offline_llm_service
from e2a_orchestration.adaptive.middleware import Prices


SOURCE = "src/fee.py"
SPEC = "spec.json"
PROMPT = "Return the approved fixed fee of 3 units."
ANSWER = "The fixture fee currently returns two units."
PLAN = {
    "kind": "fix", "subject": "fix: correct the fixed fee",
    "summary": PROMPT, "targets": [{"file": SOURCE, "region": "fee", "why": PROMPT}],
    "new_files": ["tests/test_acceptance.py"], "declaration_changes": [],
}
EDIT = {"edits": [
    {"op": "replace", "file": SOURCE, "region": "fee", "code": "def fee():\n    return 3"},
    {"op": "create", "file": "tests/test_acceptance.py", "region": "",
     "code": "from fee import fee\n\ndef test_approved_amount():\n    assert fee() == 3"},
]}


CASES = {
    "fee": dict(source=SOURCE, prompt=PROMPT, answer=ANSWER, plan=PLAN, edit=EDIT,
                question="Explain the current fixed fee.", original="def fee():\n    return 2\n",
                baseline_path="tests/test_fee.py",
                baseline="from fee import fee\n\ndef test_positive_fee():\n    assert fee() > 0\n",
                wrong="def fee():\n    return 4"),
}
BOUNDARY = "Accept quantities of 10 or more and reject quantities below 10."
CASES["inclusive-boundary"] = dict(
    source="src/quantity.py", prompt=BOUNDARY,
    answer="The current rule excludes quantities equal to ten.",
    question="Explain what happens at the quantity threshold.",
    original="def eligible(quantity):\n    return quantity > 10\n",
    baseline_path="tests/test_baseline.py",
    baseline="from quantity import eligible\n\ndef test_large_quantity():\n    assert eligible(20)\n",
    plan={
        "kind": "fix", "subject": "fix: include the minimum quantity", "summary": BOUNDARY,
        "targets": [{"file": "src/quantity.py", "region": "eligible", "why": BOUNDARY}],
        "new_files": ["tests/test_acceptance.py"], "declaration_changes": [],
    },
    edit={"edits": [
        {"op": "replace", "file": "src/quantity.py", "region": "eligible",
         "code": "def eligible(quantity):\n    return quantity >= 10"},
        {"op": "create", "file": "tests/test_acceptance.py", "region": "",
         "code": "from quantity import eligible\n\ndef test_boundary():\n"
                 "    assert not eligible(9)\n    assert eligible(10)\n    assert eligible(11)"},
    ]},
    wrong="def eligible(quantity):\n    return quantity >= 11",
)


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE).strip()


def fixture(root, *, scenario="fee"):
    case = CASES[scenario]
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Evaluation Operator")
    git(root, "config", "user.email", "evaluation@example.invalid")
    git(root, "config", "commit.gpgsign", "false")
    project = root / "sample"
    files = {
        case["source"]: case["original"],
        SPEC: json.dumps({"requirements": [{"id": "R1", "text": case["prompt"]}]}),
        case["baseline_path"]: case["baseline"],
        ".gitignore": "__pycache__/\n.pytest_cache/\n",
    }
    for path, content in files.items():
        target = project / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(content, encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-qm", "synthetic fixture")
    return project


def service(responses, metrics):
    replies = iter(responses)
    native, _ = offline_llm_service("gemini_api", lambda _: next(replies))
    infer = native.process_inference

    async def counted(*args, **kwargs):
        result = await infer(*args, **kwargs)
        metrics["model_calls"] += 1
        usage = result.get("usage") or {}
        for name in ("input_tokens", "output_tokens"):
            metrics[name] += usage.get(name) or 0
        return result

    native.process_inference = counted
    return native


def evaluate(root, interactive, retry, *, scenario="fee", specialist_reads=False):
    case = CASES[scenario]
    project = fixture(root, scenario=scenario)
    prompt, plan, edit, answer = (case[key] for key in ("prompt", "plan", "edit", "answer"))
    metrics = dict(model_calls=0, input_tokens=0, output_tokens=0, governed_source_reads=0,
                   edit_context_builds=0, workflow_invocations=0, human_reviews=1)
    start = perf_counter()
    owner = Identity("synthetic", "evaluation")
    relative = f"sample/{case['source']}"
    snapshot = RepositorySnapshot(root, {relative})
    session = EngineeringSession(snapshot, owner, redact=str, authorize=lambda *_: True,
                                 specialist_reads=specialist_reads)
    args = ["--project", str(project), "--prompt", prompt]
    edits = [json.dumps(edit)]
    if retry:
        wrong = {**edit["edits"][0], "code": case["wrong"]}
        edits.insert(0, json.dumps({"edits": [wrong, edit["edits"][1]]}))
    if interactive:
        session.create("evaluation")
        native = service([{"text": "", "tool_calls": [{"id": "source", "name": "read_source",
                         "arguments": {"query": relative}}]}, answer, answer], metrics)
        with patch.object(snapshot, "read", wraps=snapshot.read) as observed:
            result = session.investigate(
                owner, "evaluation", 0, "inspect", case["question"],
                config={"llm_service": native, "adaptive_tokens": 20000}, prices=Prices(0),
                evaluate=lambda text, evidence: text == answer and len(evidence) == 1)
            assert result.verified
            metrics["governed_source_reads"] = observed.call_count
        envelope = dict(repository=str(root), project="sample", base_commit=snapshot.commit,
                        reviewer="evaluation@example.invalid", prompt_sha256=change.sha256(prompt),
                        spec_path=f"sample/{SPEC}", spec_sha256=change.file_hash(project / SPEC), plan=plan)
        data = json.dumps(envelope).encode()
        reviewed = root.parent / "review.json"
        reviewed.write_bytes(data)
        args += ["--reviewed-plan", str(reviewed), "--reviewed-digest", hashlib.sha256(data).hexdigest()]
        replies = edits
    else:
        replies = [json.dumps(plan), *edits]

    native = service(replies, metrics)
    with patch.object(change, "bind_llm", return_value=(native, "offline-gemini")), \
            patch.object(change, "_sources", wraps=change._sources) as contexts:
        metrics["workflow_invocations"] += 1
        report = change.change(change.parser().parse_args(args), out=lambda _: None, ask=lambda _: "yes")
        metrics["edit_context_builds"] = contexts.call_count
    if not report["success"] or any(value != "passed" for value in report["checks"].values()):
        raise RuntimeError(f"Fixture verification failed: {report['checks']}")
    assert (project / case["source"]).read_text().strip() == edit["edits"][0]["code"]
    assert report["attempts"] == (2 if retry else 1)
    if interactive:
        recovered = EngineeringSession(snapshot, owner, redact=str, authorize=lambda *_: True,
                                       allowed_changes={report["change_record"]})
        status = recovered.change_status(owner, project.name, report["change_id"])
        assert status["status"] == "committed" and status["commit"] == report["commit"]
    return dict(metrics, correct=True, correction_attempts=report["attempts"] - 1,
                recovered_status=interactive, passed_checks=len(report["checks"]),
                elapsed_ms=round((perf_counter() - start) * 1000, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--retry", action="store_true", help="Seed a wrong edit and verify bounded correction")
    parser.add_argument("--specialist-reads", action="store_true",
                        help="Use the deterministic local specialist in the conversation arm")
    parser.add_argument("--scenario", choices=CASES, default="fee")
    args = parser.parse_args()
    if not 1 <= args.pairs <= 20:
        parser.error("--pairs must be between 1 and 20")
    from contextlib import redirect_stderr
    from io import StringIO

    results = {"standalone": [], "conversation": []}
    local = {key: value for key, value in os.environ.items() if not key.startswith("GITHUB_")}
    # Rapid same-length edits can otherwise reuse timestamp-based Python bytecode.
    local["PYTHONDONTWRITEBYTECODE"] = "1"
    with patch.dict(os.environ, local, clear=True), TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        for i in range(args.pairs):
            for adaptive in (bool(i % 2), not bool(i % 2)):
                key = "conversation" if adaptive else "standalone"
                with redirect_stderr(StringIO()):
                    observed = evaluate(work / f"{key}-{i}", adaptive, args.retry, scenario=args.scenario,
                                        specialist_reads=args.specialist_reads)
                results[key].append(observed)
    summary = {key: {"median_ms": statistics.median(row["elapsed_ms"] for row in rows), "samples": rows}
               for key, rows in results.items()}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
