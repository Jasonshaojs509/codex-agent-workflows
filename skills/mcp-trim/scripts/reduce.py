import argparse
import hashlib
import json
import sys


def strict_object(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("重复字段")
    return record


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=argparse.FileType("r", encoding="utf-8"))
    parser.add_argument("--id", required=True)
    parser.add_argument("--fields", nargs="+", required=True)
    parser.add_argument("--where", nargs=2, metavar=("FIELD", "JSON"))
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--bytes", type=int, default=2048)
    args = parser.parse_args()
    if args.limit < 0 or args.bytes < 128:
        parser.error("limit 必须非负，bytes 至少为 128")
    if args.where:
        field, target = args.where
        expected = encode(json.loads(target, object_pairs_hook=strict_object))
    seen = {}
    count = matches = 0
    sample = []
    for count, line in enumerate(args.source, 1):
        try:
            row = json.loads(line, object_pairs_hook=strict_object)
            if not isinstance(row, dict):
                raise ValueError("需要对象")
            identity = row[args.id]
            if type(identity) not in (str, int) or not str(identity).strip():
                raise ValueError("无效 ID")
            digest = hashlib.sha256(encode(row)).digest()
            if identity in seen:
                if seen[identity] != digest:
                    raise ValueError("同一 ID 数据冲突")
                continue
            seen[identity] = digest
            if args.where and encode(row[field]) != expected:
                continue
            matches += 1
            projected = {key: row[key] for key in args.fields}
            if any(isinstance(value, (dict, list)) for value in projected.values()):
                raise ValueError("请显式展开嵌套字段")
            if len(sample) < args.limit and len(encode(projected)) <= args.bytes:
                sample.append(projected)
                if len(encode(sample)) > args.bytes - 100:
                    sample.pop()
        except (ValueError, KeyError, UnicodeError) as error:
            parser.error(f"第 {count} 行：{error}")
    report = dict(rows=count, unique=len(seen), duplicates=count - len(seen),
                  matched=matches, omitted=matches - len(sample), sample=sample)
    while len(encode(report)) + 1 > args.bytes:
        if not sample:
            parser.error("字节上限不足以报告统计")
        sample.pop()
        report["omitted"] += 1
    sys.stdout.buffer.write(encode(report) + b"\n")


if __name__ == "__main__":
    main()
