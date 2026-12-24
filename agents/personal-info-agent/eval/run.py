"""Evaluation. Usage: python eval/run.py {fetch|baseline|agent|checker|ranking} {dev|test}"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pia import agent, sources
from pia.check import check, norm
from pia.models import LocalModel, dot
from pia.rank import by_popularity, rank

HERE = Path(__file__).parent
part, split = sys.argv[1:3]
items = [q for q in json.loads((HERE / "questions.json").read_text()) if q["split"] == split]
topics = [t for t in json.loads((HERE / "ranking.json").read_text()) if t["split"] == split]


def has_gold(text, gold):
    padded = f" {norm(text)} "
    return any(f" {norm(g)} " in padded for g in gold)


def main():
    if part == "fetch":
        for t in topics:
            for s in t["senses"]:
                assert len(sources.wiki_pages(s["titles"])) == 3, s
        for q in items:
            assert sources.wiki_pages([q["page"]]), q["page"]
        return print("fetched")
    model, rows, start = LocalModel(), [], time.time()
    if part == "baseline":
        schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
        for q in items:
            a = model.json("Answer in one short sentence.\n\nQUESTION\n" + q["question"], schema, 100)["answer"]
            rows.append({"id": q["id"], "answer": a, "correct": has_gold(a, q["gold"])})
        summary = {"correct": sum(r["correct"] for r in rows), "n": len(rows)}
    elif part == "agent":
        for q in items:
            r = agent.ask(q["question"], model)
            lead = r["claims"][0] if r["claims"] else None
            rows.append({"id": q["id"], "question": q["question"], "claims": r["claims"], "cost": r["cost"],
                         "source_errors": r["source_errors"],
                         "sources": [[p["title"], p["version"]] for p in r["passages"]],
                         "outcome": "declined" if not lead else
                         ("correct" if has_gold(lead["text"], q["gold"]) else "wrong"),
                         "lead_status": lead and lead["status"]})
        claims = [c for r in rows for c in r["claims"]]
        n = len(rows)
        summary = {"n": n, **{o: sum(r["outcome"] == o for r in rows) for o in ("correct", "wrong", "declined")},
                   "wrong_and_shown_as_supported": sum(r["outcome"] == "wrong" and r["lead_status"] == "supported" for r in rows),
                   "correct_but_flagged": sum(r["outcome"] == "correct" and r["lead_status"] != "supported" for r in rows),
                   "claims": len(claims), "claims_marked_supported": sum(c["status"] == "supported" for c in claims),
                   "questions_with_source_errors": sum(bool(r["source_errors"]) for r in rows),
                   "mean_tokens": round(sum(r["cost"]["prompt_tokens"] + r["cost"]["completion_tokens"] for r in rows) / n),
                   "mean_model_seconds": round(sum(r["cost"]["model_seconds"] for r in rows) / n, 1),
                   "api_fee_usd": sum(r["cost"]["api_fee_usd"] for r in rows)}
    elif part == "checker":
        for q in items:
            ps = [p for p in sources.passages(sources.wiki_pages([q["page"]])[0]) if has_gold(p.text, q["gold"])]
            if not ps:
                rows.append({"id": q["id"], "skipped": "answer not found on the page"})
                continue
            v = model.embed([q["true_claim"]], "query")[0]
            best = max(ps, key=lambda p: dot(v, model.embed([p.text], "document")[0]))
            rows.append({"id": q["id"], "evidence": best.text, "version": best.doc.version,
                         **{k: {"claim": q[k], **check(q[k], [best.text], model)} for k in ("true_claim", "false_claim")}})
        done = [r for r in rows if "skipped" not in r]
        summary = {"pairs": len(done), "skipped": len(rows) - len(done),
                   "false_claims_flagged": sum(r["false_claim"]["status"] != "supported" for r in done),
                   "false_claims_flagged_by_number_rule": sum(r["false_claim"]["reason"].startswith("number") for r in done),
                   "true_claims_passed": sum(r["true_claim"]["status"] == "supported" for r in done)}
    elif part == "ranking":
        for t in topics:
            docs = sources.wiki_pages([x for s in t["senses"] for x in s["titles"]])
            sense = [0] * 3 + [1] * 3
            index = {id(d): sense[i] for i, d in enumerate(docs)}
            assert len(docs) == 6
            for k, s in enumerate(t["senses"]):
                hit = lambda ds: sum(index[id(d)] == k for d in ds[:3])
                with_mem = [d for d, _, _ in rank(t["query"], docs, [{"text": s["preference"], "weight": 1}], model)]
                rows.append({"query": t["query"], "preference": s["preference"], "order": [d.title for d in with_mem],
                             "popularity": hit(by_popularity(docs)),
                             "relevance_only": hit([d for d, _, _ in rank(t["query"], docs, [], model)]),
                             "with_memory": hit(with_mem)})
        summary = {"cases": len(rows), "slots": 3 * len(rows),
                   **{k: sum(r[k] for r in rows) for k in ("popularity", "relevance_only", "with_memory")}}
    out = HERE / "results" / f"{part}_{split}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"part": part, "split": split, "model": model.model, "embed_model": model.embed_model,
                               "run_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": round(time.time() - start, 1),
                               "summary": summary, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf8")
    print(part, split, json.dumps(summary))


main()
