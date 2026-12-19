"""Shared by the beh-ask hooks: the log, the conversation record, the refusal count, and starting a separate Claude."""
import hashlib, json, os, re, shutil, subprocess, time

STATE = os.environ.get("BEH_ASK_STATE") or os.path.expanduser("~/.claude/beh-ask-state")
HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("BEH_ASK_MODEL") or "opus"
MAX_REFUSALS = 3
MIN_QUOTE = 8  # characters with spaces removed; a shorter quote ("ok") proves nothing
RESULT_CUT = 6000
NOT_USER = re.compile(r"<(system-reminder|local-command-[a-z]+|command-[a-z]+|task-notification)>.*?</\1>", re.S)


def in_helper():
    """True inside a Claude that a beh-ask hook started: its own hooks do nothing."""
    return bool(os.environ.get("BEH_ASK_HELPER"))


def log(session, hook, text):
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "hook.log"), "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {session[:8]} {hook}: {text}\n")


def squeeze(s):
    return re.sub(r"\s+", "", s or "")


def blocks_text(content, with_tools):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            out.append(b.get("text", ""))
        elif with_tools and t == "tool_use":
            out.append("[tool call] " + json.dumps(b.get("input"), ensure_ascii=False)[:1500])
        elif with_tools and t == "tool_result":
            r = b.get("content")
            if not isinstance(r, str):
                r = "\n".join(x.get("text", "") for x in (r or []) if isinstance(x, dict))
            out.append("[tool result] " + r[:RESULT_CUT] + (" …(cut)" if len(r) > RESULT_CUT else ""))
    return "\n".join(out)


def read_transcript(path):
    """Return (the conversation as text, the user's own words, the id of the user's last message).
    The user's own words leave out conversation summaries, system reminders and command output."""
    conversation, user_said, last_user = [], [], ""
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return "", "", ""
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("isSidechain") or d.get("type") not in ("user", "assistant"):
            continue
        content = d.get("message", {}).get("content")
        body = blocks_text(content, True)
        if body.strip():
            conversation.append(f"### {d['type']}\n{body}\n")
        if d["type"] == "user" and not d.get("isMeta") and not d.get("isCompactSummary"):
            own = NOT_USER.sub("", blocks_text(content, False)).strip()
            if own:
                user_said.append(own)
                last_user = d.get("uuid") or last_user
    return "\n".join(conversation), "\n".join(user_said), last_user


def rule_files(cwd, transcript_path):
    """The user's standing instructions: global and project CLAUDE.md, and the project's memory files."""
    paths = [os.path.expanduser("~/.claude/CLAUDE.md"), os.path.join(cwd, "CLAUDE.md"), os.path.join(cwd, ".claude", "CLAUDE.md")]
    memory = os.path.join(os.path.dirname(transcript_path or ""), "memory")
    if os.path.isdir(memory):
        paths += [os.path.join(memory, f) for f in sorted(os.listdir(memory)) if f.endswith(".md")]
    return [p for p in paths if os.path.isfile(p)]


def refusals(session, hook, turn):
    """How many times this hook has sent Claude back since the user's last message."""
    try:
        saved_turn, n = open(os.path.join(STATE, f"{session}.{hook}.refusals")).read().split()
        return int(n) if saved_turn == (turn or "-") else 0
    except (OSError, ValueError):
        return 0


def count_refusal(session, hook, turn):
    os.makedirs(STATE, exist_ok=True)
    n = refusals(session, hook, turn) + 1
    open(os.path.join(STATE, f"{session}.{hook}.refusals"), "w").write(f"{turn or '-'} {n}")
    return n


def work_folder(session, hook):
    path = os.path.join(STATE, "work", f"{session[:8]}-{hook}-{int(time.time() * 1000)}")
    os.makedirs(path, exist_ok=True)
    return path


def ask_claude(prompt, work, tools=(), add_dir=None, timeout=540):
    """Start a separate Claude in `work` and return what it said. It gets only the tools named,
    none of the user's settings or plugins, and beh-ask's own hooks do nothing inside it."""
    fake = os.environ.get("BEH_ASK_FAKE_ANSWER")  # tests: a file with the answer to use
    if fake:
        answer = open(fake, encoding="utf-8").read()
    else:
        claude = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
        cmd = [claude, "-p", prompt, "--model", MODEL, "--setting-sources", "project", "--no-session-persistence",
               "--tools", ",".join(tools)]
        if tools:
            cmd += ["--allowedTools", *tools]
        if add_dir:
            cmd += ["--add-dir", add_dir]
        try:
            run = subprocess.run(cmd, cwd=work, env=dict(os.environ, BEH_ASK_HELPER="1"), stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=timeout)
            answer = run.stdout or f"(no output; stderr: {run.stderr[:500]})"
        except Exception as e:  # timeout, claude not found
            answer = f"(did not run: {e})"
    open(os.path.join(work, "answer.txt"), "w", encoding="utf-8").write(answer)
    return answer


def git_facts(project):
    """What code can confirm about undoing with git, for the analyst."""
    def git(*args):
        try:
            return subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, timeout=20)
        except Exception:
            return None
    inside = git("rev-parse", "--is-inside-work-tree")
    if not inside or inside.returncode != 0 or inside.stdout.strip() != "true":
        return "The project is not a git repository. Nothing in it can be restored with git."
    status = git("status", "--short")
    listed = (status.stdout if status else "")[:4000]
    return ("The project is a git repository. Output of `git status --short` (?? marks files git does not track; "
            "those cannot be restored with git):\n" + (listed or "(nothing: no uncommitted changes)"))


