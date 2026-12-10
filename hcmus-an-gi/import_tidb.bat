@echo off
chcp 65001 >nul
setlocal

REM === Thong tin TiDB Cloud ===
set HOST=gateway01.ap-southeast-1.prod.aws.tidbcloud.com
set PORT=4000
set USER=3FzH7n2LqeSmnsi.root
set DB=hcmus_an_gi
set MYSQLBIN=C:\xampp\mysql\bin
set SQLFILE=%~dp0hcmus_an_gi_full.sql
set BACKUP=%~dp0backup_tidb_%DATE:~-4%%DATE:~3,2%%DATE:~0,2%.sql

if not exist "%SQLFILE%" (
  echo [LOI] Khong tim thay %SQLFILE%
  echo Hay dat file hcmus_an_gi_full.sql cung thu muc voi file .bat nay.
  pause & exit /b 1
)
if not exist "%MYSQLBIN%\mysql.exe" (
  echo [LOI] Khong tim thay %MYSQLBIN%\mysql.exe - sua bien MYSQLBIN cho dung thu muc XAMPP.
  pause & exit /b 1
)

set /p MYSQL_PWD=Nhap password TiDB:
cls

echo [1/3] Tao database neu chua co...
"%MYSQLBIN%\mysql.exe" -h %HOST% -P %PORT% -u %USER% --ssl -e "CREATE DATABASE IF NOT EXISTS %DB% CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
if errorlevel 1 goto :fail

echo [2/3] Backup DB hien tai -^> %BACKUP%
"%MYSQLBIN%\mysqldump.exe" -h %HOST% -P %PORT% -u %USER% --ssl --single-transaction --no-tablespaces --default-character-set=utf8mb4 %DB% > "%BACKUP%"
if errorlevel 1 goto :fail

echo [3/3] Import hcmus_an_gi_full.sql vao TiDB...
"%MYSQLBIN%\mysql.exe" -h %HOST% -P %PORT% -u %USER% --ssl --default-character-set=utf8mb4 %DB% < "%SQLFILE%"
if errorlevel 1 goto :fail

echo.
echo Kiem tra so dong:
"%MYSQLBIN%\mysql.exe" -h %HOST% -P %PORT% -u %USER% --ssl %DB% -e "SELECT (SELECT COUNT(*) FROM places) AS places, (SELECT COUNT(*) FROM dishes) AS dishes, (SELECT COUNT(*) FROM place_walk_distance) AS walk_dist;"
echo.
echo === XONG ===
set MYSQL_PWD=
pause
exit /b 0

:fail
set MYSQL_PWD=
echo.
echo [LOI] Buoc tren that bai. Chup man hinh loi gui lai de xu ly.
pause
exit /b 1
