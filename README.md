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

When Claude is about to give you options to choose from, beh-ask turns them into the decisions you actually have to make, and for each shows its target, what happens if nothing is chosen, what each option leads to compared with the others, and a recommended option with its reason, with code locations. Each question also has a "Leave it to you" option. A question like "what should we do next?" becomes the decisions inside it. Facts that the code answers are answered instead of asked. Before any of this, it checks whether the question should be asked at all, reading your own messages in the session transcript: if you asked something that has not been answered yet, if your words or a recorded decision already give the answer, or if the options rest on a premise you did not state, Claude answers, reports what it decided, or rebuilds the question instead of asking. It decides alone only what your own words or a recorded decision answer and what can be undone; push, delete, publish and the like are always asked, and when the check is unsure, it asks.

Its goal is not to ask less, but to keep your purpose and decisions, settle what can be found out, show you how the results differ for what is left to you, and so cut rework from the agent deciding alone or from missing confirmation.

How it works:

- Claude runs `/beh-ask:ask` in a separate, read-only context before asking
- Claude shows the current state and the list of decisions in its reply, then asks up to four questions at a time with AskUserQuestion
- The list and your answers are kept in `tmp/claude/beh-ask_*.md` in your project while questions remain, and the file is deleted at the end. One entry per check (the question, whether it was asked and why, what Claude did) is kept in `tmp/claude/beh-ask.log.md`, so you can see later whether not asking was right. Consider adding `tmp/claude/` to your `.gitignore`

Before you install it, note that it changes every session, not only when you call it:

- A hook blocks AskUserQuestion until the question has been through `/beh-ask:ask`
- A hook checks Claude's final reply, and sends it back through `/beh-ask:ask` if it asks you to decide or answer in plain text
- A hook adds a short instruction to every prompt you send, asking Claude to give options with AskUserQuestion rather than in its reply
- Each question takes extra time and model usage, more as it contains more decisions

It is a set of instructions to a model; Claude may not follow them. The reply check looks for wording such as "should I" or 「てよいか」, so a question worded otherwise gets through, and a reply that only mentions such wording outside quotes is sent back once. To stop it, uninstall or disable the beh-ask plugin; beh keeps working.

## Requirements

- Claude Code
- git
- `gh` (GitHub CLI), logged in, when specifying GitHub PR or issue numbers
- For beh-ask: `bash` and `grep`, which its hook runs. On Windows, Git Bash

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
├── skills/ask/SKILL.md           checks whether to ask, splits options into decisions and compares them
├── hooks/hooks.json              UserPromptSubmit, PreToolUse (AskUserQuestion) and Stop hooks
└── scripts/
    ├── check-ask.sh              lets AskUserQuestion through only after /beh-ask:ask
    └── check-stop.sh             sends a reply that asks in plain text back through /beh-ask:ask
```

## License

MIT. See `LICENSE`.
