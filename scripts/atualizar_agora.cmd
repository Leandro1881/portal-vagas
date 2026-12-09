@echo off
rem Atualizacao manual do portal local: coleta agora (sem cache) e abre o site.
echo Coletando vagas... (1 a 3 minutos)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_daily.ps1" -Forcar
start "" "%~dp0..\site\index.html"
