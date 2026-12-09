#!/usr/bin/env sh
# Execução diária local (Linux/macOS). Agende com cron (ver README).
set -e
cd "$(dirname "$0")/.."
mkdir -p data/reports
echo "=== $(date '+%F %T') ===" >> data/reports/agendado.log
python3 -m vagas.run >> data/reports/agendado.log 2>&1
