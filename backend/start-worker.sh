#!/bin/bash

# CopyTrader Worker Startup Script
# Runs the background monitoring worker

echo "🚀 Starting CopyTrader Worker..."
echo "This will:"
echo "  1. Every 10 seconds: Poll tracked traders for new trades"
echo "  2. Match detected trades to US markets"
echo "  3. Run risk checks (expiration, price, exposure, duplicates)"
echo "  4. Create copy opportunities for eligible trades"
echo ""
echo "Press Ctrl+C to stop"
echo ""

python worker.py
