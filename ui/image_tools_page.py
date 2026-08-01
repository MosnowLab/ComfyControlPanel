import os
import tempfile

from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPoint, QRect, QSize
from PySide6.QtGui import (
    QPixmap, QFont, QPainter, QPen, QBrush, QColor, QPaintEvent, QMouseEvent,
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QLineEdit, QComboBox, QFileDialog, QMessageBox, QGroupBox,
    QFormLayout, QTabWidget, QProgressBar, QListWidget, QListWidgetItem,
    QCheckBox, QScrollArea, QFrame, QSizePolicy, QSpinBox, QDialog,
    QDialogButtonBox,
)

from core.image_tools import ImageTools
from core.path_manager import PathManager
from core.config_manager import ConfigManager


class BatchWorker(QThread):
    progress = Signal(int, str)
    finished_batch = Signal(list)

    def __init__(self, task_type: str, **kwargs):
        super().__init__()
        self.task_type = task_type
        self.kwargs = kwargs
        self._running = True

    def run(self):
        results = []
        try:
            if self.task_type == "ico_single":
                input_path = self.kwargs["input_path"]
                output_path = self.kwargs["output_path"]
                self.progress.emit(0, os.path.basename(input_path))
                success, msg = ImageTools.convert_to_ico(input_path, output_path)
                results.append((input_path, success, msg))
                self.progress.emit(100, "完成")

            elif self.task_type == "ico_batch":
                input_dir = self.kwargs["input_dir"]
                output_dir = self.kwargs["output_dir"]
                exts = [".png", ".jpg", ".jpeg", ".webp", ".bmp"]
                files = [f for f in os.listdir(input_dir)
                        if os.path.splitext(f)[1].lower() in exts]
                total = len(files)
                for i, fname in enumerate(files):
                    if not self._running:
                        break
                    self.progress.emit(int((i / max(total, 1)) * 100), fname)
                    input_path = os.path.join(input_dir, fname)
                    output_path = os.path.join(output_dir, os.path.splitext(fname)[0] + ".ico")
                    success, msg = ImageTools.convert_to_ico(input_path, output_path)
                    results.append((fname, success, msg))
                self.progress.emit(100, "全部完成")

            elif self.task_type == "strip_single":
                input_path = self.kwargs["input_path"]
                output_path = self.kwargs["output_path"]
                self.progress.emit(0, os.path.basename(input_path))
                success, msg = ImageTools.strip_workflow_metadata(input_path, output_path)
                results.append((input_path, success, msg))
                self.progress.emit(100, "完成")

            elif self.task_type == "strip_batch":
                input_dir = self.kwargs["input_dir"]
                output_dir = self.kwargs.get("output_dir", input_dir)
                in_place = self.kwargs.get("in_place", True)
                add_suffix = self.kwargs.get("add_suffix", False)
                exts = [".png"]
                files = [f for f in os.listdir(input_dir)
                        if os.path.splitext(f)[1].lower() in exts]
                total = len(files)
                os.makedirs(output_dir, exist_ok=True)
                for i, fname in enumerate(files):
                    if not self._running:
                        break
                    self.progress.emit(int((i / max(total, 1)) * 100), fname)
                    input_path = os.path.join(input_dir, fname)
                    if in_place:
                        output_path = input_path
                    else:
                        if add_suffix:
                            base, ext = os.path.splitext(fname)
                            out_name = base + "[_无工作流]" + ext
                        else:
                            out_name = fname
                        output_path = os.path.join(output_dir, out_name)
                    success, msg = ImageTools.strip_workflow_metadata(input_path, output_path)
                    results.append((fname, success, msg))
                self.progress.emit(100, "全部完成")

            elif self.task_type == "convert_single":
                input_path = self.kwargs["input_path"]
                output_path = self.kwargs["output_path"]
                target_fmt = self.kwargs["target_format"]
                quality = self.kwargs.get("quality", 95)
                self.progress.emit(0, os.path.basename(input_path))
                success, msg = ImageTools.convert_format(input_path, output_path, target_fmt, quality)
                results.append((input_path, success, msg))
                self.progress.emit(100, "完成")

        except Exception as e:
            results.append((self.kwargs.get("input_path", "unknown"), False, str(e)))

        self.finished_batch.emit(results)

    def stop(self):
        self._running = False



