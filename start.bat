@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set PORT=8000
if not "%~1"=="" set PORT=%~1

rem 组委会华为云联调：固定演示口令；有 .env.cloud 时禁止静默回退 SQLite
if not defined SEED_DEMO_PASSWORD set SEED_DEMO_PASSWORD=demo1234
if not defined DEMO_HINT set "DEMO_HINT=demo / demo1234"

if not exist "backend\.env.cloud" (
  echo [错误] 未找到 backend\.env.cloud
  echo 组委会联调需连接华为云：请复制 backend\.env.cloud.example 为 backend\.env.cloud
  echo 填写 AK/SK、CLOUD_PROJECT_ID，以及已开通的 RDS_* 连接信息后重试。
  echo 也可先执行：cd backend ^&^& python scripts\reconnect_rds.py
  exit /b 2
)

if not defined ALLOW_SQLITE_FALLBACK set ALLOW_SQLITE_FALLBACK=false

echo [1/5] 检查题库服务 tikuAdapter...
set "TIKU_DIR=%~dp0external\tikuAdapter"
set "TIKU_EXE=%TIKU_DIR%\tikuAdapter.exe"
netstat -ano | findstr /R /C:":8060 .*LISTENING" >nul 2>&1
if not errorlevel 1 (
  echo 题库已在 8060 端口运行
) else (
  if not exist "%TIKU_EXE%" (
    echo 未找到 tikuAdapter.exe，出题将回退到模型或内置题库。
  ) else (
    echo 正在启动题库服务...
    start "tikuAdapter" /MIN /D "%TIKU_DIR%" tikuAdapter.exe
    powershell -NoProfile -Command "for ($i=0; $i -lt 20; $i++) { Start-Sleep -Milliseconds 500; try { $r = Invoke-WebRequest -Uri http://127.0.0.1:8060 -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } } catch {} }; exit 1"
    if errorlevel 1 (
      echo 题库启动超时，请稍后打开 http://127.0.0.1:8060 检查
    ) else (
      echo 题库已启动：http://127.0.0.1:8060
    )
  )
)

if not exist "frontend\dist\index.html" (
  echo [2/5] 构建前端...
  pushd frontend
  call npm install --no-audit --no-fund
  if errorlevel 1 goto :error
  call npm run build
  if errorlevel 1 goto :error
  popd
) else (
  echo [2/5] 前端已构建，跳过
)

echo [3/5] 安装后端与华为云 SDK...
python -m pip install -r backend\requirements.txt -q
if errorlevel 1 goto :error
python -m pip install -r backend\requirements-cloud.txt -q
if errorlevel 1 (
  echo 华为云 SDK 安装失败，组委会联调无法完成 RDS 探活。
  goto :error
)

echo [4/5] 初始化演示数据到华为云 RDS...
echo 演示账号：demo / %SEED_DEMO_PASSWORD%
cd backend
python -m app.seed --reset
if errorlevel 1 goto :error

echo [5/5] 启动服务（数据写入华为云 RDS）...
python run.py --port %PORT%
goto :eof

:error
echo 启动失败。请确认 backend\.env.cloud 中 RDS 可从本机访问，安全组已放行 3306。
exit /b 1
