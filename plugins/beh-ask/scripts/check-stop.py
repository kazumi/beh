#!/usr/bin/env python3
"""Stop hook. The hook input JSON arrives on stdin.

If Claude's final reply asks the user to decide or answer in plain text, the question did not
go through AskUserQuestion, so check-ask.py never prepared it. This hook prepares it here, and
does not count on Claude to ask again: the reply is already on the user's screen.

1. The hook asks a separate Claude two things about the reply (see stop-judge.md): does it ask
   the user something, and if not, does it stop with something open without saying what comes
   next? A sentence it points to must be in the reply.
2. Neither: the reply goes through.
3. Either: the hook starts the analyst (analyst.md), as check-ask.py does, and checks its result
   the same way.
   - It has to be asked: the hook shows the user the prepared question under the reply (what
     is decided, what each option changes, code locations, a recommendation). The user answers
     in their next message.
   - It does not have to be asked: the hook tells the user so, and sends Claude on with what
     to do instead. After 3 times since the user's last message, the reply goes through.
Every run adds a line to the log (~/.claude/beh-ask-state/hook.log).
"""
import json, os, sys

sys.dont_write_bytecode = True  # no __pycache__ in the plugin folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import behask as b

HOOK = "stop"
def not_prepared(session, why):
    b.log(session, HOOK, f"not prepared: {why}")
    print(json.dumps({"systemMessage": "beh-ask: the question in this reply was not prepared (" + why.split(" (")[0] + ")."}))
    sys.exit(0)


def main():
    if b.in_helper():
        sys.exit(0)
    data = json.load(sys.stdin)
    session = data.get("session_id") or "nosession"
    reply = data.get("last_assistant_message") or ""
    if not reply.strip():
        sys.exit(0)
    _, _, turn = b.read_transcript(data.get("transcript_path") or "")
    if b.refusals(session, HOOK, turn) >= b.MAX_REFUSALS:
        b.log(session, HOOK, "through: told 3 times already that it need not be asked")
        print(json.dumps({"systemMessage": f"beh-ask: Claude was told {b.MAX_REFUSALS} times that this need not be asked; the reply is shown as it is."}))
        sys.exit(0)
    work = b.work_folder(session, HOOK)
    prompt = open(os.path.join(b.HERE, "stop-judge.md"), encoding="utf-8").read().replace("{reply}", reply)
    answer = b.json_in(b.ask_claude(prompt, work, timeout=100))
    where = f"model {b.MODEL}, {work}"
    if not answer or not isinstance(answer.get("asks"), bool):
        b.log(session, HOOK, f"through: no usable answer ({where})")
        sys.exit(0)
    sentence = answer.get("sentence") or ""
    asks = answer["asks"] and len(b.squeeze(sentence)) >= 4 and b.squeeze(sentence) in b.squeeze(reply)
    left_open = (answer.get("what") or "").strip() if not asks and answer.get("open") is True else ""
    if not asks and not left_open:
        b.log(session, HOOK, f"through: asks={answer['asks']} open={answer.get('open')} ({where})")
        sys.exit(0)
    if asks:
        b.log(session, HOOK, f"asks in plain text: {sentence[:80]} ({where})")
        given, shown = {"asked_in_plain_text": sentence, "reply": reply}, sentence
        told = f"your reply asks the user: “{sentence}”. This does not have to be asked."
        head = "beh-ask: the reply above asks you in plain text. Prepared for that question:"
    else:
        b.log(session, HOOK, f"stops with something open: {left_open[:80]} ({where})")
        given, shown = {"left_open": left_open, "reply": reply}, left_open
        told = f"your reply stops with this still open: “{left_open}”. The user has already said what to do."
        head = "beh-ask: the reply above stops with something open and does not ask. What you have to decide for it to go on:"

    # The analyst, started by the hook, on the question Claude wrote in the reply.
    project = data.get("cwd") or os.getcwd()
    conversation, user_said, _ = b.read_transcript(data.get("transcript_path") or "")
    answer, where, rules_text = b.run_analyst(session, HOOK, project, data.get("transcript_path"), conversation,
                                              given)
    if answer and answer["result"] == "none":
        b.log(session, HOOK, f"through: the analyst found nothing open ({where})")
        sys.exit(0)
    if not answer:
        not_prepared(session, f"the analyst gave no usable answer ({where})")
    if answer["result"] == "answer":
        grounds, _ = b.confirmed_answer(answer, project, b.squeeze(user_said) + b.squeeze(rules_text), need_quote=not asks)
        if not grounds:
            not_prepared(session, f"the analyst said it need not be asked, but its grounds could not be confirmed ({where})")
        n = b.count_refusal(session, HOOK, turn)
        b.log(session, HOOK, f"{'not asked' if asks else 'sent on'} ({n}): {grounds} ({where})")
        print(json.dumps({"decision": "block",
                          "reason": f"beh-ask: {told} {answer.get('do', '')} "
                                    f"Reason: {answer.get('because', '')} {grounds}. Go on without asking, and tell the user in one line what you decided and on what grounds.",
                          "systemMessage": f"beh-ask: {'not asked' if asks else 'sent on'}: {shown[:120]} → {answer.get('do', '')} ({answer.get('because', '')} {grounds})"},
                         ensure_ascii=False))
        sys.exit(0)
    question, notes, recommended = b.build_question(answer, [], project)
    if not question:
        not_prepared(session, f"the analyst's question was not usable ({where})")
    b.log(session, HOOK, f"prepared: {len(question['options'])} options, recommended {recommended!r}, notes {notes}, "
                         f"later {len(answer.get('later') or [])} ({where})")
    lines = [head, question["question"]]
    lines += [f"{i}. {o['label']}: {o['description']}" for i, o in enumerate(question["options"], 1)]
    if notes:
        lines.append("(" + "; ".join(notes) + ")")
    print(json.dumps({"systemMessage": "\n".join(lines)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
