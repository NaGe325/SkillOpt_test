"""SkillOpt adapter scaffold for an existing AgentScope Java agent project.

The adapter intentionally treats the agent as an external executable. That
keeps SkillOpt isolated from the Maven project and lets you swap in a Java CLI,
an HTTP client, or a Python wrapper without changing SkillOpt internals.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

from skillopt.datasets.base import BatchSpec, SplitDataLoader
from skillopt.envs.base import EnvAdapter
from skillopt.gradient.reflect import run_minibatch_reflect


class JsonlDataLoader(SplitDataLoader):
    """Load benchmark cases from JSON or JSONL files under train/val/test."""

    def load_split_items(self, split_path: str) -> list[dict[str, Any]]:
        split_dir = Path(split_path)
        if not split_dir.exists():
            raise FileNotFoundError(f"Missing split directory: {split_dir}")

        items: list[dict[str, Any]] = []
        for path in sorted(split_dir.iterdir()):
            if path.suffix == ".json":
                data = json.loads(path.read_text(encoding="utf-8"))
                items.extend(data if isinstance(data, list) else [data])
            elif path.suffix == ".jsonl":
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        items.append(json.loads(line))

        for index, item in enumerate(items):
            item.setdefault("id", f"{split}-{index:04d}")
        return items


class AgentScopeJavaAdapter(EnvAdapter):
    """Run an external agent command for each task and score the response."""

    def __init__(
        self,
        *,
        split_dir: str,
        skill_init: str,
        agent_command: str,
        timeout_sec: int = 120,
        out_root: str | None = None,
        **_: Any,
    ) -> None:
        self.split_dir = Path(split_dir).expanduser().resolve()
        self.skill_init = Path(skill_init).expanduser().resolve()
        self.agent_command = agent_command
        self.timeout_sec = timeout_sec
        self.out_root = Path(out_root).expanduser().resolve() if out_root else None
        self.dataloader = JsonlDataLoader(
            split_dir=str(self.split_dir),
            split_mode="split_dir",
        )

    def setup(self, cfg: dict) -> None:
        super().setup(cfg)
        self.dataloader.setup(cfg)

    def get_dataloader(self):
        return self.dataloader

    def build_env_from_batch(self, batch: BatchSpec, **kwargs: Any) -> list[dict[str, Any]]:
        return list(batch.payload or [])

    def build_train_env(self, batch_size: int, seed: int, **kwargs: Any) -> list[dict[str, Any]]:
        batch = self.dataloader.build_train_batch(batch_size=batch_size, seed=seed, **kwargs)
        return self.build_env_from_batch(batch, **kwargs)

    def build_eval_env(self, env_num: int, split: str, seed: int, **kwargs: Any) -> list[dict[str, Any]]:
        batch = self.dataloader.build_eval_batch(env_num=env_num, split=split, seed=seed, **kwargs)
        return self.build_env_from_batch(batch, **kwargs)

    def rollout(self, env: list[dict[str, Any]], skill_content: str, out_dir: str, **kwargs: Any) -> list[dict[str, Any]]:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        skill_path = out_path / "skill.md"
        skill_path.write_text(skill_content, encoding="utf-8")

        records: list[dict[str, Any]] = []

        for item in env:
            record = self._run_case(item=item, skill_path=skill_path, case_dir=out_path / item["id"])
            records.append(record)

        return records

    def reflect(
        self,
        results: list[dict[str, Any]],
        skill_content: str,
        out_dir: str,
        **kwargs: Any,
    ) -> list[dict[str, Any] | None]:
        prediction_dir = kwargs.get("prediction_dir", os.path.join(out_dir, "predictions"))
        patches_dir = kwargs.get("patches_dir", os.path.join(out_dir, "patches"))
        return run_minibatch_reflect(
            results=results,
            skill_content=skill_content,
            prediction_dir=prediction_dir,
            patches_dir=patches_dir,
            workers=int(getattr(self, "_cfg", {}).get("analyst_workers", 1)),
            failure_only=bool(getattr(self, "_cfg", {}).get("failure_only", False)),
            minibatch_size=int(getattr(self, "_cfg", {}).get("minibatch_size", 1)),
            edit_budget=int(getattr(self, "_cfg", {}).get("edit_budget", 2)),
            random_seed=kwargs.get("random_seed"),
            error_system=self.get_error_minibatch_prompt(),
            success_system=self.get_success_minibatch_prompt(),
            step_buffer_context=kwargs.get("step_buffer_context", ""),
            meta_skill_context=kwargs.get("meta_skill_context", ""),
            update_mode=getattr(self, "_cfg", {}).get("skill_update_mode", "patch"),
        )

    def get_task_types(self) -> list[str]:
        return ["agentscope_java"]

    def _run_case(self, *, item: dict[str, Any], skill_path: Path, case_dir: Path) -> dict[str, Any]:
        case_dir.mkdir(parents=True, exist_ok=True)
        task_path = case_dir / "task.json"
        task_path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")

        env = {
            **os.environ,
            "SKILLOPT_TASK_JSON": json.dumps(item, ensure_ascii=False),
            "SKILLOPT_TASK_PATH": str(task_path),
            "SKILLOPT_SKILL_PATH": str(skill_path),
        }

        completed = subprocess.run(
            shlex.split(self.agent_command),
            cwd=str(Path(__file__).resolve().parents[2]),
            env=env,
            text=True,
            capture_output=True,
            timeout=self.timeout_sec,
            check=False,
        )

        raw = completed.stdout.strip()
        try:
            payload = json.loads(raw.splitlines()[-1]) if raw else {}
        except json.JSONDecodeError:
            payload = {"output": raw}

        output = str(payload.get("output", ""))
        trace = payload.get("trace") or raw or completed.stderr
        score = self._score(item=item, output=output, payload=payload)

        result = {
            "id": item["id"],
            "input": item.get("input"),
            "expected": item.get("expected"),
            "output": output,
            "score": score,
            "hard": 1 if score >= 1.0 else 0,
            "soft": score,
            "trajectory": trace,
            "returncode": completed.returncode,
            "stderr": completed.stderr,
        }
        (case_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    @staticmethod
    def _score(*, item: dict[str, Any], output: str, payload: dict[str, Any]) -> float:
        if "score" in payload:
            return max(0.0, min(1.0, float(payload["score"])))

        expected = item.get("expected")
        metric = item.get("metric", "contains")
        if expected is None:
            return 0.0

        expected_text = str(expected).strip()
        output_text = output.strip()

        if metric == "exact":
            return 1.0 if output_text == expected_text else 0.0
        if metric == "case_insensitive_exact":
            return 1.0 if output_text.lower() == expected_text.lower() else 0.0
        if metric == "contains":
            return 1.0 if expected_text.lower() in output_text.lower() else 0.0

        raise ValueError(f"Unsupported metric: {metric}")
