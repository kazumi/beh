#!/bin/bash
# Stop hook. The hook input JSON arrives on stdin.
# If Claude's final reply asks the user to decide or answer in plain text,
# send it back: the question goes through /beh-ask:ask first (exit 2; stderr goes to Claude).
# Needs jq or python3 to read the JSON; without either it lets every reply through.

input=$(cat)

field() {
  if command -v jq >/dev/null 2>&1; then
    jq -r --arg k "$1" '.[$k] // empty | tostring' <<<"$input" 2>/dev/null
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'import json,sys; v=json.load(sys.stdin).get(sys.argv[1]); print("" if v is None else (str(v).lower() if isinstance(v,bool) else v))' "$1" <<<"$input" 2>/dev/null
  fi
}

# Already sent back once in this stop: let it stop.
[ "$(field stop_hook_active)" = "true" ] && exit 0

# The final reply, with quoted text ("…", 「…」, `…`) removed so that talking about a phrase does not count.
reply=$(field last_assistant_message | sed -E 's/"[^"]*"//g; s/「[^」]*」//g; s/`[^`]*`//g')
[ -z "$reply" ] && exit 0

ask='てよいか|てよいです|てよければ|伝えてください|確かめてください|教えてください|決めてほしい|確かめてほしい|教えてほしい|決めてください|判断をお願い|お待ちしています|ますか[？?]|でしょうか[？?]|Shall I|Should I|Do you want|Would you like|Let me know|Please confirm|Which (one|option)'
grep -Eq "$ask" <<<"$reply" || exit 0

transcript=$(field transcript_path)

cat >&2 <<MSG
Your reply asks the user to decide or answer, in plain text. Before it goes out, run /beh-ask:ask with the question, every option, what was decided, your plan, the files involved, and the transcript path ${transcript}. If its Gate says "Not asked", do what it says instead of asking. Otherwise ask its questions with AskUserQuestion, word for word, with metadata {"source": "beh-ask:ask"}.
MSG
exit 2
