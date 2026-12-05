"""Curated WBS codes found in RB_DocCard but absent from the reference table.

Descriptions are concise working labels inferred from document titles in
RB_DocCard. They are intentionally marked as inferred in the report and
should be confirmed by the WBS owner.
"""

from __future__ import annotations

WBS_BACKFILL: dict[str, str] = {
    "0000": "General / Project-wide",
    "2810": "Radio coverage",
    "3142": "Coarse ore reclaim",
    "3250": "HPGR building",
    "3511": "Moly roughing flotation",
    "5360": "Stormwater reclaim pipeline",
    "7260": "Pevek operations complex",
    "7415": "Raw water pipeline",
    "7812": "Inter-site roads",
    "7813": "Fencing",
    "7814": "Perimeter security lighting",
    "7842": "Warehouse area marine cargo front (HVAC)",
    "7852": "Seawater intake cost estimates",
    "7853": "Seawater intake pumping station",
    "7854": "Watchman at gangway module",
    "8215": "Vehicle maintenance inspection pit",
    "8225": "Support facilities metal structures",
}
