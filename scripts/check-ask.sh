#!/bin/bash
# PreToolUse hook for AskUserQuestion. The hook input JSON arrives on stdin.
# A question that went through /beh:ask carries metadata {"source": "beh:ask"};
# let it through. Block any other with exit 2; stderr goes back to Claude.

if grep -Eq '"source"[[:space:]]*:[[:space:]]*"beh:ask"'; then
  exit 0
fi

cat >&2 <<'MSG'
These options have not been through /beh:ask. Before asking the user, run the beh:ask skill with the question text, every option with its description, what you plan to do after the answer, and the files involved. Then follow the "Steps for the agent" at the end of its output: ask its questions word for word, with metadata {"source": "beh:ask"}.
MSG
exit 2
