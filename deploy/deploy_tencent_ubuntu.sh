#!/usr/bin/env bash
# TASTAKE 智能体后端 - 腾讯云轻量应用服务器（Ubuntu 22.04/24.04）一键部署脚本
# 用法：
#   1) 仅 IP + 8000 端口部署：bash deploy/deploy_tencent_ubuntu.sh
#   2) 绑定域名 + 自动免费 HTTPS（扣子插件推荐）：bash deploy/deploy_tencent_ubuntu.sh api.yourdomain.com

set -euo pipefail

DOMAIN="${1:-}"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "========================================================"
echo "  TASTAKE 智能体后端一键部署（Ubuntu）"
echo "  项目目录: ${APP_DIR}"
echo "========================================================"

sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip ffmpeg git curl fonts-dejavu-core fonts-liberation

cd "${APP_DIR}"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
# 云端 Linux 服务端安装 FastAPI + 自动英文配音 edge-tts + 表格支持 + 公开元数据提取 yt-dlp
pip install fastapi uvicorn httpx python-dotenv pydantic edge-tts openpyxl pillow yt-dlp

# 初始化目录与环境变量模板
python3 scripts/batch_mix.py --init
if [ ! -f "${APP_DIR}/.env" ]; then
  cp "${APP_DIR}/.env.example" "${APP_DIR}/.env"
  echo "已生成默认 .env，后续可编辑 ${APP_DIR}/.env 填入 MAGI-2 / Seedance / 发布软件 API Key"
fi

# 注册 systemd 后台常驻服务（开机自启 + 崩了自动重启）
SERVICE_FILE="/etc/systemd/system/tastake-api.service"
sudo tee "${SERVICE_FILE}" > /dev/null <<EOF
[Unit]
Description=TASTAKE TikTok Agent Backend (FastAPI)
After=network.target

[Service]
Type=simple
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/uvicorn server.app:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable tastake-api
sudo systemctl restart tastake-api

echo "✅ 后端服务已启动，本机健康检查："
sleep 2
curl -s http://127.0.0.1:8000/health && echo ""

# 如果传入了域名，自动安装 Caddy 申请免费 Let's Encrypt HTTPS 证书（扣子插件必备）
if [ -n "${DOMAIN}" ]; then
  echo ">>> 正在为域名 ${DOMAIN} 配置 Caddy 自动免费 HTTPS ..."
  sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg --yes
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list > /dev/null
  sudo apt-get update -y
  sudo apt-get install -y caddy

  sudo tee /etc/caddy/Caddyfile > /dev/null <<EOF
${DOMAIN} {
    reverse_proxy 127.0.0.1:8000
}
EOF
  sudo systemctl enable caddy
  sudo systemctl restart caddy
  echo "🎉 部署完成！你的扣子插件 HTTPS 地址为：https://${DOMAIN}"
  echo "   接口文档地址：https://${DOMAIN}/docs"
else
  echo "🎉 部署完成！请确认腾讯云防火墙已放行 8000 端口。"
  echo "   测试访问：http://你的服务器公网IP:8000/docs"
  echo "   （提示：接入国内版扣子插件建议使用 HTTPS，绑定域名后重跑：bash deploy/deploy_tencent_ubuntu.sh 你的域名）"
fi
