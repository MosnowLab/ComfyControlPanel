import os
import shutil
import webbrowser
from PySide6.QtCore import Qt, Signal, QTimer, QPropertyAnimation
from PySide6.QtGui import (
    QFont, QCursor, QColor, QTextCursor,
    QLinearGradient, QPainter, QPen, QBrush,
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QFrame, QScrollArea, QGridLayout, QMessageBox, QGroupBox,
    QFormLayout, QLineEdit, QFileDialog,
    QMenu, QDialog, QSpinBox, QCheckBox, QPlainTextEdit,
    QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QApplication,
)

from core.path_manager import PathManager
from core.comfy_launcher import ComfyLauncher


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif", ".mp4", ".avi", ".mov"}


class GradientTextLabel(QLabel):
    """渐变彩色文字标签：用 paintEvent 把文字画成从紫到青的渐变色，让标题更出彩。

    目的：让 ComfyUI 启动器卡片的标题在视觉上和普通卡片明显不同，
    普通 QLabel 只能设单一颜色，这个类用 QLinearGradient 画笔把每个字染上渐变色。
    """

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        # 渐变色 stops：紫 → 蓝 → 青（在深色和浅色背景上都很醒目）
        self._colors = ["#cba6f7", "#89b4fa", "#89dceb"]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        # 水平渐变：从左到右，每个字颜色递变
        gradient = QLinearGradient(0, 0, max(self.width(), 1), 0)
        n = len(self._colors)
        for i, c in enumerate(self._colors):
            gradient.setColorAt(i / max(n - 1, 1), QColor(c))

        painter.setFont(self.font())
        # 用渐变画笔画文字（QPen 接 QBrush，QBrush 接 gradient）
        painter.setPen(QPen(QBrush(gradient), 1))
        painter.drawText(self.rect(), int(self.alignment()), self.text())
        painter.end()


