@echo off
rem Usage: validate-daily.bat daily.json
rem Prints "ok" (exit 0) or one "path: problem" line per error (exit 1). Bad JSON or missing jq: exit 2.
if "%~1"=="" (echo usage: %~nx0 daily.json 1>&2 & exit /b 2)
where jq >nul 2>nul || (echo jq not found: winget install jqlang.jq 1>&2 & exit /b 2)
jq -r -f "%~dp0validate-daily.jq" "%~1"
rem jq parse-error codes differ by version (2 or 5): fold every non-validation failure into 2.
if errorlevel 2 exit /b 2
exit /b %ERRORLEVEL%
