"""Train the root SKILL.md with SkillOpt using the local adapter scaffold."""

from __future__ import annotations

import argparse
from pathlib import Path

from skillopt_integration.adapters.agentscope_java_adapter import AgentScopeJavaAdapter
from skillopt.config import flatten_config, is_structured, load_config
from skillopt.engine.trainer import ReflACTTrainer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="skillopt_integration/configs/agentscope_java.yaml")
    parser.add_argument("--out", default=None)
    args, unknown = parser.parse_known_args()

    cfg = load_config(args.config, overrides=unknown)
    env_cfg = dict(cfg.get("env", {})) if isinstance(cfg.get("env"), dict) else {}
    flat = flatten_config(cfg) if is_structured(cfg) else cfg

    if args.out:
        env_cfg["out_root"] = args.out
        flat["out_root"] = args.out

    adapter = AgentScopeJavaAdapter(**env_cfg)
    trainer = ReflACTTrainer(cfg=flat, adapter=adapter)
    trainer.train()


if __name__ == "__main__":
    main()
