#!/usr/bin/env python3
"""
TANK跨境矩阵 · 同事电脑一键在线更新工具 (update_self.py)
直接从公司自有域名 (https://api.aucivo.cc/download/tank-matrix.zip) 下载最新纯净包，
安全覆盖代码、脚本与模板，同时 100% 完整保留同事本地的 assets/、output/、logs/ 与 .env！
"""

import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / ".update_config.json"
DEFAULT_SERVER = "https://api.aucivo.cc"
PROTECTED_TOP_DIRS = {"assets", "output", "logs"}
PROTECTED_FILES = {".env", ".update_config.json", "products_config.json"}


def _load_cfg() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"server": DEFAULT_SERVER, "key": ""}


def _save_cfg(cfg: dict):
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    print("=" * 60)
    print("   🔄 TANK跨境矩阵 · 一键在线更新（免 GitHub / 保留本地素材）")
    print("=" * 60)
    old_ver = (ROOT_DIR / "VERSION.txt").read_text(encoding="utf-8").splitlines()[1] if (ROOT_DIR / "VERSION.txt").exists() else "未知版本"
    print(f"📌 当前本机版本：{old_ver}")

    cfg = _load_cfg()
    server = os.getenv("TANK_UPDATE_SERVER", cfg.get("server") or DEFAULT_SERVER).rstrip("/")
    key = cfg.get("key", "").strip()
    if not key:
        key = input("\n请输入公司团队下载口令（首次输入后自动记住）：").strip()
        if not key:
            print("❌ 口令不能为空。")
            return
    else:
        custom = input(f"\n按回车使用已记住的团队口令更新（或输入新口令覆盖）：").strip()
        if custom:
            key = custom

    url = f"{server}/download/tank-matrix.zip?key={urllib.parse.quote(key)}"
    print(f"\n⬇️ 正在从公司专属服务器下载最新版：{server} ...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TANK-Matrix-Updater/3.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            zip_bytes = resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("❌ 团队下载口令不正确！请向负责人确认最新口令后重试。")
        else:
            print(f"❌ 下载失败（HTTP {e.code}）：{e.reason}")
        return
    except Exception as e:
        print(f"❌ 网络连接失败：{e}")
        return

    _save_cfg({"server": server, "key": key})

    updated = 0
    skipped = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            parts = Path(member.filename).parts
            # 去掉压缩包顶层目录 TANK_CrossBorder_Matrix/
            rel_parts = parts[1:] if len(parts) > 1 and parts[0] == "TANK_CrossBorder_Matrix" else parts
            if not rel_parts:
                continue
            top = rel_parts[0]
            rel_path = Path(*rel_parts)
            target = ROOT_DIR / rel_path

            # 严禁覆盖同事本地素材、成片、去重日志、密钥及自定义产品配置！
            if top in PROTECTED_TOP_DIRS and target.exists():
                skipped += 1
                continue
            if rel_path.name in PROTECTED_FILES and target.exists():
                skipped += 1
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(member))
            updated += 1

    new_ver = (ROOT_DIR / "VERSION.txt").read_text(encoding="utf-8").splitlines()[1] if (ROOT_DIR / "VERSION.txt").exists() else "最新版"
    try:
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        import create_desktop_shortcut  # noqa: E402
        create_desktop_shortcut.create_shortcut()
    except Exception:
        pass
    print("\n" + "=" * 60)
    print(f"🎉 更新完成！已更新 {updated} 个程序文件（完整保留 {skipped} 项本地素材/配置）")
    print(f"✅ 最新版本：{new_ver}")
    print("=" * 60)


if __name__ == "__main__":
    main()
