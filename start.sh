#!/bin/bash
set -e

# Simple Python Startup for Orion Music Bot
cd /home/container

# 1. Pull Latest Changes from GitHub
if [ -d ".git" ]; then
    BRANCH="${GIT_BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
    echo "🔄 Pulling latest changes from origin/$BRANCH..."
    git pull --ff-only origin "$BRANCH" || echo "⚠️ Git pull skipped or failed; continuing with local code."
fi

# 2. Setup Python Environment
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python -m venv venv
fi

source venv/bin/activate

# 3. Install Dependencies
echo "📦 Installing Dependencies..."
pip install -U pip
pip install -r requirements.txt

# 4. Weekly DB Cleanup (removes queue/history rows older than 7 days)
python -m db.cleanup

# 5. Start Bot
echo "✅ Starting Orion Music Bot..."
echo "Server Started Successfully! ✅"
exec python bot.py
