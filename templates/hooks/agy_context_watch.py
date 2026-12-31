#!/usr/bin/env python3
"""PreInvocation hook (AGY): warn once per cycle when context reaches 150k tokens.

Gated on `invocationNum == 0` so it checks once per user turn rather than
before every tool call. Tail-reads up to 512 KB of `transcriptPath` (falling
back to sibling `transcript_full.jsonl`), debounces via a tiny state file under
`artifactDirectoryPath/scratch/`, and resets once tokens drop below 150k
(for example after `/compact`).

Fails open (`{}` + exit 0) on any error.
"""
import json
import os
import sys
from pathlib import Path

THRESHOLD = 150000
TAIL_BYTES = 512 * 1024


def last_token_count(transcript_path):
    candidates = [Path(transcript_path)]
    if candidates[0].name != "transcript_full.jsonl":
        candidates.append(candidates[0].with_name("transcript_full.jsonl"))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open("rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - TAIL_BYTES))
                chunk = f.read().decode("utf-8", errors="ignore")
        except OSError:
            continue
        for line in reversed(chunk.splitlines()):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            inp = obj.get("input_tokens")
            if inp is None:
                inp = obj.get("inputTokens")
            if not isinstance(inp, int):
                continue
            cache = obj.get("cache_read_tokens")
            if cache is None:
                cache = obj.get("cacheReadTokens")
            if not isinstance(cache, int):
                cache = 0
            return inp + cache
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0
    if not isinstance(data, dict) or data.get("invocationNum") != 0:
        print("{}")
        return 0

    transcript = data.get("transcriptPath")
    artifact_dir = data.get("artifactDirectoryPath")
    conv_id = str(data.get("conversationId") or "default")
    if not isinstance(transcript, str) or not transcript:
        print("{}")
        return 0

    tokens = last_token_count(transcript)
    if tokens is None:
        print("{}")
        return 0

    state_file = None
    state = {}
    if isinstance(artifact_dir, str) and artifact_dir:
        state_file = Path(artifact_dir) / "scratch" / ".towel_ctx_state.json"
        if state_file.is_file():
            try:
                loaded = json.loads(state_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    state = loaded
            except (OSError, ValueError):
                state = {}

    if tokens < THRESHOLD:
        if conv_id in state and state_file is not None:
            state.pop(conv_id, None)
            try:
                state_file.parent.mkdir(parents=True, exist_ok=True)
                state_file.write_text(json.dumps(state), encoding="utf-8")
            except OSError:
                pass
        print("{}")
        return 0

    if state.get(conv_id):
        print("{}")
        return 0

    if state_file is not None:
        state[conv_id] = True
        try:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            pass

    k = max(1, round(tokens / 1000))
    print(json.dumps({
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": (
                        f"Context is around {k}k tokens (>=150k). Save lasting "
                        "decisions/gotchas to .towel/notes.md, delegate noisy "
                        "work to `worker`, and suggest running `/compact` at "
                        "the next natural boundary."
                    ),
                    "metadata": {
                        "user_markdown": (
                            f"**towel:** Context is around ~{k}k tokens. "
                            "Consider running `/compact` at the next natural "
                            "boundary (or starting a fresh session for the "
                            "next topic)."
                        )
                    },
                }
            }
        ]
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
