#!/bin/bash
# 依赖从华为云镜像安装。调用时应用代码和 .env 已经在 /opt/xueji。
set -euo pipefail
pkill -f "pip install" || true
sleep 1
/opt/xueji/backend/.venv/bin/pip install -r /opt/xueji/backend/requirements.txt \
  -i https://mirrors.huaweicloud.com/repository/pypi/simple \
  --trusted-host mirrors.huaweicloud.com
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
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  if curl -fsS --max-time 8 http://127.0.0.1:8000/api/health; then
    echo
    echo service_up
    exit 0
  fi
  sleep 3
done
systemctl status xueji --no-pager -l | head -n 40 || true
journalctl -u xueji -n 50 --no-pager || true
exit 1
