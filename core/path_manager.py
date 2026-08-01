import os
import json
import yaml
from typing import Optional


class PathManager:
    FOLDER_TYPES = {
        "checkpoints": {"name": "大模型 Checkpoints", "key": "checkpoints"},
        "text_encoders": {"name": "CLIP / Text Encoders", "key": "text_encoders"},
        "clip": {"name": "CLIP (兼容路径)", "key": "clip"},
        "vae": {"name": "VAE 模型", "key": "vae"},
        "upscale_models": {"name": "放大模型", "key": "upscale_models"},
        "loras": {"name": "LoRA 文件", "key": "loras"},
        "controlnet": {"name": "ControlNet", "key": "controlnet"},
        "diffusion_models": {"name": "UNet / Diffusion", "key": "diffusion_models"},
        "custom_nodes": {"name": "自定义插件", "key": "custom_nodes"},
        "workflows": {"name": "工作流", "key": "workflows"},
        "output": {"name": "输出目录", "key": "output"},
        "input": {"name": "输入目录", "key": "input"},
    }

    def __init__(self, config_path: str):
        self.config_path = config_path
        self.config = self._load_config()
        self.base_path = self.config.get("comfyui_base_path", "")
        self._extra_paths = {}
        if self.base_path:
            self._load_extra_paths()

    def _load_config(self) -> dict:
        if os.path.exists(self.config_path):
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def save_config(self, config: dict):
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
        self.config = config

    def set_base_path(self, path: str):
        self.base_path = os.path.abspath(path)
        self.config["comfyui_base_path"] = self.base_path
        self.save_config(self.config)
        self._load_extra_paths()

    def _load_extra_paths(self):
        extra_yaml = os.path.join(self.base_path, "extra_model_paths.yaml")
        if not os.path.exists(extra_yaml):
            self._extra_paths = {}
            return
        try:
            with open(extra_yaml, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            self._extra_paths = data or {}
        except Exception:
            self._extra_paths = {}

    def save_extra_paths(self, data: dict):
        extra_yaml = os.path.join(self.base_path, "extra_model_paths.yaml")
        with open(extra_yaml, "w", encoding="utf-8") as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        self._extra_paths = data

    def get_folders_for_type(self, folder_type: str) -> list[str]:
        if not self.base_path:
            return []

        extra_config = self._extra_paths.get("comfyui", {})

        if folder_type == "text_encoders":
            paths = []
            default = os.path.join(self.base_path, "models", "text_encoders")
            if os.path.isdir(default):
                paths.append(default)
            clip_default = os.path.join(self.base_path, "models", "clip")
            if os.path.isdir(clip_default):
                paths.append(clip_default)
            if folder_type in extra_config:
                for p in self._parse_multiline(extra_config[folder_type]):
                    resolved = self._resolve_extra_path(p, self.base_path)
                    if resolved and os.path.isdir(resolved):
                        paths.append(resolved)
            return self._deduplicate(paths)

        if folder_type == "diffusion_models":
            # 定死路径：ComfyUI/models/unet（不再 fallback 到 diffusion_models）
            # 用户明确指定使用 models/unet 作为扩散模型主干网络唯一目录
            paths = []
            unet_dir = os.path.join(self.base_path, "models", "unet")
            if os.path.isdir(unet_dir):
                paths.append(unet_dir)
            if folder_type in extra_config:
                for p in self._parse_multiline(extra_config[folder_type]):
                    resolved = self._resolve_extra_path(p, self.base_path)
                    if resolved and os.path.isdir(resolved):
                        paths.append(resolved)
            return self._deduplicate(paths)

        if folder_type == "workflows":
            # 定死路径：ComfyUI/user/default/workflows（不再扫描 user 下所有 workflows、不再加 blueprints）
            # 用户明确指定这是工作流唯一打开目录
            paths = []
            default_wf = os.path.join(self.base_path, "user", "default", "workflows")
            if os.path.isdir(default_wf):
                paths.append(default_wf)
            if folder_type in extra_config:
                for p in self._parse_multiline(extra_config[folder_type]):
                    resolved = self._resolve_extra_path(p, self.base_path)
                    if resolved and os.path.isdir(resolved):
                        paths.append(resolved)
            return self._deduplicate(paths)

        default_map = {
            "checkpoints": os.path.join("models", "checkpoints"),
            "clip": os.path.join("models", "clip"),
            "vae": os.path.join("models", "vae"),
            "upscale_models": os.path.join("models", "upscale_models"),
            "loras": os.path.join("models", "loras"),
            "controlnet": os.path.join("models", "controlnet"),
            "custom_nodes": os.path.join("custom_nodes"),
            "output": os.path.join("output"),
            "input": os.path.join("input"),
        }

        default_rel = default_map.get(folder_type, "")
        default_path = os.path.join(self.base_path, default_rel) if default_rel else ""

        paths = []
        if default_path and os.path.isdir(default_path):
            paths.append(default_path)

        if folder_type in extra_config:
            for p in self._parse_multiline(extra_config[folder_type]):
                resolved = self._resolve_extra_path(p, self.base_path)
                if resolved and os.path.isdir(resolved):
                    paths.append(resolved)

        return self._deduplicate(paths)

    def get_output_directory(self) -> str:
        """优先返回 extra_model_paths.yaml 中设置的 output 重定向路径，否则返回默认 output 目录。"""
        try:
            override = self._extra_paths.get("comfyui", {}).get("output")
            if override and isinstance(override, str) and override.strip():
                return os.path.abspath(override.strip())
        except Exception:
            pass
        if self.base_path:
            return os.path.join(self.base_path, "output")
        return ""

    def set_output_directory(self, new_dir: str) -> bool:
        if not self.base_path:
            return False
        extra_yaml = os.path.join(self.base_path, "extra_model_paths.yaml")
        data = {}
        if os.path.exists(extra_yaml):
            try:
                with open(extra_yaml, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
            except Exception:
                data = {}

        if not isinstance(data, dict):
            data = {}

        if "comfyui" not in data or not isinstance(data["comfyui"], dict):
            data["comfyui"] = {"base_path": self.base_path}
        elif "base_path" not in data["comfyui"]:
            data["comfyui"]["base_path"] = self.base_path

        data["comfyui"]["output"] = os.path.abspath(new_dir)

        try:
            self.save_extra_paths(data)
            return True
        except Exception:
            return False

    def remove_output_directory_override(self) -> bool:
        """移除 extra_model_paths.yaml 中的 output 字段，恢复使用默认目录。"""
        if not self.base_path:
            return False
        extra_yaml = os.path.join(self.base_path, "extra_model_paths.yaml")
        data = {}
        if os.path.exists(extra_yaml):
            try:
                with open(extra_yaml, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
            except Exception:
                data = {}

        if not isinstance(data, dict):
            data = {}

        if "comfyui" in data and isinstance(data["comfyui"], dict) and "output" in data["comfyui"]:
            del data["comfyui"]["output"]

        try:
            self.save_extra_paths(data)
            return True
        except Exception:
            return False

    def get_files_in_folder(self, folder_path: str, extensions: Optional[list[str]] = None) -> list[dict]:
        if not os.path.isdir(folder_path):
            return []

        result = []
        for root, dirs, files in os.walk(folder_path):
            for fname in files:
                ext = os.path.splitext(fname)[1].lower()
                if extensions and ext not in extensions:
                    continue
                full_path = os.path.join(root, fname)
                rel_path = os.path.relpath(full_path, folder_path)
                try:
                    size = os.path.getsize(full_path)
                except OSError:
                    size = 0
                result.append({
                    "name": fname,
                    "relative_path": rel_path,
                    "full_path": full_path,
                    "size": size,
                    "extension": ext,
                    "is_dir": False,
                })
        for dname in dirs:
            full_path = os.path.join(folder_path, dname)
            rel_path = os.path.relpath(full_path, folder_path)
            result.append({
                "name": dname,
                "relative_path": rel_path,
                "full_path": full_path,
                "size": 0,
                "extension": "",
                "is_dir": True,
            })
        return sorted(result, key=lambda x: (x["is_dir"], x["name"].lower()))

    @staticmethod
    def _parse_multiline(value) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return [v.strip() for v in value.split("|") if v.strip()]
        return [str(value)]

    @staticmethod
    def _resolve_extra_path(path: str, base_path: str) -> Optional[str]:
        if os.path.isabs(path):
            return path
        return os.path.join(base_path, path)

    @staticmethod
    def _deduplicate(paths: list[str]) -> list[str]:
        seen = set()
        result = []
        for p in paths:
            norm = os.path.normcase(os.path.normpath(p))
            if norm not in seen:
                seen.add(norm)
                result.append(p)
        return result

    @staticmethod
    def format_size(size: int) -> str:
        if size == 0:
            return "-"
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        if size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        return f"{size / (1024 * 1024 * 1024):.2f} GB"
