import argparse
import json
from pathlib import Path


def unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("重复字段")
    return record


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def records(path):
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            row = json.loads(line, object_pairs_hook=unique_fields)
            if not isinstance(row, dict) or not isinstance(row.get("case"), str) or not row["case"].strip():
                raise ValueError(f"{path}:{number} case 无效")
            yield row["case"], row


def score(expected, observed, trials):
    if trials < 1:
        raise ValueError("k 必须为正数")
    answers = {}
    for case, row in records(expected):
        if set(row) != {"case", "expected"} or case in answers:
            raise ValueError(f"预期重复或结构错误：{case}")
        answers[case] = canonical(row["expected"])
    if not answers:
        raise ValueError("评估集为空")
    hits = dict.fromkeys(answers, 0)
    seen = set()
    failed = errors = 0
    examples = []
    for case, row in records(observed):
        trial = row.get("trial")
        if case not in answers or type(trial) is not int or not 1 <= trial <= trials:
            raise ValueError(f"未知 case 或 trial 越界：{case}")
        if (case, trial) in seen:
            raise ValueError(f"重复试验：{case}/{trial}")
        seen.add((case, trial))
        if set(row) == {"case", "trial", "error"} and isinstance(row["error"], str) and row["error"].strip():
            errors += 1
            reason = "error"
        elif set(row) == {"case", "trial", "actual"}:
            if canonical(row["actual"]) == answers[case]:
                hits[case] += 1
                continue
            failed += 1
            reason = "mismatch"
        else:
            raise ValueError(f"观测结构错误：{case}/{trial}")
        if len(examples) < 6:
            examples.append([case[:80], trial, reason])
    count = len(answers)
    missing = count * trials - len(seen)
    report = dict(cases=count, k=trials, passed=sum(hits.values()), failed=failed,
                  errors=errors, missing=missing, examples=examples)
    if errors or missing:
        return report, 2
    report["pass@k"] = sum(value > 0 for value in hits.values()) / count
    report["pass^k"] = sum(value == trials for value in hits.values()) / count
    return report, int(failed > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("expected", type=Path)
    parser.add_argument("observed", type=Path)
    parser.add_argument("--k", type=int, required=True)
    args = parser.parse_args()
    try:
        result, status = score(args.expected, args.observed, args.k)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(status)
