# Codex Agent Workflows 中文使用说明

[English](README.md) · **简体中文**

这套工具把长任务进度、大批量工具返回和重复评估分成三个独立技能。可以在 Codex 里按需调用，也可以直接运行 Python 脚本。

| 遇到的问题 | 使用哪个技能 | 如何判断结果 |
| --- | --- | --- |
| 修复跨多个会话，重启后不知道从哪里继续 | [`task-harness`](skills/task-harness/SKILL.md) | 查看上次检查、失败日志和下一项验收条件 |
| MCP 导出太大，分页之间还有重复数据 | [`mcp-trim`](skills/mcp-trim/SKILL.md) | 查看唯一记录数、重复数、命中数和有限样本 |
| 同一个任务有时成功、有时失败 | [`agent-evals`](skills/agent-evals/SKILL.md) | 同时查看至少成功一次和每次都成功的任务比例 |

## 安装

建议使用 Linux 和 Python 3.12。确保已安装 Git，当前终端能运行 `codex --version`。三个助手只用 Python 标准库。安装验收还会用到 PyYAML 和 Codex 自带的 `~/.codex/skills/.system/skill-creator/scripts/quick_validate.py`。

```sh
git clone https://github.com/Jasonshaojs509/codex-agent-workflows.git
cd codex-agent-workflows
python3 activate.py --enable
```

安装器先运行测试，检查名称冲突，再在 `~/.agents/skills/` 下创建三个符号链接。随后重新读取 Codex 目录，确认每个技能只出现一次、处于启用状态且来源正确。验证失败会撤回本次新增链接。请保留原仓库目录。

新开一个 Codex 会话即可使用。可以让 Codex 按需求选择技能，也可以在请求里指定名称。无需改写全局 `AGENTS.md`、注册新 MCP 服务或启动后台任务。

## 一、分步修复与断点续跑

> `$task-harness 修复导入记录缺少数量字段时的异常。先复现，再修复并执行回归测试，保留可以续跑的进度。`

下面的例子可在仓库根目录运行。它建立临时任务，验证一份 JSON，再读取进度。

```sh
work=$(mktemp -d)
helper=skills/task-harness/scripts/progress.py
python3 "$helper" "$work/task" init '检查导出文件' '保留原始数据' '文件是有效 JSON'
printf '%s\n' '{"count":2}' > "$work/export.json"
python3 "$helper" "$work/task" check 1 -- python3 -m json.tool "$work/export.json"
python3 "$helper" "$work/task" note '已检查格式，业务字段仍需另行核对'
python3 "$helper" "$work/task" show
```

- `init` 接受目标、约束和一个或多个验收项。长期任务请选一个新的持久化目录，例如 `~/.local/state/codex-tasks/import-fix`。
- `check` 只运行当前编号的检查，退出码为零才推进。默认超时为 120 秒，可以用 `check --timeout 300 1 -- 命令` 修改。
- `show` 返回精简状态。`next` 为 `null` 表示计划中的检查已经全部通过。失败时查看 `last.log`，由 Codex 或开发者修复后重跑原命令。
- `note` 覆盖上一次备注。使用 `reopen 1` 会重新打开第一项并使后续验收失效。跨会话恢复需回到原项目工作目录。

检查命令继承当前用户的权限。参数和输出会保存在任务目录，避免放入密钥或敏感内容。检查点只保存任务状态，不会调整模型上下文窗口或自动压缩阈值。

## 二、压缩 MCP 导出结果

> `$mcp-trim 统计 tickets.jsonl 里仍打开的唯一工单数，只列三个 ID，遇到同一 ID 的内容冲突就报告。`

```sh
printf '%s\n' '{"id":1,"open":true}' '{"id":1,"open":true}' '{"id":2,"open":false}' |
  python3 skills/mcp-trim/scripts/reduce.py - --id id --fields id --where open true --limit 3
```

预期读取 3 行，去重后剩 2 个 ID，命中 1 条。将 `-` 换成文件路径即可读取本地 JSONL。每行需要是一个对象。

| 参数 | 用途 |
| --- | --- |
| `--id id` | 按顶层字段 `id` 去重。同一 ID 对应不同内容时终止 |
| `--fields id status` | 样本只展示指定的顶层标量字段 |
| `--where status '"open"'` | 精确匹配字符串；布尔值使用 `true` 或 `false` |
| `--limit 3` | 至多展示 3 条。只想看统计时用 `0` |
| `--bytes 2048` | 限制输出字节数，`omitted` 给出未展示的命中数 |

脚本只处理收到的行。需要全量统计时，应先确认上游快照、分页游标和结束标志。优先在服务端缩小字段范围，避免原始大结果先进入对话。

## 三、验证多次执行是否稳定

> `$agent-evals 用两次独立观测评估每个用例。找出只成功一次的用例，漏测时暂停发布。`

```sh
work=$(mktemp -d)
printf '%s\n' '{"case":"refund","expected":-3}' > "$work/expected.jsonl"
printf '%s\n' '{"case":"refund","trial":1,"actual":-3}' \
  '{"case":"refund","trial":2,"actual":3}' > "$work/observed.jsonl"
python3 skills/agent-evals/scripts/score.py "$work/expected.jsonl" "$work/observed.jsonl" --k 2
```

本例故意让第二次退款金额的符号出错。唯一用例至少成功一次，`pass@k` 为 100%。没有用例每次都成功，`pass^k` 为 0%。脚本按预期返回 `1`。

| 退出码 | 含义 | 处理方式 |
| --- | --- | --- |
| `0` | 所有观测都与预期一致 | 通过本轮确定性检查 |
| `1` | 存在结果差异 | 按失败编号定位原因，修复并重新执行 |
| `2` | 格式错误、漏测、重复试验或运行异常 | 先处理数据与环境问题 |

评分脚本不会代为调用模型。实际评估时，每次试验从独立环境开始，由外部检查器读取产物和副作用。执行异常可记成 `{"case":"refund","trial":2,"error":"timeout"}`。不要复制单次结果充当多次观测。

## 复验、更新和卸载

| 命令 | 用途 |
| --- | --- |
| `python3 verify.py` | 仅运行测试，包括读取本地 MCP 配置清单，不注册技能 |
| `python3 activate.py` | 运行测试，并通过 Codex 检查已安装技能的来源与启用状态 |
| `python3 activate.py --enable` | 测试通过后补齐缺失链接。重复执行不会重复注册 |

符号链接直接指向当前仓库。升级前先在独立副本里运行 `python3 verify.py`，确认通过后再替换已安装版本。如果提示同名冲突，先检查已有技能的来源。不要直接覆盖其他项目的目录。

在原仓库根目录运行以下命令，只移除指向本仓库的三个符号链接，保留任务历史和源码。

```sh
for name in task-harness mcp-trim agent-evals; do
  link="$HOME/.agents/skills/$name"
  if [ -L "$link" ] && [ "$(readlink -f "$link")" = "$(realpath "skills/$name")" ]; then
    unlink "$link"
  fi
done
```

设计参考了 [Anthropic Engineering](https://www.anthropic.com/engineering) 与 [Codex Skills](https://developers.openai.com/codex/skills)。本项目独立维护。
