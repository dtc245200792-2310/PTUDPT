@echo off
setlocal
cd /d "%~dp0"

echo Đang khởi động các dịch vụ...
docker compose up -d --no-build --remove-orphans
if errorlevel 1 (
  echo Chưa có image hoặc image bị thiếu. Đang build lần đầu...
  docker compose up --build -d --wait --wait-timeout 180
)
if errorlevel 1 (
  echo Khởi động thất bại. Xem lỗi bằng: docker compose ps
  exit /b 1
)

echo.
echo Đang chờ giao diện sẵn sàng...
set READY=
for /L %%i in (1,1,30) do (
  curl.exe -fsS http://localhost:8000/docs >nul 2>&1 && set READY=1 && goto READY
  timeout /t 1 /nobreak >nul
)
:READY
echo Ứng dụng: http://localhost:8000
echo RabbitMQ: http://localhost:15672
start "" http://localhost:8000
