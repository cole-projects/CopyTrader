#!/usr/bin/env python3
"""
Script to add market mappings for copy-trading.

Before running:
  1. Start the backend: cd backend && ./start.sh
  2. Run this script: python3 scripts/add_market_mappings.py

Example market mappings (replace with real market IDs):
  International market → US market slug
  0x123abc...         → "trump-2024-win"
  0x456def...         → "btc-eoy-2024"
"""

import sys
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

# Example mappings (replace with real data)
EXAMPLE_MAPPINGS = [
    {
        "international_market_id": "0xf3b2fb0cac19d39e4f4d50c3f6c8d6e1a2b3c4d5",
        "us_market_id": "will-trump-win-2024",
        "event_name": "Will Trump Win 2024 Presidential Election?",
        "outcome": "Yes",
        "verification_notes": "Verified exact match: title, outcome, settlement rules",
    },
    {
        "international_market_id": "0xf3b2fb0cac19d39e4f4d50c3f6c8d6e1a2b3c4d5",
        "us_market_id": "will-trump-win-2024",
        "event_name": "Will Trump Win 2024 Presidential Election?",
        "outcome": "No",
        "verification_notes": "Verified exact match: title, outcome, settlement rules",
    },
]


def add_mappings(mappings: list[dict], backend_url: str = "http://localhost:8000"):
    """Add market mappings via API."""
    client = httpx.Client()

    for mapping in mappings:
        try:
            response = client.post(
                f"{backend_url}/api/markets/mappings",
                json=mapping,
                timeout=10,
            )
            response.raise_for_status()
            data = response.json()
            print(f"✓ {data['message']}")
        except Exception as e:
            print(f"✗ Failed to add mapping: {e}")

    client.close()


def list_mappings(backend_url: str = "http://localhost:8000"):
    """List all mappings."""
    client = httpx.Client()

    try:
        response = client.get(f"{backend_url}/api/markets/mappings", timeout=10)
        response.raise_for_status()
        data = response.json()

        print(f"\n📊 Market Mappings Summary")
        print(f"  Total: {data['total']}")
        print(f"  Verified: {data['verified']}")
        print()

        if data["mappings"]:
            print("Verified mappings (ready to copy):")
            for m in data["mappings"]:
                if m["is_verified"]:
                    print(
                        f"  {m['international_market_id'][:8]}... / {m['outcome']:3} "
                        f"→ {m['us_market_id']}"
                    )
    except Exception as e:
        print(f"✗ Failed to list mappings: {e}")

    client.close()


if __name__ == "__main__":
    print("Market Mapping Manager\n")

    if len(sys.argv) > 1 and sys.argv[1] == "list":
        list_mappings()
    else:
        print("Adding example mappings...")
        add_mappings(EXAMPLE_MAPPINGS)
        print("\nRun `python3 scripts/add_market_mappings.py list` to view all mappings")
