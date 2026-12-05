#!/usr/bin/env python3
"""
TANK跨境矩阵 · 纯净团队安装包构建器 (package_release.py)
严格遵循安全规范：
  - 自动排除 .env / .git / __pycache__ / logs / output / 大视频与图片素材，绝不泄露任何 API 密钥或个人数据；
  - 保留完整可运行代码、双击 .bat 入口、产品配置、爆款模板、分场景拍摄表、小白教程与空目录骨架；
  - 写入 VERSION.txt 方便同事核对当前版本号。
"""

import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "output", "logs", "tools", ".pytest_cache", "node_modules",
}
EXCLUDE_FILES = {".env", ".update_config.json"}
EXCLUDE_EXTS = {
    ".mp4", ".mov", ".m4v", ".mkv", ".avi",
    ".mp3", ".wav", ".m4a", ".aac",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".pyc", ".pyo", ".zip", ".log",
}
# 例外允许打包进安装包的少量说明文档或表格外，媒体/密钥一律严禁打包
ALLOW_ASSETS_FILES = {"hooks.txt"}
TOP_FOLDER = "TANK_CrossBorder_Matrix"


def get_version_tag() -> str:
    sha = "local"
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT_DIR), capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            sha = r.stdout.strip()
    except Exception:
        pass
    return f"v3.0-{sha}-{datetime.now().strftime('%Y%m%d_%H%M')}"


def build_clean_zip(out_zip: Path | None = None) -> tuple[Path, int, str]:
    out_dir = ROOT_DIR / "output" / "_releases"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_zip or (out_dir / "TANK_CrossBorder_Matrix_TeamPack.zip")
    version_tag = get_version_tag()

    file_count = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT_DIR.rglob("*")):
            rel = path.relative_to(ROOT_DIR)
            parts = rel.parts
            if not parts:
                continue
            # 排除敏感/运行期目录
            if any(p in EXCLUDE_DIRS for p in parts):
                continue
            if path.is_dir():
                continue
            if path.name in EXCLUDE_FILES or path.name.startswith(".env.") and path.name != ".env.example":
                continue
            if parts[0] == "assets":
                if path.name not in ALLOW_ASSETS_FILES:
                    continue
            elif parts[:2] == ("server", "studio"):
                # 允许打包 Studio 界面内置的静态视觉配图（如 hero_tech.jpg）
                pass
            else:
                if path.suffix.lower() in EXCLUDE_EXTS:
                    continue

            arcname = f"{TOP_FOLDER}/{rel.as_posix()}"
            zf.write(path, arcname)
            file_count += 1

        # 写入版本标识
        version_text = (
            f"TANK跨境矩阵 (TANK-CrossBorder-Matrix)\n"
            f"Build: {version_tag}\n"
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        )
        zf.writestr(f"{TOP_FOLDER}/VERSION.txt", version_text.encode("utf-8"))
        file_count += 1

    return target, file_count, version_tag


if __name__ == "__main__":
    zip_path, cnt, ver = build_clean_zip()
    print(f"✅ 纯净安装包构建成功：{zip_path}")
    print(f"📦 版本：{ver} | 包含文件：{cnt} 个 | 大小：{zip_path.stat().st_size / 1024:.1f} KB")
