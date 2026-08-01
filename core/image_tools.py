import os
from typing import Optional, Tuple
from PIL import Image, PngImagePlugin


class ImageTools:
    ICO_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

    @staticmethod
    def crop_region(input_path: str, output_path: str, x0: int, y0: int, x1: int, y1: int) -> tuple[bool, str]:
        """按 (x0, y0) 到 (x1, y1) 的矩形裁剪图像（相对像素坐标），保存到 output_path。"""
        try:
            img = Image.open(input_path)
            w, h = img.size
            left = max(0, min(w, min(int(x0), int(x1))))
            right = max(0, min(w, max(int(x0), int(x1))))
            top = max(0, min(h, min(int(y0), int(y1))))
            bottom = max(0, min(h, max(int(y0), int(y1))))
            if right - left < 2 or bottom - top < 2:
                return False, f"裁剪区域过小（{right-left}x{bottom-top}），至少需要 2x2 像素。"
            cropped = img.crop((left, top, right, bottom))
            os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
            cropped.save(output_path)
            return True, f"裁剪成功（输出 {right-left}x{bottom-top}）: {output_path}"
        except Exception as e:
            return False, f"裁剪失败: {str(e)}"

    @staticmethod
    def crop_center_square(input_path: str, output_path: str, size_px: Optional[int] = None) -> tuple[bool, str]:
        """裁剪图片中心最大正方形，常用于 ICO 这种必须是正方的图标。可选指定 size_px 强行缩放到某个尺寸（如 256）。"""
        try:
            img = Image.open(input_path)
            w, h = img.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            right = left + side
            bottom = top + side
            cropped = img.crop((left, top, right, bottom))
            if isinstance(size_px, int) and size_px > 0:
                cropped = cropped.resize((size_px, size_px), Image.LANCZOS)
            os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
            cropped.save(output_path)
            return True, f"中心正方裁剪成功（{side}x{side}）: {output_path}"
        except Exception as e:
            return False, f"中心正方裁剪失败: {str(e)}"

    @staticmethod
    def convert_to_ico(input_path: str, output_path: str, sizes: Optional[list] = None) -> tuple[bool, str]:
        if sizes is None:
            sizes = ImageTools.ICO_SIZES
        try:
            img = Image.open(input_path)
            if img.mode not in ("RGBA", "RGB"):
                img = img.convert("RGBA")
            elif img.mode == "RGB":
                img = img.convert("RGBA")
            os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
            img.save(output_path, format="ICO", sizes=sizes)
            return True, f"转换成功: {output_path}"
        except Exception as e:
            return False, f"转换失败: {str(e)}"

    @staticmethod
    def strip_workflow_metadata(input_path: str, output_path: str) -> tuple[bool, str]:
        try:
            img = Image.open(input_path)
            pnginfo = PngImagePlugin.PngInfo()
            img.save(output_path, pnginfo=pnginfo)
            return True, f"已清除元数据: {output_path}"
        except Exception as e:
            return False, f"清除失败: {str(e)}"

    @staticmethod
    def batch_convert_to_ico(input_dir: str, output_dir: str, extensions: Optional[list] = None) -> list[tuple[str, bool]]:
        if extensions is None:
            extensions = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"]
        results = []
        os.makedirs(output_dir, exist_ok=True)
        for fname in os.listdir(input_dir):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in extensions:
                continue
            input_path = os.path.join(input_dir, fname)
            output_name = os.path.splitext(fname)[0] + ".ico"
            output_path = os.path.join(output_dir, output_name)
            success, msg = ImageTools.convert_to_ico(input_path, output_path)
            results.append((fname, success, msg))
        return results

    @staticmethod
    def batch_strip_metadata(input_dir: str, output_dir: str, extensions: Optional[list] = None) -> list[tuple[str, bool]]:
        if extensions is None:
            extensions = [".png"]
        results = []
        os.makedirs(output_dir, exist_ok=True)
        for fname in os.listdir(input_dir):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in extensions:
                continue
            input_path = os.path.join(input_dir, fname)
            output_path = os.path.join(output_dir, fname)
            success, msg = ImageTools.strip_workflow_metadata(input_path, output_path)
            results.append((fname, success, msg))
        return results

    @staticmethod
    def convert_format(input_path: str, output_path: str, target_format: str, quality: int = 95) -> tuple[bool, str]:
        try:
            img = Image.open(input_path)
            if target_format.upper() in ("JPEG", "JPG") and img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            save_kwargs = {}
            if target_format.upper() in ("JPEG", "JPG", "WEBP"):
                save_kwargs["quality"] = quality
            img.save(output_path, format=target_format.upper(), **save_kwargs)
            return True, f"转换成功: {output_path}"
        except Exception as e:
            return False, f"转换失败: {str(e)}"

    @staticmethod
    def get_image_info(image_path: str) -> Optional[dict]:
        try:
            img = Image.open(image_path)
            info = {
                "path": image_path,
                "format": img.format,
                "mode": img.mode,
                "size": img.size,
                "file_size": os.path.getsize(image_path),
            }
            if img.format == "PNG":
                meta = img.info
                workflow_keys = [k for k in meta.keys() if "workflow" in k.lower() or "prompt" in k.lower()]
                info["has_workflow"] = len(workflow_keys) > 0
                info["workflow_keys"] = workflow_keys
            return info
        except Exception:
            return None
