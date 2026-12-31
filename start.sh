#!/bin/bash
set -e

# Simple Python Startup for Orion Music Bot
cd /home/container

# 1. Setup Python Environment
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python -m venv venv
fi

source venv/bin/activate

# 2. Install Dependencies
echo "📦 Installing Dependencies..."
pip install -U pip
pip install -r requirements.txt

# 3. Weekly DB Cleanup (removes queue/history rows older than 7 days)
python -m db.cleanup

# 4. Start Bot
echo "✅ Starting Orion Music Bot..."
echo "Server Started Successfully! ✅"
exec python bot.py
