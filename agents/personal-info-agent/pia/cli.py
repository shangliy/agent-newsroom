import argparse
import json
import time
from pathlib import Path

from .memory import Memory

LOG = Path("data/runs.jsonl")


def log(result):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **result}, ensure_ascii=False) + "\n")


def show(r):
    if not r["answered"]:
        print("The sources found do not answer this question.")
    for c in r["claims"]:
        mark = "[supported]  " if c["status"] == "supported" else "[NOT VERIFIED]"
        print(f"{mark} {c['text']} {c['sources']}\n              {c['reason']}")
        if c["quote"]:
            print(f"              \"{c['quote']}\"")
    used = {i for c in r["claims"] for i in c["sources"]}
    print("\nSources")
    for p in r["passages"]:
        if p["id"] in used:
            print(f"  [{p['id']}] {p['title']} ({p['version']}) {p['url']}")
    print("\nWorth reading next")
    for x in r["recommendations"]:
        print(f"  - {x['title']}: {x['reason']}\n    {x['url']}")
    for e in r["source_errors"]:
        print("source error:", e)
    c = r["cost"]
    print(f"\nCost: {c['prompt_tokens']} + {c['completion_tokens']} tokens, {c['calls']} model calls, "
          f"{c['total_seconds']} s, API fee ${c['api_fee_usd']} ({c['model']})")


def main():
    ap = argparse.ArgumentParser(prog="pia", description="Personal information agent (prototype)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--json", action="store_true")
    m = sub.add_parser("memory", help="view or edit your preferences").add_subparsers(dest="action", required=True)
    m.add_parser("show")
    add = m.add_parser("add")
    add.add_argument("text")
    add.add_argument("--weight", type=float, default=1.0, help="-1 (avoid) to 1 (prefer)")
    m.add_parser("remove").add_argument("number", type=int)
    s = sub.add_parser("serve", help="open the local web page")
    s.add_argument("--port", type=int, default=8791)
    args = ap.parse_args()

    if args.cmd == "memory":
        mem = Memory()
        if args.action == "add":
            mem.add(args.text, args.weight)
        elif args.action == "remove":
            mem.remove(args.number - 1)
        for i, p in enumerate(mem.preferences, 1):
            print(f"{i}. ({p['weight']:+g}) {p['text']}")
        print(f"File: {mem.path}")
        return
    from .models import LocalModel
    if args.cmd == "serve":
        from .web import serve
        return serve(LocalModel(), args.port)
    from .agent import ask
    r = ask(args.question, LocalModel(), Memory())
    log(r)
    print(json.dumps(r, indent=2, ensure_ascii=False)) if args.json else show(r)
