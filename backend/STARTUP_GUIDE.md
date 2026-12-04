# 学迹 · 组委会华为云联调手册

组委会测试要求：**业务数据落在华为云 RDS**，`/api/health` 的 `database` 应为 `rds`。

## 1. 准备 `backend/.env.cloud`

```bash
cd backend
copy .env.cloud.example .env.cloud   # Windows
# cp .env.cloud.example .env.cloud  # macOS / Linux
```

至少填写：

| 变量 | 说明 |
| --- | --- |
| `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` | IAM 访问密钥 |
| `CLOUD_PROJECT_ID` | 区域项目 ID（如 cn-north-4） |
| `CLOUD_REGION` | 默认 `cn-north-4` |
| `RDS_HOST` | RDS 公网地址 |
| `RDS_PORT` / `RDS_USER` / `RDS_PASSWORD` / `RDS_DATABASE` | 库连接 |

若实例已存在但本机连不上，可在填好 AK/SK 与安全组后执行：

```bash
python scripts/reconnect_rds.py
```

脚本会绑定/确认公网 EIP，并把当前出口 IP 放行到安全组 3306，写回 `RDS_HOST`。

计费资源释放后，评委或队员用同一条命令把 RDS、DCS、ELB 和云主机建回来。VPC、子网、安全组、密钥对以及 `.env.cloud` 里的口令要留下，脚本不会覆盖整份配置。

```bash
cd backend
python scripts/reproduce_cloud.py
```

- 同一华为云账号、且 RDS 仍在回收站（默认保留 7 天）：恢复 `xueji-mysql`，演示数据还在。恢复成功后不要执行 `python -m app.seed --reset`。
- 评委使用自己的账号，或回收站已经没有这台库：按 MySQL 8.0、`rds.mysql.x1.large.2`、40GB 新建空库，再在仓库根目录执行 `start.bat` 导入演示数据。
- Redis 5.0 不能直接绑公网，脚本会创建 DCS 并用 ELB 放出 6379。
- 云主机规格 `s6.small.1`，系统 Ubuntu 22.04，装好当前仓库的后端和前端。公网地址每次重建都会变，写在 `backend/.xueji-app.addr`。
- 验收看 `GET /api/health`：`database` 为 `rds`，`cache` 为 `redis`。

评委自己的账号：把 `.env.cloud.example` 复制为 `backend/.env.cloud`，填入该账号的 AK/SK、项目 ID、VPC、子网、安全组，再执行上面的命令。不要执行 `provision_cloud.py --apply`，它会整份覆盖 `.env.cloud`。

## 2. 一键启动

仓库根目录：

```bat
start.bat
```

或：

```bash
chmod +x start.sh && ./start.sh
```

脚本会：安装 `requirements.txt` + `requirements-cloud.txt` → 向 **RDS** 写入演示数据 → 启动服务。  
未找到 `.env.cloud` 时直接退出，避免误跑到本机 SQLite。

## 3. 验收标准

| 检查 | 期望 |
| --- | --- |
| 打开 http://127.0.0.1:8000 | 登录页可打开 |
| 账号 | `demo` / `demo1234` |
| `GET /api/health` | `"database":"rds"` |
| 系统接入页 | RDS 状态正常，显示延迟与版本 |
| 顶栏 | 学习数据 · 云端已同步（或等价云同步文案） |

交互文档：http://127.0.0.1:8000/docs

## 4. 安全组

本机（或组委会出口 IP）必须能访问 RDS `3306`。换网络后若超时，再跑一次 `python scripts/reconnect_rds.py`。

## 5. 可选云能力

| 能力 | 配置 | 未开通时 |
| --- | --- | --- |
| DCS Redis | `REDIS_HOST` 等 | 内存缓存，页面如实标注 |
| OCR / SIS / OBS | 对应 endpoint 与 SDK | `not_configured` / 浏览器降级 |
| DeepSeek 文案 | `LLM_*` | 规则引擎兜底 |

主链路（计划、错题、周报、驾驶舱、漏洞地图等）在 **仅 RDS** 时即可完整复现。
