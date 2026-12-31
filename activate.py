import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
REGISTRY = Path.home() / ".agents/skills"
NAMES = ("task-harness", "mcp-trim", "agent-evals")


def discovery():
    messages = [
        {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "verify-skills", "version": "1"}}},
        {"method": "initialized"},
        {"id": 2, "method": "skills/list", "params": {"cwds": [str(Path.home())], "forceReload": True}},
    ]
    with subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as process:
        try:
            for message in messages:
                print(json.dumps(message), file=process.stdin, flush=True)
                if "id" not in message:
                    continue
                for line in process.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == message["id"]:
                        if "error" in reply:
                            raise RuntimeError(reply["error"])
                        break
                else:
                    raise RuntimeError("Codex 发现服务提前结束")
            data = reply["result"]["data"][0]
            if data["errors"]:
                raise RuntimeError(data["errors"])
            return data["skills"]
        finally:
            process.terminate()


def fingerprints():
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for name in NAMES for path in sorted((ROOT / "skills" / name).rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts}


def verify_catalog(entries, allow_missing):
    result = {}
    for name in NAMES:
        matches = [entry for entry in entries if entry["name"] == name]
        directory = ROOT / "skills" / name
        link = REGISTRY / name
        if not matches and allow_missing and not link.exists() and not link.is_symlink():
            continue
        if (len(matches) != 1 or not matches[0]["enabled"] or not link.is_symlink()
                or link.resolve() != directory or Path(matches[0]["path"]).resolve() != directory / "SKILL.md"):
            raise RuntimeError(f"{name} 有冲突、未启用或来源不一致")
        result[name] = matches[0]["path"]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enable", action="store_true")
    args = parser.parse_args()
    before = fingerprints()
    subprocess.run([sys.executable, ROOT / "verify.py"], check=True)
    existing = verify_catalog(discovery(), args.enable)
    if before != fingerprints():
        raise RuntimeError("测试过程中技能发生变化")
    created = []
    try:
        if args.enable:
            REGISTRY.mkdir(parents=True, exist_ok=True)
        for name in NAMES:
            if name not in existing and args.enable:
                link = REGISTRY / name
                link.symlink_to(ROOT / "skills" / name, target_is_directory=True)
                created.append(link)
        enabled = verify_catalog(discovery(), False)
        if before != fingerprints():
            raise RuntimeError("发现过程中技能发生变化")
        print(json.dumps({"new_links": len(created), "enabled": enabled, "sha256": before}, indent=2))
    except BaseException:
        for link in created:
            if link.is_symlink() and link.resolve() == ROOT / "skills" / link.name:
                link.unlink()
        raise


if __name__ == "__main__":
    main()
