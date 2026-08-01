import os
import json
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView, QCheckBox,
    QFileDialog, QMessageBox, QGroupBox, QFormLayout, QLineEdit,
    QTabWidget, QListWidget, QListWidgetItem,
    QFrame, QTextEdit, QAbstractItemView, QScrollArea, QDialog, QDialogButtonBox,
    QSizePolicy, QComboBox, QInputDialog,
)

from core.plugin_manager import PluginManager, PluginInfo
from core.config_manager import ConfigManager


# ============================================================
#  统计卡片小部件 — 用独立 widget 实现圆角卡片 + 标签 + 大数字
# ============================================================
class StatCard(QFrame):
    def __init__(self, title: str, value: str = "-", accent: str = "#89b4fa",
                 parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setMinimumWidth(140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(4)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("statCardTitle")
        layout.addWidget(self._title_label)

        self._value_label = QLabel(value)
        self._value_label.setObjectName("statCardValue")
        self._value_label.setStyleSheet(
            f"QLabel#statCardValue {{ color: {accent}; }}")
        layout.addWidget(self._value_label)

    def set_value(self, text: str):
        self._value_label.setText(text)


# ============================================================
#  批量备注弹窗
# ============================================================
class BatchNotesDialog(QDialog):
    def __init__(self, plugins, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量备注（中文说明）")
        self.setMinimumSize(720, 560)
        self._plugins = plugins
        self._editors = {}
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(16)

        header_hint = QLabel(
            "提示：中文备注用于解释插件用途，帮助小白快速理解每个插件的作用。\n"
            "留空的插件将使用统一的占位说明。"
        )
        header_hint.setObjectName("calloutInfo")
        header_hint.setWordWrap(True)
        f = QFont()
        f.setPointSize(12)
        header_hint.setFont(f)
        root.addWidget(header_hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        form = QFormLayout(container)
        form.setSpacing(14)
        form.setContentsMargins(8, 12, 8, 12)

        placeholder_default = "暂无描述，可在此处输入中文说明（例如：图像超分辨率 / ControlNet 辅助 / 视频生成等）"

        for plugin in self._plugins:
            name_label = QLabel(plugin.name)
            f_name = QFont()
            f_name.setPointSize(12)
            f_name.setBold(True)
            name_label.setFont(f_name)

            editor = QLineEdit()
            editor.setPlaceholderText(placeholder_default)
            editor.setMinimumHeight(40)
            f_edit = QFont()
            f_edit.setPointSize(12)
            editor.setFont(f_edit)
            editor.setText(plugin.notes or "")
            form.addRow(name_label, editor)
            self._editors[plugin.name] = editor

        scroll.setWidget(container)
        root.addWidget(scroll, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText("保存全部备注")
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.button(QDialogButtonBox.Save).setMinimumHeight(40)
        btns.button(QDialogButtonBox.Cancel).setMinimumHeight(40)
        btns.button(QDialogButtonBox.Save).setCursor(Qt.PointingHandCursor)
        btns.button(QDialogButtonBox.Cancel).setCursor(Qt.PointingHandCursor)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def notes_result(self) -> dict:
        result = {}
        for plugin_name, editor in self._editors.items():
            text = editor.text().strip()
            result[plugin_name] = text
        return result


# ============================================================
#  插件管理主页面
# ============================================================
class PluginManagerPage(QWidget):
    plugin_changed = Signal()

    def __init__(self, plugin_manager: PluginManager, config_manager: ConfigManager,
                 parent=None):
        super().__init__(parent)
        self.pm = plugin_manager
        self.cm = config_manager
        self._init_ui()

    # ==============================================================
    #  主布局
    # ==============================================================
    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(36, 28, 36, 28)
        root_layout.setSpacing(22)

        # --- 页面头部（标题 + 启动耗时徽章 + 问号按钮） ---
        header_row = QHBoxLayout()
        header_row.setSpacing(16)

        header_left = QVBoxLayout()
        header_left.setSpacing(6)

        title = QLabel("插件管理")
        title.setObjectName("pageTitle")
        f_title = QFont()
        f_title.setPointSize(26)
        f_title.setBold(True)
        title.setFont(f_title)
        header_left.addWidget(title)

        subtitle = QLabel(
            "管理 ComfyUI 自定义插件，支持启用停用、一键打开插件目录、统一批量备注，以及根据工作流自动配置。"
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        f_sub = QFont()
        f_sub.setPointSize(13)
        subtitle.setFont(f_sub)
        header_left.addWidget(subtitle)

        header_row.addLayout(header_left, 1)

        # 问号帮助按钮已删除，说明文字移到页面底部
        self._startup_badge = QLabel("启动预期约 - 秒")

        root_layout.addLayout(header_row)

        # --- Tabs ---
        tabs = QTabWidget()
        tabs.setMinimumHeight(300)
        tabs.addTab(self._create_plugin_list_tab(), "插件列表")
        tabs.addTab(self._create_workflow_auto_tab(), "按工作流自动启用")
        tabs.addTab(self._create_plugin_mapping_tab(), "插件节点映射总览")
        root_layout.addWidget(tabs, 1)

        # --- 底部提示分区（独立容器，文本从上往下，不会越界到插件列表） ---
        hint_box = QFrame()
        hint_box.setObjectName("pluginHelpBox")
        hint_box_layout = QVBoxLayout(hint_box)
        hint_box_layout.setContentsMargins(16, 14, 16, 14)
        hint_box_layout.setSpacing(6)

        hint_title = QLabel("使用说明")
        f_ht = QFont()
        f_ht.setPointSize(12)
        f_ht.setBold(True)
        hint_title.setFont(f_ht)
        hint_title.setObjectName("pluginHelpTitle")
        hint_box_layout.addWidget(hint_title)

        hint_text = QLabel(
            "ComfyUI 启动时会把 custom_nodes 里「所有插件」一次性加载，插件越多启动越慢。\n"
            "不常用的停用后，启动时间可从分钟级压缩到秒级；换工作流时随时再启用即可。\n\n"
            "「启用全部」= 全部加载，节点最全，启动最慢。\n"
            "「仅保留必备」= 只留核心插件，启动最快（约 30 秒内）。\n"
            "白色「已启用」= 插件加载中；蓝色「已停用」= 插件不加载，点一下即可切换。\n"
            "双击备注列可编辑插件中文说明。"
        )
        hint_text.setObjectName("mutedHint")
        hint_text.setWordWrap(True)
        f_ht2 = QFont()
        f_ht2.setPointSize(11)
        hint_text.setFont(f_ht2)
        hint_box_layout.addWidget(hint_text)

        root_layout.addWidget(hint_box)

    # ==============================================================
    #  Tab 1：插件列表
    # ==============================================================
    def _create_plugin_list_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(4, 12, 4, 8)
        layout.setSpacing(12)

        # --- 搜索 + 工具栏（左右分区） ---
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self._plugin_search = QLineEdit()
        self._plugin_search.setPlaceholderText("搜索插件名或备注...")
        self._plugin_search.setMinimumHeight(40)
        self._plugin_search.setObjectName("pluginSearchBar")
        f_s = QFont()
        f_s.setPointSize(12)
        self._plugin_search.setFont(f_s)
        self._plugin_search.textChanged.connect(self._apply_plugin_filter)
        top_row.addWidget(self._plugin_search, 1)

        # 右侧工具栏按钮组
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        btn_scan = QPushButton("重新扫描")
        btn_scan.setObjectName("secondaryBtn")
        btn_scan.setMinimumHeight(40)
        btn_scan.setCursor(Qt.PointingHandCursor)
        btn_scan.clicked.connect(self._scan_plugins)
        toolbar.addWidget(btn_scan)

        btn_open_dir = QPushButton("打开插件目录")
        btn_open_dir.setObjectName("successBtn")
        btn_open_dir.setMinimumHeight(40)
        btn_open_dir.setCursor(Qt.PointingHandCursor)
        btn_open_dir.clicked.connect(self._open_custom_nodes_dir)
        toolbar.addWidget(btn_open_dir)

        btn_batch_notes = QPushButton("批量备注")
        btn_batch_notes.setObjectName("successBtn")
        btn_batch_notes.setMinimumHeight(40)
        btn_batch_notes.setCursor(Qt.PointingHandCursor)
        btn_batch_notes.clicked.connect(self._open_batch_notes_dialog)
        toolbar.addWidget(btn_batch_notes)

        top_row.addLayout(toolbar)
        layout.addLayout(top_row)

        # --- 批量操作行 ---
        batch_row = QHBoxLayout()
        batch_row.setSpacing(10)

        btn_enable_all = QPushButton("启用全部")
        btn_enable_all.setObjectName("successBtn")
        btn_enable_all.setMinimumHeight(38)
        btn_enable_all.setCursor(Qt.PointingHandCursor)
        btn_enable_all.setToolTip("启用所有插件。下次启动 ComfyUI 能识别的节点最全，但启动最慢。")
        btn_enable_all.clicked.connect(self._enable_all)
        batch_row.addWidget(btn_enable_all)

        btn_disable_non_essential = QPushButton("仅保留必备插件")
        btn_disable_non_essential.setObjectName("dangerBtn")
        btn_disable_non_essential.setMinimumHeight(38)
        btn_disable_non_essential.setCursor(Qt.PointingHandCursor)
        btn_disable_non_essential.setToolTip(
            "只启用 ComfyUI-Manager / rgthree-comfy 等必备插件，\n"
            "其它全部停用。下次启动 ComfyUI 最快（约 30 秒以内）。"
        )
        btn_disable_non_essential.clicked.connect(self._enable_essential_only)
        batch_row.addWidget(btn_disable_non_essential)

        # 启动耗时徽章，放在批量操作行
        self._startup_badge.setObjectName("startupBadge")
        f_badge = QFont()
        f_badge.setPointSize(12)
        f_badge.setBold(True)
        self._startup_badge.setFont(f_badge)
        batch_row.addWidget(self._startup_badge)

        batch_row.addStretch()

        self._filter_count = QLabel("")
        self._filter_count.setObjectName("filterCountLabel")
        f_fc = QFont()
        f_fc.setPointSize(12)
        self._filter_count.setFont(f_fc)
        batch_row.addWidget(self._filter_count)

        layout.addLayout(batch_row)

        # --- 插件配置方案管理 ---
        profile_row = QHBoxLayout()
        profile_row.setSpacing(10)

        profile_label = QLabel("插件方案:")
        profile_label.setObjectName("mutedHint")
        f_pl = QFont()
        f_pl.setPointSize(12)
        profile_label.setFont(f_pl)
        profile_row.addWidget(profile_label)

        self._profile_combo = QComboBox()
        self._profile_combo.setMinimumHeight(38)
        self._profile_combo.setFont(f_pl)
        self._profile_combo.setToolTip(
            "保存当前插件配置为方案，方便切换不同工作流时快速恢复。\n"
            "例如：保存「图生视频」方案、「ControlNet」方案等。"
        )
        profile_row.addWidget(self._profile_combo, 1)

        self._btn_save_profile = QPushButton("保存当前方案")
        self._btn_save_profile.setObjectName("secondaryBtn")
        self._btn_save_profile.setMinimumHeight(38)
        self._btn_save_profile.setCursor(Qt.PointingHandCursor)
        self._btn_save_profile.clicked.connect(self._save_profile)
        profile_row.addWidget(self._btn_save_profile)

        self._btn_load_profile = QPushButton("加载方案")
        self._btn_load_profile.setObjectName("successBtn")
        self._btn_load_profile.setMinimumHeight(38)
        self._btn_load_profile.setCursor(Qt.PointingHandCursor)
        self._btn_load_profile.clicked.connect(self._load_profile)
        profile_row.addWidget(self._btn_load_profile)

        self._btn_delete_profile = QPushButton("删除方案")
        self._btn_delete_profile.setObjectName("dangerBtn")
        self._btn_delete_profile.setMinimumHeight(38)
        self._btn_delete_profile.setCursor(Qt.PointingHandCursor)
        self._btn_delete_profile.clicked.connect(self._delete_profile)
        profile_row.addWidget(self._btn_delete_profile)

        layout.addLayout(profile_row)

        # --- 插件表格 ---
        self.plugin_table = QTableWidget()
        self.plugin_table.setObjectName("pluginTable")
        self.plugin_table.setColumnCount(3)
        self.plugin_table.setHorizontalHeaderLabels(
            ["插件名称", "备注", "状态"]
        )
        self.plugin_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)
        self.plugin_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Stretch)
        self.plugin_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.Fixed)
        self.plugin_table.setColumnWidth(2, 140)
        self.plugin_table.horizontalHeader().setStretchLastSection(False)
        self.plugin_table.verticalHeader().setVisible(False)
        self.plugin_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.plugin_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.plugin_table.setAlternatingRowColors(True)
        self.plugin_table.setShowGrid(False)
        self.plugin_table.setMinimumHeight(300)
        f_tbl = QFont()
        f_tbl.setPointSize(12)
        self.plugin_table.setFont(f_tbl)
        self.plugin_table.verticalHeader().setDefaultSectionSize(52)
        self.plugin_table.setWordWrap(True)
        self.plugin_table.setTextElideMode(Qt.ElideNone)
        self.plugin_table.cellDoubleClicked.connect(self._on_table_double_click)
        layout.addWidget(self.plugin_table, 1)

        self._scan_plugins()
        return widget

    # ==============================================================
    #  Tab 2：按工作流自动启用
    # ==============================================================
    def _create_workflow_auto_tab(self) -> QWidget:
        widget = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 12, 4, 16)
        layout.setSpacing(16)

        # --- 使用说明卡 ---
        hint = QLabel(
            "选择一个 ComfyUI 工作流 JSON 文件，系统会自动分析其中使用的所有节点，\n"
            "并建议启用需要的插件、禁用不需要的插件。\n"
            "适用场景：切换不同类型的工作流（如图生视频、控制网等）时快速切换插件配置。"
        )
        hint.setObjectName("calloutInfo")
        hint.setWordWrap(True)
        f = QFont()
        f.setPointSize(12)
        hint.setFont(f)
        layout.addWidget(hint)

        # --- 工作流选择区 ---
        group = QGroupBox("根据工作流自动配置插件")
        form = QFormLayout(group)
        form.setSpacing(14)
        form.setContentsMargins(24, 22, 24, 24)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.wf_path_edit = QLineEdit()
        self.wf_path_edit.setPlaceholderText("选择工作流 JSON 文件...")
        self.wf_path_edit.setMinimumHeight(40)
        self.wf_path_edit.setFont(f)
        row.addWidget(self.wf_path_edit, 1)
        btn = QPushButton("选择")
        btn.setObjectName("secondaryBtn")
        btn.setMinimumHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._select_workflow)
        row.addWidget(btn)
        form.addRow("工作流文件", self._wrap(row))

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        btn_analyze = QPushButton("分析工作流")
        btn_analyze.setObjectName("secondaryBtn")
        btn_analyze.setMinimumHeight(40)
        btn_analyze.setCursor(Qt.PointingHandCursor)
        btn_analyze.clicked.connect(self._analyze_workflow)
        row2.addWidget(btn_analyze)

        self.chk_disable_unused = QCheckBox("同时禁用不需要的插件")
        self.chk_disable_unused.setChecked(False)
        f2 = QFont()
        f2.setPointSize(12)
        self.chk_disable_unused.setFont(f2)
        row2.addWidget(self.chk_disable_unused)
        row2.addStretch()
        form.addRow(self._wrap(row2))

        btn_apply = QPushButton("一键应用配置")
        btn_apply.setObjectName("successBtn")
        btn_apply.setMinimumHeight(44)
        btn_apply.setCursor(Qt.PointingHandCursor)
        btn_apply.clicked.connect(self._apply_auto_config)
        form.addRow(btn_apply)

        layout.addWidget(group)

        # --- 分析结果区 ---
        result_group = QGroupBox("分析结果")
        result_layout = QVBoxLayout(result_group)
        result_layout.setContentsMargins(20, 22, 20, 20)

        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setMinimumHeight(280)
        self.result_text.setPlaceholderText(
            "选择工作流文件后点击分析，结果将显示在此处...")
        self.result_text.setStyleSheet(
            "font-family: 'Consolas', 'Courier New', monospace; font-size: 12px;")
        result_layout.addWidget(self.result_text)

        layout.addWidget(result_group, 1)

        scroll.setWidget(container)
        outer = QVBoxLayout(widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return widget

    # ==============================================================
    #  Tab 3：插件节点映射总览
    # ==============================================================
    def _create_plugin_mapping_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(4, 12, 4, 8)
        layout.setSpacing(14)

        # 提示文字：告诉小白什么时候才需要用这个 Tab
        use_case_hint = QLabel(
            "这是专业模块。小白日常操作：插件启用停用、写备注，在「插件列表」Tab 就够了。\n"
            "什么时候用这个 Tab：\n"
            "  (1) 工作流报某个节点红框，需要反查它属于哪个插件；\n"
            "  (2) 想总览一下每个插件到底提供了哪些节点（含节点中文显示名映射）。"
        )
        use_case_hint.setObjectName("calloutInfo")
        use_case_hint.setWordWrap(True)
        f = QFont()
        f.setPointSize(12)
        use_case_hint.setFont(f)
        layout.addWidget(use_case_hint)

        # --- 上半部分：插件总览表 ---
        group_a = QGroupBox("插件总览（插件名 | 节点数量 | 节点中文显示名 | 启用状态）")
        group_layout = QVBoxLayout(group_a)
        group_layout.setContentsMargins(12, 14, 12, 12)
        group_layout.setSpacing(10)

        self.mapping_overview_table = QTableWidget()
        self.mapping_overview_table.setObjectName("pluginTable")
        self.mapping_overview_table.setColumnCount(4)
        self.mapping_overview_table.setHorizontalHeaderLabels(
            ["插件名称", "节点数量", "节点中文显示名（映射名称）", "启用状态"]
        )
        # 4 列的拉伸模式：名称和映射名自动拉伸，数量和状态按内容适应
        self.mapping_overview_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.mapping_overview_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.mapping_overview_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.mapping_overview_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.mapping_overview_table.horizontalHeader().setStretchLastSection(False)
        self.mapping_overview_table.verticalHeader().setVisible(False)
        self.mapping_overview_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.mapping_overview_table.setAlternatingRowColors(True)
        self.mapping_overview_table.setShowGrid(False)
        self.mapping_overview_table.setMinimumHeight(220)
        self.mapping_overview_table.setFont(f)
        self.mapping_overview_table.setWordWrap(True)
        self.mapping_overview_table.setTextElideMode(Qt.ElideNone)
        self.mapping_overview_table.verticalHeader().setDefaultSectionSize(42)
        group_layout.addWidget(self.mapping_overview_table)
        layout.addWidget(group_a, 1)

        # --- 下半部分：节点明细搜索 ---
        group_b = QGroupBox("节点明细（搜索节点名反查所属插件）")
        group_b_layout = QVBoxLayout(group_b)
        group_b_layout.setContentsMargins(12, 14, 12, 12)
        group_b_layout.setSpacing(10)

        # 搜索行：搜索框 + 计数标签 + 刷新按钮
        row = QHBoxLayout()
        row.setSpacing(10)
        self._node_map_search = QLineEdit()
        self._node_map_search.setPlaceholderText(
            "输入节点名快速筛选（例如 KSampler / ControlNetApply 等）。留空显示全部。"
        )
        self._node_map_search.setMinimumHeight(40)
        self._node_map_search.setFont(f)
        self._node_map_search.textChanged.connect(self._refresh_node_map_with_search)
        row.addWidget(self._node_map_search, 1)

        self._node_map_count = QLabel("节点总数：0 个")
        self._node_map_count.setObjectName("mutedHint")
        self._node_map_count.setFont(f)
        row.addWidget(self._node_map_count)

        btn_refresh = QPushButton("刷新节点映射")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.setMinimumHeight(40)
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.clicked.connect(self._refresh_plugin_mapping_page)
        btn_refresh.setFont(f)
        row.addWidget(btn_refresh)
        group_b_layout.addLayout(row)

        self.node_list = QListWidget()
        self.node_list.setMinimumHeight(300)
        self.node_list.setFont(f)
        self.node_list.setWordWrap(True)
        group_b_layout.addWidget(self.node_list, 1)
        layout.addWidget(group_b, 1)

        self._refresh_plugin_mapping_page()
        return widget

    # ==============================================================
    #  搜索过滤
    # ==============================================================
    def _apply_plugin_filter(self):
        keyword = self._plugin_search.text().strip().lower() if hasattr(
            self, '_plugin_search') else ""
        visible_count = 0
        total = self.plugin_table.rowCount()
        for r in range(total):
            if not keyword:
                self.plugin_table.setRowHidden(r, False)
                visible_count += 1
                continue
            name_item = self.plugin_table.item(r, 0)
            notes_item = self.plugin_table.item(r, 1)
            name_text = (name_item.text() if name_item else "").lower()
            notes_text = (notes_item.text() if notes_item else "").lower()
            match = keyword in name_text or keyword in notes_text
            self.plugin_table.setRowHidden(r, not match)
            if match:
                visible_count += 1

        if keyword:
            self._filter_count.setText(
                f"搜索「{self._plugin_search.text().strip()}」→ 显示 {visible_count} / {total} 个插件")
            self._filter_count.setStyleSheet(
                "QLabel#filterCountLabel { color: #cba6f7; font-weight: bold; }")
        else:
            self._filter_count.setText("")
            self._filter_count.setStyleSheet("")

    # ==============================================================
    #  扫描 & 填充表格
    # ==============================================================
    def _scan_plugins(self):
        if not self.pm.base_path:
            QMessageBox.warning(
                self, "提示",
                "请先在启动时弹出的引导框里选 ComfyUI 文件夹位置，\n"
                "或者在「关于我」页面最底下设置 ComfyUI 路径。")
            return

        self.pm.scan_plugins()

        notes_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "config",
            "plugin_notes.json")
        self._load_plugin_notes(notes_file)

        self.plugin_table.setRowCount(len(self.pm.plugins))
        for row, plugin in enumerate(self.pm.plugins):
            f = QFont()
            f.setPointSize(12)

            # 0. 插件名称
            name_item = QTableWidgetItem(plugin.name)
            name_item.setToolTip(plugin.path)
            name_item.setFont(f)
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            self.plugin_table.setItem(row, 0, name_item)

            # 1. 备注
            placeholder_default = "（未填写，点击「批量备注」或双击这里添加中文说明）"
            notes_text = plugin.notes.strip() if plugin.notes else ""
            notes_item = QTableWidgetItem(
                notes_text if notes_text else placeholder_default)
            notes_item.setForeground(
                QColor("#f9e2af") if notes_text else QColor("#6c7086"))
            notes_item.setFont(f)
            notes_item.setFlags(
                notes_item.flags() | Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            notes_item.setFlags(notes_item.flags() & ~Qt.ItemIsEditable)
            if not notes_text:
                notes_item.setToolTip(
                    "双击这里可以编辑中文备注说明。\n"
                    "或点击顶部「批量备注」一次给全部插件写。")
            else:
                notes_item.setToolTip(
                    "双击查看完整备注并编辑：\n\n" + notes_text)
            self.plugin_table.setItem(row, 1, notes_item)

            # 2. 状态按钮
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(6, 4, 6, 4)
            btn_layout.setSpacing(0)

            if plugin.enabled:
                btn_toggle = QPushButton("已启用")
                btn_toggle.setObjectName("pluginToggleOn")
                btn_toggle.setToolTip(
                    "这个插件正在加载，ComfyUI 启动时会用到它。\n点一下可以停用，加速启动。"
                )
            else:
                btn_toggle = QPushButton("已停用")
                btn_toggle.setObjectName("pluginToggleOff")
                btn_toggle.setToolTip(
                    "这个插件没有加载（ComfyUI 启动更快）。\n下次用对应工作流前点这里启用。"
                )
            btn_toggle.setMinimumWidth(100)
            btn_toggle.setMinimumHeight(34)
            btn_toggle.setCursor(Qt.PointingHandCursor)
            btn_toggle.setFont(f)
            btn_toggle.clicked.connect(
                lambda checked, p=plugin: self._toggle_plugin(p))
            btn_layout.addWidget(btn_toggle, 0, Qt.AlignCenter)
            btn_layout.addStretch()

            self.plugin_table.setCellWidget(row, 2, btn_widget)

        self.plugin_table.resizeRowsToContents()
        for r in range(self.plugin_table.rowCount()):
            if self.plugin_table.rowHeight(r) < 52:
                self.plugin_table.setRowHeight(r, 52)

        # 更新统计卡片
        enabled_count = sum(1 for p in self.pm.plugins if p.enabled)
        disabled_count = sum(1 for p in self.pm.plugins if not p.enabled)
        total_nodes = sum(
            len(p.node_types) for p in self.pm.plugins if p.enabled)
        est_seconds = 5 + int(enabled_count * 0.3 + total_nodes * 0.02)

        self._startup_badge.setText(f"启动预期约 {est_seconds} 秒")

        # 同步刷新搜索过滤
        self._apply_plugin_filter()

        # 同步刷新专业 Tab
        if hasattr(self, '_refresh_mapping_overview_table'):
            self._refresh_mapping_overview_table()

        # 同步刷新方案下拉框
        self._refresh_profiles()

    # ==============================================================
    #  节点映射总览
    # ==============================================================
    def _refresh_plugin_mapping_page(self):
        self._refresh_mapping_overview_table()
        self._refresh_node_map()

    def _refresh_mapping_overview_table(self):
        if not hasattr(self,
                       'mapping_overview_table') or self.mapping_overview_table is None:
            return
        self.mapping_overview_table.setRowCount(len(self.pm.plugins))
        f = QFont()
        f.setPointSize(12)
        for row, plugin in enumerate(self.pm.plugins):
            name_item = QTableWidgetItem(plugin.name)
            name_item.setToolTip(f"插件目录：{plugin.path}")
            name_item.setFont(f)
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            self.mapping_overview_table.setItem(row, 0, name_item)

            cnt = len(plugin.node_types)
            cnt_item = QTableWidgetItem(str(cnt))
            cnt_item.setFont(f)
            cnt_item.setTextAlignment(Qt.AlignCenter)
            cnt_item.setFlags(cnt_item.flags() & ~Qt.ItemIsEditable)
            self.mapping_overview_table.setItem(row, 1, cnt_item)

            display_text = ", ".join(plugin.display_names[:3])
            if len(plugin.display_names) > 3:
                display_text += " 等" + str(
                    len(plugin.display_names)) + " 个"
            dn_item = QTableWidgetItem(display_text or "-")
            if plugin.display_names:
                dn_item.setToolTip(
                    "全部中文映射名称：\n" + "\n".join(plugin.display_names))
            dn_item.setFont(f)
            dn_item.setFlags(dn_item.flags() & ~Qt.ItemIsEditable)
            self.mapping_overview_table.setItem(row, 2, dn_item)

            if plugin.enabled:
                status_item = QTableWidgetItem("已启用")
                status_item.setForeground(QColor("#cdd6f4"))
            else:
                status_item = QTableWidgetItem("已停用")
                status_item.setForeground(QColor("#89b4fa"))
            status_item.setFont(f)
            status_item.setTextAlignment(Qt.AlignCenter)
            status_item.setFlags(status_item.flags() & ~Qt.ItemIsEditable)
            self.mapping_overview_table.setItem(row, 3, status_item)
        self.mapping_overview_table.resizeRowsToContents()
        for r in range(self.mapping_overview_table.rowCount()):
            if self.mapping_overview_table.rowHeight(r) < 42:
                self.mapping_overview_table.setRowHeight(r, 42)

    # ==============================================================
    #  按钮操作
    # ==============================================================
    def _open_custom_nodes_dir(self):
        if not self.pm.base_path:
            QMessageBox.warning(self, "提示",
                                "请先在 [关于] 页面配置 ComfyUI 路径。")
            return
        d = os.path.join(self.pm.base_path, "custom_nodes")
        if not os.path.isdir(d):
            QMessageBox.information(self, "提示",
                                    "custom_nodes 目录不存在或尚未创建。")
            return
        try:
            os.startfile(d)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"{d}\n\n{e}")

    def _open_batch_notes_dialog(self):
        if not self.pm.plugins:
            QMessageBox.information(self, "提示",
                                    "还没有可备注的插件，请先点击「重新扫描」。")
            return
        dlg = BatchNotesDialog(self.pm.plugins, self)
        if dlg.exec() != QDialog.Accepted:
            return
        result = dlg.notes_result()
        for plugin in self.pm.plugins:
            plugin.notes = result.get(plugin.name, "")
        notes_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "config",
            "plugin_notes.json")
        self._save_plugin_notes(notes_file)
        self._scan_plugins()

    def _toggle_plugin(self, plugin: PluginInfo):
        if plugin.enabled:
            success, msg = self.pm.disable_plugin(plugin.name)
        else:
            success, msg = self.pm.enable_plugin(plugin.name)
        if success:
            self._scan_plugins()
            self.plugin_changed.emit()
        else:
            QMessageBox.critical(self, "切换失败", msg)

    def _enable_all(self):
        errors = []
        for plugin in self.pm.plugins:
            if not plugin.enabled:
                success, msg = self.pm.enable_plugin(plugin.name)
                if not success:
                    errors.append(msg)
        if errors:
            QMessageBox.warning(self, "部分失败", "\n".join(errors))
        self._scan_plugins()
        self.plugin_changed.emit()

    @staticmethod
    def _essential_plugin_whitelist() -> set:
        return {
            "ComfyUI-Manager",
            "ComfyUI-Custom-Scripts",
            "rgthree-comfy",
            "ComfyUI-Workflow-Component",
        }

    def _enable_essential_only(self):
        if not self.pm.plugins:
            QMessageBox.information(self, "提示",
                                    "还没有扫描到插件。先点「重新扫描」。")
            return
        white = {w.lower() for w in self._essential_plugin_whitelist()}
        errors = []
        disabled_count = 0
        for plugin in self.pm.plugins:
            keep = any(key in plugin.name.lower() for key in white)
            if keep and not plugin.enabled:
                ok, msg = self.pm.enable_plugin(plugin.name)
                if not ok:
                    errors.append(msg)
            elif (not keep) and plugin.enabled:
                ok, msg = self.pm.disable_plugin(plugin.name)
                if ok:
                    disabled_count += 1
                else:
                    errors.append(msg)
        self._scan_plugins()
        self.plugin_changed.emit()
        title = "轻量模式已应用"
        msg = (
            "已保留 ComfyUI-Manager、rgthree 等 "
            + str(len(self._essential_plugin_whitelist()))
            + " 类必备插件，额外停用了 "
            + str(disabled_count)
            + " 个插件。\n\n"
            + "下次启动 ComfyUI 会从分钟级启动时间缩短到秒级（约 30 秒以内）。\n"
            + "想换某个工作流时，随时用「按工作流自动启用」再把需要的插件加回来。"
        )
        if errors:
            msg += "\n\n个别失败：\n" + "\n".join(errors)
        QMessageBox.information(self, title, msg)

    # ==============================================================
    #  双击表格 → 编辑备注 + 评分
    # ==============================================================
    def _on_table_double_click(self, row: int, col: int):
        if col == 1:
            plugin = self.pm.plugins[row] if 0 <= row < len(
                self.pm.plugins) else None
            if plugin is None:
                return
            dlg = QDialog(self)
            dlg.setWindowTitle(f"编辑备注：{plugin.name}")
            dlg.setMinimumSize(700, 500)
            v = QVBoxLayout(dlg)
            v.setContentsMargins(20, 18, 20, 16)
            v.setSpacing(12)

            status_text = "已启用" if plugin.enabled else "已停用"
            title = QLabel(
                f"插件：{plugin.name}\n"
                f"节点数：{len(plugin.node_types)} 个    状态：{status_text}\n\n"
                +
                (f"当前备注：\n{plugin.notes.strip()}" if plugin.notes
                 and plugin.notes.strip() else
                 "还没有写备注，在下面大框里写吧。"
                 ))
            title.setObjectName("calloutInfo")
            title.setWordWrap(True)
            f_title = QFont()
            f_title.setPointSize(12)
            title.setFont(f_title)
            v.addWidget(title)

            editor = QTextEdit()
            editor.setPlaceholderText(
                "示例：\n图像超分辨率插件（Real-ESRGAN）。\n"
                "用于出图后把 1024px 放大到 2048 或 4096。\n"
                "工作流「海报高清输出.json」会用到。")
            editor.setPlainText(
                plugin.notes.strip() if plugin.notes else "")
            f_editor = QFont()
            f_editor.setPointSize(13)
            editor.setFont(f_editor)
            v.addWidget(editor, 1)

            btns = QDialogButtonBox(
                QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            btns.button(QDialogButtonBox.Save).setText("保存备注")
            btns.button(QDialogButtonBox.Cancel).setText("取消")
            for btn in btns.buttons():
                btn.setMinimumHeight(40)
                btn.setCursor(Qt.PointingHandCursor)
            btns.accepted.connect(
                lambda: self._save_single_note_and_close(
                    dlg, plugin, editor))
            btns.rejected.connect(dlg.reject)
            v.addWidget(btns)
            dlg.exec()
        else:
            item = self.plugin_table.item(row, col)
            if item is None:
                return
            tip = item.toolTip()
            if tip:
                header = self.plugin_table.horizontalHeaderItem(col)
                header_text = header.text() if header is not None else "信息"
                QMessageBox.information(self, header_text, tip)

    def _save_single_note_and_close(self, dlg: QDialog, plugin: PluginInfo,
                                    editor: QTextEdit):
        plugin.notes = editor.toPlainText().strip()
        notes_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "config",
            "plugin_notes.json")
        self._save_plugin_notes(notes_file)
        self._scan_plugins()
        self.plugin_changed.emit()
        dlg.accept()

    # ==============================================================
    #  工作流 Tab 方法
    # ==============================================================
    def _select_workflow(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择工作流文件",
            self.pm.base_path or "",
            "工作流文件 (*.json)")
        if path:
            self.wf_path_edit.setText(path)

    def _analyze_workflow(self):
        path = self.wf_path_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "提示", "请选择有效的工作流文件。")
            return
        analysis = self.pm.analyze_workflow(path)
        if "error" in analysis:
            self.result_text.setPlainText(analysis["error"])
            return
        text = (
            "工作流分析结果\n"
            + "=" * 50 + "\n"
            + "文件：" + os.path.basename(path) + "\n"
            + "节点数量：" + str(analysis["nodes_count"]) + "\n\n"
            + "使用的节点类型（" + str(
                len(analysis["node_types"])) + " 个）：\n"
            + "\n".join("  - " + nt for nt in analysis["node_types"])
            + "\n\n外部节点类型（非comfy-core, " + str(
                len(analysis["external_node_types"])) + " 个）：\n"
        )
        if analysis["external_node_types"]:
            text += "\n".join(
                "  - " + nt for nt in analysis["external_node_types"])
        else:
            text += "  （无）"
        text += (
            "\n\n需要的插件（" + str(
                len(analysis["required_plugins"])) + " 个）：\n"
        )
        if analysis["required_plugins"]:
            text += "\n".join(
                "  - " + p for p in analysis["required_plugins"])
        else:
            text += "  （无，全部使用内置节点）"
        self.result_text.setPlainText(text)

    def _apply_auto_config(self):
        path = self.wf_path_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "提示", "请先选择工作流文件。")
            return
        plan = self.pm.auto_configure_plugins(path)
        if "error" in plan:
            QMessageBox.warning(self, "错误", plan["error"])
            return
        summary = plan["summary"]
        disable_unused = self.chk_disable_unused.isChecked()
        msg = "即将执行以下操作：\n\n"
        msg += "需要启用（" + str(
            len(summary["to_enable"])) + " 个）：\n"
        if summary["to_enable"]:
            msg += "\n".join("  - " + p for p in summary["to_enable"])
        else:
            msg += "  （无）"
        msg += "\n\n"
        if disable_unused:
            msg += "需要禁用（" + str(
                len(summary["to_disable"])) + " 个）：\n"
            if summary["to_disable"]:
                msg += "\n".join(
                    "  - " + p for p in summary["to_disable"])
            else:
                msg += "  （无）"
            msg += "\n\n"
        msg += (
            "已正确配置：" + str(summary["already_correct"]) + " 个\n\n"
            "注意：此操作会修改插件文件夹名称，需要重启 ComfyUI 生效。"
        )
        reply = QMessageBox.question(
            self, "确认操作", msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            result = self.pm.apply_auto_configure(path, disable_unused)
            result_msg = "操作完成！\n\n"
            if result["results"]["enabled"]:
                result_msg += "已启用：" + ", ".join(
                    result["results"]["enabled"]) + "\n"
            if result["results"]["disabled"]:
                result_msg += "已禁用：" + ", ".join(
                    result["results"]["disabled"]) + "\n"
            if result["results"]["errors"]:
                result_msg += "\n错误：\n" + "\n".join(
                    "  - " + e for e in result["results"]["errors"]) + "\n"
            if result["needs_restart"]:
                result_msg += "\n请重启 ComfyUI 使更改生效！"
            QMessageBox.information(self, "结果", result_msg)
            self._scan_plugins()
            self._refresh_node_map()
            self.plugin_changed.emit()

    # ==============================================================
    #  节点映射
    # ==============================================================
    def _refresh_node_map_with_search(self):
        self._refresh_node_map()

    def _refresh_node_map(self):
        self.node_list.clear()
        mapping = {}
        for plugin in self.pm.plugins:
            for node_type in plugin.node_types:
                mapping[node_type] = plugin.name
        core_types = {
            "CheckpointLoaderSimple", "UNETLoader", "CLIPLoader",
            "DualCLIPLoader",
            "VAELoader", "CLIPTextEncode", "ConditioningZeroOut", "KSampler",
            "VAEDecode", "VAEncode", "EmptySD3LatentImage",
            "EmptyLatentImage",
            "LoadImage", "PreviewImage", "SaveImage",
            "ModelSamplingAuraFlow", "ModelSamplingSD3", "ControlNetLoader",
            "ControlNetApply", "ImageScale", "UpscaleModelLoader",
            "LatentUpscale", "LoadLoRA", "LoraLoader", "LoRAStack",
            "PrimitiveNode", "Reroute", "Note",
        }
        keyword = ""
        if hasattr(self,
                   '_node_map_search') and self._node_map_search is not None:
            keyword = self._node_map_search.text().strip().lower()
        f = QFont()
        f.setPointSize(12)
        f_bold = QFont()
        f_bold.setPointSize(13)
        f_bold.setBold(True)
        total_visible_nodes = 0
        for plugin in self.pm.plugins:
            if not plugin.node_types:
                continue
            if keyword:
                matched = sorted([
                    nt for nt in plugin.node_types
                    if keyword in nt.lower()
                    or keyword in plugin.name.lower()
                ])
            else:
                matched = sorted(plugin.node_types)
            if not matched:
                continue
            total_visible_nodes += len(matched)
            header = QListWidgetItem(
                plugin.name + " （命中 " + str(len(matched)) + " / 共 "
                + str(len(plugin.node_types)) + " 个节点）")
            header.setForeground(QColor("#cba6f7"))
            header.setFont(f_bold)
            header.setToolTip(
                "这个插件提供的自定义节点列表。节点带 [core] 标记 = 是 ComfyUI 内置核心节点。"
            )
            self.node_list.addItem(header)
            for nt in matched:
                tag = "  [core]" if nt in core_types else ""
                it = QListWidgetItem("    " + nt + tag)
                if nt in core_types:
                    it.setForeground(QColor("#74c7ec"))
                else:
                    it.setForeground(QColor("#a6adc8"))
                it.setFont(f)
                it.setToolTip(
                    f"节点名：{nt}\n"
                    f"所属插件：{plugin.name}\n"
                    f"插件目录：{plugin.path}\n"
                    + ("状态：已启用" if plugin.enabled else "状态：已停用"))
                self.node_list.addItem(it)
        if hasattr(self,
                   '_node_map_count') and self._node_map_count is not None:
            total_all_nodes = sum(
                len(p.node_types) for p in self.pm.plugins)
            if keyword:
                self._node_map_count.setText(
                    f"搜索「{self._node_map_search.text().strip()}」-> 命中 {total_visible_nodes} / 共 {total_all_nodes} 节点"
                )
            else:
                self._node_map_count.setText(
                    f"插件共 {len(self.pm.plugins)} 个 · 自定义节点共 {total_all_nodes} 个"
                )
        if not mapping:
            item = QListWidgetItem(
                "尚未扫描到插件节点信息。请先点「刷新节点映射」或在插件列表点「重新扫描」。"
            )
            item.setForeground(QColor("#6c7086"))
            item.setFont(f)
            self.node_list.addItem(item)
        elif keyword and total_visible_nodes == 0:
            item = QListWidgetItem(
                f"没有找到含「{self._node_map_search.text().strip()}」的节点。\n"
                f"提示：如果工作流里报「节点 XXX 不存在红框」，把那个节点名完整复制到这里搜索，\n"
                f"就能看到它属于哪个插件。只要那个插件是「已停用」，去插件列表启用它再重启 ComfyUI 就解决了。"
            )
            item.setForeground(QColor("#f38ba8"))
            item.setFont(f)
            self.node_list.addItem(item)

    # ==============================================================
    #  备注持久化
    # ==============================================================
    def _load_plugin_notes(self, notes_file: str):
        if os.path.exists(notes_file):
            try:
                with open(notes_file, "r", encoding="utf-8") as f:
                    notes = json.load(f)
                for plugin in self.pm.plugins:
                    if plugin.name not in notes:
                        continue
                    v = notes[plugin.name]
                    if isinstance(v, str):
                        plugin.notes = v
                    elif isinstance(v, dict):
                        plugin.notes = v.get("notes", "") or ""
                    else:
                        plugin.notes = ""
            except Exception:
                pass

    def _save_plugin_notes(self, notes_file: str):
        notes = {}
        for plugin in self.pm.plugins:
            if plugin.notes and str(plugin.notes).strip():
                notes[plugin.name] = {
                    "notes": plugin.notes or "",
                }
        os.makedirs(os.path.dirname(notes_file), exist_ok=True)
        with open(notes_file, "w", encoding="utf-8") as f:
            json.dump(notes, f, indent=4, ensure_ascii=False)

    # ==============================================================
    #  插件配置方案管理
    # ==============================================================
    @staticmethod
    def _get_profiles_path() -> str:
        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "config",
            "plugin_profiles.json")

    def _refresh_profiles(self):
        """刷新方案下拉框。"""
        if not hasattr(self, '_profile_combo'):
            return
        current_text = self._profile_combo.currentText()
        self._profile_combo.clear()
        profiles = self.pm.list_profiles(self._get_profiles_path())
        if not profiles:
            self._profile_combo.addItem("（暂无方案，点「保存当前方案」创建）")
            self._profile_combo.setEnabled(False)
            self._btn_load_profile.setEnabled(False)
            self._btn_delete_profile.setEnabled(False)
            return
        self._profile_combo.setEnabled(True)
        self._btn_load_profile.setEnabled(True)
        self._btn_delete_profile.setEnabled(True)
        for p in profiles:
            label = f"{p['name']}（{p['enabled_count']} 启用 / {p['disabled_count']} 停用）"
            self._profile_combo.addItem(label, p['name'])
        # 尝试恢复之前选中的方案
        if current_text:
            for i in range(self._profile_combo.count()):
                if self._profile_combo.itemText(i) == current_text:
                    self._profile_combo.setCurrentIndex(i)
                    break

    def _save_profile(self):
        if not self.pm.plugins:
            QMessageBox.information(self, "提示", "请先扫描插件。")
            return
        name, ok = QInputDialog.getText(
            self, "保存插件方案",
            "请输入方案名称（例如：图生视频 / ControlNet / 轻量模式）：",
            text="")
        if not ok or not name.strip():
            return
        success, msg = self.pm.save_profile(name, self._get_profiles_path())
        if success:
            self._refresh_profiles()
            # 选中新保存的方案
            for i in range(self._profile_combo.count()):
                if name.strip() in self._profile_combo.itemText(i):
                    self._profile_combo.setCurrentIndex(i)
                    break
        QMessageBox.information(self, "保存结果", msg)

    def _load_profile(self):
        idx = self._profile_combo.currentIndex()
        if idx < 0:
            return
        name = self._profile_combo.itemData(idx)
        if not name:
            return
        reply = QMessageBox.question(
            self, "确认加载方案",
            f"即将加载方案「{name}」。\n"
            f"这会自动启用/停用对应插件，需要重启 ComfyUI 生效。\n\n"
            f"确定要继续吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        success, msg, stats = self.pm.load_profile(name, self._get_profiles_path())
        self._scan_plugins()
        if stats.get("errors"):
            msg += "\n\n个别失败：\n" + "\n".join(stats["errors"])
        QMessageBox.information(self, "加载结果", msg)
        self.plugin_changed.emit()

    def _delete_profile(self):
        idx = self._profile_combo.currentIndex()
        if idx < 0:
            return
        name = self._profile_combo.itemData(idx)
        if not name:
            return
        reply = QMessageBox.question(
            self, "确认删除方案",
            f"确定要删除方案「{name}」吗？\n"
            f"这只是删除保存的配置记录，不会影响当前插件的启用状态。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        success, msg = self.pm.delete_profile(name, self._get_profiles_path())
        self._refresh_profiles()
        QMessageBox.information(self, "删除结果", msg)

    # ==============================================================
    #  工具方法
    # ==============================================================
    @staticmethod
    def _wrap(layout) -> QWidget:
        widget = QWidget()
        widget.setLayout(layout)
        return widget