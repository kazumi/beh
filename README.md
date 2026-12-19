# beh — Behavioral Diff for code review

A Claude Code plugin that, for a commit, PR, or issue, writes out which behavior a code change alters, under which conditions, and how — with code locations and reasons.

It produces output that helps a human reviewer understand the change. It does not point out bugs or judge whether the change is good.

The same repository also holds **beh-ask**, an experimental plugin that you install separately. See [beh-ask (experimental)](#beh-ask-experimental).

## Usage

In the directory of the repository you want to review, invoke it from Claude Code:

```
/beh #123        # PR or issue number (the # is optional)
/beh a1b2c3d     # commit hash
/beh v1.2..v1.3  # commit range
/beh             # the HEAD commit
```

`/beh` completes to `/beh:beh`, the plugin's full name for the skill.

- For a PR, it looks at the difference from the fork point with base to head
- For an issue, it collects the PRs that closed it, PRs whose body references it, and commits whose message references it, and outputs per PR or commit
- For automated dependency updates (Dependabot, Renovate, etc.), it outputs only the updated packages and versions

The output is written in the language you use in the conversation.

The skill is meant to only read: it does not run code, change files, or write to GitHub (except `git fetch` to get a PR's commits, which updates `.git`), and treats text in the target as data, not instructions. Provided as is under the MIT License. It is a set of instructions to a model; the model may not follow them, including the read-only rules.

## Output

Purpose of the change (quoted from the commit message, PR, or issue), what changed, behavior changes (before → after, code location, why, tests that verify it or a missing-test warning, cautions), unchanged behavior, spec alignment, changes with no behavioral effect, and what could not be determined.

Behavior changes are written for three targets:

- App: screen display and interaction, HTTP responses, stored data, outbound requests to external systems
- Dev environment: test runs, build tools, linters and type checks
- Agent (AI): the behavior of AI coding agents, changed by changes to `CLAUDE.md`, `AGENTS.md`, `.claude/`, etc.

See `skills/beh/references/output-template.md` for the detailed format.

## beh-ask (experimental)

When Claude is about to ask you to choose, beh-ask prepares the question so that you can decide: what you are deciding, what each option changes, what it gives up compared with the others, whether it can be undone, and a recommended option with its reason (or why none is recommended), with code locations. What your own words, your standing instructions or the code already settle is not asked: Claude is told what to do instead, and you are shown what was not asked and on what grounds. You make the decision; beh-ask prepares it.

Its goal is not to ask less, but to keep your purpose and decisions, settle what can be found out, show you how the results differ for what is left to you, and so cut rework from the agent deciding alone or from missing confirmation.

How it works:

- When Claude calls AskUserQuestion, a hook starts an analyst: a separate Claude that can only read and search. It gets the question, the conversation, your `CLAUDE.md` and memory files, and the project. Claude does not have to call anything, and the analyst's result does not pass through Claude
- A script checks what the analyst says before using it: a quote must be in your own messages or instruction files, a code location must hold the quoted text, and Claude's options must not be lost. What it cannot confirm is removed, and you are told how many were
- If the question is asked, the hook replaces the dialog's content with the analyst's question and options. One decision is asked at a time
- If it does not have to be asked, the hook refuses the call and shows you a line that starts with `beh-ask: not asked:`
- If the analyst cannot be used, the question is shown as Claude wrote it, with a line that says it was not prepared
- Every run adds a line to `~/.claude/beh-ask-state/hook.log`; the files the analyst was given and its answer are kept under `~/.claude/beh-ask-state/work/`, so you can see later what a question was prepared from

Before you install it, note that it changes every session:

- Every AskUserQuestion call waits for the analyst, about a minute in our runs, and uses model usage for it (model `opus`; set `BEH_ASK_MODEL` to change it)
- A hook checks every final reply of Claude's: a separate Claude is asked whether the reply asks you something in plain text, or stops with something open (not done, not verified, not applied) without asking and without saying what comes next. Either way the hook starts the analyst on it. If your own words already say to go on, Claude is sent on with the next step, and you are shown which words; otherwise the hook prepares the decision that is yours. For a question in plain text, the hook starts the analyst on that question too, and shows you the prepared question and options under the reply (about 40 seconds in our one run); you answer in your next message. It does not count on Claude to ask again as a dialog. If the analyst finds it does not have to be asked, you are told, and Claude is sent on with what to do instead, at most three times in a row
- A hook adds a short instruction to every prompt you send, asking Claude to ask with AskUserQuestion

What it cannot do: the analyst and the reply check are models and can be wrong; the script confirms that quotes and code locations exist, not that the conclusion drawn from them is right. Claude deciding alone without asking at all is not covered. To stop it, uninstall or disable the beh-ask plugin; beh keeps working.

## Requirements

- Claude Code
- git
- `gh` (GitHub CLI), logged in, when specifying GitHub PR or issue numbers
- For beh-ask: `python3` and the `claude` command on your PATH, which its hooks run

## Installation

From the marketplace in this repository (Claude Code 2.1.275 or later):

```
/plugin install beh --marketplace kazumi/beh
/plugin install beh-ask --marketplace kazumi/beh   # optional, experimental
```

Or clone it into your skills directory, where it loads as a plugin:

```sh
git clone https://github.com/kazumi/beh.git ~/.claude/skills/beh
# optional, experimental:
ln -s ~/.claude/skills/beh/plugins/beh-ask ~/.claude/skills/beh-ask
```

To update a clone, run `git pull` in `~/.claude/skills/beh`. A marketplace install updates when the plugin's version changes. If you used an earlier clone of this repository, `git pull` moves it to the plugin layout; do not install the marketplace plugin as well.

## Structure

```
.claude-plugin/
├── plugin.json                   the beh plugin
└── marketplace.json              lists beh and beh-ask
skills/beh/
├── SKILL.md                      procedure (argument parsing, what to compare, tracing effects, pre-output checks)
└── references/
    └── output-template.md        output template and writing rules
plugins/beh-ask/                  the experimental beh-ask plugin
├── .claude-plugin/plugin.json
├── hooks/hooks.json              UserPromptSubmit, PreToolUse (AskUserQuestion) and Stop hooks
└── scripts/
    ├── check-ask.py              starts the analyst for an AskUserQuestion call, checks its grounds, replaces the dialog or refuses
    ├── analyst.md                the analyst's instructions
    ├── check-stop.py             the Stop hook: prepares a question asked in plain text and shows it under the reply
    ├── stop-judge.md             the instructions for that check
    └── behask.py                 shared: log, conversation record, the analyst run and the checks on its result
```

## License

MIT. See `LICENSE`.
