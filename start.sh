#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PORT="${1:-8000}"

# 组委会华为云联调：固定演示口令；有 .env.cloud 时禁止静默回退 SQLite
export SEED_DEMO_PASSWORD="${SEED_DEMO_PASSWORD:-demo1234}"
export DEMO_HINT="${DEMO_HINT:-demo / demo1234}"

if [ ! -f backend/.env.cloud ]; then
  echo "[错误] 未找到 backend/.env.cloud"
  echo "组委会联调需连接华为云：请复制 backend/.env.cloud.example 为 backend/.env.cloud"
  echo "填写 AK/SK、CLOUD_PROJECT_ID，以及已开通的 RDS_* 连接信息后重试。"
  echo "也可先执行：cd backend && python scripts/reconnect_rds.py"
  exit 2
fi

export ALLOW_SQLITE_FALLBACK="${ALLOW_SQLITE_FALLBACK:-false}"

if [ ! -f frontend/dist/index.html ]; then
  echo "[1/4] 构建前端..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
else
  echo "[1/4] 前端已构建，跳过"
fi

echo "[2/4] 安装后端与华为云 SDK..."
python -m pip install -r backend/requirements.txt -q
python -m pip install -r backend/requirements-cloud.txt -q

echo "[3/4] 初始化演示数据到华为云 RDS..."
echo "演示账号：demo / ${SEED_DEMO_PASSWORD}"
cd backend
python -m app.seed --reset

echo "[4/4] 启动服务（数据写入华为云 RDS）..."
python run.py --port "$PORT"
