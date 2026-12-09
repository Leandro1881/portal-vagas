# Execução diária local (Windows). Agende com o Agendador de Tarefas (ver README).
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force -Path "data\reports" | Out-Null
$env:PYTHONIOENCODING = "utf-8"
$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"=== $stamp ===" | Out-File -FilePath "data\reports\agendado.log" -Append -Encoding utf8
python -m vagas.run 2>&1 | Out-File -FilePath "data\reports\agendado.log" -Append -Encoding utf8
