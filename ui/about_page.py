import os
import webbrowser
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QGroupBox, QFrame, QFormLayout, QLineEdit, QFileDialog,
    QMessageBox, QScrollArea,
)


class AboutPage(QWidget):
    def __init__(self, config_manager, parent=None):
        super().__init__(parent)
        self.cm = config_manager
        self._init_ui()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(32, 24, 32, 24)
        root_layout.setSpacing(20)

        header = QVBoxLayout()
        header.setSpacing(6)

        title = QLabel("关于我")
        title.setObjectName("pageTitle")
        f = QFont()
        f.setPointSize(24)
        f.setBold(True)
        title.setFont(f)
        header.addWidget(title)

        subtitle = QLabel("关于 ComfyUI 控制面板、作者信息、链接设置与 ComfyUI 根路径配置。")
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

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        scroll.setWidget(container)

        scroll_layout = QVBoxLayout(container)
        scroll_layout.setContentsMargins(0, 8, 8, 16)
        scroll_layout.setSpacing(22)

        # ---------- 关于本软件 ----------
        about_group = QGroupBox("关于本软件")
        about_layout = QVBoxLayout(about_group)
        about_layout.setSpacing(10)
        about_layout.setContentsMargins(24, 24, 24, 24)

        app_name = QLabel("ComfyUI 控制面板")
        app_name.setObjectName("aboutAppName")
        app_name.setAlignment(Qt.AlignCenter)
        f3 = QFont()
        f3.setPointSize(22)
        f3.setBold(True)
        app_name.setFont(f3)
        about_layout.addWidget(app_name)

        desc_text = (
            "一个为 ComfyUI 用户打造的图形化管理工具。\n"
            "以制作图片为先，控制为辅，让小白也能轻松上手。\n\n"
            "核心功能：\n"
            "  · 快捷浏览 — 一键打开所有模型、插件与工作流目录\n"
            "  · 路径配置 — 自由设置输出路径与额外模型目录\n"
            "  · 图片工具 — ICO 转换、工作流元数据清除、格式转换\n"
            "  · 插件管理 — 启用 / 禁用、中文备注、工作流自动配置"
        )
        desc = QLabel(desc_text)
        desc.setObjectName("aboutDesc")
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        f4 = QFont()
        f4.setPointSize(12)
        desc.setFont(f4)
        about_layout.addWidget(desc)
        about_layout.addSpacing(4)

        version = QLabel("Version 1.0.0")
        version.setObjectName("aboutVersion")
        version.setAlignment(Qt.AlignCenter)
        f5 = QFont()
        f5.setPointSize(11)
        version.setFont(f5)
        about_layout.addWidget(version)

        scroll_layout.addWidget(about_group)

        # ---------- 关注与支持 ----------
        links_group = QGroupBox("关注与支持")
        links_layout = QHBoxLayout(links_group)
        links_layout.setSpacing(14)
        links_layout.setContentsMargins(24, 22, 24, 24)

        # 第一行：GitHub + 哔哩哔哩 + 爱发电
        row1 = QHBoxLayout()
        row1.setSpacing(14)

        self.btn_github = self._create_link_button(
            "GitHub",
            self.cm.get_nested("urls", "github", default="https://github.com"),
            "github",
        )
        row1.addWidget(self.btn_github, 1)

        self.btn_bilibili = self._create_link_button(
            "哔哩哔哩",
            self.cm.get_nested("urls", "bilibili", default="https://bilibili.com"),
            "bilibili",
        )
        row1.addWidget(self.btn_bilibili, 1)

        self.btn_afadian = self._create_link_button(
            "爱发电",
            self.cm.get_nested("urls", "afadian", default="https://afdian.net"),
            "afadian",
        )
        row1.addWidget(self.btn_afadian, 1)

        self.btn_liblib = self._create_link_button(
            "LiblibAI",
            self.cm.get_nested("urls", "liblib", default="https://www.liblib.art"),
            "liblib",
        )
        row1.addWidget(self.btn_liblib, 1)

        links_layout.addLayout(row1)

        scroll_layout.addWidget(links_group)

        # ---------- 链接设置 ----------
        settings_group = QGroupBox("链接设置")
        form = QFormLayout(settings_group)
        form.setSpacing(14)
        form.setContentsMargins(24, 22, 24, 24)

        self.github_edit = QLineEdit(self.cm.get_nested("urls", "github", default=""))
        self.github_edit.setPlaceholderText("https://github.com/your-name")
        self.github_edit.setMinimumHeight(40)
        self.github_edit.setFont(f4)
        form.addRow("GitHub", self.github_edit)

        self.bilibili_edit = QLineEdit(self.cm.get_nested("urls", "bilibili", default=""))
        self.bilibili_edit.setPlaceholderText("https://space.bilibili.com/your-id")
        self.bilibili_edit.setMinimumHeight(40)
        self.bilibili_edit.setFont(f4)
        form.addRow("哔哩哔哩", self.bilibili_edit)

        self.afadian_edit = QLineEdit(self.cm.get_nested("urls", "afadian", default=""))
        self.afadian_edit.setPlaceholderText("https://afdian.net/a/your-id")
        self.afadian_edit.setMinimumHeight(40)
        self.afadian_edit.setFont(f4)
        form.addRow("爱发电", self.afadian_edit)

        self.liblib_edit = QLineEdit(self.cm.get_nested("urls", "liblib", default=""))
        self.liblib_edit.setPlaceholderText("https://www.liblib.art/user/your-id")
        self.liblib_edit.setMinimumHeight(40)
        self.liblib_edit.setFont(f4)
        form.addRow("LiblibAI", self.liblib_edit)

        btn_save_links = QPushButton("保存链接设置")
        btn_save_links.setObjectName("successBtn")
        btn_save_links.setMinimumHeight(42)
        btn_save_links.setCursor(Qt.PointingHandCursor)
        btn_save_links.clicked.connect(self._save_links)
        form.addRow(btn_save_links)

        scroll_layout.addWidget(settings_group)

        # ---------- ComfyUI 路径设置 ----------
        path_group = QGroupBox("ComfyUI 路径设置")
        path_form = QFormLayout(path_group)
        path_form.setSpacing(14)
        path_form.setContentsMargins(24, 22, 24, 24)

        self.path_edit = QLineEdit(self.cm.get("comfyui_base_path", ""))
        self.path_edit.setPlaceholderText("选择 ComfyUI 安装目录...")
        self.path_edit.setMinimumHeight(40)
        self.path_edit.setFont(f4)
        path_form.addRow("ComfyUI 路径", self.path_edit)

        row = QHBoxLayout()
        row.setSpacing(10)
        btn_browse = QPushButton("浏览")
        btn_browse.setObjectName("secondaryBtn")
        btn_browse.setMinimumHeight(40)
        btn_browse.setCursor(Qt.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_comfyui_path)
        row.addWidget(btn_browse)

        btn_save_path = QPushButton("保存并重新加载")
        btn_save_path.setObjectName("successBtn")
        btn_save_path.setMinimumHeight(40)
        btn_save_path.setCursor(Qt.PointingHandCursor)
        btn_save_path.clicked.connect(self._save_comfyui_path)
        row.addWidget(btn_save_path)
        row.addStretch()
        path_form.addRow(self._wrap(row))

        scroll_layout.addWidget(path_group)
        scroll_layout.addStretch()

        root_layout.addWidget(scroll, 1)

        # 强制从 config 重新加载，确保按钮链接与输入框都取到最新值
        self.update_links()

    def _create_link_button(self, text: str, url: str, accent: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("aboutLinkBtn")
        btn.setProperty("accent", accent)
        btn.setMinimumHeight(60)
        btn.setCursor(Qt.PointingHandCursor)
        btn.style().unpolish(btn)
        btn.style().polish(btn)
        btn.clicked.connect(lambda: webbrowser.open(url))
        return btn

    @staticmethod
    def _wrap(layout) -> QWidget:
        widget = QWidget()
        widget.setLayout(layout)
        return widget

    def _save_links(self):
        self.cm.set_nested("urls", "github", self.github_edit.text().strip())
        self.cm.set_nested("urls", "bilibili", self.bilibili_edit.text().strip())
        self.cm.set_nested("urls", "afadian", self.afadian_edit.text().strip())
        self.cm.set_nested("urls", "liblib", self.liblib_edit.text().strip())
        self.update_links()
        self._refresh_link_buttons()
        QMessageBox.information(self, "成功", "链接设置已保存。")

    def _refresh_link_buttons(self):
        for btn, key in [
            (self.btn_github, "github"),
            (self.btn_bilibili, "bilibili"),
            (self.btn_afadian, "afadian"),
            (self.btn_liblib, "liblib"),
        ]:
            url = self.cm.get_nested("urls", key, default="")
            try:
                while btn.receivers(btn.clicked) > 0:
                    btn.clicked.disconnect()
            except Exception:
                pass
            btn.clicked.connect(lambda u=url: webbrowser.open(u) if u else None)

    def _browse_comfyui_path(self):
        path = QFileDialog.getExistingDirectory(self, "选择 ComfyUI 安装目录")
        if path:
            self.path_edit.setText(path)

    def _save_comfyui_path(self):
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "提示", "请输入或选择 ComfyUI 路径。")
            return
        if not os.path.isdir(path):
            QMessageBox.warning(self, "提示", "路径不存在或不是文件夹。")
            return
        self.cm.set("comfyui_base_path", path)
        QMessageBox.information(
            self, "成功",
            "ComfyUI 路径已设置为：\n" + path + "\n\n请重启软件以加载新路径。"
        )

    def update_links(self):
        self.github_edit.setText(self.cm.get_nested("urls", "github", default=""))
        self.bilibili_edit.setText(self.cm.get_nested("urls", "bilibili", default=""))
        self.afadian_edit.setText(self.cm.get_nested("urls", "afadian", default=""))
        self.liblib_edit.setText(self.cm.get_nested("urls", "liblib", default=""))
        self._refresh_link_buttons()