def run_analyst(session, hook, project, transcript_path, conversation, question):
    """Start the analyst (analyst.md) on `question`. Return (its answer or None, where it ran, the rules as text)."""
    work = work_folder(session, hook + "-analyst" if hook != "ask" else hook)
    os.makedirs(os.path.join(work, "rules"))
    open(os.path.join(work, "conversation.txt"), "w", encoding="utf-8").write(conversation)
    open(os.path.join(work, "question.json"), "w", encoding="utf-8").write(json.dumps(question, ensure_ascii=False, indent=1))
    open(os.path.join(work, "git.txt"), "w", encoding="utf-8").write(git_facts(project))
    rules_text = ""
    for i, src in enumerate(rule_files(project, transcript_path)):
        text = open(src, encoding="utf-8", errors="replace").read()
        rules_text += text + "\n"
        open(os.path.join(work, "rules", f"{i}_{os.path.basename(src)}"), "w", encoding="utf-8").write(f"(from {src})\n{text}")
    prompt = open(os.path.join(HERE, "analyst.md"), encoding="utf-8").read().replace("{project}", project)
    answer = json_in(ask_claude(prompt, work, tools=("Read", "Grep", "Glob"), add_dir=project))
    if not answer or answer.get("result") not in ("answer", "ask", "none"):
        answer = None
    return answer, f"model {MODEL}, {work}", rules_text


def ground_holds(ground, project):
    """True if the file has the quoted text at that line (three lines either side allowed)."""
    try:
        path = os.path.realpath(os.path.join(project, ground["file"]))
        if not path.startswith(os.path.realpath(project) + os.sep):
            return False
        text = squeeze(ground["text"])
        line = int(ground["line"])
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except (KeyError, TypeError, ValueError, OSError):
        return False
    window = squeeze("".join(lines[max(0, line - 4):line + 3]))
    return len(text) >= 4 and text in window


def checked_grounds(grounds, project):
    held = [g for g in grounds or [] if isinstance(g, dict) and ground_holds(g, project)]
    return held, len(grounds or []) - len(held)


def confirmed_answer(answer, project, pool, need_quote=False):
    """For "do not ask": (the grounds code could confirm, as text; a key for counting), or (None, None)."""
    quote = answer.get("quote") or ""
    parts = [squeeze(x) for x in re.split(r"\s+/\s+|\n+", quote) if squeeze(x)]  # several passages, each word for word
    quoted = len(squeeze(quote)) >= MIN_QUOTE and (squeeze(quote) in pool or
                                                    all(len(x) >= MIN_QUOTE and x in pool for x in parts))
    held, _ = checked_grounds(answer.get("grounds"), project)
    if (not quoted and not held) or (need_quote and not quoted):
        return None, None  # "the user said to go on" needs the user's words, not a code location
    grounds = (f"“{quote}”" if quoted else "") + "".join(f" [{g['file']}:{g['line']}]" for g in held)
    return grounds.strip(), hashlib.sha1((quote or str(held)).encode()).hexdigest()[:12]


def build_question(answer, asked, project):
    """For "ask": (the question for the dialog, notes for the user, the recommended label), or (None, [], None).
    `asked` is what Claude passed to AskUserQuestion; empty when Claude asked in plain text."""
    options = [o for o in answer.get("options") or [] if isinstance(o, dict) and o.get("label") and o.get("description")]
    labels = [o["label"] for o in options]
    if not answer.get("question") or not 2 <= len(options) <= 4 or len(set(labels)) != len(labels):
        return None, [], None
    removed = 0
    for o in options:
        held, lost = checked_grounds(o.get("grounds"), project)
        removed += lost
        if held:
            o["description"] = o["description"].rstrip() + " " + " ".join(f"[{g['file']}:{g['line']}]" for g in held)
    # Claude's own options must not be lost (only checked when the analyst kept to one question).
    lost_options = []
    if len(asked) == 1:
        kept = {o.get("from") for o in options}
        for original in asked[0].get("options") or []:
            if original.get("label") not in kept and original.get("label") not in labels:
                if len(options) < 4:
                    options.append({"label": original["label"], "description": original.get("description") or ""})
                else:
                    lost_options.append(original["label"])
    recommended = answer.get("recommended") if answer.get("recommended") in labels else None
    text = answer["question"]
    for o in options:
        if recommended and o["label"] == recommended:
            options.remove(o)
            o["label"] = o["label"] + " (Recommended)"
            options.insert(0, o)
            break
    if not recommended and answer.get("no_recommendation"):
        text = text.rstrip() + " " + answer["no_recommendation"].strip()
    question = {"question": text, "header": (answer.get("header") or (asked[0].get("header") if asked else "") or "")[:12],
                "multiSelect": bool(answer.get("multiSelect")),
                "options": [{"label": o["label"], "description": o["description"]} for o in options]}
    notes = []
    if removed:
        notes.append(f"{removed} code location(s) could not be confirmed and were removed")
    if lost_options:
        notes.append("left out for lack of room: " + ", ".join(lost_options))
    if len(asked) > 1:
        notes.append(f"Claude asked {len(asked)} questions; one is asked now")
    if not recommended and not answer.get("no_recommendation"):
        notes.append("the analyst gave no recommendation and no reason for that")
    return question, notes, recommended


def json_in(answer):
    m = re.search(r"\{.*\}", answer or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None
