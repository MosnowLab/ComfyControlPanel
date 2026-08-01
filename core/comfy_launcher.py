import os
import sys
import socket
import subprocess
from PySide6.QtCore import QProcess, Signal, QObject, QTimer


class ComfyLauncher(QObject):
    """ComfyUI 启动器核心：用 QProcess 启动/停止 ComfyUI，实时输出日志。"""

    # 日志输出信号（每行一条，带级别标签）
    log_output = Signal(str, str)  # (text, level)  level: "info"|"error"|"warn"
    # 状态变化信号
    state_changed = Signal(str)    # "running"|"stopped"|"starting"|"stopping"
    # 启动完成信号（检测到端口可连接时触发）
    server_ready = Signal(str)     # server_url

    def __init__(self, comfyui_base_path: str = ""):
        super().__init__()
        self.base_path = comfyui_base_path
        self._process: QProcess | None = None
        self._port = 8188
        self._host = "127.0.0.1"
        self._extra_args: list[str] = []
        self._state = "stopped"
        self._ready_timer: QTimer | None = None
        self._ready_checks = 0

    # ==============================================================
    #  路径推导
    # ==============================================================
    @property
    def portable_root(self) -> str:
        """ComfyUI_windows_portable 根目录（python_embeded 的父目录）。"""
        if not self.base_path:
            return ""
        # base_path 是 ComfyUI/ 目录，往上一级就是 portable 根目录
        return os.path.dirname(self.base_path)

    @property
    def python_exe(self) -> str:
        """嵌入式 python.exe 路径。"""
        return os.path.join(self.portable_root, "python_embeded", "python.exe")

    @property
    def main_py(self) -> str:
        """ComfyUI main.py 路径。"""
        return os.path.join(self.base_path, "main.py") if self.base_path else ""

    @property
    def server_url(self) -> str:
        return f"http://{self._host}:{self._port}"

    # ==============================================================
    #  状态
    # ==============================================================
    @property
    def state(self) -> str:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._state == "running"

    def _set_state(self, state: str):
        self._state = state
        self.state_changed.emit(state)

    # ==============================================================
    #  启动参数
    # ==============================================================
    def set_port(self, port: int):
        self._port = max(1024, min(65535, port))

    def set_host(self, host: str):
        self._host = host.strip() or "127.0.0.1"

    def set_extra_args(self, args: list[str]):
        self._extra_args = [a.strip() for a in args if a.strip()]

    def get_launch_args(self) -> list[str]:
        """构建完整的启动参数列表。"""
        args = [
            "-s",
            self.main_py,
            "--windows-standalone-build",
            f"--port",
            str(self._port),
            f"--listen",
            self._host,
        ]
        args.extend(self._extra_args)
        return args

    # ==============================================================
    #  启动 / 停止
    # ==============================================================
    def launch(self) -> tuple[bool, str]:
        """启动 ComfyUI。返回 (成功?, 消息)。"""
        if self._state in ("running", "starting"):
            return False, "ComfyUI 正在运行或正在启动"

        if not self.base_path or not os.path.isfile(self.main_py):
            return False, f"找不到 ComfyUI main.py：{self.main_py}"

        if not os.path.isfile(self.python_exe):
            return False, f"找不到嵌入式 Python：{self.python_exe}"

        self._set_state("starting")
        self._emit_log(f"正在启动 ComfyUI...", "info")
        self._emit_log(f"  Python: {self.python_exe}", "info")
        self._emit_log(f"  工作目录: {self.portable_root}", "info")
        self._emit_log(f"  参数: {' '.join(self.get_launch_args())}", "info")
        self._emit_log(f"  访问地址: {self.server_url}", "info")

        self._process = QProcess()
        self._process.setWorkingDirectory(self.portable_root)
        self._process.setProcessChannelMode(QProcess.MergedChannels)

        self._process.readyReadStandardOutput.connect(self._on_ready_read)
        self._process.stateChanged.connect(self._on_proc_state_changed)
        self._process.errorOccurred.connect(self._on_proc_error)
        self._process.finished.connect(self._on_proc_finished)

        try:
            self._process.start(self.python_exe, self.get_launch_args())
        except Exception as e:
            self._set_state("stopped")
            self._emit_log(f"启动失败: {e}", "error")
            return False, f"启动失败: {e}"

        # 启动后轮询检测端口是否可连接
        self._ready_checks = 0
        self._ready_timer = QTimer()
        self._ready_timer.timeout.connect(self._check_server_ready)
        self._ready_timer.start(2000)  # 每 2 秒检测一次

        return True, "ComfyUI 正在启动..."

    def stop(self) -> tuple[bool, str]:
        """停止 ComfyUI。"""
        if self._state == "stopped":
            return True, "ComfyUI 已停止"

        if not self._process:
            self._set_state("stopped")
            return True, "没有运行中的进程"

        self._set_state("stopping")
        self._emit_log("正在停止 ComfyUI...", "warn")

        if self._ready_timer:
            self._ready_timer.stop()
            self._ready_timer = None

        try:
            # 先尝试优雅终止
            self._process.terminate()
            # 3 秒后还没退出就强杀
            QTimer.singleShot(3000, self._kill_if_still_running)
        except Exception as e:
            self._emit_log(f"停止失败: {e}", "error")
            return False, f"停止失败: {e}"

        return True, "正在停止 ComfyUI..."

    def _kill_if_still_running(self):
        """3 秒后如果进程还在，强制 kill。"""
        if self._process and self._process.state() != QProcess.NotRunning:
            self._emit_log("进程未响应，强制终止...", "warn")
            self._process.kill()

    # ==============================================================
    #  端口检测
    # ==============================================================
    def _check_server_ready(self):
        """轮询检测 ComfyUI 端口是否可连接。"""
        self._ready_checks += 1
        if self._ready_checks > 60:  # 最多检测 120 秒
            if self._ready_timer:
                self._ready_timer.stop()
                self._ready_timer = None
            self._emit_log("ComfyUI 启动超时（超过 120 秒），请检查日志", "warn")
            return

        if self._is_port_open():
            if self._ready_timer:
                self._ready_timer.stop()
                self._ready_timer = None
            self._set_state("running")
            self._emit_log(f"ComfyUI 已就绪！访问地址: {self.server_url}", "info")
            self.server_ready.emit(self.server_url)

    def _is_port_open(self) -> bool:
        """检测端口是否可连接。"""
        try:
            with socket.create_connection(
                (self._host, self._port), timeout=1
            ):
                return True
        except (OSError, socket.timeout):
            return False

    # ==============================================================
    #  QProcess 信号处理
    # ==============================================================
    def _on_ready_read(self):
        if not self._process:
            return
        data = self._process.readAllStandardOutput().data()
        if not data:
            return
        # ComfyUI 在 Windows 下可能输出 GBK 或 UTF-8
        text = self._decode_output(data)
        for line in text.splitlines():
            line = line.rstrip()
            if not line:
                continue
            level = self._classify_log_line(line)
            self._emit_log(line, level)

    @staticmethod
    def _decode_output(data: bytes) -> str:
        """尝试用多种编码解码输出。"""
        for enc in ("utf-8", "gbk", "gb2312", "latin-1"):
            try:
                return data.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return data.decode("utf-8", errors="replace")

    @staticmethod
    def _classify_log_line(line: str) -> str:
        """根据日志内容判断级别。"""
        lower = line.lower()
        if "error" in lower or "traceback" in lower or "exception" in lower:
            return "error"
        if "warn" in lower or "deprecat" in lower:
            return "warn"
        return "info"

    def _emit_log(self, text: str, level: str = "info"):
        self.log_output.emit(text, level)

    def _on_proc_state_changed(self, qstate: QProcess.ProcessState):
        if qstate == QProcess.NotRunning:
            if self._state != "stopping":
                # 进程意外退出
                self._set_state("stopped")
        elif qstate == QProcess.Starting:
            pass  # 保持 starting 状态
        elif qstate == QProcess.Running:
            pass  # 等端口检测确认 running

    def _on_proc_error(self, error: QProcess.ProcessError):
        error_msgs = {
            QProcess.FailedToStart: "进程启动失败（可能 python.exe 路径不对）",
            QProcess.Crashed: "进程崩溃",
            QProcess.Timedout: "进程超时",
            QProcess.WriteError: "写入进程失败",
            QProcess.ReadError: "读取进程输出失败",
            QProcess.UnknownError: "未知错误",
        }
        msg = error_msgs.get(error, "未知错误")
        self._emit_log(f"进程错误: {msg}", "error")

    def _on_proc_finished(self, exit_code: int, exit_status: QProcess.ExitStatus):
        if self._ready_timer:
            self._ready_timer.stop()
            self._ready_timer = None
        if exit_code == 0:
            self._emit_log(f"ComfyUI 进程已退出（退出码 {exit_code}）", "info")
        else:
            self._emit_log(
                f"ComfyUI 进程异常退出（退出码 {exit_code}）", "warn"
            )
        self._set_state("stopped")

    # ==============================================================
    #  清理
    # ==============================================================
    def cleanup(self):
        """程序关闭时调用，确保子进程被终止。"""
        if self._ready_timer:
            self._ready_timer.stop()
            self._ready_timer = None
        if self._process and self._process.state() != QProcess.NotRunning:
            self._process.terminate()
            self._process.waitForFinished(3000)
            if self._process.state() != QProcess.NotRunning:
                self._process.kill()
