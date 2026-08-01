import os
import sys

import ctypes
import platform

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)


def main():
    if platform.system() == "Windows":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QIcon

    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    # Windows：允许外部线程/进程设置前台窗口，避免 PyInstaller onefile 解压后
    # bootloader 仍然占着前台锁，导致我们的 Qt 窗口标题栏按钮变灰
    try:
        user32 = ctypes.windll.user32
        ASFW_ANY = -1
        user32.AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("ComfyUI Control Panel")
    app.setOrganizationName("ComfyControlPanel")

    icon_path = os.path.join(_SCRIPT_DIR, "Comfy.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    config_path = os.path.join(_SCRIPT_DIR, "config", "app_config.json")

    from ui.main_window import MainWindow

    # 1. 最轻量构造
    window = MainWindow(config_path, icon_path)

    # 2. 强制 Qt 立即创建原生 HWND（否则 DWM 可能要拖到第一轮事件循环才合成）
    #    这一步 + show() 后 Windows 才会真的给我们画非客户区按钮
    try:
        _ = window.winId()
    except Exception:
        pass

    # 3. show + 显式把窗口顶到前台、激活
    #    - Qt 的 activateWindow() 在打包环境经常没用，必须用 user32 原生 API
    window.show()
    if platform.system() == "Windows":
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            hwnd = int(window.winId())
            # 三件套：置顶 + 设活动窗口 + 设前台窗口
            user32.BringWindowToTop(hwnd)
            user32.SetActiveWindow(hwnd)
            # 配合前面 AllowSetForegroundWindow(-1)，SetForegroundWindow 100% 生效
            user32.SetForegroundWindow(hwnd)
            # 清理 PyInstaller bootloader 偶尔留下的 WS_EX_NOACTIVATE / WS_EX_TOOLWINDOW
            WS_EX_APPWINDOW = 0x00040000
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            GWL_EXSTYLE = -20
            cur_ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_ex = (cur_ex | WS_EX_APPWINDOW) & ~WS_EX_NOACTIVATE & ~WS_EX_TOOLWINDOW
            if new_ex != cur_ex:
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex)
                SWP_NOMOVE = 0x0002
                SWP_NOSIZE = 0x0001
                SWP_FRAMECHANGED = 0x0020
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED)
        except Exception:
            # 以上任一步失败都无所谓，只是让它"更稳"而已，Qt 自己照样能跑
            window.raise_()
            window.activateWindow()

    # 4. 先做一轮 processEvents：把上面所有 show / SetForegroundWindow 的消息都泵掉
    #    DWM 画标题栏 + 按钮激活态就靠这一轮
    app.processEvents()

    # 5. 用 QTimer.singleShot(0, …) 把重初始化放到事件循环的第一个空闲回调
    #    关键：不要同步调用 post_show_initialize！
    #    否则 setStyleSheet(1000+行 QSS) 会阻塞 show() 之后的激活消息，
    #    导致用户看到的标题栏又是灰的、点不动 X。
    #    异步延迟 = 让第一轮事件循环先把 DWM 激活画出来，再慢慢填内容
    QTimer.singleShot(0, lambda: _heavy_init(window, app))

    sys.exit(app.exec())


def _heavy_init(window, app):
    """窗口已经显示 + 激活之后才执行的重任务（解析 QSS、实例化 4 个页面等）。"""
    try:
        window.post_show_initialize()
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        # 最后再泵一轮，把 post_show_initialize 里 setStyleSheet 触发的重绘消息清掉
        app.processEvents()


if __name__ == "__main__":
    main()