class CropRectWidget(QLabel):
    """图片裁剪预览控件：显示图片 + 常驻的矩形裁剪框。

    小白交互说明（一句话版）：
      - 选图后：自动出现「居中最大正方形」裁剪框（1:1 锁定时）
      - 拖裁剪框的 4 个角（小方块） → 缩放裁剪框（自动保持比例）
      - 拖裁剪框中间空白区域 → 平移裁剪框
      - 点击裁剪框外的空白 → 不改变选区（之前的旧代码会清空选区，已修复）

    几何契约（单一来源 of truth，参考经验 100083091）：
      - 唯一状态变量 _sel_rect: widget-local 坐标下的选区（始终 normalized）
      - 不再维护 drag_start/drag_end 两个点，所有交互只改 _sel_rect
      - 原图坐标换算集中在 get_selection_px() 一处，唯一入口 _offset / _scale
    """

    # 选区发生变化时触发（用于外部显示像素尺寸、启用裁剪按钮等）
    selection_changed = Signal()
    # 用户切换了裁剪比例时触发
    aspect_ratio_changed = Signal(object)

    # 距离图片边框 ≤ 10 像素时自动吸附到图片边缘（小白友好）
    EDGE_SNAP_THRESHOLD = 10
    # 4 角手柄的命中半径：距离角点 ≤ 8px 就算抓住了
    HANDLE_RADIUS = 8
    # 4 角手柄的视觉大小（绘制时的正方形边长）
    HANDLE_SIZE = 10
    # 缩放/移动时内部最小尺寸（低于就夹到这个值，防止出现 0 像素选区）
    MIN_SELECTION_SIZE = 6


    def __init__(self, parent=None, aspect_ratio=None):
        super().__init__(parent)
        # 原图路径（绝对路径字符串）
        self._orig_path = ""
        # 原图像素尺寸 (width, height)
        self._orig_size = (0, 0)
        # 已经缩放到控件内显示的 pixmap
        self._pixmap: QPixmap | None = None
        # 缩放比 = 显示宽度 / 原图宽度（缩放后图高度 / 原图高度也是这个值，Qt.KeepAspectRatio）
        self._scale = 1.0
        # 缩放后图片在本控件内部的左上偏移（因为居中显示，所以不是 0,0）
        self._offset = QPoint(0, 0)
        # 唯一的选区：widget-local 坐标，始终 normalized（left/top < right/bottom）
        self._sel_rect: QRect | None = None
        # 比例约束：None=自由；(w,h)=锁定比例，如 (1,1) 正方形
        self._aspect_ratio = aspect_ratio
        # 拖拽模式：none / move / resize_tl / resize_tr / resize_bl / resize_br
        self._drag_mode = "none"
        # 开始拖拽时的鼠标位置（widget-local）
        self._drag_mouse_start: QPoint | None = None
        # 开始拖拽时的选区快照（移动/缩放基于快照增量，防止拖拽过程中抖动）
        self._drag_sel_start: QRect | None = None

        # 基础 Qt 属性
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet(
            "QLabel { background: #1e1e2e; border: 2px dashed #8839ef; border-radius: 10px; color: #cdd6f4; }"
        )
        self.setText(
            "\n\n把图片从 Windows 资源管理器拖到这里\n"
            "或者点「选择图片」按钮选图\n\n"
            "选好图片后：自动出现最大正方形裁剪框，\n"
            "拖 4 个角可缩放，拖中间可移动位置"
        )
        self.setAcceptDrops(True)
        self.setFont(QFont("Microsoft YaHei UI", 12))


    # ---------- 对外公开接口 ----------
    def set_aspect_ratio(self, ratio):
        """切换裁剪比例。传 None 自由比例，传 (w,h) 元组锁定比例。"""
        self._aspect_ratio = ratio
        self.aspect_ratio_changed.emit(ratio)
        # 如果已有选区，按新比例重建一个居中最大矩形
        if self._pixmap is not None and self._orig_size != (0, 0):
            self._build_max_center_selection()
        self.update()

    def aspect_ratio(self):
        """返回当前比例设定。"""
        return self._aspect_ratio

    def set_center_selection(self, ratio=None) -> bool:
        """把选区重置为居中最大矩形（小白一键重置入口）。"""
        if self._pixmap is None or self._orig_size == (0, 0):
            return False
        if ratio is not None:
            self._aspect_ratio = ratio
            self.aspect_ratio_changed.emit(self._aspect_ratio)
        self._build_max_center_selection()
        self.selection_changed.emit()
        self.update()
        return True

    def set_image(self, path: str):
        """用户选图或拖图后调用：加载图片 + 自动建立最大比例裁剪框。"""
        pm = QPixmap(path)
        if pm.isNull():
            return
        self._orig_path = path
        from PIL import Image as PImage
        with PImage.open(path) as pil:
            self._orig_size = pil.size
        # 先缩放图片到控件内
        self._update_scaled_pixmap(pm)
        # 自动建立最大比例裁剪框（这是旧代码缺失的，小白最需要的默认体验）
        self._build_max_center_selection()
        self.selection_changed.emit()
        self.update()

    def get_selection_px(self):
        """返回原图坐标下的 (x0, y0, x1, y1) 裁剪区域，None 表示无有效选区。"""
        if self._sel_rect is None or self._orig_size == (0, 0):
            return None
        # 唯一的换算点：widget-local → 图片显示局部 → 原图像素
        s = max(self._scale, 1e-6)
        img_x0 = max(0, int((self._sel_rect.left()   - self._offset.x()) / s))
        img_y0 = max(0, int((self._sel_rect.top()    - self._offset.y()) / s))
        img_x1 = max(0, min(self._orig_size[0], int((self._sel_rect.right()  - self._offset.x()) / s)))
        img_y1 = max(0, min(self._orig_size[1], int((self._sel_rect.bottom() - self._offset.y()) / s)))
        if img_x1 - img_x0 < 2 or img_y1 - img_y0 < 2:
            return None
        return (img_x0, img_y0, img_x1, img_y1)

    def clear_selection(self):
        """清空选区（外部用，例如清除原图按钮）。"""
        self._sel_rect = None
        self.update()
        self.selection_changed.emit()


    # ---------- 内部：计算类 ----------
    def _image_rect(self) -> QRect:
        """返回缩放后图片在本控件内的显示矩形（widget-local）。"""
        if self._pixmap is None:
            return QRect()
        return QRect(self._offset, self._pixmap.size())

    def _build_max_center_selection(self):
        """依据当前比例约束，在缩放后图片内部生成「最大居中矩形」并写入 _sel_rect。"""
        img_rect = self._image_rect()
        if not img_rect.isValid():
            return
        iw, ih = img_rect.width(), img_rect.height()
        if iw < 5 or ih < 5:
            return
        if self._aspect_ratio is None:
            # 自由比例 → 直接等于整张图
            self._sel_rect = QRect(img_rect)
        else:
            rw, rh = self._aspect_ratio
            if rw <= 0 or rh <= 0:
                self._sel_rect = QRect(img_rect)
                return
            target = rw / rh
            # 比较图片比例 vs 目标比例，决定哪一边先碰边界
            img_ratio = iw / ih
            if img_ratio >= target:
                h = ih
                w = int(round(h * target))
            else:
                w = iw
                h = int(round(w / target))
            x0 = img_rect.left() + (iw - w) // 2
            y0 = img_rect.top() + (ih - h) // 2
            self._sel_rect = QRect(x0, y0, w, h)
        # 也做一次边缘吸附：四边贴着图片边就直接吸齐
        self._snap_to_image_edges()

    def _snap_to_image_edges(self):
        """对选区做边缘吸附：每条边距离图片边框 ≤ 阈值就直接贴齐。"""
        if self._sel_rect is None:
            return
        img_rect = self._image_rect()
        if not img_rect.isValid():
            return
        left   = self._sel_rect.left()
        top    = self._sel_rect.top()
        right  = self._sel_rect.right()
        bottom = self._sel_rect.bottom()
        if abs(left   - img_rect.left())   <= self.EDGE_SNAP_THRESHOLD:   left   = img_rect.left()
        if abs(top    - img_rect.top())    <= self.EDGE_SNAP_THRESHOLD:   top    = img_rect.top()
        if abs(right  - img_rect.right())  <= self.EDGE_SNAP_THRESHOLD:   right  = img_rect.right()
        if abs(bottom - img_rect.bottom()) <= self.EDGE_SNAP_THRESHOLD:   bottom = img_rect.bottom()
        self._sel_rect = QRect(QPoint(left, top), QPoint(right, bottom))

    def _hit_handle(self, p: QPoint) -> str:
        """判断鼠标点 p 命中了什么：'resize_tl/tr/bl/br' / 'move' / 'none'。"""
        if self._sel_rect is None:
            return "none"
        r = self._sel_rect
        h = self.HANDLE_RADIUS
        # 4 个角的小方块（TL=左上，TR=右上，BL=左下，BR=右下）
        corners = {
            "resize_tl": QPoint(r.left(),  r.top()),
            "resize_tr": QPoint(r.right(), r.top()),
            "resize_bl": QPoint(r.left(),  r.bottom()),
            "resize_br": QPoint(r.right(), r.bottom()),
        }
        for mode, corner in corners.items():
            if abs(p.x() - corner.x()) <= h and abs(p.y() - corner.y()) <= h:
                return mode
        # 不在角上，但在选区内部 → 移动模式
        if r.contains(p):
            return "move"
        # 选区外 → 不响应（之前旧代码这里会「从空开始画新框」，这就是导致选区被清空的 bug）
        return "none"

    def _clamp_rect_inside_image(self, r: QRect) -> QRect:
        """保证矩形 r 完全落在缩放后图片区域内，不允许选区跑到图片外面空白背景上。"""
        img_rect = self._image_rect()
        if not img_rect.isValid():
            return r
        # 先保证宽高合法（MIN 以上）+ 夹到图片的最大尺寸
        w = max(self.MIN_SELECTION_SIZE, min(r.width(),  img_rect.width()))
        h = max(self.MIN_SELECTION_SIZE, min(r.height(), img_rect.height()))
        # x：把矩形整体推到图片左边界以内，再按右边界推回
        x = max(img_rect.left(), r.left())
        if x + w > img_rect.right() + 1:
            x = img_rect.right() + 1 - w
        y = max(img_rect.top(), r.top())
        if y + h > img_rect.bottom() + 1:
            y = img_rect.bottom() + 1 - h
        return QRect(x, y, w, h)

    def _apply_ratio_to_resize(self, anchor_corner: QPoint, new_opposite: QPoint) -> QRect:
        """缩放时保持比例：以 anchor_corner 为固定点（被抓住的对角），按比例约束算出新矩形。"""
        img_rect = self._image_rect()
        if self._aspect_ratio is None or not img_rect.isValid():
            # 自由比例：直接用两点建矩形
            r = QRect(anchor_corner, new_opposite).normalized()
            return self._clamp_rect_inside_image(r)
        rw, rh = self._aspect_ratio
        if rw <= 0 or rh <= 0:
            r = QRect(anchor_corner, new_opposite).normalized()
            return self._clamp_rect_inside_image(r)
        target_ratio = rw / rh

        # 以 anchor 为原点，先算 dx/dy（带正负号，决定朝哪个方向延伸）
        raw_dx = new_opposite.x() - anchor_corner.x()
        raw_dy = new_opposite.y() - anchor_corner.y()
        sign_x = 1 if raw_dx >= 0 else -1
        sign_y = 1 if raw_dy >= 0 else -1

        # 方案 1：以 |dy| 为主，推出 w；如果超界就方案 2 以 |dx| 为主
        h_try = max(self.MIN_SELECTION_SIZE, abs(raw_dy))
        w_try = max(self.MIN_SELECTION_SIZE, int(round(h_try * target_ratio)))
        cand = QRect(anchor_corner, QPoint(
            anchor_corner.x() + sign_x * w_try,
            anchor_corner.y() + sign_y * h_try
        )).normalized()
        clamped = self._clamp_rect_inside_image(cand)
        # 如果夹的结果高度和候选高度一样，说明没被压矮（没撞到宽边界），方案 1 可用
        if clamped.height() == cand.height():
            return clamped

        # 方案 2：以 |dx| 为主，推出 h
        w_try = max(self.MIN_SELECTION_SIZE, abs(raw_dx))
        h_try = max(self.MIN_SELECTION_SIZE, int(round(w_try / target_ratio)))
        cand = QRect(anchor_corner, QPoint(
            anchor_corner.x() + sign_x * w_try,
            anchor_corner.y() + sign_y * h_try
        )).normalized()
        return self._clamp_rect_inside_image(cand)

    def _handle_corner_by_mode(self, mode: str, rect: QRect) -> QPoint:
        """缩放模式下，返回被「抓住不放」的那个角（与用户拖的角相对的对角，作为固定锚点）。"""
        table = {
            "resize_tl": rect.bottomRight(),  # 拖左上 → 固定右下
            "resize_tr": rect.bottomLeft(),   # 拖右上 → 固定左下
            "resize_bl": rect.topRight(),     # 拖左下 → 固定右上
            "resize_br": rect.topLeft(),      # 拖右下 → 固定左上
        }
        return table.get(mode, rect.topLeft())


    # ---------- 内部：Qt 事件类 ----------
    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md is None or not md.hasUrls():
            return super().dragEnterEvent(event)
        if any(u.isLocalFile() for u in md.urls()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        md = event.mimeData()
        if md is None or not md.hasUrls():
            return super().dropEvent(event)
        for u in md.urls():
            if u.isLocalFile():
                p = u.toLocalFile()
                if os.path.isfile(p) and os.path.splitext(p)[1].lower() in {
                    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff",
                }:
                    self.set_image(p)
                    event.acceptProposedAction()
                    return
        super().dropEvent(event)

    def resizeEvent(self, event):
        """窗口缩放：重新缩放 pixmap，并保持选区占原图的比例（否则窗口一拉大，选区位置就飘了）。"""
        super().resizeEvent(event)
        if self._pixmap is None:
            return
        # 先记录旧选区占原图的百分比（归一化）
        old_ratio = None
        if self._sel_rect is not None and self._orig_size != (0, 0):
            sel_px = self.get_selection_px()
            if sel_px is not None:
                w, h = self._orig_size
                x0, y0, x1, y1 = sel_px
                old_ratio = (x0/w, y0/h, x1/w, y1/h)
        # 重新缩放图片（会改写 _offset / _scale / _pixmap）
        orig_pm = QPixmap(self._orig_path)
        if not orig_pm.isNull():
            self._update_scaled_pixmap(orig_pm)
        # 再根据之前的百分比还原回新的 widget-local 选区（保证窗口缩放后选区依然锁着原图片的同一区域）
        if old_ratio and self._pixmap is not None:
            rx0, ry0, rx1, ry1 = old_ratio
            img_rect = self._image_rect()
            iw, ih = img_rect.width(), img_rect.height()
            x0 = img_rect.left() + int(rx0 * iw)
            y0 = img_rect.top()  + int(ry0 * ih)
            x1 = img_rect.left() + int(rx1 * iw)
            y1 = img_rect.top()  + int(ry1 * ih)
            self._sel_rect = QRect(QPoint(x0, y0), QPoint(x1, y1))
            self._snap_to_image_edges()
        self.update()

    def _update_scaled_pixmap(self, original: QPixmap):
        """把原图缩放到控件内部（Qt.KeepAspectRatio 保持比例 + 居中显示）。"""
        avail_w = max(self.width() - 8, 20)
        avail_h = max(self.height() - 8, 20)
        scaled = original.scaled(avail_w, avail_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._pixmap = scaled
        # 居中偏移 = (控件尺寸 - 缩放后图片尺寸) / 2
        self._offset = QPoint(
            (self.width() - scaled.width()) // 2,
            (self.height() - scaled.height()) // 2,
        )
        if self._orig_size[0] > 0:
            self._scale = scaled.width() / self._orig_size[0]

    def paintEvent(self, event: QPaintEvent):
        """绘制：背景 → 图片 → 选区蒙层/框 → 4 角手柄 → 像素尺寸文字。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)

        # 1. 背景
        painter.fillRect(self.rect(), QColor("#1e1e2e"))

        # 2. 没有图 → 让父类画 placeholder 文字
        if self._pixmap is None:
            painter.end()
            super().paintEvent(event)
            return

        # 3. 绘制缩放后的图片（居中偏移处）
        painter.drawPixmap(self._offset, self._pixmap)

        # 4. 选区存在 → 画半透明覆盖 + 虚线框
        if self._sel_rect is not None and self._sel_rect.isValid():
            rect = self._sel_rect

            # 4a. 选区外：半透明黑色（让用户更清楚看到选区内才是保留区域）
            mask_color = QColor(0, 0, 0, 110)
            painter.fillRect(QRect(self._offset.x(), self._offset.y(),
                                   rect.left() - self._offset.x(), self._pixmap.height()), mask_color)
            painter.fillRect(QRect(rect.right() + 1, self._offset.y(),
                                   self._offset.x() + self._pixmap.width() - (rect.right() + 1),
                                   self._pixmap.height()), mask_color)
            painter.fillRect(QRect(rect.left(), self._offset.y(),
                                   rect.width(), rect.top() - self._offset.y()), mask_color)
            painter.fillRect(QRect(rect.left(), rect.bottom() + 1,
                                   rect.width(), self._offset.y() + self._pixmap.height() - (rect.bottom() + 1)), mask_color)

            # 4b. 选区边框（粉色虚线，高对比）
            pen = QPen(QColor("#f38ba8"), 2, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect)

            # 4c. 4 角手柄（实色小方块，让用户一眼知道「拖这里缩放」）
            hs = self.HANDLE_SIZE
            half = hs // 2
            handle_color = QColor("#89b4fa")
            painter.setBrush(QBrush(handle_color))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            corners = [
                QPoint(rect.left(),  rect.top()),
                QPoint(rect.right(), rect.top()),
                QPoint(rect.left(),  rect.bottom()),
                QPoint(rect.right(), rect.bottom()),
            ]
            for c in corners:
                painter.drawRect(c.x() - half, c.y() - half, hs, hs)

            # 4d. 左上角的像素尺寸文字（原图坐标的选区大小）
            s = max(self._scale, 1e-6)
            pw = int(rect.width()  / s)
            ph = int(rect.height() / s)
            txt = f"{pw} x {ph} 像素"
            painter.setPen(QColor("#eff1f5"))
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Bold))
            # 文字背景半透明黑，防止叠在浅色图片上看不清
            tb = painter.fontMetrics().boundingRect(txt)
            bg = QRect(rect.left() + 4, rect.top() + 4, tb.width() + 12, tb.height() + 8)
            painter.fillRect(bg, QColor(0, 0, 0, 160))
            painter.drawText(bg.adjusted(6, 4, -6, -4), Qt.AlignLeft | Qt.AlignVCenter, txt)

        painter.end()

    def mousePressEvent(self, event: QMouseEvent):
        """按下左键：命中判定 → 记录模式 + 快照。"""
        if self._pixmap is None or event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        p = event.position().toPoint()
        mode = self._hit_handle(p)
        if mode == "none":
            # 旧代码的问题就在这里：之前会「从当前点开始重新画选区」
            # 现在修复为：点选区外不响应（避免小白误触清空选区）
            return
        self._drag_mode = mode
        self._drag_mouse_start = QPoint(p)
        self._drag_sel_start = QRect(self._sel_rect)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent):
        """拖动中：按模式更新选区。"""
        if self._drag_mode == "none" or self._drag_sel_start is None:
            return super().mouseMoveEvent(event)
        p = event.position().toPoint()
        dx = p.x() - self._drag_mouse_start.x()
        dy = p.y() - self._drag_mouse_start.y()

        if self._drag_mode == "move":
            # 移动：选区整体平移，最后夹回图片内部
            new_rect = self._drag_sel_start.translated(dx, dy)
            self._sel_rect = self._clamp_rect_inside_image(new_rect)

        else:
            # 缩放：固定「被抓住角的对角」，把鼠标点作为新的对角点，再按比例约束
            anchor = self._handle_corner_by_mode(self._drag_mode, self._drag_sel_start)
            self._sel_rect = self._apply_ratio_to_resize(anchor, p)

        # 缩放/移动之后也做一次边缘吸附（小白贴边更顺滑）
        self._snap_to_image_edges()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent):
        """松开左键：结束拖拽 → 触发 selection_changed 给外部刷新 UI。"""
        if self._drag_mode == "none" or event.button() != Qt.LeftButton:
            return super().mouseReleaseEvent(event)
        self._drag_mode = "none"
        self._drag_mouse_start = None
        self._drag_sel_start = None
        self.selection_changed.emit()
        self.update()



class ImageToolsPage(QWidget):
    def __init__(self, path_manager: PathManager = None, config_manager: ConfigManager = None, parent=None):
        super().__init__(parent)
        self._worker = None
        self.pm = path_manager
        self.cm = config_manager

        # 自动清理工作流
        self._auto_strip_enabled = False
        self._auto_strip_seen = set()
        self._auto_strip_timer = QTimer(self)
        self._auto_strip_timer.setInterval(3500)
        self._auto_strip_timer.timeout.connect(self._auto_strip_tick)

        # ICO Tab 新状态
        self.ico_original_path: str = ""  # 「当前原图」路径（可能经过裁剪）
        self.ico_working_copy: str = ""  # 用户点击裁剪后，生成的临时文件路径
        self.ico_generated_path: str = ""  # 转换成功后的 ICO 文件路径

        self._init_ui()
        self._load_auto_strip_state()

    def _get_default_ico_output_dir(self, subfolder: str | None = None) -> str:
        """
        ICO 默认输出根目录：ComfyUI 同级目录下新建「comfyUI 控制面板输出」。
        - subfolder = None  →  根目录（放正式 ICO 文件）
        - subfolder = ".tmp" →  根目录下的 .tmp 子目录（放裁剪中间产物）
        如果没配置 ComfyUI 路径，则 fallback 到用户主目录。
        """
        root = None
        if self.pm is not None and getattr(self.pm, "base_path", ""):
            comfy_root_dir = os.path.abspath(self.pm.base_path)
            if os.path.isdir(comfy_root_dir):
                # ComfyUI 的父目录 = ComfyUI 的同级目录
                root = os.path.dirname(comfy_root_dir)
        if not root:
            # Fallback：没有配置路径就放到用户目录
            from pathlib import Path as _P
            root = str(_P.home())
        out_root = os.path.join(root, "comfyUI 控制面板输出")
        if subfolder:
            out_root = os.path.join(out_root, subfolder)
        os.makedirs(out_root, exist_ok=True)
        return out_root

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(32, 24, 32, 24)
        root_layout.setSpacing(20)

        header = QVBoxLayout()
        header.setSpacing(6)

        title = QLabel("图片工具")
        title.setObjectName("pageTitle")
        f = QFont()
        f.setPointSize(24)
        f.setBold(True)
        title.setFont(f)
        header.addWidget(title)

        subtitle = QLabel("常用图片处理工具集：ICO 图标生成（支持拖拽 / 裁剪 / 中心正方）、工作流元数据清除、格式转换。")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        f2 = QFont()
        f2.setPointSize(13)
        subtitle.setFont(f2)
        header.addWidget(subtitle)

        root_layout.addLayout(header)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setObjectName("sectionDivider")
        line.setFixedHeight(1)
        root_layout.addWidget(line)

        tabs = QTabWidget()
        tabs.setMinimumHeight(300)

        tabs.addTab(self._wrap_in_scroll(self._create_strip_tab()), "去工作流")
        tabs.addTab(self._wrap_in_scroll(self._create_ico_tab()), "转 ICO")
        tabs.addTab(self._wrap_in_scroll(self._create_convert_tab()), "格式转换")

        root_layout.addWidget(tabs, 1)

    # ======================================================
    # 转 ICO Tab（重设计：左拖放缩略图 + 中间箭头 + 右输出 + 裁剪）
    # ======================================================
    def _create_ico_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 16, 8, 8)
        layout.setSpacing(18)


        # ---------- 左-中-右 三栏：原图 → 箭头转换 → ICO ----------
        main_three = QHBoxLayout()
        main_three.setSpacing(18)

        # （1）左边：原图卡片（内含常驻裁剪框）
        left_group = QGroupBox("原图（自动生成最大正方形裁剪框，拖 4 角缩放、拖中间移动）")
        left_form = QVBoxLayout(left_group)
        left_form.setContentsMargins(18, 18, 18, 18)
        left_form.setSpacing(12)

        self.ico_left_preview = CropRectWidget(aspect_ratio=(1, 1))  # ICO 必须正方 → 默认 1:1 锁定
        self.ico_left_preview.selection_changed.connect(self._update_crop_status_hint)
        left_form.addWidget(self.ico_left_preview, 1)

        left_btn_row = QHBoxLayout()
        left_btn_row.setSpacing(10)
        btn_pick_left = QPushButton("选择图片")
        btn_pick_left.setObjectName("secondaryBtn")
        btn_pick_left.setMinimumHeight(38)
        btn_pick_left.setCursor(Qt.PointingHandCursor)
        btn_pick_left.clicked.connect(self._pick_ico_original)
        left_btn_row.addWidget(btn_pick_left, 1)
        btn_clear = QPushButton("清除原图")
        btn_clear.setObjectName("secondaryBtn")
        btn_clear.setMinimumHeight(38)
        btn_clear.setCursor(Qt.PointingHandCursor)
        btn_clear.clicked.connect(self._clear_ico_state)
        left_btn_row.addWidget(btn_clear, 1)
        left_form.addLayout(left_btn_row)

        self.ico_left_hint = QLabel("原图：（还没选）")
        self.ico_left_hint.setObjectName("mutedHint")
        self.ico_left_hint.setWordWrap(True)
        hf = QFont()
        hf.setPointSize(11)
        self.ico_left_hint.setFont(hf)
        left_form.addWidget(self.ico_left_hint)

        left_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_three.addWidget(left_group, 3)

        # （2）中间：大箭头 + 执行转换按钮
        center_col = QVBoxLayout()
        center_col.setSpacing(14)
        center_col.addStretch(2)
        arrow_label = QLabel("转换为 ICO  →")
        arrow_label.setAlignment(Qt.AlignCenter)
        af = QFont()
        af.setPointSize(22)
        af.setBold(True)
        arrow_label.setFont(af)
        arrow_label.setStyleSheet("color: #cba6f7; padding: 10px 12px;")
        arrow_label.setWordWrap(True)
        center_col.addWidget(arrow_label)

        self.btn_do_convert = QPushButton("开始转换为 ICO")
        self.btn_do_convert.setObjectName("successBtn")
        self.btn_do_convert.setMinimumHeight(56)
        bf = QFont()
        bf.setPointSize(16)
        bf.setBold(True)
        self.btn_do_convert.setFont(bf)
        self.btn_do_convert.setCursor(Qt.PointingHandCursor)
        self.btn_do_convert.clicked.connect(self._run_ico_convert)
        self.btn_do_convert.setToolTip(
            "把左边的图片（如果裁剪过就是裁剪后的那张）转换为 ICO，结果显示在右边卡片。\n"
            "生成的 ICO 自动包含 16/32/48/64/128/256 六种大小，直接放到 Windows 快捷方式 / 应用图标都能正常显示。"
        )
        center_col.addWidget(self.btn_do_convert)
        center_col.addStretch(3)
        wrap_center = QWidget()
        wrap_center.setLayout(center_col)
        wrap_center.setMinimumWidth(160)
        wrap_center.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
        main_three.addWidget(wrap_center, 1)

        # （3）右边：ICO 输出卡片
        right_group = QGroupBox("转换后 ICO")
        right_form = QVBoxLayout(right_group)
        right_form.setContentsMargins(18, 18, 18, 18)
        right_form.setSpacing(12)

        self.ico_right_preview = QLabel("ICO 预览\n（转换完成后会显示在这里）")
        self.ico_right_preview.setAlignment(Qt.AlignCenter)
        self.ico_right_preview.setMinimumSize(240, 240)
        self.ico_right_preview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.ico_right_preview.setStyleSheet(
            "QLabel { background: #1e1e2e; border: 2px dashed #f38ba8; border-radius: 10px; color: #cdd6f4; }"
        )
        pf = QFont()
        pf.setPointSize(13)
        self.ico_right_preview.setFont(pf)
        right_form.addWidget(self.ico_right_preview, 1)

        right_row = QHBoxLayout()
        right_row.setSpacing(10)
        btn_save_ico = QPushButton("另存 ICO 文件到...")
        btn_save_ico.setObjectName("successBtn")
        btn_save_ico.setMinimumHeight(42)
        btn_save_ico.setCursor(Qt.PointingHandCursor)
        btn_save_ico.clicked.connect(self._save_ico_to)
        right_row.addWidget(btn_save_ico, 1)
        btn_open_ico_folder = QPushButton("打开 ICO 所在文件夹")
        btn_open_ico_folder.setObjectName("secondaryBtn")
        btn_open_ico_folder.setMinimumHeight(42)
        btn_open_ico_folder.setCursor(Qt.PointingHandCursor)
        btn_open_ico_folder.clicked.connect(self._open_ico_folder)
        right_row.addWidget(btn_open_ico_folder, 1)
        right_form.addLayout(right_row)

        self.ico_right_hint = QLabel("输出 ICO：（转换完成后会显示文件路径和大小）")
        self.ico_right_hint.setObjectName("mutedHint")
        self.ico_right_hint.setWordWrap(True)
        self.ico_right_hint.setFont(hf)
        right_form.addWidget(self.ico_right_hint)

        right_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_three.addWidget(right_group, 3)
        wrap_three = QWidget()
        wrap_three.setLayout(main_three)
        wrap_three.setMinimumHeight(400)
        wrap_three.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(wrap_three, 1)



        # ---------- 裁剪为正方形（放在三栏转换下面、批量上面）----------
        crop_group = QGroupBox("裁剪为正方形（ICO 必须是正方形，先裁剪再转换效果最好）")
        crop_form = QVBoxLayout(crop_group)
        crop_form.setContentsMargins(24, 22, 24, 24)
        crop_form.setSpacing(14)
        crop_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        # 问号帮助按钮（右上角）
        help_row = QHBoxLayout()
        help_row.setSpacing(0)
        help_row.addStretch(1)
        help_btn = QPushButton("?")
        help_btn.setObjectName("helpFloatingBtn")
        help_btn.setFixedSize(32, 32)
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.setToolTip("点击查看裁剪方法说明")
        help_btn.clicked.connect(self._show_ico_crop_help)
        help_row.addWidget(help_btn)
        crop_form.addLayout(help_row)

        # 状态提示（小白看的当前情况）
        self.ico_crop_status = QLabel(
            "当前状态：还没选图。先在上面左边「原图」卡片拖图进去，或点「选择图片」。"
        )
        self.ico_crop_status.setObjectName("calloutInfo")
        self.ico_crop_status.setWordWrap(True)
        sf = QFont()
        sf.setPointSize(12)
        self.ico_crop_status.setFont(sf)
        crop_form.addWidget(self.ico_crop_status)

        # 两个裁剪按钮：一键中心正方 / 手动裁剪对话框
        crop_btn_row = QHBoxLayout()
        crop_btn_row.setSpacing(12)

        btn_center_crop = QPushButton("① 裁剪中心最大正方形（推荐小白用）")
        btn_center_crop.setObjectName("secondaryBtn")
        btn_center_crop.setMinimumHeight(44)
        bf2 = QFont()
        bf2.setPointSize(13)
        bf2.setBold(True)
        btn_center_crop.setFont(bf2)
        btn_center_crop.setCursor(Qt.PointingHandCursor)
        btn_center_crop.setToolTip(
            "自动截取图片正中间的最大正方形区域（256x256），\n"
            "不用手动调，适合大部分头像/图标场景。"
        )
        btn_center_crop.clicked.connect(self._crop_center_square)
        crop_btn_row.addWidget(btn_center_crop, 1)

        btn_manual_crop = QPushButton("② 打开手动裁剪对话框（精确选区域）")
        btn_manual_crop.setObjectName("secondaryBtn")
        btn_manual_crop.setMinimumHeight(44)
        btn_manual_crop.setFont(bf2)
        btn_manual_crop.setCursor(Qt.PointingHandCursor)
        btn_manual_crop.setToolTip(
            "弹出一个大窗口，你可以拖 4 个角缩放裁剪框、拖中间移动位置，\n"
            "调好后点「应用裁剪」就会用你选的区域生成新图。"
        )
        btn_manual_crop.clicked.connect(self._open_manual_crop_dialog)
        crop_btn_row.addWidget(btn_manual_crop, 1)

        crop_form.addLayout(crop_btn_row)

        layout.addWidget(crop_group)



        # ---------- 批量转 ICO（保留旧功能，但下移到下方）----------
        batch_group = QGroupBox("批量转 ICO（整个文件夹）")
        batch_form = QFormLayout(batch_group)
        batch_form.setSpacing(14)
        batch_form.setContentsMargins(24, 22, 24, 24)
        batch_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        f = QFont()
        f.setPointSize(12)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.ico_batch_input_dir = QLineEdit()
        self.ico_batch_input_dir.setPlaceholderText("选择包含图片的文件夹...")
        self.ico_batch_input_dir.setMinimumHeight(40)
        self.ico_batch_input_dir.setFont(f)
        row.addWidget(self.ico_batch_input_dir, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._select_dir(self.ico_batch_input_dir, "选择输入文件夹"))
        row.addWidget(btn)
        batch_form.addRow("输入文件夹", self._wrap(row))

        row = QHBoxLayout()
        row.setSpacing(10)
        self.ico_batch_output_dir = QLineEdit()
        self.ico_batch_output_dir.setPlaceholderText("留空则自动输出到：ComfyUI 同级目录 / comfyUI 控制面板输出")
        self.ico_batch_output_dir.setMinimumHeight(40)
        self.ico_batch_output_dir.setFont(f)
        row.addWidget(self.ico_batch_output_dir, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._select_dir(self.ico_batch_output_dir, "选择输出文件夹"))
        row.addWidget(btn)
        batch_form.addRow("输出文件夹（可选）", self._wrap(row))

        btn_batch = QPushButton("批量转换")
        btn_batch.setObjectName("successBtn")
        btn_batch.setMinimumHeight(42)
        btn_batch.setCursor(Qt.PointingHandCursor)
        btn_batch.clicked.connect(self._convert_ico_batch)
        batch_form.addRow(btn_batch)

        layout.addWidget(batch_group)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMinimumHeight(22)
        layout.addWidget(self.progress_bar)

        self.log_list = QListWidget()
        self.log_list.setMaximumHeight(120)
        layout.addWidget(self.log_list)

        return widget

    # ======================================================
    # ICO 重设计后的辅助函数
    # ======================================================
    def _ico_crop_help_row(self) -> QWidget:
        """裁剪区域标题行 + 问号按钮"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addStretch(1)
        help_btn = QPushButton("?")
        help_btn.setObjectName("helpFloatingBtn")
        help_btn.setFixedSize(32, 32)
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.setToolTip("点击查看裁剪方法说明")
        help_btn.clicked.connect(self._show_ico_crop_help)
        layout.addWidget(help_btn)
        return row

    def _show_ico_crop_help(self):
        QMessageBox.information(
            self, "ICO 裁剪方法",
            "ICO 图标必须是正方形（如 256x256）。\n\n"
            "使用方法（小白三步搞定）：\n"
            "1. 拖一张图片到上面左边「原图」卡片，或点「选择图片」。\n"
            "   ⚡ 选好图片后，会自动出现「最大正方形裁剪框」（粉色虚线框），不用自己画！\n\n"
            "2. 调整裁剪框位置和大小：\n"
            "   • 拖裁剪框的 4 个蓝色小方块（角）→ 放大缩小裁剪框（自动保持 1:1 正方形）\n"
            "   • 拖裁剪框中间的空白区域 → 左右上下移动裁剪框\n"
            "   • 靠近图片边缘时自动吸附（小白不用刻意对齐）\n\n"
            "3. 有两种方式完成裁剪（任选一种）：\n"
            "   方式①：下面「裁剪为正方形」区点「① 裁剪中心最大正方形」（推荐小白，一键搞定）\n"
            "   方式②：下面「裁剪为正方形」区点「② 打开手动裁剪对话框」（精确选区域）\n"
            "   或者直接点中间「开始转换为 ICO」（会自动使用当前裁剪框的区域）\n\n"
            "如果原图本来就是正方形（如 512x512），跳过裁剪直接转换也可以。"
        )

    def _update_crop_status_hint(self):
        # 根据当前选图状态和裁剪框，更新下面「裁剪为正方形」区的状态文字
        path = self.ico_original_path or self.ico_working_copy or ""
        if not path or not os.path.isfile(path):
            self.ico_crop_status.setText("当前状态：还没选图。先在上面左边「原图」卡片拖图进去，或点「选择图片」。")
            return
        info = ImageTools.get_image_info(path) or {}
        w, h = info.get("size") or (0, 0)
        sel_px = self.ico_left_preview.get_selection_px()
        square_txt = "（正方形，转 ICO 前无需裁剪）" if w == h > 0 else f"（非正方形，建议先裁剪）"

        if sel_px is None:
            # 理论上选图后就自动有选区了，这里只做兜底
            self.ico_crop_status.setText(
                f"当前状态：已选图 {os.path.basename(path)}，尺寸 {w}x{h} {square_txt}。\n"
                "建议：点下面「① 裁剪中心最大正方形」一键搞定，或拖图片上的粉色虚线框调整。"
            )
        else:
            x0, y0, x1, y1 = sel_px
            self.ico_crop_status.setText(
                f"当前状态：已选图 {os.path.basename(path)}，尺寸 {w}x{h} {square_txt}。\n"
                f"当前裁剪区域（原图像素）= 左上 ({x0},{y0}) → 大小 {x1-x0}x{y1-y0}（1:1 正方形）。\n"
                "接下来：拖图片上的粉色虚线框调整位置/大小，或直接点中间「开始转换为 ICO」，或用下面两个按钮裁剪。"
            )

    def _clear_ico_state(self):
        # 清空 ICO 相关的全部状态（原图路径、裁剪副本、生成的 ICO 文件）
        self.ico_original_path = ""
        self.ico_working_copy = ""
        self.ico_generated_path = ""

        # 清空左侧裁剪预览控件的内部状态（用它自己的公开接口 clear_selection，不要手动改私有字段）
        if self.ico_left_preview is not None:
            self.ico_left_preview._orig_path = ""
            self.ico_left_preview._orig_size = (0, 0)
            self.ico_left_preview._pixmap = None
            self.ico_left_preview._sel_rect = None  # 唯一的选区状态，旧代码的 _drag_start/_drag_end 已删除
            self.ico_left_preview._drag_mode = "none"
            self.ico_left_preview._drag_mouse_start = None
            self.ico_left_preview._drag_sel_start = None
            self.ico_left_preview.setText(
                "\n\n把图片从 Windows 资源管理器拖到这里\n"
                "或者点「选择图片」按钮选图\n\n"
                "选好图片后：自动出现最大正方形裁剪框，\n"
                "拖 4 个角可缩放，拖中间可移动位置"
            )
            self.ico_left_preview.update()

        # 清空右侧 ICO 预览
        self.ico_right_preview.setText("ICO 预览\n（转换完成后会显示在这里）")
        self.ico_right_preview.setPixmap(QPixmap())

        # 清空文字提示
        self.ico_left_hint.setText("原图：（还没选）")
        self.ico_right_hint.setText("输出 ICO：（转换完成后会显示文件路径和大小）")
        self.ico_crop_status.setText("当前状态：还没选图。先在上面左边「原图」卡片拖图进去，或点「选择图片」。")

    def _pick_ico_original(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择要转 ICO 的图片",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.tiff)",
        )
        if not path:
            return
        self._set_ico_original(path)

    def _set_ico_original(self, path: str):
        self.ico_original_path = path
        self.ico_working_copy = ""  # 新选的图，先取消之前的裁剪
        self.ico_left_preview.set_image(path)
        info = ImageTools.get_image_info(path) or {}
        w, h = info.get("size") or (0, 0)
        self.ico_left_hint.setText(
            f"原图：{path}\n尺寸：{w} x {h}  大小：{info.get('file_size', 0)//1024} KB"
        )
        self._update_crop_status_hint()

    def _crop_center_square(self):
        src = self.ico_original_path
        if not src or not os.path.isfile(src):
            QMessageBox.information(self, "提示", "先在左边「原图」卡片里放一张图片。")
            return
        tmp_dir = self._get_default_ico_output_dir(".tmp")
        os.makedirs(tmp_dir, exist_ok=True)
        base = os.path.splitext(os.path.basename(src))[0]
        dst = os.path.join(tmp_dir, base + "_center256.png")
        ok, msg = ImageTools.crop_center_square(src, dst, 256)
        if not ok:
            QMessageBox.warning(self, "裁剪失败", msg)
            return
        self.ico_working_copy = dst
        self.ico_left_preview.set_image(dst)
        info = ImageTools.get_image_info(dst) or {}
        w, h = info.get("size") or (0, 0)
        self.ico_left_hint.setText(
            f"原图（裁剪副本）：{dst}\n尺寸：{w} x {h}  大小：{info.get('file_size', 0)//1024} KB"
        )
        self._update_crop_status_hint()
        QMessageBox.information(self, "裁剪完成", f"已裁剪中心正方 256x256，可继续在中间点「开始转换为 ICO」。\n\n{msg}")

    def _open_manual_crop_dialog(self):
        """弹出一个大对话框：里面一个大 CropRectWidget + 两个 SpinBox 显示坐标 + 「应用裁剪」按钮。"""
        src = self.ico_original_path
        if not src or not os.path.isfile(src):
            QMessageBox.information(self, "提示", "先在主界面左边「原图」卡片里放一张图片。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("手动裁剪为正方形 - " + os.path.basename(src))
        dlg.setMinimumSize(900, 720)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)

        info = ImageTools.get_image_info(src) or {}
        w, h = info.get("size") or (0, 0)

        # 标题行 + 问号按钮
        head_row = QHBoxLayout()
        head_row.setSpacing(12)
        head = QLabel(
            f"原图尺寸：{w} x {h}  像素    路径：{os.path.basename(src)}\n"
            "在图片上拖动鼠标即可画正方形选区。"
        )
        head.setWordWrap(True)
        f = QFont()
        f.setPointSize(12)
        head.setFont(f)
        head_row.addWidget(head, 1)

        help_btn = QPushButton("?")
        help_btn.setObjectName("helpFloatingBtn")
        help_btn.setFixedSize(32, 32)
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.setToolTip("点击查看裁剪方法说明")
        help_btn.clicked.connect(self._show_ico_crop_help)
        head_row.addWidget(help_btn, 0, Qt.AlignTop)
        v.addLayout(head_row)

        crop_view = CropRectWidget(aspect_ratio=(1, 1))  # ICO 必须正方 → 始终 1:1
        crop_view.setMinimumHeight(480)
        crop_view.set_image(src)
        v.addWidget(crop_view, 1)

        # 坐标行（只读显示当前选区）
        coord_form = QHBoxLayout()
        coord_form.setSpacing(14)
        def _mk_spin(max_val: int, title: str):
            sp = QSpinBox()
            sp.setRange(0, max_val)
            sp.setMinimumHeight(38)
            sp.setMinimumWidth(110)
            sp.setPrefix(f"  {title} ")
            sp.setSuffix("  像素")
            sf = QFont()
            sf.setPointSize(12)
            sf.setBold(True)
            sp.setFont(sf)
            sp.setReadOnly(True)
            return sp

        sp_x0 = _mk_spin(max(w, 0), "x0")
        sp_y0 = _mk_spin(max(h, 0), "y0")
        sp_x1 = _mk_spin(max(w, 0), "x1")
        sp_y1 = _mk_spin(max(h, 0), "y1")
        sp_w = _mk_spin(max(w, 0), "宽")
        sp_h = _mk_spin(max(h, 0), "高")

        def _sync_coord():
            sel = crop_view.get_selection_px()
            if sel is None:
                return
            x0, y0, x1, y1 = sel
            sp_x0.setValue(x0)
            sp_y0.setValue(y0)
            sp_x1.setValue(x1)
            sp_y1.setValue(y1)
            sp_w.setValue(x1 - x0)
            sp_h.setValue(y1 - y0)

        crop_view.selection_changed.connect(_sync_coord)
        for sp in (sp_x0, sp_y0, sp_x1, sp_y1, sp_w, sp_h):
            coord_form.addWidget(sp)
        coord_form.addStretch(1)
        wrap_coord = QWidget()
        wrap_coord.setLayout(coord_form)
        v.addWidget(wrap_coord)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("应用裁剪（使用选区生成新图）")
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        for b in btns.buttons():
            b.setMinimumHeight(42)
            b.setCursor(Qt.PointingHandCursor)

        def _apply_and_close():
            sel = crop_view.get_selection_px()
            if sel is None:
                QMessageBox.warning(dlg, "没有选区", "你还没画选区：在上面大图里按鼠标左键拖一个矩形。")
                return
            x0, y0, x1, y1 = sel
            tmp_dir = self._get_default_ico_output_dir(".tmp")
            os.makedirs(tmp_dir, exist_ok=True)
            base = os.path.splitext(os.path.basename(crop_view._orig_path or src))[0]
            dst = os.path.join(tmp_dir, base + f"_crop_{x0}_{y0}_{x1}_{y1}.png")
            ok, msg = ImageTools.crop_region(crop_view._orig_path or src, dst, x0, y0, x1, y1)
            if not ok:
                QMessageBox.warning(dlg, "裁剪失败", msg)
                return
            self.ico_working_copy = dst
            self.ico_left_preview.set_image(dst)
            info2 = ImageTools.get_image_info(dst) or {}
            w2, h2 = info2.get("size") or (0, 0)
            self.ico_left_hint.setText(
                f"原图（手动裁剪副本）：{dst}\n尺寸：{w2} x {h2}  大小：{info2.get('file_size', 0)//1024} KB"
            )
            self._update_crop_status_hint()
            QMessageBox.information(self, "裁剪完成", f"已用选区裁剪出 {x1-x0}x{y1-y0} 的新图，可继续点中间的「开始转换为 ICO」。\n\n{msg}")
            dlg.accept()

        btns.accepted.connect(_apply_and_close)
        btns.rejected.connect(dlg.reject)
        v.addWidget(btns)
        dlg.exec()

    def _run_ico_convert(self):
        src = self.ico_working_copy or self.ico_original_path
        if not src or not os.path.isfile(src):
            QMessageBox.warning(self, "还没有选图",
                                "先在左边「原图」卡片里放一张图片（拖进去或点「选择图片」按钮）。")
            return
        info = ImageTools.get_image_info(src) or {}
        w, h = info.get("size") or (0, 0)
        if w != h:
            reply = QMessageBox.question(
                self,
                "图片不是正方形",
                f"当前图片 {w}x{h}，不是正方形。ICO 必须是正方形，会按长边压缩，图标会变形。\n\n"
                "建议：先在下面「裁剪为正方形」区点「① 裁剪中心最大正方形」或「② 手动裁剪对话框」。\n"
                "现在仍然要直接转换吗？",
            )
            if reply != QMessageBox.Yes:
                return
        # 生成默认 ICO（放到 ComfyUI 同级目录的「comfyUI 控制面板输出」里）
        tmp_dir = self._get_default_ico_output_dir()
        os.makedirs(tmp_dir, exist_ok=True)
        base = os.path.splitext(os.path.basename(src))[0]
        out = os.path.join(tmp_dir, base + ".ico")
        self._start_worker(
            "ico_single",
            self.progress_bar,
            self.log_list,
            input_path=src,
            output_path=out,
        )
        # 把 worker 之后的结果（ico 预览、右栏文字）挂到 finished_batch 上
        def _after(results):
            ok_any = any(ok for _, ok, _ in results)
            if ok_any and os.path.isfile(out):
                self.ico_generated_path = out
                pm = QPixmap(out)
                if not pm.isNull():
                    pm = pm.scaled(400, 400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.ico_right_preview.setPixmap(pm)
                    self.ico_right_preview.setText("")
                else:
                    self.ico_right_preview.setText("ICO 已生成，但系统没有 ICO 预览组件。\n点下方「另存 ICO 文件到...」保存。")
                size_kb = os.path.getsize(out) // 1024
                self.ico_right_hint.setText(
                    f"输出 ICO：{out}\n大小：{size_kb} KB   内含尺寸：16x16 / 32x32 / 48x48 / 64x64 / 128x128 / 256x256"
                )
        if self._worker is not None:
            # 已在 _start_worker 里连接了 _on_finished，再追加一个
            self._worker.finished_batch.connect(_after)

    def _save_ico_to(self):
        if not self.ico_generated_path or not os.path.isfile(self.ico_generated_path):
            QMessageBox.warning(self, "还没生成 ICO", "先点中间「开始转换为 ICO」按钮生成一份 ICO。")
            return
        default_name = os.path.basename(self.ico_generated_path)
        # 另存默认目录也用 ComfyUI 同级目录的「comfyUI 控制面板输出」
        default_dir = self._get_default_ico_output_dir()
        default_path = os.path.join(default_dir, default_name)
        dst, _ = QFileDialog.getSaveFileName(self, "另存 ICO 文件", default_path, "ICO 文件 (*.ico)")
        if not dst:
            return
        if not dst.lower().endswith(".ico"):
            dst += ".ico"
        try:
            import shutil as _s
            _s.copy2(self.ico_generated_path, dst)
        except Exception as e:
            QMessageBox.warning(self, "保存失败", f"{dst}\n\n{e}")
            return
        QMessageBox.information(self, "保存成功", "ICO 文件已保存到：\n" + dst)
        try:
            os.startfile(os.path.dirname(dst))
        except Exception:
            pass

    def _open_ico_folder(self):
        target = ""
        if self.ico_generated_path and os.path.isfile(self.ico_generated_path):
            target = os.path.dirname(self.ico_generated_path)
        else:
            # 优先打开 ComfyUI 同级目录的「comfyUI 控制面板输出」
            target = self._get_default_ico_output_dir()
        if not target or not os.path.isdir(target):
            QMessageBox.warning(self, "还没生成 ICO", "先点中间「开始转换为 ICO」生成一份，或在下面批量转换完成后再来打开。")
            return
        try:
            os.startfile(target)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"{target}\n\n{e}")

    # ======================================================
    # 去工作流 Tab（保持不变，保持现有逻辑）
    # ======================================================
    def _create_strip_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 16, 8, 8)
        layout.setSpacing(18)

        f = QFont()
        f.setPointSize(12)

        auto_group = QGroupBox("自动清理输出目录工作流")
        auto_form = QVBoxLayout(auto_group)
        auto_form.setSpacing(12)
        auto_form.setContentsMargins(24, 22, 24, 24)
        auto_group.setMinimumHeight(260)

        self.chk_auto_strip = QCheckBox(
            "启用后，对 ComfyUI 输出目录中新生成的 PNG 图片，\n自动清除工作流和提示词元数据，仅保留纯图片。"
        )
        f_cb = QFont()
        f_cb.setPointSize(12)
        self.chk_auto_strip.setFont(f_cb)
        self.chk_auto_strip.stateChanged.connect(self._on_auto_strip_toggled)
        auto_form.addWidget(self.chk_auto_strip)

        self.lbl_auto_strip_status = QLabel("")
        self.lbl_auto_strip_status.setObjectName("sectionDesc")
        self.lbl_auto_strip_status.setWordWrap(True)
        auto_form.addWidget(self.lbl_auto_strip_status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_auto_strip_run = QPushButton("立即清理整个输出目录")
        self.btn_auto_strip_run.setObjectName("secondaryBtn")
        self.btn_auto_strip_run.setMinimumHeight(40)
        self.btn_auto_strip_run.setCursor(Qt.PointingHandCursor)
        self.btn_auto_strip_run.clicked.connect(self._run_output_dir_strip)
        btn_row.addWidget(self.btn_auto_strip_run)
        btn_row.addStretch()
        auto_form.addLayout(btn_row)

        layout.addWidget(auto_group)

        info = QLabel(
            "ComfyUI 生成的 PNG 图片会在文件中嵌入工作流和提示词元数据。\n"
            "此工具可以将这些元数据清除，得到纯图片文件，保护您的工作流隐私。"
        )
        info.setObjectName("calloutInfo")
        info.setWordWrap(True)
        info.setFont(f)
        layout.addWidget(info)

        single_group = QGroupBox("清除单图元数据")
        single_form = QFormLayout(single_group)
        single_form.setSpacing(14)
        single_form.setContentsMargins(24, 22, 24, 24)
        single_group.setMinimumHeight(320)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.strip_input_edit = QLineEdit()
        self.strip_input_edit.setPlaceholderText("选择 PNG 图片...")
        self.strip_input_edit.setMinimumHeight(40)
        self.strip_input_edit.setFont(f)
        row.addWidget(self.strip_input_edit, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._select_strip_input)
        row.addWidget(btn)
        single_form.addRow("输入图片", self._wrap(row))

        row = QHBoxLayout()
        row.setSpacing(10)
        self.strip_output_edit = QLineEdit()
        self.strip_output_edit.setPlaceholderText("输出路径（留空则覆盖原文件）...")
        self.strip_output_edit.setMinimumHeight(40)
        self.strip_output_edit.setFont(f)
        row.addWidget(self.strip_output_edit, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._select_strip_output)
        row.addWidget(btn)
        single_form.addRow("输出路径", self._wrap(row))

        btn_strip = QPushButton("清除元数据")
        btn_strip.setObjectName("successBtn")
        btn_strip.setMinimumHeight(42)
        btn_strip.setCursor(Qt.PointingHandCursor)
        btn_strip.clicked.connect(self._strip_single)
        single_form.addRow(btn_strip)

        layout.addWidget(single_group)

        batch_group = QGroupBox("批量清除元数据")
        batch_form = QFormLayout(batch_group)
        batch_form.setSpacing(14)
        batch_form.setContentsMargins(24, 22, 24, 24)
        batch_group.setMinimumHeight(440)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.strip_batch_dir = QLineEdit()
        self.strip_batch_dir.setPlaceholderText("选择包含 PNG 的文件夹...")
        self.strip_batch_dir.setMinimumHeight(40)
        self.strip_batch_dir.setFont(f)
        row.addWidget(self.strip_batch_dir, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._select_dir(self.strip_batch_dir, "选择文件夹"))
        row.addWidget(btn)
        batch_form.addRow("输入文件夹", self._wrap(row))

        self.chk_strip_suffix = QCheckBox("文件名添加 [_无工作流] 后缀（如 image.png → image[_无工作流].png）")
        self.chk_strip_suffix.setChecked(False)
        f2 = QFont()
        f2.setPointSize(12)
        self.chk_strip_suffix.setFont(f2)
        batch_form.addRow(self.chk_strip_suffix)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.strip_output_dir = QLineEdit()
        self.strip_output_dir.setPlaceholderText("留空则原地覆盖或在同目录生成...")
        self.strip_output_dir.setMinimumHeight(40)
        self.strip_output_dir.setFont(f)
        row.addWidget(self.strip_output_dir, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._select_dir(self.strip_output_dir, "选择输出文件夹"))
        row.addWidget(btn)
        batch_form.addRow("另存到文件夹（可选）", self._wrap(row))

        self.chk_in_place = QCheckBox("原地覆盖（清除后替换原文件）")
        self.chk_in_place.setChecked(True)
        self.chk_in_place.setFont(f2)
        batch_form.addRow(self.chk_in_place)

        btn_batch_strip = QPushButton("批量清除")
        btn_batch_strip.setObjectName("successBtn")
        btn_batch_strip.setMinimumHeight(42)
        btn_batch_strip.setCursor(Qt.PointingHandCursor)
        btn_batch_strip.clicked.connect(self._strip_batch)
        batch_form.addRow(btn_batch_strip)

        layout.addWidget(batch_group)

        self.strip_progress = QProgressBar()
        self.strip_progress.setVisible(False)
        self.strip_progress.setMinimumHeight(22)
        layout.addWidget(self.strip_progress)

        self.strip_log = QListWidget()
        self.strip_log.setMaximumHeight(120)
        layout.addWidget(self.strip_log)

        return widget

    # ======================================================
    # 格式转换 Tab（保持不变）
    # ======================================================
    def _create_convert_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 16, 8, 8)
        layout.setSpacing(18)

        group = QGroupBox("图片格式转换")
        form = QFormLayout(group)
        form.setSpacing(14)
        form.setContentsMargins(24, 22, 24, 24)
        group.setMinimumHeight(360)
        f = QFont()
        f.setPointSize(12)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.conv_input_edit = QLineEdit()
        self.conv_input_edit.setPlaceholderText("选择输入图片...")
        self.conv_input_edit.setMinimumHeight(40)
        self.conv_input_edit.setFont(f)
        row.addWidget(self.conv_input_edit, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._select_conv_input)
        row.addWidget(btn)
        form.addRow("输入图片", self._wrap(row))

        self.conv_format_combo = QComboBox()
        self.conv_format_combo.addItems(["PNG", "JPEG", "WEBP", "BMP", "TIFF"])
        self.conv_format_combo.setMinimumHeight(40)
        self.conv_format_combo.setFont(f)
        form.addRow("目标格式", self.conv_format_combo)

        self.conv_quality_combo = QComboBox()
        self.conv_quality_combo.addItems(["95 (高质量)", "90", "80", "70", "60 (小体积)"])
        self.conv_quality_combo.setCurrentIndex(0)
        self.conv_quality_combo.setMinimumHeight(40)
        self.conv_quality_combo.setFont(f)
        form.addRow("压缩质量", self.conv_quality_combo)

        btn_convert = QPushButton("转换")
        btn_convert.setObjectName("successBtn")
        btn_convert.setMinimumHeight(42)
        btn_convert.setCursor(Qt.PointingHandCursor)
        btn_convert.clicked.connect(self._convert_format)
        form.addRow(btn_convert)

        layout.addWidget(group)
        layout.addStretch()

        return widget

    # ======================================================
    # 通用工具函数
    # ======================================================
    @staticmethod
    def _wrap(layout) -> QWidget:
        widget = QWidget()
        widget.setLayout(layout)
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        widget.setMinimumWidth(320)
        return widget

    @staticmethod
    def _wrap_in_scroll(content: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        scroll.setWidget(content)
        return scroll

    def _select_strip_input(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 PNG 图片", "", "PNG 文件 (*.png)")
        if path:
            self.strip_input_edit.setText(path)

    def _select_strip_output(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存为 PNG", "", "PNG 文件 (*.png)")
        if path:
            self.strip_output_edit.setText(path)

    def _select_conv_input(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择图片",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.tiff)",
        )
        if path:
            self.conv_input_edit.setText(path)

    def _select_dir(self, edit: QLineEdit, title: str):
        path = QFileDialog.getExistingDirectory(self, title)
        if path:
            edit.setText(path)

    def _log(self, widget: QListWidget, message: str):
        item = QListWidgetItem(message)
        widget.addItem(item)
        widget.scrollToBottom()

    def _start_worker(self, task_type: str, progress_bar: QProgressBar, log_widget: QListWidget, **kwargs):
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "提示", "已有任务在运行中。")
            return

        progress_bar.setVisible(True)
        progress_bar.setValue(0)
        log_widget.clear()

        self._worker = BatchWorker(task_type, **kwargs)
        self._worker.progress.connect(
            lambda val, msg: (progress_bar.setValue(val), self._log(log_widget, "[" + str(val) + "%] " + msg))
        )
        self._worker.finished_batch.connect(
            lambda results: self._on_finished(results, progress_bar, log_widget)
        )
        self._worker.start()

    def _on_finished(self, results: list, progress_bar: QProgressBar, log_widget: QListWidget):
        success_count = sum(1 for _, ok, _ in results if ok)
        fail_count = sum(1 for _, ok, _ in results if not ok)
        self._log(log_widget, "完成! 成功: " + str(success_count) + ", 失败: " + str(fail_count))
        progress_bar.setValue(100)

    def _convert_ico_batch(self):
        input_dir = self.ico_batch_input_dir.text().strip()
        output_dir = self.ico_batch_output_dir.text().strip()
        if not input_dir or not os.path.isdir(input_dir):
            QMessageBox.warning(self, "提示", "请选择输入文件夹。")
            return
        if not output_dir:
            output_dir = self._get_default_ico_output_dir()
        os.makedirs(output_dir, exist_ok=True)
        self._start_worker(
            "ico_batch",
            self.progress_bar,
            self.log_list,
            input_dir=input_dir,
            output_dir=output_dir,
        )

    def _strip_single(self):
        input_path = self.strip_input_edit.text().strip()
        output_path = self.strip_output_edit.text().strip()
        if not input_path or not os.path.isfile(input_path):
            QMessageBox.warning(self, "提示", "请选择输入 PNG 图片。")
            return
        if not output_path:
            output_path = input_path
        if self.chk_strip_suffix.isChecked():
            base, ext = os.path.splitext(output_path)
            output_path = base + "[_无工作流]" + ext
        self._start_worker(
            "strip_single",
            self.strip_progress,
            self.strip_log,
            input_path=input_path,
            output_path=output_path,
        )

    def _strip_batch(self):
        input_dir = self.strip_batch_dir.text().strip()
        if not input_dir or not os.path.isdir(input_dir):
            QMessageBox.warning(self, "提示", "请选择文件夹。")
            return
        in_place = self.chk_in_place.isChecked()
        add_suffix = self.chk_strip_suffix.isChecked()
        output_dir = self.strip_output_dir.text().strip() if hasattr(self, 'strip_output_dir') else ""

        if not output_dir:
            output_dir = input_dir
        else:
            os.makedirs(output_dir, exist_ok=True)
            in_place = False

        self._start_worker(
            "strip_batch",
            self.strip_progress,
            self.strip_log,
            input_dir=input_dir,
            output_dir=output_dir,
            in_place=in_place,
            add_suffix=add_suffix,
        )

    def _convert_format(self):
        input_path = self.conv_input_edit.text().strip()
        if not input_path or not os.path.isfile(input_path):
            QMessageBox.warning(self, "提示", "请选择输入图片。")
            return
        target_fmt = self.conv_format_combo.currentText()
        quality_idx = self.conv_quality_combo.currentIndex()
        quality_map = {0: 95, 1: 90, 2: 80, 3: 70, 4: 60}
        quality = quality_map.get(quality_idx, 95)

        output_path = os.path.splitext(input_path)[0] + "." + target_fmt.lower()
        success, msg = ImageTools.convert_format(input_path, output_path, target_fmt, quality)
        if success:
            QMessageBox.information(self, "成功", msg)
        else:
            QMessageBox.critical(self, "失败", msg)

    # ======================================================
    # 自动清理输出目录工作流（保持不变）
    # ======================================================
    def _load_auto_strip_state(self):
        enabled = False
        if self.cm is not None:
            try:
                enabled = bool(self.cm.get_nested("image_tools", "auto_strip_output", default=False))
            except Exception:
                enabled = False
        self.chk_auto_strip.blockSignals(True)
        self.chk_auto_strip.setChecked(enabled)
        self.chk_auto_strip.blockSignals(False)
        self._auto_strip_enabled = enabled
        self._refresh_auto_strip_status()
        self._update_auto_timer()

    def _save_auto_strip_state(self, enabled: bool):
        if self.cm is None:
            return
        try:
            self.cm.set_nested("image_tools", "auto_strip_output", bool(enabled))
        except Exception:
            pass

    def _output_dir(self) -> str:
        if self.pm is None:
            return ""
        d = self.pm.get_output_directory() or (
            os.path.join(self.pm.base_path, "output") if self.pm.base_path else ""
        )
        return d

    def _refresh_auto_strip_status(self):
        d = self._output_dir()
        if not d:
            self.lbl_auto_strip_status.setText("未配置输出目录，请先在 [快捷浏览] 中设置。")
        elif self._auto_strip_enabled:
            self.lbl_auto_strip_status.setText(
                "已开启 - 自动监控：" + d + "\n新生成的 PNG 图片将被清除工作流元数据。"
            )
        else:
            self.lbl_auto_strip_status.setText("未开启 - 当前监控目录：" + d)

    def _update_auto_timer(self):
        if self._auto_strip_enabled and self._output_dir():
            self._auto_strip_timer.start()
        else:
            self._auto_strip_timer.stop()

    def _on_auto_strip_toggled(self, state: int):
        enabled = state == Qt.Checked
        if enabled:
            reply = QMessageBox.question(
                self,
                "确认启用自动清理",
                "您真的要使输出的图片仅保留图片吗？\n\n"
                "启用后，所有新输出的 PNG 图片将自动清除工作流和提示词元数据。\n"
                "您随时可以返回这里取消此功能。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                self.chk_auto_strip.blockSignals(True)
                self.chk_auto_strip.setChecked(False)
                self.chk_auto_strip.blockSignals(False)
                self._auto_strip_enabled = False
                self._refresh_auto_strip_status()
                self._update_auto_timer()
                return
        self._auto_strip_enabled = enabled
        self._save_auto_strip_state(enabled)
        self._refresh_auto_strip_status()
        self._update_auto_timer()

    def _auto_strip_tick(self):
        d = self._output_dir()
        if not d or not os.path.isdir(d):
            return
        if self._worker and self._worker.isRunning():
            return
        try:
            targets = []
            for entry in os.scandir(d):
                if not entry.is_file():
                    continue
                name = entry.name.lower()
                if not name.endswith(".png"):
                    continue
                full = entry.path
                if full in self._auto_strip_seen:
                    continue
                try:
                    if entry.stat().st_size <= 0:
                        continue
                except OSError:
                    continue
                targets.append(full)
            if targets:
                for t in targets:
                    self._auto_strip_seen.add(t)
                self._log(self.strip_log, "[自动] 检测到 " + str(len(targets)) + " 张新图，开始清理...")
                self._run_output_dir_strip(target_files=targets, use_progress=False)
        except OSError:
            return

    def _run_output_dir_strip(self, target_files: list = None, use_progress: bool = True):
        d = self._output_dir()
        if not d or not os.path.isdir(d):
            QMessageBox.warning(self, "提示", "输出目录不存在或尚未配置。")
            return
        if target_files is None:
            target_files = [
                os.path.join(d, f) for f in os.listdir(d)
                if f.lower().endswith(".png")
                and os.path.isfile(os.path.join(d, f))
                and os.path.getsize(os.path.join(d, f)) > 0
            ]
            if not target_files:
                QMessageBox.information(self, "提示", "输出目录中暂无可清理的 PNG 图片。")
                return
            if len(target_files) > 500:
                reply = QMessageBox.question(
                    self, "文件较多",
                    "检测到 " + str(len(target_files)) + " 张图片，确认全部清理？"
                )
                if reply != QMessageBox.Yes:
                    return
        for t in target_files:
            self._auto_strip_seen.add(t)

        progress = self.strip_progress if use_progress else None
        if progress is not None:
            progress.setVisible(True)
            progress.setValue(0)
        total = len(target_files)
        ok = 0
        fail = 0
        for i, path in enumerate(target_files):
            try:
                success, _msg = ImageTools.strip_workflow_metadata(path, path)
                if success:
                    ok += 1
                else:
                    fail += 1
            except Exception:
                fail += 1
            if progress is not None and total > 0:
                progress.setValue(int(((i + 1) / total) * 100))
            self._log(
                self.strip_log,
                "[" + str(i + 1) + "/" + str(total) + "] " + os.path.basename(path)
            )
        if use_progress:
            QMessageBox.information(
                self, "完成",
                "成功清理 " + str(ok) + " 张，失败 " + str(fail) + " 张。"
            )
