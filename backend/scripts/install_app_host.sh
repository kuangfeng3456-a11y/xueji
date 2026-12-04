#!/bin/bash
# 在学迹云主机上安装已打包的后端和前端，并以前台进程之外的系统服务拉起。
# 调用前把 xueji-app.tar 和 xueji-app.env 放到 /root。不打印连接参数。
set -euo pipefail
mkdir -p /opt/xueji
tar -xf /root/xueji-app.tar -C /opt/xueji
install -m 600 /root/xueji-app.env /opt/xueji/backend/.env.cloud
if ! grep -q '^SECRET_KEY=' /opt/xueji/backend/.env.cloud; then
  echo "SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" >> /opt/xueji/backend/.env.cloud
fi
export DEBIAN_FRONTEND=noninteractive
for _ in 1 2 3 4 5 6; do
  if apt-get update && apt-get install -y python3 python3-venv python3-pip; then
    break
  fi
  echo "等待软件源锁"
  sleep 15
done
python3 -m venv /opt/xueji/backend/.venv
PIP_MIRROR="https://mirrors.huaweicloud.com/repository/pypi/simple"
PIP_HOST="mirrors.huaweicloud.com"
/opt/xueji/backend/.venv/bin/pip install -U pip -i "$PIP_MIRROR" --trusted-host "$PIP_HOST"
/opt/xueji/backend/.venv/bin/pip install -r /opt/xueji/backend/requirements.txt \
  -i "$PIP_MIRROR" \
  --trusted-host "$PIP_HOST"
cat > /etc/systemd/system/xueji.service << 'EOF'
[Unit]
Description=Xueji learning coach
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/xueji/backend
EnvironmentFile=/opt/xueji/backend/.env.cloud
Environment=APP_ENV=production
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONPATH=/opt/xueji/backend
ExecStart=/opt/xueji/backend/.venv/bin/python -u run.py --host 0.0.0.0 --port 8000
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now xueji
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 8 http://127.0.0.1:8000/api/health; then
    echo
    echo service_up
    exit 0
  fi
  sleep 3
done
systemctl status xueji --no-pager -l | head -n 40 || true
journalctl -u xueji -n 40 --no-pager || true
exit 1
