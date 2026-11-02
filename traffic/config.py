"""Load the settings from config.yaml and secrets from a .env file.

Why two files?
  * config.yaml  -> normal settings, safe to share with your team / judges.
  * .env         -> secrets (Telegram token). Never share or upload this file.
"""
import os
from pathlib import Path

import yaml

# Folder that contains config.yaml (one level above this file)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env(env_path=None):
    """Read KEY=VALUE lines from .env into environment variables."""
    env_path = Path(env_path or PROJECT_ROOT / ".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        # Don't overwrite a variable that is already set in the system
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _merge(base, extra):
    """Copy values from `extra` into `base`, going inside nested sections."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(path=None, site=None):
    """Return the whole config as a Python dictionary.

    site: optional small YAML file (e.g. sites/poland_morning.yaml) with only the
          settings that are different for one camera - usually the road polygon,
          count line and calibration. Everything else comes from config.yaml.
    """
    path = Path(path or PROJECT_ROOT / "config.yaml")
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if site:
        with open(site, encoding="utf-8") as f:
            _merge(cfg, yaml.safe_load(f) or {})
    load_env()
    # Make relative paths (database, snapshots) relative to the project folder
    cfg["database"] = str(PROJECT_ROOT / cfg.get("database", "data/traffic.db"))
    cfg["snapshot_dir"] = str(PROJECT_ROOT / cfg.get("snapshot_dir", "data/snapshots"))
    return cfg


def camera_info(cfg, camera_id):
    """Find one camera's details (name, lat, lon) by its id."""
    for cam in cfg.get("cameras", []):
        if cam["id"] == camera_id:
            return cam
    # Unknown camera: return a placeholder so the program still runs
    return {"id": camera_id, "name": camera_id, "lat": 0.0, "lon": 0.0, "direction": "NS"}
