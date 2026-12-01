@echo off
rem Delete every ingested chunk from the pgvector database.
rem
rem   scripts\reset_db_state.bat          empty the table (keeps its embedding size)
rem   scripts\reset_db_state.bat --drop   drop the table; the api recreates it on the
rem                                       next run (use this after changing EMBED_DIM)
setlocal

set CONTAINER=postgres
set DB=ragdb
set TABLE=chunks

if "%~1"=="" (
    set "SQL=TRUNCATE %TABLE% RESTART IDENTITY;"
) else if "%~1"=="--drop" (
    set "SQL=DROP TABLE IF EXISTS %TABLE%;"
) else (
    echo usage: %~nx0 [--drop] 1>&2
    exit /b 2
)

echo Running on %CONTAINER%/%DB%: %SQL%
docker exec %CONTAINER% psql -v ON_ERROR_STOP=1 -U postgres -d %DB% -c "%SQL%"
exit /b %ERRORLEVEL%
