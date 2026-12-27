"""Tiny config loader: config.yaml (copied from config.example.yaml) with ${ENV_VAR} expansion.

Secrets never live in the YAML: reference them as ${NAME} and export NAME in your shell or a local .env.
"""
import os, re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_ENV = re.compile(r"\$\{([A-Z0-9_]+)\}")


def _expand(v):
    if isinstance(v, str):
        return _ENV.sub(lambda m: os.environ.get(m.group(1), ""), v)
    if isinstance(v, dict):
        return {k: _expand(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_expand(x) for x in v]
    return v


def load(path=None):
    import yaml  # PyYAML
    path = path or os.environ.get("PIPELINE_CONFIG", os.path.join(ROOT, "config.yaml"))
    if not os.path.exists(path):
        raise SystemExit(f"config not found: {path} (cp config.example.yaml config.yaml)")
    with open(path) as f:
        return _expand(yaml.safe_load(f) or {})


def get(cfg, dotted, default=None):
    cur = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur
