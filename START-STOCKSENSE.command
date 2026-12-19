#!/usr/bin/env bash
# StockSense AI: one-click start for Mac (and Linux).
# Double-click this file (Mac), or run:  bash START-STOCKSENSE.command
# Needs Docker Desktop: https://www.docker.com/products/docker-desktop/
cd "$(dirname "$0")" || exit 1
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
pause() { printf '\nPress Enter to close this window.'; read -r _; }

if ! command -v docker >/dev/null 2>&1; then
  say "Docker Desktop is not installed."
  echo "1. Download and install it from https://www.docker.com/products/docker-desktop/"
  echo "2. Open Docker Desktop once and wait until it says it is running."
  echo "3. Double-click START-STOCKSENSE again."
  (command -v open >/dev/null && open "https://www.docker.com/products/docker-desktop/") || true
  pause; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  say "Starting Docker Desktop..."
  (command -v open >/dev/null && open -a Docker) || true
  for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 3; done
  docker info >/dev/null 2>&1 || { say "Docker is not running. Open Docker Desktop, wait until it is running, then try again."; pause; exit 1; }
fi

rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }
if [ ! -f backend/.env ]; then
  say "First start: creating secure settings..."
  DBPW=$(rand 24); SECRET=$(rand 64); ADMINPW="Admin-$(rand 10)"
  FERNET=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_')
  printf 'DB_PASSWORD=%s\nWITH_YOLO=0\nWEB_PORT=8080\n' "$DBPW" > .env
  sed -e "s#^ENVIRONMENT=.*#ENVIRONMENT=production#" \
      -e "s#^DATABASE_URL=.*#DATABASE_URL=postgresql+psycopg://stock:$DBPW@db:5432/stockai#" \
      -e "s#^SECRET_KEY=.*#SECRET_KEY=$SECRET#" \
      -e "s#^ENCRYPTION_KEY=.*#ENCRYPTION_KEY=$FERNET#" \
      -e "s#^COOKIE_SECURE=.*#COOKIE_SECURE=false#" \
      -e "s#^CORS_ORIGINS=.*#CORS_ORIGINS=http://localhost:8080#" \
      -e "s#^FRONTEND_URL=.*#FRONTEND_URL=http://localhost:8080#" \
      -e "s#^BOOTSTRAP_SUPER_ADMIN_EMAIL=.*#BOOTSTRAP_SUPER_ADMIN_EMAIL=admin@stocksense.local#" \
      -e "s#^BOOTSTRAP_SUPER_ADMIN_PASSWORD=.*#BOOTSTRAP_SUPER_ADMIN_PASSWORD=$ADMINPW#" \
      backend/.env.example > backend/.env
  cat > FIRST-LOGIN.txt <<TXT
StockSense AI - first sign-in (keep this file private)

Open:      http://localhost:8080
Username:  superadmin
Password:  $ADMINPW

1. Sign in, then go to Super Admin > Companies > Create company.
2. Sign out and sign in as the company admin you created.
3. Product Management > Train Object: add 3-10 photos of each product.
4. AI Chatbot Training > Product / Object Training > Train.
5. Start Capture > "Use this laptop's camera" > Start, then hold a product inside the box.

Keep backend/.env safe: it holds the keys that protect saved passwords.
TXT
  say "Your sign-in details are in FIRST-LOGIN.txt (username superadmin, password $ADMINPW)"
fi

say "Starting StockSense AI (the first start downloads and builds everything: 5-15 minutes)..."
docker compose up -d --build || { say "Start failed. See the messages above, or TROUBLESHOOTING in docs/."; pause; exit 1; }
say "Waiting for the app to be ready..."
for _ in $(seq 1 100); do curl -fs http://localhost:8080/api/health >/dev/null 2>&1 && break; sleep 3; done
if curl -fs http://localhost:8080/api/health >/dev/null 2>&1; then
  say "StockSense AI is running at http://localhost:8080"
  (command -v open >/dev/null && open http://localhost:8080) || (command -v xdg-open >/dev/null && xdg-open http://localhost:8080) || true
  [ -f FIRST-LOGIN.txt ] && echo "Sign-in details: FIRST-LOGIN.txt"
  echo "To stop it later, double-click STOP-STOCKSENSE.command."
else
  say "The app did not answer yet. Run 'docker compose logs api' to see why."
fi
pause
