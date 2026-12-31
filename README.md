# Codex Agent Workflows

**English** · [简体中文](README.zh-CN.md)

Three Codex skills for resuming work, reducing large tool results, and checking whether an agent succeeds consistently. Each skill includes a small Python command that also works outside a model session.

| Skill | When to use it | What you get |
| --- | --- | --- |
| [`task-harness`](skills/task-harness/SKILL.md) | A fix spans multiple steps or sessions | A checkpoint, the next acceptance check, and a log for each attempt |
| [`mcp-trim`](skills/mcp-trim/SKILL.md) | An MCP export has overlapping pages or too many fields | Unique counts and a byte-limited sample of selected fields |
| [`agent-evals`](skills/agent-evals/SKILL.md) | A tool or skill sometimes passes and sometimes fails | Per-suite success rates, failure IDs, and a machine-readable exit code |

The skill instructions are in Simplified Chinese. Prompts can be in English or Chinese. No background process, new MCP server, or changes to `AGENTS.md` are needed.

## Install

Use Linux with Python 3.12, Git, and Codex CLI on `PATH`. The helpers use the Python standard library. The installation checks also use PyYAML and the Codex `skill-creator` validator at `~/.codex/skills/.system/skill-creator/scripts/quick_validate.py`.

```sh
git clone https://github.com/Jasonshaojs509/codex-agent-workflows.git
cd codex-agent-workflows
python3 activate.py --enable
```

The installer runs the tests, checks the Codex catalog for conflicts, then links the three directories under `~/.agents/skills/`. It refreshes the catalog and verifies each name and path. If verification fails, it removes the links created during that run. Keep this checkout in place.

Start a new Codex session and try one of these prompts.

```text
$task-harness Reproduce the missing-field bug, fix it, rerun the failing test and then the full suite. Save a checkpoint.
$mcp-trim Count unique open tickets in tickets.jsonl. Show only three IDs and flag conflicting duplicates.
$agent-evals Score two independent runs per case. Identify cases that passed only once.
```

## Try the helpers

Run these examples from the checkout. They only use temporary local files.

### Resume a checked task

```sh
work=$(mktemp -d)
helper=skills/task-harness/scripts/progress.py
python3 "$helper" "$work/task" init 'Check the export' 'Keep input unchanged' 'Valid JSON'
printf '%s\n' '{"count":2}' > "$work/export.json"
python3 "$helper" "$work/task" check 1 -- python3 -m json.tool "$work/export.json"
python3 "$helper" "$work/task" show
```

`next` becomes `null` when all checks pass. A failed check keeps the step open. Inspect the log, repair the cause and repeat the check. Use `note` to capture decisions and `reopen 1` to invalidate stale results. Resume from the original working directory.

### Reduce an export

```sh
printf '%s\n' '{"id":1,"open":true}' '{"id":1,"open":true}' '{"id":2,"open":false}' |
  python3 skills/mcp-trim/scripts/reduce.py - --id id --fields id --where open true --limit 3
```

This reports three input rows, two unique IDs, and one match. Conflicting records with the same ID stop the command. The helper processes local JSONL or standard input. Check upstream pagination separately.

### Measure repeatability

```sh
work=$(mktemp -d)
printf '%s\n' '{"case":"refund","expected":-3}' > "$work/expected.jsonl"
printf '%s\n' '{"case":"refund","trial":1,"actual":-3}' \
  '{"case":"refund","trial":2,"actual":3}' > "$work/observed.jsonl"
python3 skills/agent-evals/scripts/score.py "$work/expected.jsonl" "$work/observed.jsonl" --k 2
```

This example intentionally exits with `1`. The case passed once (`pass@k = 1`) but failed the consistency check (`pass^k = 0`). The scorer compares independent observations that you supply. It does not run a model.

| Exit code | Scorer result |
| --- | --- |
| `0` | Every trial matched |
| `1` | At least one observed result differed |
| `2` | Invalid input, missing trial, or execution error |

## Verify and maintain

- `python3 verify.py` runs the regression suite without registering skills. It reads the local MCP inventory through `codex mcp list --json`.
- `python3 activate.py` runs the suite and verifies the installed links through `codex app-server`.
- `python3 activate.py --enable` also creates missing links. Repeating it leaves existing matching links in place.

The links point to live files. Test updates in a separate checkout before replacing the installed version. To uninstall, run this from the original checkout. It removes only links resolving to these directories.

```sh
for name in task-harness mcp-trim agent-evals; do
  link="$HOME/.agents/skills/$name"
  if [ -L "$link" ] && [ "$(readlink -f "$link")" = "$(realpath "skills/$name")" ]; then
    unlink "$link"
  fi
done
```

## Safety and scope

The checkpoint helper executes the command you provide with your current permissions and stores its arguments and output locally. Use trusted checks and keep secrets out of command lines and logs. Review test failures before publishing a change. A zero exit code only establishes the condition your check actually tested.

The workflows draw on [Anthropic Engineering](https://www.anthropic.com/engineering) and [Codex skills](https://developers.openai.com/codex/skills). This is an independent project.
