import os
import re
import ast
import json
from datetime import datetime
from typing import Optional


class PluginInfo:
    def __init__(self, name: str, path: str, enabled: bool = True):
        self.name = name
        self.path = path
        self.enabled = enabled
        self.description = ""
        self.node_types = []
        self.display_names = []
        self.notes = ""
        self.rating = 0  # 0 = 未评分，1-5 = 用户评的星级

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "path": self.path,
            "enabled": self.enabled,
            "description": self.description,
            "node_types": self.node_types,
            "display_names": self.display_names,
            "notes": self.notes,
            "rating": self.rating,
        }


class PluginManager:
    def __init__(self, comfyui_base_path: str):
        self.base_path = comfyui_base_path
        self.custom_nodes_dir = os.path.join(comfyui_base_path, "custom_nodes")
        self.plugins: list[PluginInfo] = []
        self._node_to_plugin: dict[str, str] = {}

    def scan_plugins(self) -> list[PluginInfo]:
        self.plugins = []
        self._node_to_plugin = {}

        if not os.path.isdir(self.custom_nodes_dir):
            return self.plugins

        for entry in os.listdir(self.custom_nodes_dir):
            entry_path = os.path.join(self.custom_nodes_dir, entry)

            if os.path.isdir(entry_path):
                if entry.startswith("__") or entry.startswith("."):
                    continue
                enabled = not entry.endswith(".disabled")
                plugin_name = entry.replace(".disabled", "")
                plugin = PluginInfo(name=plugin_name, path=entry_path, enabled=enabled)
                self._extract_plugin_info(plugin)
                self.plugins.append(plugin)

            elif os.path.isfile(entry_path) and entry.endswith(".py") and not entry.startswith("__"):
                if entry.endswith(".example"):
                    continue
                plugin_name = os.path.splitext(entry)[0]
                if plugin_name.startswith("."):
                    continue
                plugin = PluginInfo(name=plugin_name, path=entry_path, enabled=True)
                self._extract_plugin_info(plugin)
                self.plugins.append(plugin)

        self._build_node_mapping()
        return self.plugins

    def _extract_plugin_info(self, plugin: PluginInfo):
        if os.path.isfile(plugin.path):
            py_files = [plugin.path]
        elif os.path.isdir(plugin.path):
            py_files = []
            for root, dirs, files in os.walk(plugin.path):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for f in files:
                    if f.endswith(".py"):
                        py_files.append(os.path.join(root, f))
        else:
            return

        all_node_types = {}
        all_display_names = {}
        docstring_found = False

        for py_file in py_files:
            try:
                with open(py_file, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()

                if not docstring_found:
                    docstring = self._extract_docstring(content)
                    if docstring:
                        plugin.description = docstring.strip()
                        docstring_found = True

                node_mappings = self._extract_node_mappings(content)
                for k, v in node_mappings.items():
                    all_node_types[k] = v

                display_mappings = self._extract_display_mappings(content)
                for k, v in display_mappings.items():
                    all_display_names[k] = v
            except Exception:
                pass

        plugin.node_types = list(all_node_types.keys())
        plugin.display_names = list(all_display_names.values())

    @staticmethod
    def _extract_docstring(content: str) -> str:
        try:
            tree = ast.parse(content)
            if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) and isinstance(tree.body[0].value.value, str):
                return tree.body[0].value.value
        except SyntaxError:
            pass

        match = re.match(r'^\s*"""(.*?)"""', content, re.DOTALL)
        if match:
            return match.group(1)
        match = re.match(r"^\s*'''(.*?)'''", content, re.DOTALL)
        if match:
            return match.group(1)
        return ""

    @staticmethod
    def _extract_node_mappings(content: str) -> dict[str, str]:
        mappings = {}
        pattern = r'NODE_CLASS_MAPPINGS\s*=\s*\{([^}]+)\}'
        match = re.search(pattern, content, re.DOTALL)
        if match:
            body = match.group(1)
            for m in re.finditer(r'["\']([^"\']+)["\']\s*:\s*(\w+)', body):
                node_type = m.group(1)
                class_name = m.group(2)
                mappings[node_type] = class_name
        return mappings

    @staticmethod
    def _extract_display_mappings(content: str) -> dict[str, str]:
        mappings = {}
        pattern = r'NODE_DISPLAY_NAME_MAPPINGS\s*=\s*\{([^}]+)\}'
        match = re.search(pattern, content, re.DOTALL)
        if match:
            body = match.group(1)
            for m in re.finditer(r'["\']([^"\']+)["\']\s*:\s*["\']([^"\']+)["\']', body):
                node_type = m.group(1)
                display_name = m.group(2)
                mappings[node_type] = display_name
        return mappings

    def _build_node_mapping(self):
        self._node_to_plugin = {}
        for plugin in self.plugins:
            for node_type in plugin.node_types:
                self._node_to_plugin[node_type] = plugin.name

    def get_plugin_by_name(self, name: str) -> Optional[PluginInfo]:
        for p in self.plugins:
            if p.name == name:
                return p
        return None

    def enable_plugin(self, plugin_name: str) -> tuple[bool, str]:
        plugin = self.get_plugin_by_name(plugin_name)
        if not plugin:
            return False, f"插件 '{plugin_name}' 未找到"

        if plugin.enabled:
            return True, f"插件已启用"

        old_path = plugin.path
        new_path = old_path.replace(".disabled", "") if old_path.endswith(".disabled") else old_path
        try:
            os.rename(old_path, new_path)
            plugin.path = new_path
            plugin.enabled = True
            return True, f"插件 '{plugin_name}' 已启用（需重启 ComfyUI 生效）"
        except Exception as e:
            return False, f"启用失败: {str(e)}"

    def disable_plugin(self, plugin_name: str) -> tuple[bool, str]:
        plugin = self.get_plugin_by_name(plugin_name)
        if not plugin:
            return False, f"插件 '{plugin_name}' 未找到"

        if not plugin.enabled:
            return True, f"插件已禁用"

        new_path = plugin.path + ".disabled"
        if os.path.exists(new_path):
            return False, f"目标路径已存在: {new_path}"
        try:
            os.rename(plugin.path, new_path)
            plugin.path = new_path
            plugin.enabled = False
            return True, f"插件 '{plugin_name}' 已禁用（需重启 ComfyUI 生效）"
        except Exception as e:
            return False, f"禁用失败: {str(e)}"

    def analyze_workflow(self, workflow_path: str) -> dict:
        try:
            with open(workflow_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            return {"error": f"无法解析工作流: {str(e)}"}

        node_types_used = set()
        nodes_info = []

        self._extract_nodes_from_dict(data, node_types_used, nodes_info, 0)

        required_plugins = set()
        for nt in node_types_used:
            if nt in self._node_to_plugin:
                required_plugins.add(self._node_to_plugin[nt])

        core_node_types = {
            "CheckpointLoaderSimple", "UNETLoader", "CLIPLoader", "DualCLIPLoader",
            "VAELoader", "CLIPTextEncode", "ConditioningZeroOut", "KSampler",
            "VAEDecode", "VAEncode", "EmptySD3LatentImage", "EmptyLatentImage",
            "LoadImage", "PreviewImage", "SaveImage", "LoadImageOutput",
            "ModelSamplingAuraFlow", "ModelSamplingSD3", "ControlNetLoader",
            "ControlNetApply", "ImageScale", "UpscaleModelLoader",
            "LatentUpscale", "LoadLoRA", "LoraLoader", "LoRAStack",
            "PrimitiveNode", "Reroute", "Note", "KSamplerSelect",
            "CheckpointLoader", "CLIPLoaderSimple", "DualCLIPLoaderSimple",
            "ControlNetApplyAdvanced", "ImageScaleBy", "ImageScaleToTotalPixels",
            "ImageUpscaleWithModel", "LoadImageOutput", "SaveImageWebsocket",
            "AudioRead", "AudioWrite", "AudioToWaveform", "CombineAudio",
            "PreviewAudio", "LoadAudio", "AudioVolume", "AudioMixer",
            "DualCFGGuider", "CFGGuider", "BasicGuider", "KSamplerWithRef",
            "KSamplerWithRefMerge", "KSamplerWithRefStack",
            "ModelSampling", "ModelSamplingFlux", "ModelSamplingAuraFlow",
            "CLIPSetLastLayer", "CLIPVisionLoader", "CLIPVisionEncode",
            "StyleModelLoader", "LoraLoader", "LoRAStack", "HypernetworkLoader",
            "PromptExpander", "ConditioningAverage", "ConditioningCombine",
            "ConditioningConcat", "ConditioningSetArea",
            "ConditioningSetAreaWeighted", "ConditioningSetMask",
            "ConditioningTile", "ConditioningUpscale", "ConditioningZeroOut",
            "ConditioningCLIPMerge", "CLIPTextEncode",
        }

        external_types = node_types_used - core_node_types

        return {
            "node_types": sorted(node_types_used),
            "external_node_types": sorted(external_types),
            "required_plugins": sorted(required_plugins),
            "nodes_count": len(nodes_info),
            "nodes": nodes_info,
        }

    DATA_TYPES = {
        "STRING", "INT", "FLOAT", "BOOL", "IMAGE", "MODEL", "CLIP", "VAE",
        "CONDITIONING", "LATENT", "CONTROL_NET", "UPSCALE_MODEL", "AUDIO",
        "MASK", "BBOX", "SEG", "POSE", "DEPTH", "NORMAL", "SAM", "FACE",
        "POINT", "RECT", "STRING", "COMBO", "BYTES", "INT64", "FLOAT64",
        "QVECTOR", "QUANTIZED", "GUIDER", "DETECT", "SEGS", "RICH_TEXT",
        "WORKFLOW", "PROMPT", "BOOLEAN", "HISTOGRAM", "RGB", "RGBA",
        "XY", "XYZ", "VEC3", "VEC4", "MAT4", "TRANSFORM",
    }

    def _extract_nodes_from_dict(self, obj, node_types_used: set, nodes_info: list, depth: int = 0):
        if isinstance(obj, dict):
            if "type" in obj and isinstance(obj["type"], str):
                node_type = obj["type"]
                if node_type not in self.DATA_TYPES and len(node_type) > 2:
                    if not node_type.isupper():
                        node_types_used.add(node_type)
                        title = obj.get("title", "")
                        nodes_info.append({
                            "type": node_type,
                            "title": title,
                            "id": obj.get("id"),
                        })
            for key, value in obj.items():
                self._extract_nodes_from_dict(value, node_types_used, nodes_info, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                self._extract_nodes_from_dict(item, node_types_used, nodes_info, depth)

    def auto_configure_plugins(self, workflow_path: str) -> dict:
        analysis = self.analyze_workflow(workflow_path)
        if "error" in analysis:
            return analysis

        required = set(analysis["required_plugins"])
        actions = {"enable": [], "disable": [], "already_enabled": [], "already_disabled": []}

        for plugin in self.plugins:
            if plugin.name in required:
                if plugin.enabled:
                    actions["already_enabled"].append(plugin.name)
                else:
                    actions["enable"].append(plugin.name)
            else:
                if plugin.enabled:
                    actions["disable"].append(plugin.name)
                else:
                    actions["already_disabled"].append(plugin.name)

        return {
            "analysis": analysis,
            "actions": actions,
            "summary": {
                "required_plugins": sorted(required),
                "to_enable": actions["enable"],
                "to_disable": actions["disable"],
                "already_correct": len(actions["already_enabled"]) + len(actions["already_disabled"]),
            }
        }

    def apply_auto_configure(self, workflow_path: str, disable_unused: bool = False) -> dict:
        plan = self.auto_configure_plugins(workflow_path)
        results = {"enabled": [], "disabled": [], "errors": []}

        for name in plan["actions"]["enable"]:
            success, msg = self.enable_plugin(name)
            if success:
                results["enabled"].append(name)
            else:
                results["errors"].append(msg)

        if disable_unused:
            for name in plan["actions"]["disable"]:
                success, msg = self.disable_plugin(name)
                if success:
                    results["disabled"].append(name)
                else:
                    results["errors"].append(msg)

        return {
            "plan": plan,
            "results": results,
            "needs_restart": len(results["enabled"]) > 0 or len(results["disabled"]) > 0,
        }

    def load_notes(self, notes_path: str):
        if os.path.exists(notes_path):
            try:
                with open(notes_path, "r", encoding="utf-8") as f:
                    notes = json.load(f)
                for plugin in self.plugins:
                    if plugin.name in notes:
                        plugin.notes = notes[plugin.name]
            except Exception:
                pass

    def save_notes(self, notes_path: str):
        notes = {}
        for plugin in self.plugins:
            if plugin.notes:
                notes[plugin.name] = plugin.notes
        os.makedirs(os.path.dirname(notes_path) if os.path.dirname(notes_path) else ".", exist_ok=True)
        with open(notes_path, "w", encoding="utf-8") as f:
            json.dump(notes, f, indent=4, ensure_ascii=False)

    # ==============================================================
    #  插件配置方案管理（Profiles）
    # ==============================================================
    @staticmethod
    def _load_profiles(profiles_path: str) -> dict:
        if os.path.exists(profiles_path):
            try:
                with open(profiles_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    @staticmethod
    def _save_profiles(profiles_path: str, data: dict):
        os.makedirs(os.path.dirname(profiles_path) if os.path.dirname(profiles_path) else ".", exist_ok=True)
        with open(profiles_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

    def list_profiles(self, profiles_path: str) -> list[dict]:
        """返回所有方案列表，每个方案含 name/enabled_count/disabled_count/created_at。"""
        profiles = self._load_profiles(profiles_path)
        result = []
        for name, data in profiles.items():
            result.append({
                "name": name,
                "enabled_count": len(data.get("enabled", [])),
                "disabled_count": len(data.get("disabled", [])),
                "created_at": data.get("created_at", ""),
            })
        return result

    def save_profile(self, name: str, profiles_path: str) -> tuple[bool, str]:
        """保存当前插件配置为一个方案。"""
        name = name.strip()
        if not name:
            return False, "方案名称不能为空"
        profiles = self._load_profiles(profiles_path)
        enabled = [p.name for p in self.plugins if p.enabled]
        disabled = [p.name for p in self.plugins if not p.enabled]
        profiles[name] = {
            "enabled": enabled,
            "disabled": disabled,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_profiles(profiles_path, profiles)
        return True, f"方案「{name}」已保存（{len(enabled)} 个启用，{len(disabled)} 个停用）"

    def load_profile(self, name: str, profiles_path: str) -> tuple[bool, str, dict]:
        """加载方案，自动启用/禁用对应插件。返回 (成功?, 消息, 统计)。"""
        profiles = self._load_profiles(profiles_path)
        if name not in profiles:
            return False, f"方案「{name}」不存在", {}
        profile = profiles[name]
        target_enabled = set(profile.get("enabled", []))
        errors = []
        enabled_count = 0
        disabled_count = 0
        for plugin in self.plugins:
            should_enable = plugin.name in target_enabled
            if should_enable and not plugin.enabled:
                ok, msg = self.enable_plugin(plugin.name)
                if ok:
                    enabled_count += 1
                else:
                    errors.append(msg)
            elif not should_enable and plugin.enabled:
                ok, msg = self.disable_plugin(plugin.name)
                if ok:
                    disabled_count += 1
                else:
                    errors.append(msg)
        stats = {"enabled": enabled_count, "disabled": disabled_count, "errors": errors}
        return True, f"方案「{name}」已加载（启用 {enabled_count} 个，停用 {disabled_count} 个）", stats

    def delete_profile(self, name: str, profiles_path: str) -> tuple[bool, str]:
        """删除指定方案。"""
        profiles = self._load_profiles(profiles_path)
        if name not in profiles:
            return False, f"方案「{name}」不存在"
        del profiles[name]
        self._save_profiles(profiles_path, profiles)
        return True, f"方案「{name}」已删除"
