@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Lines before "chcp 65001" must stay ASCII: cmd reads them with the old code page.
set "OLD_CP="
for /f "tokens=2 delims=:" %%a in ('chcp') do set /a OLD_CP=%%a 2>nul
chcp 65001 >nul

rem 실습 시작 파일. Python이 없어도 실행되는 시작점이다.
rem 하는 일: 한글 출력 맞추기 -> 실습 폴더로 이동 -> 위치 확인 -> Python 찾기 -> 버전 확인 -> start.py 실행.
rem 환경 준비, Codex 확인, 사이트 띄우기는 start.py가 한다.
rem 이 파일은 UTF-8(BOM 없음), Windows 줄바꿈(CRLF)으로 저장한다.
rem 시작할 때의 코드 페이지(OLD_CP)는 끝날 때 되돌린다.

echo.
echo [1/6] 화면 글자를 맞추는 중...

echo [2/6] 실습 폴더로 이동하는 중...
set "HERE=%~dp0"
if "%HERE:~0,2%"=="\\" goto network_folder
cd /d "%HERE%" 2>nul
if errorlevel 1 goto cannot_move
echo        위치: "%CD%"

echo [3/6] 실습 파일이 모두 있는지 확인하는 중...
if not exist "start.py" goto missing_files
if not exist "runner\" goto missing_files
if not exist "site\" goto missing_files
if not exist "parking-repo\" goto missing_files

echo [4/6] Python을 찾는 중...
set "PY="
set "PY_VER="
set "OLD_VER="
call :try_python py -3
if defined PY goto found_python
call :try_python python
if defined PY goto found_python
goto no_python

:found_python
echo [5/6] Python 버전을 확인하는 중... %PY_VER% (%PY%)

echo [6/6] 실습 프로그램을 시작하는 중...
echo.
%PY% start.py %*
set "CODE=%ERRORLEVEL%"
rem start.py의 종료 코드: 0 정상 종료 또는 취소, 2 이유와 할 일을 이미 안내하고 멈춤, 그 밖은 예상하지 못한 오류.
if "%CODE%"=="0" goto finish
if "%CODE%"=="2" goto stop_with_code
goto program_failed

rem ---------------------------------------------------------------------------
rem Python 후보 하나를 시험한다. 실제로 실행되고 3.10 이상이면 PY에 남긴다.
rem Microsoft Store를 여는 가짜 python은 실행이 실패하므로 여기서 걸러진다.
:try_python
%* -c "import sys" >nul 2>&1
if errorlevel 1 exit /b 0
set "CANDIDATE_VER="
for /f "delims=" %%v in ('%* -c "import sys; print(sys.version.split()[0])" 2^>nul') do set "CANDIDATE_VER=%%v"
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    set "OLD_VER=%CANDIDATE_VER%"
    exit /b 0
)
set "PY=%*"
set "PY_VER=%CANDIDATE_VER%"
exit /b 0

rem ---------------------------------------------------------------------------
:network_folder
echo.
echo 네트워크 폴더에서는 실행할 수 없습니다.
echo 실습 폴더를 내 PC(예: C:\Practice_1)로 복사한 뒤, 그 안의 start.bat을 다시 실행하세요.
echo        지금 위치: "%HERE%"
goto stop

:cannot_move
echo.
echo 실습 폴더로 이동하지 못했습니다.
echo        위치: "%HERE%"
echo 실습 폴더를 C:\ 바로 아래처럼 짧은 경로로 옮긴 뒤 다시 실행하세요.
goto stop

:missing_files
echo.
echo 실습에 필요한 파일이 이 폴더에 없습니다.
echo        지금 위치: "%CD%"
echo "%CD%" | find /i ".zip" >nul
if not errorlevel 1 (
    echo 압축 파일 안에서 바로 실행한 것 같습니다.
    echo 압축 파일을 마우스 오른쪽 버튼으로 눌러 "압축 풀기"를 한 뒤, 풀린 폴더의 start.bat을 실행하세요.
    goto stop
)
echo 실습 폴더 전체를 받았는지, start.bat을 다른 곳으로 옮기지 않았는지 확인하세요.
goto stop

:no_python
echo.
if defined OLD_VER (
    echo 설치된 Python의 버전이 낮습니다: %OLD_VER%
) else (
    echo Python을 찾지 못했습니다.
)
echo 이 실습에는 Python 3.10 이상이 필요합니다.
echo Python 3.10 이상을 설치한 뒤 이 파일을 다시 실행하세요. 설치가 어려우면 진행자에게 알려 주세요.
goto stop

:program_failed
echo.
echo 실습 프로그램이 오류로 끝났습니다(종료 코드 %CODE%).
echo 위에 나온 내용을 진행자에게 보여 주세요.
goto stop_with_code

rem ---------------------------------------------------------------------------
:stop
set "CODE=1"
:stop_with_code
echo.
echo 아무 키나 누르면 창을 닫습니다.
pause >nul
goto finish

:finish
if defined OLD_CP chcp %OLD_CP% >nul
endlocal & exit /b %CODE%
