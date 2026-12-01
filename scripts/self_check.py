#!/usr/bin/env python3
"""
TANK跨境矩阵 · 同事新电脑一键环境体检脚本
装完 0_剪辑电脑首次安装点我.bat 后自动运行，用纯白话逐项汇报是否就绪。
"""

import importlib
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import env_bootstrap  # noqa: E402


def main():
    print("\n" + "=" * 60)
    print("   🩺 TANK跨境矩阵 · 本机运行环境一键体检报告")
    print("=" * 60)
    all_ok = True

    # 1. Python 版本
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    print(f"  ✅ Python 运行环境：{py_ver}（{sys.executable}）")

    # 2. FFmpeg 自动探测（支持刚装完免重启）
    ff = env_bootstrap.ensure_ffmpeg_in_path()
    if ff:
        print(f"  ✅ FFmpeg 视频引擎：已就绪（{ff}）")
    else:
        print("  ❌ FFmpeg 视频引擎：未检测到！请重试安装或从 https://www.gyan.dev/ffmpeg/builds/ 下载放入 C:\\ffmpeg\\bin")
        all_ok = False

    # 3. 必备 Python 包检查
    required = [
        ("fastapi", "网页工作台引擎"),
        ("uvicorn", "本地服务引擎"),
        ("multipart", "网页上传素材支持"),
        ("pyJianYingDraft", "剪映草稿自动生成"),
        ("edge_tts", "免费美式神经配音"),
        ("PIL", "图文轮播与宫格切图"),
        ("numpy", "4K 防虚焦清晰度检测"),
        ("httpx", "网络与 AI 接口调用"),
        ("openpyxl", "Excel 表格读写"),
    ]
    missing = []
    for mod, desc in required:
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(f"{mod}({desc})")
    if not missing:
        print(f"  ✅ 全部 {len(required)} 项核心依赖包：安装完整")
    else:
        print(f"  ❌ 缺少依赖包：{', '.join(missing)}")
        all_ok = False

    # 4. 剪映草稿目录检测（选装，不影响出 MP4）
    jy_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"
    if jy_dir.exists():
        print(f"  ✅ 剪映专业版草稿目录：已自动识别")
    else:
        print("  ℹ️  剪映专业版：本机未检测到（不影响直接渲染 MP4 成片，安装剪映后自动识别）")

    # 5. 检查素材与 .env 状态
    krill_clips = list((ROOT_DIR / "assets" / "krill_oil").glob("*/*.mp4"))
    if krill_clips:
        print(f"  ✅ 素材库检测：南极磷虾油已有 {len(krill_clips)} 段本地视频素材")
    else:
        print("  ℹ️  素材库当前为空：请把实拍素材放入 assets\\产品名\\，或先双击 6_点我智能拆条扩充素材库.bat")

    if (ROOT_DIR / ".env").exists():
        print("  ✅ AI 密钥配置：已检测到本地 .env（可直接生成 AI 开头钩子）")
    else:
        print("  ℹ️  未配置 .env（不影响免费本地混剪/剪映草稿/配音/拆条；如需 AI 生成开头再向负责人索取 .env）")

    print("=" * 60)
    if all_ok:
        print("  🎉 体检全部通过！这台电脑现在已经完全可以使用！")
        print("  👉 推荐入口 1（可视化界面）：双击 00_点我打开TANK跨境矩阵工作台.bat")
        print("  👉 推荐入口 2（快捷菜单）：  双击 2_点我批量生成剪映草稿或成片.bat")
    else:
        print("  ⚠️ 存在红色未通过项，请截图发给管理员处理。")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
