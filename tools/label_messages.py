"""Label operator messages with a local Ollama model (second reader for the corrections baseline).

Input: the operator-messages file written by the coordinator (entries "[date time | session]", the message,
then a line starting "after: "). Output: a JSONL file with one label per message (kept OUTSIDE git:
it holds no text, only index, date, session and label). Prints counts only. Resumable.
Stdlib only. Not for decisions: it is a cross-check of Opus labels, never the baseline itself.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LABELS = ("task_request", "question", "correction", "decision_or_answer", "approval_or_ok",
          "frustration_or_process_complaint", "exploration", "other")
HEADER = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \| ([0-9a-f]{8})\]$")
PROMPT = (
    "You label ONE message from a software founder (the operator) to an AI coding assistant. Reply with exactly one label "
    "and nothing else. Labels: task_request (asks the assistant to do or build something); question (asks for "
    "information or an explanation); correction (says the assistant did or said something wrong, or did not do what "
    "was asked, or repeats an earlier instruction because it was ignored); decision_or_answer (answers a question "
    "from the assistant or makes a choice); approval_or_ok (short yes, ok, go ahead); "
    "frustration_or_process_complaint (complains about how the work is done, cost or waste, without a specific "
    "task); exploration (shares a link, idea or screenshot to discuss); other.\n"
    "A correction needs the operator to point at something the assistant did. 'after:' shows what the assistant said "
    "just before.")


@dataclass
class Msg:
    index: int
    date: str
    time: str
    session: str
    text: str
    after: str


def parse_messages(md: str) -> list[Msg]:
    out: list[Msg] = []
    cur: tuple[str, str, str] | None = None
    body: list[str] = []
    after = ""

    def flush() -> None:
        nonlocal cur, body, after
        if cur is not None:
            out.append(Msg(len(out), cur[0], cur[1], cur[2], "\n".join(body).strip(), after.strip()))
        cur, body, after = None, [], ""

    for line in md.splitlines():
        m = HEADER.match(line)
        if m:
            flush()
            cur = (m.group(1), m.group(2), m.group(3))
        elif cur is not None and line.startswith("after: "):
            after = line[len("after: "):]
        elif cur is not None:
            body.append(line)
    flush()
    return out


def normalise(reply: str) -> str:
    low = reply.strip().lower().replace(" ", "_")
    for lab in LABELS:
        if low.startswith(lab):
            return lab
    for lab in LABELS:
        if lab in low:
            return lab
    return "unparsed"


COT = ("First reason step by step in at most three short sentences: what did the assistant just do, what is the operator "
       "doing in this message, which label fits. Then end with a last line of exactly 'Label: <label>'.")


def final_label(reply: str, cot: bool) -> str:
    if not cot:
        return normalise(reply)
    tail = reply.rsplit("Label:", 1)
    return normalise(tail[1]) if len(tail) == 2 else "unparsed"


def ask(model: str, url: str, msg: Msg, keep_alive: str, cot: bool = False) -> tuple[str, float]:
    tail = "\nReasoning:" if cot else "\nLabel:"
    prompt = f"{PROMPT}\n{COT if cot else ''}\n\n---\nafter: {msg.after[:170]}\nmessage: {msg.text[:700]}\n---{tail}"
    body = {"model": model, "prompt": prompt, "stream": False, "think": False, "keep_alive": keep_alive,
            "options": {"num_predict": 220 if cot else 12, "temperature": 0}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    raw = json.load(urllib.request.urlopen(req, timeout=300))
    reply = raw.get("response", "") if isinstance(raw, dict) else ""
    return final_label(str(reply), cot), time.time() - t0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("messages", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=0, help="stop after N new labels (0 = all)")
    ap.add_argument("--model", default="gemma4:26b")
    ap.add_argument("--url", default="http://localhost:11434/api/generate")
    ap.add_argument("--keep-alive", default="10m")
    ap.add_argument("--cot", action="store_true", help="reason in a few sentences before the label")
    ap.add_argument("--every", type=int, default=1, help="label every Nth message (index %% N == 0)")
    a = ap.parse_args(argv)
    msgs = parse_messages(a.messages.read_text(encoding="utf-8"))
    done: set[int] = set()
    if a.out.exists():
        done = {int(json.loads(x)["index"]) for x in a.out.read_text().splitlines() if x.strip()}
    todo = [m for m in msgs if m.index not in done and m.index % a.every == 0]
    if a.limit:
        todo = todo[: a.limit]
    t_all = time.time()
    with a.out.open("a", encoding="utf-8") as fh:
        for n, m in enumerate(todo, 1):
            lab, secs = ask(a.model, a.url, m, a.keep_alive, a.cot)
            fh.write(json.dumps({"index": m.index, "date": m.date, "session": m.session, "label": lab,
                                 "secs": round(secs, 2), "model": a.model}) + "\n")
            fh.flush()
            if n % 50 == 0:
                print(f"{n}/{len(todo)} labelled, {time.time() - t_all:.0f}s", flush=True)
    rows = [json.loads(x) for x in a.out.read_text().splitlines() if x.strip()]
    counts: dict[str, int] = {}
    for r in rows:
        counts[str(r["label"])] = counts.get(str(r["label"]), 0) + 1
    print(json.dumps({"messages_in_file": len(msgs), "labelled_total": len(rows), "counts": counts,
                      "seconds_this_run": round(time.time() - t_all)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
