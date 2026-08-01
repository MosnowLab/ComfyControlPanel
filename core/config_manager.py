import os
import json
from typing import Any


class ConfigManager:
    def __init__(self, config_path: str):
        self.config_path = config_path
        self.config = self._load()

    def _load(self) -> dict:
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return self._defaults()
        return self._defaults()

    def _defaults(self) -> dict:
        return {
            "comfyui_base_path": "",
            "last_output_dir": "",
            "theme": "dark",
            "window_geometry": [100, 100, 1200, 800],
            "urls": {
                "github": "https://github.com/your-name",
                "bilibili": "https://space.bilibili.com/your-id",
                "afadian": "https://afdian.net/a/your-id",
            },
            "plugin_notes": {},
            "node_plugin_map": {},
        }

    def save(self):
        os.makedirs(os.path.dirname(self.config_path) if os.path.dirname(self.config_path) else ".", exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def set(self, key: str, value: Any):
        self.config[key] = value
        self.save()

    def get_nested(self, *keys, default: Any = None) -> Any:
        obj = self.config
        for k in keys:
            if isinstance(obj, dict) and k in obj:
                obj = obj[k]
            else:
                return default
        return obj

    def set_nested(self, *keys_and_value):
        keys = keys_and_value[:-1]
        value = keys_and_value[-1]
        obj = self.config
        for k in keys[:-1]:
            if k not in obj or not isinstance(obj[k], dict):
                obj[k] = {}
            obj = obj[k]
        obj[keys[-1]] = value
        self.save()
