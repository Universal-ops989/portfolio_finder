@echo off
rem Portfolio Finder launcher for Windows.
rem Double-click this file (or run it from a terminal) to start the backend API
rem and the dashboard, each in its own window, then open the dashboard in your
rem browser. Close those two windows (or press Ctrl+C in them) to stop the app.
rem
rem The first run also sets everything up: it creates backend\.venv, installs
rem the Python packages and installs the frontend's node_modules.

setlocal EnableExtensions

rem --- Ports ---------------------------------------------------------------
rem Change these if something else on your machine already uses them.
set "FRONTEND_PORT=3001"
set "BACKEND_PORT=8001"

set "ROOT=%~dp0"
set "BACKEND_DIR=%ROOT%backend"
set "FRONTEND_DIR=%ROOT%frontend"
set "VENV_PY=%BACKEND_DIR%\.venv\Scripts\python.exe"

rem The dashboard calls the API at this address, and the API accepts requests
rem from the dashboard's address. These override any value in .env.
set "NEXT_PUBLIC_API_URL=http://localhost:%BACKEND_PORT%"
set "CORS_ORIGINS=http://localhost:%FRONTEND_PORT%,http://127.0.0.1:%FRONTEND_PORT%"

title Portfolio Finder launcher
echo.
echo  Portfolio Finder
echo  ================
echo.

rem --- Requirements ----------------------------------------------------------
where node >nul 2>nul || (
    echo [ERROR] Node.js was not found. Install Node.js 20 or newer from https://nodejs.org
    goto :fail
)
if not exist "%VENV_PY%" (
    where python >nul 2>nul || (
        echo [ERROR] Python was not found. Install Python 3.11 or newer from https://www.python.org
        goto :fail
    )
)

rem --- Ports must be free ----------------------------------------------------
call :check_port %BACKEND_PORT% backend || goto :fail
call :check_port %FRONTEND_PORT% frontend || goto :fail

rem --- First-run setup -------------------------------------------------------
if not exist "%VENV_PY%" (
    echo Setting up the Python environment. This only happens once...
    python -m venv "%BACKEND_DIR%\.venv" || goto :fail
    "%VENV_PY%" -m pip install --upgrade pip >nul
    "%VENV_PY%" -m pip install -r "%BACKEND_DIR%\requirements.txt" || goto :fail
    echo.
    echo Installing the Chromium browser for JavaScript-rendered sites (optional^)...
    "%VENV_PY%" -m playwright install chromium || echo [WARN] Chromium was not installed. Static sites still work.
    echo.
)
if not exist "%FRONTEND_DIR%\node_modules" (
    echo Installing frontend packages. This only happens once...
    pushd "%FRONTEND_DIR%"
    call npm install || (popd & goto :fail)
    popd
    echo.
)

rem --- Start both servers ----------------------------------------------------
echo Starting the backend on http://localhost:%BACKEND_PORT% ...
start "Portfolio Finder - Backend (port %BACKEND_PORT%)" /d "%BACKEND_DIR%" cmd /k ""%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port %BACKEND_PORT%"

echo Starting the dashboard on http://localhost:%FRONTEND_PORT% ...
start "Portfolio Finder - Dashboard (port %FRONTEND_PORT%)" /d "%FRONTEND_DIR%" cmd /k "npx next dev --webpack -p %FRONTEND_PORT%"

rem --- Wait for the dashboard, then open it ----------------------------------
echo.
echo Waiting for the dashboard to be ready...
set /a TRIES=0
:wait
set /a TRIES+=1
curl.exe -s -o nul "http://localhost:%FRONTEND_PORT%/" && goto :ready
if %TRIES% geq 120 (
    echo [WARN] The dashboard did not answer after 2 minutes. Check its window for errors.
    goto :done
)
ping -n 2 127.0.0.1 >nul
goto :wait

:ready
start "" "http://localhost:%FRONTEND_PORT%"

:done
echo.
echo  Dashboard:  http://localhost:%FRONTEND_PORT%
echo  API docs:   http://localhost:%BACKEND_PORT%/docs
echo.
echo  To stop the app, close the "Portfolio Finder - Backend" and
echo  "Portfolio Finder - Dashboard" windows.
echo.
endlocal
exit /b 0

rem --- Helpers ----------------------------------------------------------------
:check_port
netstat -ano -p tcp | findstr /r /c:":%1 .*LISTENING" >nul
if errorlevel 1 exit /b 0
echo [ERROR] Port %1 is already in use, so the %2 cannot start.
echo         Is Portfolio Finder already running? If not, change %2 port
echo         at the top of start.bat.
exit /b 1

:fail
echo.
echo Portfolio Finder did not start.
pause
endlocal
exit /b 1
