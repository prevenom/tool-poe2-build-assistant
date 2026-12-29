"""Question catalogue: asks the local model and checks the answers for facts that are documented in the knowledge base.

    python tests/ask_questions.py <build.xml> [--without] [--only id,id] [--out answers.json]
    python tests/ask_questions.py <folder from make_shadow_builds.py> --catalogue questions_builds.json

--without leaves out the knowledge base, for a comparison before and after. Needs Ollama and Path of Building.
The check is by patterns, so read the answers in --out before trusting a result.
"""
import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

from poe2_assistant import agent, config  # noqa: E402
from poe2_assistant.tools import Toolbox  # noqa: E402

NEW = ("look_up_mechanic", "estimate_mechanic", "analyse_build", "simulate_fight")


def grade(entry: dict, answer: str) -> bool:
    text = answer.replace("*", "").replace("’", "'").strip()
    return bool(text) and all(re.search(p, text, re.I) for p in entry["must"]) \
        and not any(re.search(p, text, re.I) for p in entry.get("must_not") or [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("build")
    ap.add_argument("--without", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--catalogue", default="questions_shadow.json", help="questions with a \"build\" use that file from the folder given")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    cfg = config.load()
    with open(os.path.join(ROOT, "tests", a.catalogue), encoding="utf-8") as f:
        questions = [q for q in json.load(f) if not a.only or q["id"] in a.only.split(",")]
    if a.without:
        agent.TOOLS = [t for t in agent.TOOLS if t["function"]["name"] not in NEW]
        agent.SYSTEM = "\n".join(x for x in agent.SYSTEM.splitlines() if not (x.startswith("- ") and any(n + end in x for n in NEW for end in (" first", ". Always", ". Report"))))
    results = []
    for q in questions:
        calls = []
        t = time.time()
        bot = agent.Assistant(cfg.ollama_url, cfg.model, Toolbox(cfg.pob_path, os.path.join(a.build, q["build"] + ".xml") if q.get("build") else a.build), language="English", log=calls.append)
        try:
            answer = bot.ask(q["q"])
        except RuntimeError as e:
            answer = f"ERROR {e}"
        results.append({"id": q["id"], "ok": grade(q, answer), "seconds": round(time.time() - t), "question": q["q"], "answer": answer, "calls": calls})
        print(f"{'ok  ' if results[-1]['ok'] else 'FAIL'} {q['id']} ({results[-1]['seconds']} s, {len(calls)} tool calls)", flush=True)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"{sum(r['ok'] for r in results)} of {len(results)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
