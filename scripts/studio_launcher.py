#!/usr/bin/env python3
"""一键启动 TANK跨境矩阵 Web Studio 可视化工作台并自动打开浏览器"""

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT_DIR / "server"
SCRIPT_DIR = ROOT_DIR / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SERVER_DIR))
import env_bootstrap  # noqa: E402

env_bootstrap.ensure_ffmpeg_in_path()


def _lan_ip() -> str:
    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.", "198.18.", "198.19.")):
                candidates.append(ip)
    except Exception:
        pass
    for prefix in ("192.168.", "10.", "172."):
        for ip in candidates:
            if ip.startswith(prefix):
                return ip
    return candidates[0] if candidates else "127.0.0.1"


def _is_port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6):
            return True
    except OSError:
        return False


def main():
    import uvicorn

    port = int(os.getenv("SERVER_PORT", "8000"))
    easy_mode = "--easy" in sys.argv
    route = "/easy" if easy_mode else "/studio"
    local_url = f"http://127.0.0.1:{port}{route}"
    lan_url = f"http://{_lan_ip()}:{port}{route}"

    if _is_port_open(port):
        print(f"✅ 检测到本地 TANK 工作台已在运行，正在直接为你打开：{local_url}")
        webbrowser.open(local_url)
        return

    print("=" * 64)
    print(f"   🚀 TANK跨境矩阵 · {'极简版 AI+混剪测试台' if easy_mode else 'Web Studio 专业工作台'}启动中...")
    print(f"   💻 本机访问地址：{local_url}")
    print(f"   🌐 同事局域网免安装直连：{lan_url}")
    print("   （使用期间请保持本窗口开启；关闭窗口即停止工作台）")
    print("=" * 64)

    def _open_browser():
        time.sleep(1.5)
        webbrowser.open(local_url)

    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)


if __name__ == "__main__":
    main()
