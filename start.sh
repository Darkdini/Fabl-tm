#!/usr/bin/env sh
# Третий мир: Война Королей — запуск сервера (Termux / Linux / macOS).
# Требуется только Python 3 (в Termux: pkg install python).
cd "$(dirname "$0")"
PORT="${1:-8080}"
if command -v termux-open-url >/dev/null 2>&1; then
  (sleep 2; termux-open-url "http://localhost:$PORT") &
fi
exec python3 server/main.py "$PORT"
