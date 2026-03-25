#!/usr/bin/env bash
set -e

echo "🐝 Bootstrapping MasbeeAI environment..."

if [ ! -d ".venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv .venv
fi

echo "🔄 Activating virtual environment..."
source .venv/bin/activate

echo "⬇️ Installing dependencies..."
pip install --upgrade pip
pip install -e ".[dev]"

if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        echo "📄 Creating .env from .env.example..."
        cp .env.example .env
        echo "⚠️  Please update .env with your ANTHROPIC_API_KEY"
    else
        echo "⚠️  Warning: .env.example not found."
    fi
fi

echo "✅ Environment ready! Run 'source .venv/bin/activate' to use it."
