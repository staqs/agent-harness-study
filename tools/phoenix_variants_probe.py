# /// script
# requires-python = ">=3.12"
# dependencies = ["opentelemetry-sdk==1.45.2", "opentelemetry-exporter-otlp-proto-http==1.45.2"]
# ///
"""task step 1 probe: send three synthetic model-call spans to a SCRATCH Phoenix project, one per way of
carrying reasoning text, so the UI can be screenshotted. Never the real project. Fixed text, no transcript data."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backfill_phoenix as b  # noqa: E402

REASON = "REASONING-PROBE: first I check the file, then I decide to run the test."
REPLY = "REPLY-PROBE: done."


def span(variant: str, extra: dict[str, b.AttrVal]) -> b.SpanPlan:
    now = time.time_ns()
    a: dict[str, b.AttrVal] = {
        "openinference.span.kind": "LLM", "session.id": f"probe-{variant}", "llm.model_name": "probe",
        "input.value": "probe input", "input.mime_type": "text/plain", "output.mime_type": "text/plain",
        "llm.input_messages.0.message.role": "user", "llm.input_messages.0.message.content": "probe input",
        "llm.output_messages.0.message.role": "assistant", "output.value": REPLY,
    }
    a.update(extra)
    return b.SpanPlan(f"probe_{variant}", "LLM", a, now, now + 10**9, f"probe:{variant}", None, trace_key=variant)


def main() -> int:
    o = "llm.output_messages.0.message"
    plans = [
        span("a_custom_attr", {f"{o}.content": REPLY, "thinking.value": REASON}),
        span("b_text_part", {f"{o}.contents.0.message_content.type": "text", f"{o}.contents.0.message_content.text": REPLY,
                             f"{o}.contents.1.message_content.type": "text",
                             f"{o}.contents.1.message_content.text": f"[reasoning] {REASON}"}),
        span("c_native_reasoning", {f"{o}.contents.0.message_content.type": "text", f"{o}.contents.0.message_content.text": REPLY,
                                    f"{o}.contents.1.message_content.type": "reasoning",
                                    f"{o}.contents.1.message_content.text": REASON}),
    ]
    n = b.send("probe.jsonl", plans, b.DEFAULT_ENDPOINT, project="claude-backfill-scratch")
    print(f"sent {n} of {len(plans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