class FolderCard(QFrame):
    """文件夹快捷卡片。

    目的：让用户像用 Windows 资源管理器一样，一键打开 ComfyUI 常用文件夹，
    不需要每次都去层层翻目录。把人们常用的 ComfyUI 文件夹直接铺在这里，
    点一下就打开，像原生 Windows 浏览文件夹一样自然。
    """

    clicked = Signal()

    def __init__(self, title: str, subtitle: str, accent_color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("folderCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(110)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(6)

        self.accent_bar = QFrame()
        self.accent_bar.setObjectName("folderCardAccent")
        self.accent_bar.setFixedHeight(3)
        self.accent_bar.setStyleSheet(f"background-color: {accent_color}; border-radius: 2px;")
        layout.addWidget(self.accent_bar)

        layout.addSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName("folderCardTitle")
        title_label.setWordWrap(True)
        f = QFont()
        f.setPointSize(14)
        f.setBold(True)
        title_label.setFont(f)
        layout.addWidget(title_label)

        sub_label = QLabel(subtitle)
        sub_label.setObjectName("folderCardSubtitle")
        sub_label.setWordWrap(True)
        f2 = QFont()
        f2.setPointSize(11)
        sub_label.setFont(f2)
        self.subtitle_label = sub_label
        layout.addWidget(sub_label)

        layout.addStretch()

        hint = QLabel("点击打开文件夹")
        hint.setObjectName("folderCardHint")
        f3 = QFont()
        f3.setPointSize(10)
        hint.setFont(f3)
        layout.addWidget(hint)

    def set_subtitle(self, text: str):
        self.subtitle_label.setText(text)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class DropFolderCard(FolderCard):
    """可接受从 Windows 资源管理器拖入文件的文件夹卡片。

    目的：让用户像在 Windows 里管理文件一样，直接把文件拖到对应目录的卡片上，
    不需要打开资源管理器一层层找目录再粘贴。

    拖入模式：
    - 普通拖入（默认）→ 复制文件（安全，原文件还在，拖错了不会丢）
    - 按住 Shift 拖入  → 移动文件（适合整理文件，把文件从 A 挪到 B）

    filter_images=True  → 仅接受图片/视频扩展名（输入输出卡片用）
    filter_images=False → 接受所有扩展名（快捷浏览的模型/工作流等卡片用）
    """

    files_dropped = Signal(list)  # list of (src_path, dst_path, ok, error_msg)

    def __init__(self, title: str, subtitle: str, accent_color: str,
                 target_dir_getter, parent=None, filter_images: bool = True):
        super().__init__(title, subtitle, accent_color, parent)
        self._target_dir_getter = target_dir_getter  # callable -> str（目标目录）
        self._filter_images = bool(filter_images)
        self.setAcceptDrops(True)

    def _target_dir(self) -> str:
        try:
            return (self._target_dir_getter() or "").strip()
        except Exception:
            return ""

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md is None or not md.hasUrls():
            return super().dragEnterEvent(event)
        urls = md.urls()
        if any(u.isLocalFile() for u in urls):
            # 检测是否按住了 Shift（移动模式）
            is_move = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
            if is_move:
                # 移动模式：橙色虚线框
                self.setStyleSheet(
                    "QFrame#folderCard { border: 2px dashed #fab387; border-radius: 14px; }"
                )
            else:
                # 复制模式（默认）：紫色虚线框
                self.setStyleSheet(
                    "QFrame#folderCard { border: 2px dashed #8839ef; border-radius: 14px; }"
                )
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self.setStyleSheet("")
        super().dragLeaveEvent(event)

    @staticmethod
    def _unique_path(dst_dir: str, filename: str) -> str:
        # 如果目标目录已存在同名文件，自动加 (1) (2) 后缀，避免覆盖
        base, ext = os.path.splitext(filename)
        i = 1
        candidate = os.path.join(dst_dir, filename)
        while os.path.exists(candidate):
            candidate = os.path.join(dst_dir, f"{base}({i}){ext}")
            i += 1
        return candidate

    def dropEvent(self, event):
        self.setStyleSheet("")
        md = event.mimeData()
        if md is None or not md.hasUrls():
            return super().dropEvent(event)
        target = self._target_dir()
        if not target:
            QMessageBox.warning(
                self,
                "未设置目标目录",
                "这个卡片对应的目录还没设置（输出目录为空）。\n请先在下面的「输出目录设置」里选择路径。",
            )
            return
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "无法创建目录", f"{target}\n\n{e}")
            return

        # 拖入瞬间检测 Shift 键：按住 = 移动，没按 = 复制
        is_move = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        action_word = "移动" if is_move else "复制"

        results = []
        for url in md.urls():
            if not url.isLocalFile():
                continue
            src = url.toLocalFile()
            if not os.path.isfile(src):
                continue
            ext = os.path.splitext(src)[1].lower()
            if self._filter_images and ext not in IMAGE_EXTS:
                results.append((src, None, False, "不是图片或视频文件，已跳过"))
                continue
            dst = self._unique_path(target, os.path.basename(src))
            try:
                if is_move:
                    # 移动模式：原位置文件不保留，直接挪走
                    shutil.move(src, dst)
                else:
                    # 复制模式（默认）：原位置文件保留一份，拖错了不会丢
                    shutil.copy2(src, dst)
                results.append((src, dst, True, ""))
            except Exception as e:
                results.append((src, None, False, str(e)))

        ok_n = sum(1 for _, _, ok, _ in results if ok)
        fail_n = len(results) - ok_n
        self.files_dropped.emit(results)
        if not results:
            if self._filter_images:
                QMessageBox.information(self, "未处理", "拖入的文件中没有可识别的图片或视频。")
            else:
                QMessageBox.information(self, "未处理", "拖入的内容中没有可识别的文件。")
            return
        # 根据操作模式显示不同的提示文字
        if is_move:
            msg = f"完成！\n成功移动 {ok_n} 个文件到目录：\n{target}\n失败 {fail_n} 个。\n\n（文件已从原位置移走）"
        else:
            msg = f"完成！\n成功复制 {ok_n} 个文件到目录：\n{target}\n失败 {fail_n} 个。\n\n（原位置的文件都还在，不用担心弄丢）\n\n提示：按住 Shift 拖入 = 移动文件"
        if fail_n > 0:
            errs = "\n".join(f" - {os.path.basename(s)}: {m}" for s, _, ok, m in results if not ok)
            msg += "\n\n失败详情：\n" + errs
        QMessageBox.information(self, f"已{action_word}文件", msg)
        try:
            os.startfile(target)
        except Exception:
            pass
        event.acceptProposedAction()


class LauncherCard(QFrame):
    """ComfyUI 启动器卡片：毛玻璃质感 + 发光状态灯 + 独特视觉设计。

    和普通文件夹卡片（FolderCard）的区别：
    - 独立 objectName「launcherCard」，不复用 folderCard 样式
    - 深色主题：白色毛玻璃渐变底 + 白色高光边框
    - 浅色主题：黑色毛玻璃渐变底 + 深色阴影边框
    - 没有顶部彩色横条，改用左上角「发光状态指示灯」
    - 运行中时状态灯脉冲闪烁（绿灯亮→暗→亮）
    - 外阴影让卡片浮起来，立体感更强
    - 更大的标题字体和更精致的排版
    """

    status_message = Signal(str)

    # 4 种状态的视觉参数：(灯色, 状态文字, 提示文字)
    STATE_STYLES = {
        "stopped": ("#585b70", "已停止", "左键启动 · 右键更多"),
        "starting": ("#f9e2af", "正在启动...", "请稍候"),
        "running": ("#a6e3a1", "运行中", "左键停止 · 右键更多"),
        "stopping": ("#f38ba8", "正在停止...", "请稍候"),
    }

    def __init__(self, launcher: ComfyLauncher, parent=None):
        super().__init__(parent)
        # 独立 objectName，让 QSS 能单独控制启动器卡片样式
        self.setObjectName("launcherCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(130)
        self._launcher = launcher
        self._log_dialog: LauncherLogDialog | None = None
        self._pulse_phase = False  # 脉冲动画的当前相位（亮/暗）

        # 外阴影效果：让卡片浮起来，模拟毛玻璃的立体质感
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setColor(QColor(0, 0, 0, 70))
        shadow.setOffset(0, 4)
        self.setGraphicsEffect(shadow)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(6)

        # 第一行：发光状态灯 + 大标题
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        # 状态指示灯（圆形发光点，运行中时脉冲闪烁）
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(12, 12)
        self.status_dot.setAlignment(Qt.AlignCenter)
        top_row.addWidget(self.status_dot)

        # 标题用渐变彩色文字（紫→蓝→青），和普通卡片单一色标题形成差异
        title_label = GradientTextLabel("ComfyUI 启动器")
        title_label.setObjectName("launcherCardTitle")
        title_label.setWordWrap(True)
        tf = QFont("Microsoft YaHei UI", 15)
        tf.setBold(True)
        title_label.setFont(tf)
        top_row.addWidget(title_label)
        top_row.addStretch()
        layout.addLayout(top_row)

        # 第二行：状态文字（带状态色）
        self.subtitle_label = QLabel("已停止")
        self.subtitle_label.setObjectName("launcherCardSubtitle")
        self.subtitle_label.setWordWrap(True)
        sf = QFont("Microsoft YaHei UI", 11)
        sf.setBold(True)
        self.subtitle_label.setFont(sf)
        layout.addWidget(self.subtitle_label)

        layout.addStretch()

        # 底部：操作提示
        self.hint_label = QLabel("左键启动 · 右键更多")
        self.hint_label.setObjectName("launcherCardHint")
        hf = QFont("Microsoft YaHei UI", 10)
        self.hint_label.setFont(hf)
        layout.addWidget(self.hint_label)

        # 脉冲定时器：运行中时让状态灯闪烁（必须在 _update_appearance 之前创建）
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(700)
        self._pulse_timer.timeout.connect(self._pulse_tick)

        self._launcher.state_changed.connect(self._on_state_changed)
        self._launcher.log_output.connect(self._on_log_output)
        self._update_appearance(self._launcher.state)

    def _update_appearance(self, state: str):
        # 根据启动器状态更新灯色、状态文字、提示文字
        color, title, hint = self.STATE_STYLES.get(state, self.STATE_STYLES["stopped"])
        self._set_dot_style(color, bright=False)
        self.subtitle_label.setText(title)
        self.subtitle_label.setStyleSheet(f"color: {color};")
        self.hint_label.setText(hint)
        # 运行中才启动脉冲，其他状态停止
        if state == "running":
            self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
            self._pulse_phase = False

    def _set_dot_style(self, color: str, bright: bool):
        # 状态灯样式：圆形 + 边框，bright=True 时加发光光晕
        if bright:
            self.status_dot.setStyleSheet(
                f"background-color: {color}; border-radius: 6px; "
                f"border: 2px solid {color};"
            )
        else:
            self.status_dot.setStyleSheet(
                f"background-color: {color}; border-radius: 6px; "
                f"border: 2px solid rgba(255,255,255,0.3);"
            )

    def _pulse_tick(self):
        # 脉冲效果：在亮/暗之间切换，让用户一眼看到「正在运行」
        self._pulse_phase = not self._pulse_phase
        color, _, _ = self.STATE_STYLES.get(self._launcher.state, self.STATE_STYLES["running"])
        self._set_dot_style(color, bright=self._pulse_phase)

    def _on_state_changed(self, state: str):
        self._update_appearance(state)
        _, title, _ = self.STATE_STYLES.get(state, self.STATE_STYLES["stopped"])
        self.status_message.emit(f"ComfyUI: {title}")

    def _on_log_output(self, text: str, level: str):
        if self._log_dialog and self._log_dialog.isVisible():
            self._log_dialog.append_log(text, level)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._toggle()
        elif event.button() == Qt.RightButton:
            self._show_context_menu()
        super().mousePressEvent(event)

    def _toggle(self):
        if self._launcher.is_running or self._launcher.state == "starting":
            self._launcher.stop()
        else:
            success, msg = self._launcher.launch()
            if not success:
                self.status_message.emit(msg)

    def _show_context_menu(self):
        menu = QMenu(self)
        menu.addAction("查看启动日志", self._show_log_dialog)
        menu.addAction("启动参数设置", self._show_param_dialog)
        menu.addSeparator()
        if self._launcher.is_running:
            menu.addAction("打开浏览器", self._open_browser)
        menu.addAction("清空日志", self._clear_log)
        menu.exec(QCursor.pos())

    def _show_log_dialog(self):
        if self._log_dialog is None:
            self._log_dialog = LauncherLogDialog(self._launcher, self)
        self._log_dialog.show()
        self._log_dialog.raise_()
        self._log_dialog.activateWindow()

    def _show_param_dialog(self):
        dialog = LauncherParamDialog(self._launcher, self)
        dialog.exec()

    def _open_browser(self):
        try:
            webbrowser.open(self._launcher.server_url)
        except Exception:
            pass

    def _clear_log(self):
        if self._log_dialog:
            self._log_dialog.clear_log()
        self.status_message.emit("日志已清空")


class LauncherLogDialog(QDialog):
    """启动日志查看对话框。"""

    def __init__(self, launcher: ComfyLauncher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self.setWindowTitle("ComfyUI 启动日志")
        self.setMinimumSize(720, 500)
        self._init_ui()
        self._launcher.log_output.connect(self.append_log)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("启动日志")
        f = QFont()
        f.setPointSize(16)
        f.setBold(True)
        title.setFont(f)
        layout.addWidget(title)

        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(5000)
        self._log_view.setStyleSheet(
            "QPlainTextEdit { "
            "  font-family: 'Consolas', 'Courier New', monospace; "
            "  font-size: 12px; "
            "  background-color: #1e1e2e; "
            "  color: #cdd6f4; "
            "  border: 1px solid #313244; "
            "  border-radius: 8px; "
            "  padding: 12px; "
            "}"
        )
        layout.addWidget(self._log_view, 1)

        btn_row = QHBoxLayout()
        btn_clear = QPushButton("清空日志")
        btn_clear.clicked.connect(self.clear_log)
        btn_row.addWidget(btn_clear)
        btn_row.addStretch()
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.close)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

    def append_log(self, text: str, level: str = "info"):
        color_map = {"info": "#cdd6f4", "warn": "#f9e2af", "error": "#f38ba8"}
        color = color_map.get(level, "#cdd6f4")
        safe = text.replace("<", "&lt;").replace(">", "&gt;")
        self._log_view.appendHtml(f'<span style="color:{color};">{safe}</span>')
        self._log_view.moveCursor(QTextCursor.End)

    def clear_log(self):
        self._log_view.clear()


class LauncherParamDialog(QDialog):
    """启动参数设置对话框。"""

    def __init__(self, launcher: ComfyLauncher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self.setWindowTitle("ComfyUI 启动参数")
        self.setMinimumWidth(520)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("启动参数")
        f = QFont()
        f.setPointSize(16)
        f.setBold(True)
        title.setFont(f)
        layout.addWidget(title)

        hint = QLabel(
            "一般不用改。如果显存不够可以加 --lowvram，\n"
            "想让局域网其他设备访问（手机/平板）把监听地址改成 0.0.0.0。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #7f849c;")
        f_hint = QFont()
        f_hint.setPointSize(11)
        hint.setFont(f_hint)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(14)

        self._port_spin = QSpinBox()
        self._port_spin.setRange(1024, 65535)
        self._port_spin.setValue(8188)
        self._port_spin.setMinimumHeight(36)
        form.addRow("端口号", self._port_spin)

        self._host_edit = QLineEdit("127.0.0.1")
        self._host_edit.setMinimumHeight(36)
        self._host_edit.setToolTip(
            "默认 127.0.0.1 只允许本机访问。\n"
            "改成 0.0.0.0 可以让局域网其他设备访问。"
        )
        form.addRow("监听地址", self._host_edit)

        self._extra_args_edit = QLineEdit()
        self._extra_args_edit.setPlaceholderText("例如：--lowvram --preview-method auto")
        self._extra_args_edit.setMinimumHeight(36)
        self._extra_args_edit.setToolTip(
            "额外启动参数，用空格分隔。\n"
            "常用：--lowvram / --highvram / --preview-method auto"
        )
        form.addRow("额外参数", self._extra_args_edit)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        btn_ok = QPushButton("保存")
        btn_ok.setObjectName("successBtn")
        btn_ok.clicked.connect(self._save)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def _save(self):
        self._launcher.set_port(self._port_spin.value())
        self._launcher.set_host(self._host_edit.text())
        extra = self._extra_args_edit.text().strip()
        self._launcher.set_extra_args(extra.split() if extra else [])
        self.accept()


class FileManagerPage(QWidget):
    file_selected = Signal(str)
    status_message = Signal(str)
    config_changed = Signal()

    def __init__(self, path_manager: PathManager, launcher: ComfyLauncher = None, parent=None):
        super().__init__(parent)
        self.pm = path_manager
        self.launcher = launcher
        # 弹幕提示相关属性
        self._toast_hint_text = ""       # 弹幕文字（由 _build_section 设置）
        self._toast_label = None         # 弹幕 QLabel（懒创建）
        self._toast_opacity = None       # 弹幕透明度效果（用于淡出动画）
        self._toast_shown = False        # 是否已经显示过（只显示一次，不重复弹）
        self._toast_timer = QTimer(self) # 停留时间到了触发淡出的定时器
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._fade_out_toast)
        self._fade_anim = None           # 淡出动画引用（防止被GC回收）
        self._init_ui()
        self._load_output_config()

    def showEvent(self, event):
        """页面显示时弹出一个弹幕提示（仅第一次），停留5秒后自动淡出消失。"""
        super().showEvent(event)
        # 只在第一次显示时弹出，切换 Tab 回来不再弹
        if self._toast_hint_text and not self._toast_shown:
            self._toast_shown = True
            # 延迟200毫秒再弹，确保布局已完成、宽度准确
            QTimer.singleShot(200, lambda: self._show_toast(self._toast_hint_text))

    def _show_toast(self, text: str):
        """显示弹幕式提示：浮在分割线下方居中，5秒后自动淡出。"""
        if self._toast_label is None:
            # 第一次调用时创建弹幕 QLabel（浮在页面上方，不加入任何布局）
            self._toast_label = QLabel(self)
            self._toast_label.setObjectName("sectionHint")
            hf = QFont("Microsoft YaHei UI", 10)
            hf.setBold(True)
            self._toast_label.setFont(hf)
            self._toast_label.setAlignment(Qt.AlignCenter)
            self._toast_label.setContentsMargins(16, 8, 16, 8)
            # 透明度效果（用于淡出动画）
            self._toast_opacity = QGraphicsOpacityEffect(self._toast_label)
            self._toast_label.setGraphicsEffect(self._toast_opacity)

        self._toast_label.setText(text)
        self._toast_label.adjustSize()
        # 放在分割线下方居中（标题+间距+分割线大约在 y=80 左右，放到 y=95）
        x = (self.width() - self._toast_label.width()) // 2
        self._toast_label.move(max(x, 32), 95)
        self._toast_label.raise_()
        self._toast_label.show()
        self._toast_opacity.setOpacity(1.0)
        # 5秒后开始淡出
        self._toast_timer.start(5000)

    def _fade_out_toast(self):
        """5秒到了，用600毫秒淡出动画把弹幕消失掉。"""
        if self._toast_label is None or not self._toast_label.isVisible():
            return
        self._fade_anim = QPropertyAnimation(self._toast_opacity, b"opacity", self)
        self._fade_anim.setDuration(600)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._toast_label.hide)
        self._fade_anim.start()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(32, 24, 32, 24)
        root_layout.setSpacing(20)

        header = QVBoxLayout()
        header.setSpacing(6)

        title = QLabel("快捷浏览")
        title.setObjectName("pageTitle")
        f = QFont()
        f.setPointSize(24)
        f.setBold(True)
        title.setFont(f)
        header.addWidget(title)

        root_layout.addLayout(header)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setObjectName("sectionDivider")
        line.setFixedHeight(1)
        root_layout.addWidget(line)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        scroll.setWidget(container)

        content_layout = QVBoxLayout(container)
        content_layout.setContentsMargins(0, 8, 8, 16)
        content_layout.setSpacing(28)

        # 目的：让用户像用 Windows 资源管理器一样，一键打开 ComfyUI 常用文件夹。
        # 把人们最常用的 ComfyUI 文件夹（大模型/LoRA/VAE/工作流等）直接铺在这里，
        # 点一下就打开对应目录，不用每次都去资源管理器里一层层翻。
        # 拖入文件到卡片 = 复制到该目录；按住 Shift 拖入 = 移动到该目录。
        content_layout.addWidget(self._build_section(
            "快速浏览",
            "核心模型、工作流与常用目录",
            [
                ("checkpoints", "大模型", "Checkpoint 模型（.ckpt、.safetensors）", "#f38ba8"),
                ("text_encoders", "文本编码器", "CLIP 模型，用于文本语义编码", "#fab387"),
                ("vae", "VAE 模型", "变分自编码器，负责图像重建", "#a6e3a1"),
                ("upscale_models", "放大模型", "图像超分辨率放大模型", "#94e2d5"),
                ("loras", "LoRA 文件", "LoRA 微调模型，用于风格或特征注入", "#89b4fa"),
                ("controlnet", "ControlNet", "条件控制网络模型", "#b4befe"),
                ("diffusion_models", "UNet / Diffusion", "扩散模型主干网络（models/unet）", "#cba6f7"),
                ("workflows", "工作流文件", "JSON 工作流（user/default/workflows）", "#f9e2af"),
            ],
            hint_text="拖入 = 复制    Shift + 拖入 = 移动"
        ))

        # ---- 快速浏览 / 输入输出 明显分界线 ----
        io_divider = QFrame()
        io_divider.setFrameShape(QFrame.HLine)
        io_divider.setFixedHeight(3)
        io_divider.setStyleSheet(
            "QFrame { background-color: #5c6072; border-radius: 2px; }"
        )
        content_layout.addSpacing(6)
        content_layout.addWidget(io_divider)
        content_layout.addSpacing(6)

        # ---- 输入输出区块（3 张可拖放卡片：输入 / 默认输出 / 新输出）----
        io_wrapper = QWidget()
        io_layout = QVBoxLayout(io_wrapper)
        io_layout.setContentsMargins(0, 0, 0, 0)
        io_layout.setSpacing(18)

        io_layout.addWidget(self._build_io_section())
        io_layout.addWidget(self._create_output_redirect_group())
        content_layout.addWidget(io_wrapper)

        content_layout.addStretch()

        root_layout.addWidget(scroll, 1)

    @staticmethod
    def _wrap_layout(lay) -> QWidget:
        w = QWidget()
        w.setLayout(lay)
        return w

    def _input_dir(self) -> str:
        if not self.pm.base_path:
            return ""
        return os.path.join(self.pm.base_path, "input")

    def _output_default_dir(self) -> str:
        if not self.pm.base_path:
            return ""
        return os.path.join(self.pm.base_path, "output")

    def _output_current_dir(self) -> str:
        default = self._output_default_dir()
        redirect = (self.pm.get_output_directory() or "").strip() if self.pm else ""
        if redirect:
            return redirect
        return default

    def _output_redirect_dir(self) -> str:
        default = self._output_default_dir()
        redirect = (self.pm.get_output_directory() or "").strip() if self.pm else ""
        if not redirect or not default:
            return ""
        try:
            if os.path.normcase(os.path.normpath(redirect)) == os.path.normcase(os.path.normpath(default)):
                return ""
        except Exception:
            pass
        return redirect

    def _build_io_section(self) -> QWidget:
        """构建输入输出区块：3 列网格，3 张可拖放卡片（输入 / 默认输出 / 新输出）。"""
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title = QLabel("输入输出")
        title.setObjectName("sectionTitle")
        f = QFont()
        f.setPointSize(16)
        f.setBold(True)
        title.setFont(f)
        header_row.addWidget(title)

        desc = QLabel("工作流处理的输入图像与生成结果，点击卡片打开文件夹，也可以从资源管理器拖文件进来直接移动到目录。")
        desc.setObjectName("sectionDesc")
        desc.setWordWrap(True)
        f2 = QFont()
        f2.setPointSize(11)
        desc.setFont(f2)
        header_row.addWidget(desc, 1)

        layout.addLayout(header_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        for col in range(3):
            grid.setColumnStretch(col, 1)
            grid.setColumnMinimumWidth(col, 220)

        # --- 第 1 张：输入目录 ---
        input_card = DropFolderCard(
            "输入目录",
            "加载到工作流中的源图像与素材",
            "#74c7ec",
            lambda: self._input_dir(),
        )
        input_card.clicked.connect(lambda: self._open_abs_path(self._input_dir(), "输入目录"))
        self.io_input_card = input_card
        grid.addWidget(input_card, 0, 0)

        # --- 第 2 张：默认输出目录 ---
        out_default_card = DropFolderCard(
            "默认输出目录",
            "ComfyUI 自带的 output 文件夹",
            "#eba0ac",
            lambda: self._output_default_dir(),
        )
        out_default_card.clicked.connect(lambda: self._open_abs_path(self._output_default_dir(), "默认输出目录"))
        self.io_default_out_card = out_default_card
        grid.addWidget(out_default_card, 0, 1)

        # --- 第 3 张：新输出目录（重定向）紫色 ---
        redirect = self._output_redirect_dir()
        new_sub = ("你设置的重定向输出目录（ComfyUI 新生成的图片、视频会写在这里）"
                   if redirect else
                   "你还没设置新输出目录（与默认目录一致，在下方设置后生效）")
        new_card = DropFolderCard(
            "新输出目录",
            new_sub,
            "#8839ef",
            lambda: self._output_current_dir(),
        )
        new_card.accent_bar.setStyleSheet(
            "background-color: #8839ef; height: 4px; border-radius: 2px;"
        )
        new_card.clicked.connect(lambda: self._open_abs_path(self._output_current_dir(), "新输出目录"))
        self.io_new_out_card = new_card
        grid.addWidget(new_card, 0, 2)

        layout.addLayout(grid)
        return section

    def _refresh_output_cards_subtitle(self):
        if not hasattr(self, 'io_new_out_card') or self.io_new_out_card is None:
            return
        redirect = self._output_redirect_dir()
        sub = ("你设置的重定向输出目录（ComfyUI 新生成的图片、视频会写在这里）"
               if redirect else
               "你还没设置新输出目录（与默认目录一致，在下方设置后生效）")
        self.io_new_out_card.set_subtitle(sub)

    def _create_output_redirect_group(self) -> QGroupBox:
        group = QGroupBox("输出目录设置")
        form = QFormLayout(group)
        form.setSpacing(12)
        form.setContentsMargins(22, 20, 22, 20)

        hint = QLabel(
            "将输出目录重定向到其他磁盘或文件夹，可避免系统盘占用过多空间。\n"
            "改完之后，上面「新输出目录（重定向）」卡片会同步显示新路径。"
        )
        hint.setWordWrap(True)
        hint.setObjectName("sectionDesc")
        f = QFont()
        f.setPointSize(11)
        hint.setFont(f)
        form.addRow(hint)

        path_row = QHBoxLayout()
        path_row.setSpacing(10)
        self.output_path_edit = QLineEdit()
        self.output_path_edit.setPlaceholderText("选择或输入输出目录路径...")
        self.output_path_edit.setMinimumHeight(40)
        f2 = QFont()
        f2.setPointSize(12)
        self.output_path_edit.setFont(f2)
        path_row.addWidget(self.output_path_edit, 1)

        btn_browse = QPushButton("浏览")
        btn_browse.setObjectName("secondaryBtn")
        btn_browse.setMinimumHeight(40)
        btn_browse.setCursor(Qt.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_output_dir)
        path_row.addWidget(btn_browse)

        form.addRow("输出路径", self._wrap_layout(path_row))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        btn_apply = QPushButton("应用")
        btn_apply.setObjectName("successBtn")
        btn_apply.setMinimumHeight(40)
        btn_apply.setMinimumWidth(120)
        btn_apply.setCursor(Qt.PointingHandCursor)
        btn_apply.clicked.connect(self._apply_output_dir)
        btn_row.addWidget(btn_apply)

        btn_reset = QPushButton("重置为默认")
        btn_reset.setObjectName("secondaryBtn")
        btn_reset.setMinimumHeight(40)
        btn_reset.setCursor(Qt.PointingHandCursor)
        btn_reset.clicked.connect(self._reset_output_dir)
        btn_row.addWidget(btn_reset)

        btn_row.addStretch()
        form.addRow(self._wrap_layout(btn_row))

        self.output_status_label = QLabel("")
        self.output_status_label.setObjectName("sectionDesc")
        self.output_status_label.setWordWrap(True)
        form.addRow(self.output_status_label)

        return group

    # ---------- 输出目录重定向逻辑 ----------
    def _load_output_config(self):
        current = self.pm.get_output_directory()
        self.output_path_edit.setText(current)
        self._update_status(current)
        self._refresh_output_cards_subtitle()

    def _update_status(self, current: str):
        default = os.path.join(self.pm.base_path, "output") if self.pm.base_path else ""
        if not current:
            self.output_status_label.setText("")
            return
        try:
            same_path = (
                default and os.path.normcase(os.path.normpath(current))
                == os.path.normcase(os.path.normpath(default))
            )
        except Exception:
            same_path = False
        if same_path or not default:
            self.output_status_label.setText("当前使用默认输出目录。")
        else:
            self.output_status_label.setText("当前已重定向到：" + current)

    def _browse_output_dir(self):
        start_dir = self.output_path_edit.text().strip()
        if not start_dir or not os.path.isdir(start_dir):
            start_dir = self.pm.base_path or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", start_dir)
        if path:
            self.output_path_edit.setText(path)

    def _apply_output_dir(self):
        target = self.output_path_edit.text().strip()
        if not target:
            QMessageBox.warning(self, "提示", "请先输入或选择目标目录。")
            return
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "无法创建目录", f"{target}\n\n{e}")
            return
        ok = self.pm.set_output_directory(target)
        if ok:
            self._update_status(target)
            self._refresh_output_cards_subtitle()
            self.config_changed.emit()
            self.status_message.emit("输出目录已设置为：" + target)
            QMessageBox.information(
                self, "成功",
                "输出目录已成功设置为：\n" + target + "\n\n新生成的图片和视频将保存到该位置。"
            )
        else:
            QMessageBox.warning(
                self, "保存失败",
                "已尝试写入 extra_model_paths.yaml，但未能写入文件。\n请检查文件权限。"
            )

    def _reset_output_dir(self):
        if not self.pm.base_path:
            QMessageBox.warning(self, "提示", "请先在 [关于] 页面配置 ComfyUI 根目录路径。")
            return
        default = os.path.join(self.pm.base_path, "output")
        self.output_path_edit.setText(default)
        ok = self.pm.remove_output_directory_override()
        if ok:
            self._update_status(default)
            self._refresh_output_cards_subtitle()
            self.config_changed.emit()
            self.status_message.emit("已恢复默认输出目录。")
            QMessageBox.information(
                self, "已重置",
                "输出目录已恢复为默认位置：\n" + default
            )
        else:
            QMessageBox.warning(
                self, "重置失败",
                "已尝试清除配置，但写入文件时出现错误。\n请检查文件权限。"
            )

    def _build_section(self, section_title: str, section_desc: str, items: list,
                       hint_text: str = "") -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title = QLabel(section_title)
        title.setObjectName("sectionTitle")
        f = QFont()
        f.setPointSize(16)
        f.setBold(True)
        title.setFont(f)
        header_row.addWidget(title)

        desc = QLabel(section_desc)
        desc.setObjectName("sectionDesc")
        desc.setWordWrap(True)
        f2 = QFont()
        f2.setPointSize(11)
        desc.setFont(f2)
        header_row.addWidget(desc, 1)

        # 可选的弹幕提示文字：存起来，页面显示时以弹幕形式出现3秒后淡出
        if hint_text:
            self._toast_hint_text = hint_text

        layout.addLayout(header_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        # 三列等宽，防止某列过窄导致文字被挤压
        for col in range(3):
            grid.setColumnStretch(col, 1)
            grid.setColumnMinimumWidth(col, 220)

        for idx, (folder_key, name, subtitle, color) in enumerate(items):
            # 快捷浏览卡片全部升级为可拖放：不限制扩展名，用户拖什么文件就移动什么
            card = DropFolderCard(
                name,
                subtitle,
                color,
                lambda k=folder_key: self._section_card_dir(k),
                filter_images=False,
            )
            card.clicked.connect(lambda k=folder_key, n=name: self._open_folder(k, n))
            grid.addWidget(card, idx // 3, idx % 3)

        # 第 9 个位置放启动器卡片（左键启动/停止，右键查看日志/参数）
        if self.launcher:
            launcher_card = LauncherCard(self.launcher)
            launcher_card.status_message.connect(self.status_message.emit)
            grid.addWidget(launcher_card, len(items) // 3, len(items) % 3)

        layout.addLayout(grid)
        return section

    def _open_abs_path(self, path: str, display_name: str):
        if not path:
            QMessageBox.warning(
                self, "未设置路径",
                f"{display_name} 对应的目录路径为空，请先在下面的「输出目录设置」中配置。",
            )
            return
        if not os.path.isdir(path):
            try:
                os.makedirs(path, exist_ok=True)
            except Exception as e:
                QMessageBox.information(
                    self, "提示",
                    f"{display_name} 目录不存在且无法创建：\n{path}\n\n错误：{e}"
                )
                return
        try:
            os.startfile(path)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"{path}\n\n{e}")
            return
        self.status_message.emit(f"已打开 {display_name}: {path}")

    def _section_card_dir(self, folder_key: str) -> str:
        """给快捷浏览区域卡片用的目标目录 getter：取 pm.get_folders_for_type 最后一个（主目录）。"""
        try:
            if folder_key == "output":
                return self._output_current_dir() or ""
            if not self.pm.base_path:
                return ""
            folders = self.pm.get_folders_for_type(folder_key) or []
            if not folders:
                # 兜底：拼接 base_path + models/<folder_key>，确保就算没配置也有目标路径
                base = (self.pm.base_path or "").rstrip("\\/")
                if folder_key == "workflows":
                    return os.path.join(base, "user", "default", "workflows") if base else ""
                if folder_key == "diffusion_models":
                    return os.path.join(base, "models", "unet") if base else ""
                return os.path.join(base, "models", folder_key) if base else ""
            return folders[-1] or ""
        except Exception:
            return ""

    def _open_folder(self, folder_key: str, display_name: str):
        if not self.pm.base_path and folder_key not in ("output",):
            QMessageBox.warning(self, "提示", "请先在 [关于] 页面配置 ComfyUI 根目录路径。")
            return

        if folder_key == "output":
            self._open_abs_path(self._output_current_dir(), display_name)
            return

        folders = self.pm.get_folders_for_type(folder_key)
        if not folders:
            QMessageBox.information(self, "提示", f"{display_name} 目录不存在或尚未创建。")
            return
        opened_primary = folders[-1]
        if os.path.isdir(opened_primary):
            try:
                os.startfile(opened_primary)
                self.status_message.emit(f"已打开 {display_name}: {opened_primary}")
            except Exception as e:
                QMessageBox.warning(self, "打开失败", f"{opened_primary}\n\n{e}")

    def refresh_config(self):
        try:
            self._load_output_config()
            self._refresh_output_cards_subtitle()
        except Exception:
            pass
