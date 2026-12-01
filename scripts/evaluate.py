"""Evaluation: python -m scripts.evaluate [--allow-external-llm] [file_or_folder ...]
   (default: scenarios/*.json)

Scenario format: {"id", "input" (one requirement per line), "expected_categories": [...] (optional,
one per line), "seeded_defects": [{"type": "ambiguity"|"conflict", "evidence": "..."}]}

Defect matching is by type and count per scenario: predicted ambiguities = ambiguity findings,
predicted conflicts = distinct conflict descriptions. TP = min(predicted, seeded), FP = excess
predicted, FN (missed) = excess seeded. Results are only meaningful with a real model."""
import glob, json, os, statistics, sys, tempfile, time
from collections import Counter

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/eval.db"  # never touch the real DB

from app import config  # noqa: E402
from app.llm import LLMError  # noqa: E402
from app.orchestrator import workflow  # noqa: E402
from app.repository.repo import PersistenceError, Repository, get_session, init_db  # noqa: E402

TYPES = ("ambiguity", "conflict")


def load(paths):
    files = []
    for p in paths or ["scenarios"]:
        files += sorted(glob.glob(os.path.join(p, "*.json"))) if os.path.isdir(p) else [p]
    out = {}
    for f in files:
        for sc in json.load(open(f, encoding="utf-8")):
            out[sc["id"]] = sc
    return list(out.values())


def pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def main():
    args = sys.argv[1:]
    allow_external_llm = "--allow-external-llm" in args
    scenarios = load([arg for arg in args if arg != "--allow-external-llm"])
    init_db()
    tp, fp, fn = Counter(), Counter(), Counter()
    cls_ok = cls_total = 0
    times, errors, missed, false_pos = [], [], [], []

    for sc in scenarios:
        session = get_session()
        start = time.perf_counter()
        try:
            inp = workflow.analyze(sc["input"], "eval", Repository(session), allow_external_llm)
        except (LLMError, PersistenceError, workflow.ExternalLLMConsentRequired) as e:
            errors.append((sc["id"], str(e)[:120]))
            session.close()
            continue
        times.append(time.perf_counter() - start)
        reqs = Repository.current(inp)

        pred = {
            "ambiguity": sum(1 for r in reqs for f in r.findings if f.kind == "ambiguity"),
            "conflict": len({f.evidence for r in reqs for f in r.findings if f.kind == "conflict"}),
        }
        seeded = Counter(d["type"] for d in sc.get("seeded_defects", []))
        for t in TYPES:
            tp[t] += min(pred[t], seeded[t])
            fp[t] += max(0, pred[t] - seeded[t])
            fn[t] += max(0, seeded[t] - pred[t])
            if seeded[t] > pred[t]:
                missed.append(f"{sc['id']}: {seeded[t] - pred[t]} {t} missed")
            if pred[t] > seeded[t]:
                false_pos.append(f"{sc['id']}: {pred[t] - seeded[t]} extra {t}")

        exp = sc.get("expected_categories")
        if exp:
            got = [r.category for r in reqs]
            cls_total += len(exp)
            if len(got) == len(exp):
                cls_ok += sum(a == b for a, b in zip(got, exp))
        session.close()

    def prf(t=None):
        ts = [t] if t else TYPES
        a, b, c = (sum(x[k] for k in ts) for x in (tp, fp, fn))
        return (a / (a + b) if a + b else None), (a / (a + c) if a + c else None)

    p, r = prf()
    result = {
        "provider": config.llm_provider(), "scenarios_total": len(scenarios),
        "scenarios_completed": len(times), "scenarios_failed": errors,
        "classification_accuracy": cls_ok / cls_total if cls_total else None,
        "defect_precision": p, "defect_recall": r,
        "per_type": {t: dict(zip(("precision", "recall"), prf(t)), tp=tp[t], fp=fp[t], fn=fn[t]) for t in TYPES},
        "false_positives": sum(fp.values()), "missed_issues": sum(fn.values()),
        "missed_detail": missed, "false_positive_detail": false_pos,
        "time_sec": ({"mean": statistics.mean(times), "median": statistics.median(times),
                      "p95": sorted(times)[max(0, int(round(0.95 * len(times))) - 1)]} if times else None),
    }
    json.dump(result, open("evaluation_results.json", "w"), indent=2)

    print(f"\nProvider: {result['provider']}   Scenarios completed: {len(times)}/{len(scenarios)}")
    print(f"Classification accuracy: {pct(result['classification_accuracy'])} ({cls_ok}/{cls_total})")
    print(f"Defect detection  precision: {pct(p)}   recall: {pct(r)}")
    for t in TYPES:
        print(f"  {t:9s} precision {pct(result['per_type'][t]['precision'])}  recall {pct(result['per_type'][t]['recall'])}"
              f"  (TP {tp[t]}, FP {fp[t]}, FN {fn[t]})")
    print(f"False positives: {result['false_positives']}   Missed issues: {result['missed_issues']}")
    if times:
        t = result["time_sec"]
        print(f"Time per scenario: mean {t['mean']:.2f}s  median {t['median']:.2f}s  p95 {t['p95']:.2f}s")
    for line in missed:
        print("  MISSED:", line)
    for line in false_pos:
        print("  FALSE+:", line)
    for sid, msg in errors:
        print(f"  FAILED {sid}: {msg}")
    if config.llm_provider() == "mock":
        print("\nNOTE: provider is 'mock' (keyword stand-ins). Use a real model for numbers you report.")
    print("Saved evaluation_results.json")


if __name__ == "__main__":
    main()
