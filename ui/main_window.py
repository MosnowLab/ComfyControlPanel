import os
import sys
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QFontDatabase, QLinearGradient
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QStackedWidget, QStatusBar, QFrame, QSizePolicy,
    QMessageBox,
)

from core.path_manager import PathManager
from core.plugin_manager import PluginManager
from core.config_manager import ConfigManager
from core.comfy_launcher import ComfyLauncher
from ui.file_manager_page import FileManagerPage
from ui.image_tools_page import ImageToolsPage
from ui.plugin_manager_page import PluginManagerPage
from ui.about_page import AboutPage


class MainWindow(QMainWindow):
    def __init__(self, config_path: str, icon_path: str = ""):
        super().__init__()
        self.config_path = config_path
        self._icon_path = icon_path
        self._post_init_done = False
        # True 表示"用户上次是最大化关窗"，这个状态必须等 show()/winId() 创建出来
        # 之后才去 setWindowState，否则 DWM 会把最大化态的"客户区向上偏移 7-8px"
        # 应用在原生窗口未创建时，结果就是标题栏 top=-7 在屏幕外看不见
        self._pending_maximize = False

        # 轻量构造：先快速搭框架 + 立刻 show；真正重的放 show() 之后再做
        self.cm = ConfigManager(config_path)
        self._current_theme = self.cm.get("theme", "dark")
        self._init_ui()
        self._init_pages_skeleton()
        self._restore_geometry()

    def post_show_initialize(self):
        """在 window.show() + processEvents 之后调用，保证用户第一时间看到窗口和标题栏。"""
        if self._post_init_done:
            return
        self._post_init_done = True

        # 必须先确保有原生窗口句柄（winId() 会创建），
        # 然后才能安全地应用"最大化"状态 — DWM 需要有 HWND 才能正确偏移客户区。
        try:
            _ = int(self.winId())
        except Exception:
            pass
        if getattr(self, '_pending_maximize', False):
            self._pending_maximize = False
            # 用 QTimer.singleShot(0, ...) 把最大化切换延迟到下一轮事件循环，
            # 确保之前的 show()/激活 API (SetForegroundWindow 等) 已经被 DWM 处理完，
            # 再套上 Maximized 就不会出现"客户区顶到屏幕外、标题栏 top=-7"的 bug
            QTimer.singleShot(0, self._apply_pending_maximize)

        # ===== 启动时核心：如果 comfyui_base_path 没配置，立刻自动探测 + 友好引导 =====
        # 1. 先读配置里存的用户路径
        saved_path = (self.cm.get("comfyui_base_path", "") or "").strip()
        detected = self._resolve_or_guide_comfyui_path(saved_path)
        # 如果用户取消了引导框（返回 None），仍然先按空路径把程序框架启起来，用户可以去关于页再设置
        if detected is None:
            detected = ""
        self.cm.set("comfyui_base_path", detected)  # 保存用户的选择

        self.pm = PathManager(self.config_path)
        self.pm.base_path = detected
        if self.pm.base_path:
            self.pm._load_extra_paths()

        self.plugin_mgr = PluginManager(self.pm.base_path or "")
        # 插件扫描很重，不要阻塞窗口显示，留到进入 plugins 页时按需扫描

        self._wire_pages_heavy()   # 给已创建的页面注入 pm/plugin_mgr 等重依赖
        self._apply_styles()
        self._update_theme_button()
        self._update_header_style()
        self._update_path_hint()
        self._update_status()

    @staticmethod
    def _looks_like_comfy_root(path: str) -> bool:
        """给一个目录路径，判断它看起来是不是 ComfyUI 的根目录（必须能找到 main.py + models/）。"""
        if not path or not os.path.isdir(path):
            return False
        main_py = os.path.join(path, "main.py")
        models_dir = os.path.join(path, "models")
        return os.path.isfile(main_py) and os.path.isdir(models_dir)

    def _autodetect_comfyui_path(self) -> str:
        """小白友好：自动找 ComfyUI。优先级：
        1) EXE / 项目脚本所在目录的上一级（就是你的 ComfyUI_windows_portable 里的 ComfyUI/）
        2) EXE 同目录下就叫 ComfyUI/ 的文件夹
        3) 程序脚本目录（onefile 解压到 %TEMP%\\_MEIxxxx）里找同层的 ComfyUI（兼容 onefile 模式）
        """
        candidates = []
        script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        project_root = os.path.dirname(script_dir)
        candidates.append(os.path.join(project_root, "ComfyUI"))
        candidates.append(os.path.join(script_dir, "ComfyUI"))
        # onefile 解压目录也试一下它的上一级
        if getattr(sys, 'frozen', False):
            exe_dir = os.path.dirname(sys.executable)
            candidates.append(os.path.join(exe_dir, "ComfyUI"))
            candidates.append(exe_dir)
        for p in candidates:
            if self._looks_like_comfy_root(p):
                return p
        return ""

    def _resolve_or_guide_comfyui_path(self, saved_path: str) -> str | None:
        """先验证用户保存的路径对不对；不对或空 → 自动探测；探测不到 → 弹小白友好的对话框引导选目录。
        返回选定的 ComfyUI 根目录字符串；用户取消对话框返回 None。
        """
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        # 1) 用户保存过且目录有效 → 直接用
        if saved_path and self._looks_like_comfy_root(saved_path):
            return saved_path

        # 2) 保存的路径失效（比如用户挪了位置）→ 先自动探测
        auto = self._autodetect_comfyui_path()
        if auto:
            return auto

        # 3) 实在探测不到 → 图形化引导小白选目录
        if saved_path and not self._looks_like_comfy_root(saved_path):
            msg1 = ("我们之前记住的 ComfyUI 安装位置：\n\n"
                    f"  {saved_path}\n\n"
                    "已经找不到了，可能是你把文件夹移走或改名了。\n"
                    "请重新选择 ComfyUI 文件夹所在位置。\n\n"
                    "（文件夹里应该能看到 main.py 和 models 文件夹）")
            QMessageBox.warning(self, "ComfyUI 路径找不到了", msg1)
        else:
            msg2 = ("欢迎使用 ComfyUI 控制面板！\n\n"
                    "第一次启动还没有设置 ComfyUI 的安装位置，\n"
                    "请在接下来弹出的窗口里选择你电脑上 ComfyUI 所在的文件夹。\n\n"
                    "正确的文件夹里必须能看到两个东西：\n"
                    "  (1) main.py（启动 ComfyUI 的那个文件）\n"
                    "  (2) models（放模型的文件夹）\n\n"
                    "选完一次以后就永远不用再选啦，控制面板会永远记住这个位置。\n"
                    "（随时可以在「关于我」页面底部重新改）")
            QMessageBox.information(self, "请选择 ComfyUI 文件夹", msg2)

        # 打开图形化文件夹选择器，小白直接点选就行，不用手动敲路径
        while True:
            chosen = QFileDialog.getExistingDirectory(
                self, "请选择 ComfyUI 所在的文件夹（里面有 main.py 和 models 文件夹）",
                os.path.expanduser("~")
            )
            # 用户点取消 → 返回 None 让调用方自己兜底
            if not chosen:
                return None
            # 选对了 → 返回
            if self._looks_like_comfy_root(chosen):
                return chosen
            # 选错了 → 解释错在哪里并重试，小白友好不放弃
            retry = QMessageBox.question(
                self, "这不是正确的 ComfyUI 文件夹",
                "你选择的文件夹：\n\n"
                f"  {chosen}\n\n"
                "里面没找到 ComfyUI 的 main.py 和 models 文件夹。\n"
                "可能是你选的太浅（只选到了 ComfyUI_windows_portable/ 而不是里面的 ComfyUI/），\n"
                "也可能是选到了自定义插件目录。\n\n"
                "正确的选择应该是一个叫 ComfyUI 的文件夹，双击进去能看到 main.py。\n\n"
                "要重新选择吗？"
            )
            if retry != QMessageBox.Yes:
                return None

    def _apply_pending_maximize(self):
        from PySide6.QtCore import Qt as _Qt
        self.setWindowState(_Qt.WindowMaximized)
        self.raise_()
        self.activateWindow()

    def _restore_geometry(self):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtCore import Qt as _Qt

        primary = QGuiApplication.primaryScreen()
        if primary is None:
            return

        screen = primary.geometry()           # 整块屏（含任务栏）
        work = primary.availableGeometry()    # 工作区（不含任务栏）

        # 1) 优先恢复 windowState：用户上次最大化关闭 → 直接 showMaximized，标题栏不会丢
        saved_state = self.cm.get("window_state", 0)
        try:
            saved_state = int(saved_state.value) if hasattr(saved_state, 'value') else int(saved_state)
        except Exception:
            saved_state = 0
        flag_max = int(_Qt.WindowMaximized.value) if hasattr(_Qt.WindowMaximized, 'value') else int(_Qt.WindowMaximized)

        geom = self.cm.get("window_geometry")
        if not (geom and isinstance(geom, list) and len(geom) == 4):
            # 无 geometry 时直接退出，用默认 1280x820
            # 但如果保存了 Maximized 态，标记 pending（必须在 show 后应用）
            if saved_state & flag_max:
                self._pending_maximize = True
            return

        x, y, w, h = geom

        # 2) 约束宽高到屏幕内
        w = max(self.minimumWidth(), min(w, screen.width()))
        h = max(self.minimumHeight(), min(h, screen.height()))

        # 3) 关键！检测"假最大化 / Aero Snap Top 痕迹"：
        #    如果保存的 w ≈ work.width() 且 h ≈ work.height() → 用户上次大概率是最大化关的
        #    此时不要用 setGeometry 硬塞（DWM 会把它当成 Snap Top，标题栏顶到屏幕最上方消失），
        #    而是先 setWindowState(WindowMaximized) 进入真最大化，DWM 自动正确绘制标题栏
        near_full_width  = (w >= work.width()  - 80)   # 允许 80px 以内误差（边框/Aero 阴影）
        near_full_height = (h >= work.height() - 80)
        near_top          = (y <= work.top() + 20)       # y 在屏幕顶端 20px 内
        snap_top_like = near_full_width and near_full_height and near_top
        # 保存的 state 是 Maximized 也直接最大化
        should_maximize = bool(saved_state & flag_max) or snap_top_like

        if should_maximize:
            # 真最大化：DWM 会自动把窗口客户区放在工作区内，标题栏可见
            # 但 setWindowState 必须在原生窗口创建后（show()/winId() 后）调，
            # 否则 DWM 会把最大化客户区向上偏移 7-8px → 标题栏 top=-7 看不见
            # 所以这里先标记 pending，后面 post_show_initialize 里再真正应用
            self._pending_maximize = True
            return

        # 4) 普通态：把 x/y 约束在工作区内，保证标题栏 40px 一定可见
        x = max(work.left(), min(x, work.left() + work.width()  - w))
        y = max(work.top(),  min(y, work.top()  + work.height() - h))
        # 最终如果底部超出屏幕，向上推（双保险）
        if y + h > work.bottom():
            y = work.bottom() - h
        self.setGeometry(x, y, w, h)

    def _set_window_icon(self):
        if self._icon_path and os.path.isfile(self._icon_path):
            try:
                self.setWindowIcon(QIcon(self._icon_path))
            except Exception:
                pass

    def _init_ui(self):
        self.setWindowTitle("ComfyUI 控制面板")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 820)

        # 立刻设置窗口图标（不要等到 post_show_initialize → _apply_styles 再设）
        # DWM 合成非客户区（标题栏/X 按钮）时需要"窗口类有图标/有标题/有系统菜单"三个信号齐
        # 如果 show() 之后 icon 还是 null，DWM 可能把非客户区划成"未激活态灰框"
        self._set_window_icon()

        # 显式把所有标题栏元素的 flag 都加上，避免 Qt 默认 flags 漏了 WindowCloseButtonHint
        # （Qt6 里 QMainWindow 默认 flags 可能没有 WindowCloseButtonHint 这一位，
        # 虽然原生 WS_SYSMENU 存在会让 DWM 先画出 X，但 Qt 内部判定"关闭按钮不可点"导致它变灰）
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )

        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)

        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._create_sidebar(root_layout)
        self._create_content_area(root_layout)

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("正在加载…")  # 立即显示占位，避免状态栏空白

    def _create_sidebar(self, parent_layout: QHBoxLayout):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        sidebar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setFixedHeight(112)
        self._header_frame = header
        # 默认先用暗色 objectName，等 _apply_styles() 后 _update_header_style() 会根据当前主题重写
        self._header_frame.setObjectName("sidebarHeaderDark")

        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 20, 20, 20)
        header_layout.setSpacing(10)

        left_layout = QVBoxLayout()
        left_layout.setSpacing(6)

        title = QLabel("ComfyUI")
        title.setObjectName("sidebarTitle")
        self._title_label = title
        f = QFont()
        f.setPointSize(18)
        f.setBold(True)
        title.setFont(f)
        left_layout.addWidget(title)

        subtitle = QLabel("控制面板")
        subtitle.setObjectName("sidebarSubtitle")
        self._subtitle_label = subtitle
        f2 = QFont()
        f2.setPointSize(11)
        subtitle.setFont(f2)
        left_layout.addWidget(subtitle)

        header_layout.addLayout(left_layout, 1)

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeToggleBtn")
        self.theme_btn.setFixedSize(40, 40)
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("切换主题")
        self.theme_btn.clicked.connect(self._toggle_theme)
        self._update_theme_button()
        header_layout.addWidget(self.theme_btn, 0, Qt.AlignRight | Qt.AlignVCenter)

        layout.addWidget(header)

        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(12, 18, 12, 16)
        nav_layout.setSpacing(6)

        self.nav_buttons = {}
        nav_items = [
            ("files", "快捷浏览"),
            ("plugins", "插件管理"),
            ("tools", "图片工具"),
            ("about", "关于我"),
        ]

        for key, text in nav_items:
            btn = QPushButton(text)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(42)
            btn.clicked.connect(lambda checked, k=key: self._switch_page(k))
            nav_layout.addWidget(btn)
            self.nav_buttons[key] = btn

        nav_layout.addSpacing(12)
        nav_layout.addStretch()

        path_hint = QLabel()
        path_hint.setText("ComfyUI 路径：未配置")
        path_hint.setObjectName("pathHint")
        path_hint.setWordWrap(True)
        nav_layout.addWidget(path_hint)
        self._path_hint = path_hint

        version_label = QLabel("Version 1.0.0")
        version_label.setObjectName("versionLabel")
        version_label.setAlignment(Qt.AlignCenter)
        nav_layout.addWidget(version_label)
        self._version_label = version_label

        layout.addWidget(nav_container, 1)

        parent_layout.addWidget(sidebar)

    def _create_content_area(self, parent_layout: QHBoxLayout):
        self.content_area = QFrame()
        self.content_area.setObjectName("contentArea")

        layout = QVBoxLayout(self.content_area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        parent_layout.addWidget(self.content_area, 1)

    def _init_pages_skeleton(self):
        """骨架构造，不做任何重 IO。真实的依赖注入在 post_show_initialize()。"""
        # 先用一个占位，post_show_initialize 再实例化真正的页面（需要 path_manager / plugin_manager）
        placeholder = QLabel("正在加载…")
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setObjectName("loadingPlaceholder")
        self.stack.addWidget(placeholder)
        self.stack.addWidget(QLabel(""))
        self.stack.addWidget(QLabel(""))
        self.stack.addWidget(QLabel(""))

        self.nav_buttons["files"].setChecked(True)
        self._current_page = "files"

    def _wire_pages_heavy(self):
        """show() 之后再执行：实例化 4 个页面，替换 placeholder。"""
        self.launcher = ComfyLauncher(self.pm.base_path or "")
        self.page_files = FileManagerPage(self.pm, self.launcher)
        self.page_tools = ImageToolsPage(self.pm, self.cm)
        self.page_plugins = PluginManagerPage(self.plugin_mgr, self.cm)
        self.page_about = AboutPage(self.cm)

        for i in range(self.stack.count()):
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()

        self.stack.addWidget(self.page_files)
        self.stack.addWidget(self.page_plugins)
        self.stack.addWidget(self.page_tools)
        self.stack.addWidget(self.page_about)
        self.stack.setCurrentIndex(0)
        self._current_page = "files"

        self.page_files.status_message.connect(self._show_status)
        self.page_plugins.plugin_changed.connect(self._on_plugins_changed)

    def _switch_page(self, key: str):
        if not self._post_init_done:
            return  # 初始化完成前不响应切页
        for k, btn in self.nav_buttons.items():
            btn.setChecked(k == key)

        page_map = {
            "files": 0,
            "plugins": 1,
            "tools": 2,
            "about": 3,
        }

        self.stack.setCurrentIndex(page_map.get(key, 0))
        self._current_page = key

        if key == "plugins":
            self.page_plugins._scan_plugins()
        elif key == "about":
            self.page_about.update_links()
        elif key == "files":
            self.page_files.refresh_config()

    def _apply_styles(self):
        styles_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "resources", "styles"
        )
        if self._current_theme == "light":
            qss_path = os.path.join(styles_dir, "light.qss")
        else:
            qss_path = os.path.join(styles_dir, "style.qss")

        if os.path.exists(qss_path):
            with open(qss_path, "r", encoding="utf-8") as f:
                self.setStyleSheet(f.read())
        # 注意：window icon 在 __init__ 已经设置过，这里不要重复设置
        # （每次 setWindowIcon 都会触发 DWM 重绘标题栏，容易出现闪灰）

    def _toggle_theme(self):
        self._current_theme = "light" if self._current_theme == "dark" else "dark"
        self.cm.set("theme", self._current_theme)
        self._apply_styles()
        self._update_theme_button()
        self._update_header_style()

    def _update_theme_button(self):
        if self._current_theme == "dark":
            self.theme_btn.setText("◎")
            self.theme_btn.setToolTip("切换到亮色主题")
        else:
            self.theme_btn.setText("◉")
            self.theme_btn.setToolTip("切换到暗色主题")

    def _update_header_style(self):
        # header 的背景色由 QSS 匹配 objectName 控制（objectName 切换更轻量）
        from PySide6.QtWidgets import QApplication
        target = "sidebarHeaderDark" if self._current_theme == "dark" else "sidebarHeaderLight"
        if self._header_frame.objectName() != target:
            self._header_frame.setObjectName(target)
            # 让所有缓存的样式失效并重新应用（ensurePolish 是 QWidget 自带的官方 API，比手动 unpolish 稳）
            self._header_frame.ensurePolished()
            QApplication.instance().processEvents()

    def _update_path_hint(self):
        path = self.pm.base_path or ""
        self._path_hint.setText(
            "ComfyUI 路径：" + (os.path.basename(path) if path else "未配置")
        )

    def _update_status(self):
        if self.pm.base_path:
            path = self.pm.base_path
            self.statusBar().showMessage("ComfyUI 路径：" + path)
        else:
            self.statusBar().showMessage("请在 [关于] 页面配置 ComfyUI 根目录路径")

    def _show_status(self, msg: str):
        self.statusBar().showMessage(msg)

    def _on_config_changed(self):
        if not self._post_init_done:
            return
        self.pm._load_extra_paths()
        self.plugin_mgr.base_path = self.pm.base_path
        self.plugin_mgr.custom_nodes_dir = (
            os.path.join(self.pm.base_path, "custom_nodes") if self.pm.base_path else ""
        )
        self.launcher.base_path = self.pm.base_path or ""
        self._update_status()
        self._update_path_hint()

    def _on_plugins_changed(self):
        pass

    def closeEvent(self, event):
        if self._post_init_done:
            from PySide6.QtCore import Qt as _Qt
            # 先清理启动器子进程，避免关闭窗口后 ComfyUI 还在后台跑
            try:
                self.launcher.cleanup()
            except Exception:
                pass
            try:
                ws = self.windowState()
                state_v = int(ws.value) if hasattr(ws, 'value') else int(ws)
                flag_max_v = int(_Qt.WindowMaximized.value) if hasattr(_Qt.WindowMaximized, 'value') else int(_Qt.WindowMaximized)
                is_max = bool(state_v & flag_max_v)
                # 保存窗口状态（Maximized / Normal）
                self.cm.set("window_state", state_v)
                # 几何只在 Normal 态保存，Maximized 态的 geometry 是 work_area 尺寸，
                # 下次启动直接靠 window_state=Maximized 走真最大化路径（标题栏正常显示）
                if not is_max:
                    self.cm.set("window_geometry", [
                        self.x(), self.y(), self.width(), self.height()
                    ])
            except Exception:
                pass
        event.accept()
