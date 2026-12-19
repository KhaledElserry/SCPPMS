#!/bin/sh
cd "$(dirname "$0")"
(sleep 1; command -v xdg-open >/dev/null && xdg-open http://127.0.0.1:8765 || open http://127.0.0.1:8765) 2>/dev/null &
exec python3 -m scppms.web --demo --db scppms.db --port 8765
