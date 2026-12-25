import json
import os

from .workspace import (
    CONFIG_FILE,
    require_current_workspace,
    workspace_file_path,
    workspace_migration_lock,
)


class ConfigError(ValueError):
    """The project configuration can't be read."""


def parse_config(content):
    """Return the configuration held in one file's text."""

    try:
        config = json.loads(content)
    except json.JSONDecodeError as error:
        raise ConfigError(f"{CONFIG_FILE} is not valid JSON: {error}") from error
    if not isinstance(config, dict):
        raise ConfigError(f"{CONFIG_FILE} must hold a JSON object")
    return config


def load_config(project_path="."):
    with workspace_migration_lock(project_path):
        require_current_workspace(project_path)
        file_path = workspace_file_path(project_path, CONFIG_FILE)
        if not os.path.exists(file_path):
            return {}
        with open(file_path, "r", encoding="utf-8") as f:
            return parse_config(f.read())


def save_config(config_dict, project_path="."):
    with workspace_migration_lock(project_path):
        require_current_workspace(project_path)
        file_path = workspace_file_path(project_path, CONFIG_FILE)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=2)
