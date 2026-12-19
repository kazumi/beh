#!/usr/bin/env python3
"""PreToolUse hook for AskUserQuestion. The hook input JSON arrives on stdin.

When Claude is about to ask the user to choose, this hook starts an analyst (a separate,
read-only Claude; see analyst.md) with the question, the conversation, the user's rules and
the project. Claude does not have to call anything, and the analyst's result does not pass
through Claude on its way to the user.

- The analyst prepares the question: the hook replaces the dialog's content with it
  (what is decided, what each option changes, code locations, a recommendation).
- The analyst finds it does not have to be asked (the user already decided it, or the code
  answers it): the hook refuses the call, tells Claude what to do instead, and shows the
  user what was not asked and on what grounds.
- The analyst cannot be used: the question goes out as Claude wrote it, and the user is told.

Code checks what the analyst says before using it: quotes must be in the user's own words or
rule files, code locations must hold the quoted text, and Claude's options must not be lost.
Every run adds a line to the log (~/.claude/beh-ask-state/hook.log).
"""
import json, os, sys

sys.dont_write_bytecode = True  # no __pycache__ in the plugin folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import behask as b

HOOK = "ask"


def out(obj):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(0)


def as_written(session, why, notice):
    """Let the question out as Claude wrote it, and tell the user it was not prepared."""
    b.log(session, HOOK, f"as written: {why}")
    out({"systemMessage": notice})


def main():
    if b.in_helper():
        sys.exit(0)
    data = json.load(sys.stdin)
    session = data.get("session_id") or "nosession"
    tool_input = data.get("tool_input") or {}
    asked = tool_input.get("questions") or []
    project = data.get("cwd") or os.getcwd()
    conversation, user_said, _ = b.read_transcript(data.get("transcript_path") or "")
    if not asked:
        sys.exit(0)
    if not conversation:
        as_written(session, "no conversation record", "beh-ask: this question was not prepared (the conversation record could not be read).")

    # The analyst, started by the hook.
    answer, where, rules_text = b.run_analyst(session, HOOK, project, data.get("transcript_path"), conversation, {"questions": asked})
    if not answer or answer["result"] == "none":
        as_written(session, f"the analyst gave no usable answer ({where})",
                   "beh-ask: this question was not prepared (the analyst gave no usable answer).")

    pool = b.squeeze(user_said) + b.squeeze(rules_text)

    # Not asked: only on grounds that code can confirm.
    if answer["result"] == "answer":
        grounds, key = b.confirmed_answer(answer, project, pool)
        if not grounds:
            as_written(session, f"the analyst said not to ask, but its grounds could not be confirmed ({where})",
                       "beh-ask: this question was not prepared (the analyst's grounds could not be confirmed).")
        if b.refusals(session, HOOK, key) >= b.MAX_REFUSALS:
            as_written(session, f"refused {b.MAX_REFUSALS} times on the same grounds ({where})",
                       f"beh-ask: this question was refused {b.MAX_REFUSALS} times and is shown as Claude wrote it.")
        b.count_refusal(session, HOOK, key)
        b.log(session, HOOK, f"not asked: {grounds} ({where})")
        first = (asked[0].get("question") or "")[:120]
        out({"systemMessage": f"beh-ask: not asked: {first} → {answer.get('do', '')} ({answer.get('because', '')} {grounds})",
             "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                    "permissionDecisionReason":
                                        f"beh-ask: do not ask this. {answer.get('do', '')} Reason: {answer.get('because', '')} {grounds}. "
                                        "Go on without asking, and tell the user in one line what you decided and on what grounds."}})

    # Asked: build the dialog from the analyst's result.
    question, notes, recommended = b.build_question(answer, asked, project)
    if not question:
        as_written(session, f"the analyst's question was not usable ({where})",
                   "beh-ask: this question was not prepared (the analyst's result was not usable).")
    b.log(session, HOOK, f"prepared: {len(question['options'])} options, recommended {recommended!r}, "
                         f"notes {notes}, later {len(answer.get('later') or [])} ({where})")
    result = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": dict(tool_input, questions=[question])}}
    if notes:
        result["systemMessage"] = "beh-ask: " + "; ".join(notes) + "."
    out(result)


if __name__ == "__main__":
    main()
