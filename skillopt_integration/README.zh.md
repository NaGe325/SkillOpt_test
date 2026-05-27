# SkillOpt 接入脚手架

这个目录用于把根目录的 `SKILL.md` 接入 SkillOpt 做离线优化。它不会修改 Maven 模块，也不会直接侵入 AgentScope Java 代码；SkillOpt 会通过一个外部 runner 命令调用你的 agent。

## 文件说明

- `adapters/agentscope_java_adapter.py`：SkillOpt EnvAdapter，负责加载数据、写入当前 skill、调用 runner、评分。
- `configs/agentscope_java.yaml`：最小训练配置。
- `data/sample_split/`：示例 train/val/test 数据。
- `examples/echo_runner.py`：只用于验证链路的假 runner。
- `scripts/train_agentscope_skill.py`：训练入口。

## 数据格式

每个 split 目录支持 `.json` 或 `.jsonl`。最小字段：

```json
{
  "id": "case-001",
  "input": "给 agent 的任务",
  "expected": "期望命中的文本",
  "metric": "contains"
}
```

当前内置评分支持：

- `contains`
- `exact`
- `case_insensitive_exact`

如果你的 runner 自己能评分，可以直接输出 `score`，adapter 会优先使用 runner 返回的分数。

## Runner 协议

SkillOpt 每跑一个 case，会给 runner 注入三个环境变量：

- `SKILLOPT_TASK_JSON`：当前任务 JSON 字符串。
- `SKILLOPT_TASK_PATH`：当前任务文件路径。
- `SKILLOPT_SKILL_PATH`：当前候选 skill 文件路径。

runner 需要向 stdout 打印一段 JSON，至少包含：

```json
{
  "output": "agent 最终输出",
  "trace": "可选，执行轨迹",
  "score": 1.0
}
```

`score` 可选；没有时 adapter 会按 `expected` 和 `metric` 自动评分。

## 怎么接你的真实 agent

先把 `skillopt_integration/configs/agentscope_java.yaml` 里的：

```yaml
agent_command: python skillopt_integration/examples/echo_runner.py
```

换成你的真实命令。例如 Java CLI：

```yaml
agent_command: java -jar path/to/your-agent-runner.jar
```

或者 Maven exec：

```yaml
agent_command: mvn -pl agentscope-examples/quickstart exec:java -Dexec.mainClass=com.example.SkillOptRunner
```

你的 runner 读取 `SKILLOPT_SKILL_PATH` 和 `SKILLOPT_TASK_JSON`，运行 agent，最后打印 JSON。

## 运行

在本仓库根目录执行：

```bash
python skillopt_integration/scripts/train_agentscope_skill.py \
  --config skillopt_integration/configs/agentscope_java.yaml
```

前提是你的 Python 环境已经安装 SkillOpt：

```bash
pip install -e /path/to/SkillOpt
```

训练输出默认在：

```text
skillopt_outputs/agentscope_java/
```

重点看：

```text
best_skill.md
history.json
skills/
steps/
```

## 建议的下一步

1. 先把 `data/sample_split/` 换成你的真实 agent case。
2. 写一个真实 runner，确保单个 case 可以输出 `{"output": "...", "trace": "...", "score": 0.0}`。
3. 用 20 到 50 个 case 跑小规模训练。
4. 人工 diff `best_skill.md` 和根目录 `SKILL.md`，确认没有破坏关键约束后再合并。

