# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Presets of both amplifiers: read, check, convert and write. Only files and bytes, no network.

A preset is a dictionary: {"amp": "CVR" or "IPD", "name", "kanaele": [...], "basis": base64}.
"basis" holds the original data. Only fields that differ from it are written, everything else stays
byte for byte as it was. The German field names are stored in preset files and sent to the browser.
"""
