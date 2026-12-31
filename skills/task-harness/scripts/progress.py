import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile


def brief(value):
    if not value.strip() or len(value) > 420:
        raise argparse.ArgumentTypeError("需要 1 到 420 个字符")
    return value.strip()


def run_check(directory, command, timeout):
    if not command or timeout < 1:
        raise SystemExit("需要明确的检查命令和正数超时")
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".log", delete=False) as log:
        try:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            log.write(str(error).encode())
            return {"log": log.name, "result": "launch_error"}
        try:
            code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            if isinstance(error, KeyboardInterrupt):
                raise
            return {"log": log.name, "result": "timeout"}
    return {"log": log.name, "result": "passed" if code == 0 else "failed", "exit": code}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init")
    init.add_argument("goal", type=brief)
    init.add_argument("constraints", type=brief)
    init.add_argument("steps", nargs="+", type=brief)
    actions.add_parser("show")
    actions.add_parser("note").add_argument("text", type=brief)
    actions.add_parser("reopen").add_argument("number", type=int)
    check = actions.add_parser("check")
    check.add_argument("--timeout", type=int, default=120)
    check.add_argument("number", type=int)
    check.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    directory = args.directory.resolve()
    state_file = directory / "state.json"
    if args.action == "init":
        directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    if not directory.is_dir():
        parser.error("找不到任务目录")
    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "init":
            state = dict(root=str(Path.cwd()), goal=args.goal, constraints=args.constraints,
                         steps=args.steps, done=0, note="", last=None)
        else:
            state = json.loads(state_file.read_text())
        if state["root"] != str(Path.cwd()):
            parser.error("请切换到原任务目录 " + state["root"])
        current = state["done"] + 1
        total = len(state["steps"])
        status = 0
        if args.action == "note":
            state["note"] = args.text
        elif args.action == "reopen":
            if not 1 <= args.number <= min(current, total):
                parser.error("只能重开当前或已完成的步骤")
            state.update(done=args.number - 1, last=None)
        elif args.action == "check":
            if current > total or args.number != current:
                parser.error("步骤不匹配，请先 show")
            result = run_check(directory, args.command, args.timeout)
            result["step"] = current
            with (directory / "checks.jsonl").open("a") as history:
                print(json.dumps(dict(result, command=args.command)), file=history)
            state["last"] = result
            if result["result"] == "passed":
                state["done"] += 1
            else:
                status = 1
        if args.action != "show":
            with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as output:
                json.dump(state, output, ensure_ascii=False)
            os.replace(output.name, state_file)
        done = state["done"]
        summary = {key: state[key] for key in ("goal", "constraints", "note", "last")}
        summary.update(done=done, total=total, next=None if done == total else
                       {"step": done + 1, "accept": state["steps"][done]})
        print(json.dumps(summary, ensure_ascii=False))
        return status


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"检查点不可用：{error}")
