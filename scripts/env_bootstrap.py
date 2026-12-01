#!/usr/bin/env python3
"""
跨电脑环境自愈模块 (env_bootstrap.py)
解决同事新电脑刚用 winget 安装 FFmpeg 后未重启导致 PATH 找不到 ffmpeg/ffprobe 的常见坑：
自动扫描 Windows WinGet / Scoop / 常见目录，将 ffmpeg.exe 所在目录注入当前进程 PATH。
"""

import os
import shutil
from pathlib import Path


def ensure_ffmpeg_in_path() -> str | None:
    existing = shutil.which("ffmpeg")
    if existing:
        return existing

    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates: list[Path] = [
        local_app / "Microsoft" / "WinGet" / "Links",
        Path("C:/ffmpeg/bin"),
        Path("D:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
    ]

    # 递归探测 WinGet 安装的 Gyan.FFmpeg 包目录
    winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
    if winget_pkgs.exists():
        for pkg in winget_pkgs.glob("*FFmpeg*"):
            for exe in pkg.rglob("ffmpeg.exe"):
                candidates.insert(0, exe.parent)

    for folder in candidates:
        if folder.exists() and (folder / "ffmpeg.exe").exists():
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
            return str(folder / "ffmpeg.exe")
    return None
