#!/usr/bin/env python3
"""自动在 Windows 桌面创建干净的「TANK Studio」快捷方式，同事无需再翻找十几个文件"""

import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
TARGET_BAT = ROOT_DIR / "00_点我打开TANK跨境矩阵工作台.bat"


def create_shortcut() -> bool:
    if not TARGET_BAT.exists():
        return False
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$desk = [Environment]::GetFolderPath('Desktop'); "
        "$lnk = $ws.CreateShortcut((Join-Path $desk 'TANK Studio.lnk')); "
        f"$lnk.TargetPath = '{str(TARGET_BAT)}'; "
        f"$lnk.WorkingDirectory = '{str(ROOT_DIR)}'; "
        "$lnk.Description = 'TANK跨境矩阵 · 通版短视频创作工作台'; "
        "$lnk.IconLocation = 'shell32.dll,238'; "
        "$lnk.Save();"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if res.returncode == 0:
        print("  ✅ 已在电脑桌面创建快捷图标：「TANK Studio」（以后直接双击桌面图标即可打开！）")
        return True
    return False


if __name__ == "__main__":
    create_shortcut()
