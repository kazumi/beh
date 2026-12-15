#!/bin/bash
# PreToolUse hook for AskUserQuestion. The hook input JSON arrives on stdin.
# A question that went through /beh-ask:ask carries metadata {"source": "beh-ask:ask"};
# let it through. Block any other with exit 2; stderr goes back to Claude.

input=$(cat)

if grep -Eq '"source"[[:space:]]*:[[:space:]]*"beh-ask:ask"' <<<"$input"; then
  exit 0
fi

if command -v jq >/dev/null 2>&1; then
  transcript=$(jq -r '.transcript_path // empty' <<<"$input" 2>/dev/null)
elif command -v python3 >/dev/null 2>&1; then
  transcript=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("transcript_path") or "")' <<<"$input" 2>/dev/null)
fi

cat >&2 <<MSG
These options have not been through /beh-ask:ask. Before asking the user, run the beh-ask:ask skill with the question text, every option with its description, what has already been decided in the conversation, what you plan to do after the answer, the files involved, and the transcript path ${transcript}. Then follow the "Steps for the agent" at the end of its output: ask its questions word for word, with metadata {"source": "beh-ask:ask"}.
MSG
exit 2
