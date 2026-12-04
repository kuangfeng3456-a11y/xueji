@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "OUT=%~dp0xueji-source-submit.zip"
echo 正在打包组委会复现源码（排除密钥与本地数据）...

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "$root = (Resolve-Path '.').Path;" ^
  "$out = Join-Path $root 'xueji-source-submit.zip';" ^
  "$staging = Join-Path $env:TEMP ('xueji-submit-' + [guid]::NewGuid().ToString('N'));" ^
  "New-Item -ItemType Directory -Path $staging | Out-Null;" ^
  "$xd = @('/XD','.git','node_modules','.venv','venv','__pycache__','.pytest_cache','uploads','.mypy_cache','.ruff_cache','htmlcov');" ^
  "$xf = @('/XF','.env','.env.cloud','*.db','*.db-journal','*.log','*.pyc','xueji-source-submit.zip');" ^
  "& robocopy $root $staging /E /NFL /NDL /NJH /NJS /nc /ns /np @xd @xf | Out-Null;" ^
  "if ($LASTEXITCODE -ge 8) { throw ('robocopy failed: ' + $LASTEXITCODE) };" ^
  "if (Test-Path $out) { Remove-Item -LiteralPath $out -Force };" ^
  "Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $out -CompressionLevel Optimal;" ^
  "Remove-Item -LiteralPath $staging -Recurse -Force;" ^
  "$count = (Add-Type -AssemblyName System.IO.Compression.FileSystem -PassThru | Out-Null; [IO.Compression.ZipFile]::OpenRead($out).Entries.Count);" ^
  "Write-Output ('OK ' + $out);" ^
  "Write-Output ('entries=' + $count)"

if errorlevel 1 (
  echo 打包失败。
  exit /b 1
)

echo.
echo 已生成：%OUT%
echo 源码包不含密钥。组委会联调还需单独提供 backend\.env.cloud（含 RDS 连接）。
echo 评委：解压 → 放入 .env.cloud → start.bat → 账号 demo / demo1234 → /api/health 为 database=rds。
exit /b 0
