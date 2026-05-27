"""Tiny runner used only to verify the SkillOpt adapter wiring.

Replace this file or the `env.agent_command` config value with your real
AgentScope Java invocation.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


task = json.loads(os.environ["SKILLOPT_TASK_JSON"])
skill_path = Path(os.environ["SKILLOPT_SKILL_PATH"])
skill_text = skill_path.read_text(encoding="utf-8")

output = task.get("mock_output") or task.get("input", "")
trace = {
    "runner": "echo_runner",
    "skill_chars": len(skill_text),
    "task_id": task.get("id"),
}

print(json.dumps({"output": output, "trace": trace}, ensure_ascii=False))

