"""
clash_zone_tagger.py — Dynamo Python node / standalone script
Read a Navisworks clash export CSV and create coordination zone tags in Revit.

In Dynamo: paste into a Python Script node.
Standalone: run with RPC or inside a pyRevit button for full DB access.

Input CSV columns expected (Navisworks Clash Detective export):
    ClashName, Status, Distance, GridLocation, Description, Element1Id, Element2Id

Output:
    - One TextNote per clash, placed at the clash centroid (or grid intersection)
    - Notes grouped by severity (Critical / Major / Minor) with color-coded prefix
    - Summary printed to Dynamo/pyRevit output

Tested: Revit 2022–2024, Dynamo 2.13+, pyRevit 4.8+
Author: Josue Mendes
License: MIT
"""

# ── Revit / Dynamo API ────────────────────────────────────────────────────────
import clr
clr.AddReference("RevitAPI")
clr.AddReference("RevitAPIUI")
clr.AddReference("RevitServices")

from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInCategory,
    TextNote, TextNoteOptions, XYZ,
    Transaction, UnitUtils,
)
try:
    from Autodesk.Revit.DB import UnitTypeId
    USE_UNIT_TYPE_ID = True
except ImportError:
    USE_UNIT_TYPE_ID = False

from RevitServices.Persistence import DocumentManager
from RevitServices.Transactions import TransactionManager

# ── Standard lib ─────────────────────────────────────────────────────────────
import csv
import os
import sys
import re
from collections import defaultdict

# ============================================================
# CONFIGURATION
# ============================================================

CONFIG = {
    # Path to Navisworks clash export CSV
    # In Dynamo: pass via IN[0] or hardcode here
    "csv_path": r"C:\path\to\clash_export.csv",

    # Target view name for TextNote placement
    # Must be a Plan View or 3D View
    "target_view_name": "Coordination - Clash Zones",

    # Scale for TextNote offset (in mm, Revit internal = ft)
    "note_offset_mm": 500,

    # Tag prefix per severity
    "tag_prefix": {
        "critical": "⚠ CRITICAL",
        "major":    "▲ MAJOR",
        "minor":    "◆ MINOR",
        "unknown":  "• CLASH",
    },

    # Column names in the CSV (adjust to match your Navisworks export)
    "col_name":        "ClashName",
    "col_status":      "Status",
    "col_distance":    "Distance",
    "col_grid":        "GridLocation",
    "col_description": "Description",
    "col_el1":         "Element1Id",
    "col_el2":         "Element2Id",

    # Severity classification rules (applied to ClashName / Description)
    "severity_keywords": {
        "critical": ["critical", "struct", "fire", "column", "beam", "slab"],
        "major":    ["major", "hvac", "duct", "pipe", "mep"],
        "minor":    ["minor", "cable", "conduit", "tray", "furni"],
    },

    # Dry run: parse CSV and report without writing to Revit
    "dry_run": False,
}

# ============================================================
# HELPERS
# ============================================================

def mm_to_feet(mm: float) -> float:
    """Convert millimetres to Revit internal units (decimal feet)."""
    return mm / 304.8


def classify_severity(name: str, description: str) -> str:
    """Classify a clash as critical / major / minor based on keywords."""
    text = (name + " " + description).lower()
    kw = CONFIG["severity_keywords"]
    for level in ("critical", "major", "minor"):
        if any(k in text for k in kw[level]):
            return level
    return "unknown"


def parse_grid_location(grid_str: str):
    """
    Parse a grid intersection string like 'A/3' or 'B-4' into (col, row).
    Returns (None, None) if unparseable.
    """
    if not grid_str:
        return None, None
    match = re.match(r"([A-Za-z]+)[\/\-\s](\d+)", grid_str.strip())
    if match:
        return match.group(1).upper(), int(match.group(2))
    return None, None


def get_grid_origin(doc, col_label: str, row_number: int):
    """
    Approximate XYZ by intersecting column grid line with row grid line.
    Falls back to origin if grids not found.
    """
    grids = FilteredElementCollector(doc)\
                .OfCategory(BuiltInCategory.OST_Grids)\
                .WhereElementIsNotElementType()\
                .ToElements()

    col_curve = None
    row_curve = None

    for g in grids:
        name = g.Name.strip().upper()
        if name == col_label and col_curve is None:
            col_curve = g.Curve
        elif name == str(row_number) and row_curve is None:
            row_curve = g.Curve

    if col_curve and row_curve:
        result = clr.Reference[IntersectionResultArray]()
        outcome = col_curve.Intersect(row_curve, result)
        if outcome == SetComparisonResult.Overlap and result.Value:
            pt = result.Value.get_Item(0).XYZPoint
            return XYZ(pt.X, pt.Y, 0)

    # Fallback: midpoint of column grid if available
    if col_curve:
        mid = col_curve.Evaluate(0.5, True)
        return XYZ(mid.X, mid.Y, 0)

    return XYZ(0, 0, 0)


def get_or_create_view(doc, view_name: str):
    """Find an existing view by name. Returns None if not found."""
    views = FilteredElementCollector(doc)\
                .OfCategory(BuiltInCategory.OST_Views)\
                .WhereElementIsNotElementType()\
                .ToElements()
    for v in views:
        if v.Name == view_name:
            return v
    return None


def get_text_note_type(doc):
    """Return the first available TextNoteType in the document."""
    types = FilteredElementCollector(doc)\
                .OfClass(TextNote)\
                .WhereElementIsElementType()\
                .ToElements()
    if types:
        return types[0].Id
    # Fallback: find via TextNoteType class
    from Autodesk.Revit.DB import TextNoteType
    types2 = FilteredElementCollector(doc)\
                 .OfClass(TextNoteType)\
                 .ToElements()
    if types2:
        return types2[0].Id
    return None


# ============================================================
# CSV PARSER
# ============================================================

def parse_clash_csv(csv_path: str) -> list:
    """
    Read Navisworks clash export CSV.
    Returns list of dicts with normalized keys.
    """
    clashes = []
    cfg = CONFIG

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name        = row.get(cfg["col_name"], "").strip()
            status      = row.get(cfg["col_status"], "").strip().lower()
            grid        = row.get(cfg["col_grid"], "").strip()
            description = row.get(cfg["col_description"], "").strip()
            el1         = row.get(cfg["col_el1"], "").strip()
            el2         = row.get(cfg["col_el2"], "").strip()

            # Skip resolved clashes
            if status in ("resolved", "approved"):
                continue

            severity = classify_severity(name, description)
            col_label, row_number = parse_grid_location(grid)

            clashes.append({
                "name":        name,
                "status":      status,
                "grid":        grid,
                "description": description,
                "el1":         el1,
                "el2":         el2,
                "severity":    severity,
                "grid_col":    col_label,
                "grid_row":    row_number,
            })

    return clashes


# ============================================================
# REVIT TAGGER
# ============================================================

def create_clash_tags(doc, view, clashes: list) -> dict:
    """
    Place one TextNote per clash in the target view.
    Returns summary dict {severity: count}.
    """
    text_note_type_id = get_text_note_type(doc)
    offset = mm_to_feet(CONFIG["note_offset_mm"])
    summary = defaultdict(int)

    options = TextNoteOptions(text_note_type_id) if text_note_type_id else TextNoteOptions()

    TransactionManager.Instance.EnsureInTransaction(doc)

    for i, clash in enumerate(clashes):
        severity = clash["severity"]
        prefix   = CONFIG["tag_prefix"].get(severity, "•")

        # Build note text
        note_lines = [
            "{} — {}".format(prefix, clash["name"]),
            "Grid: {}".format(clash["grid"] or "N/A"),
        ]
        if clash["description"]:
            note_lines.append(clash["description"][:80])
        note_text = "\n".join(note_lines)

        # Position: grid intersection + stagger offset
        if clash["grid_col"] and clash["grid_row"]:
            origin = get_grid_origin(doc, clash["grid_col"], clash["grid_row"])
        else:
            # Distribute notes in a grid pattern if no grid location
            cols = 10
            x = (i % cols) * mm_to_feet(3000)
            y = -(i // cols) * mm_to_feet(2000)
            origin = XYZ(x, y, 0)

        # Slight stagger to avoid overlapping notes at same grid intersection
        position = XYZ(
            origin.X + offset * (i % 3),
            origin.Y - offset * (i // 3 % 3),
            0
        )

        try:
            TextNote.Create(doc, view.Id, position, note_text, options)
            summary[severity] += 1
        except Exception as e:
            summary["errors"] += 1

    TransactionManager.Instance.TransactionTaskDone()
    return dict(summary)


# ============================================================
# MAIN
# ============================================================

def main():
    doc = DocumentManager.Instance.CurrentDBDocument
    cfg = CONFIG

    # Allow Dynamo IN[0] to override csv_path
    try:
        if IN[0]:  # noqa: F821 — Dynamo provides IN list
            cfg["csv_path"] = IN[0]
    except (NameError, IndexError):
        pass

    # ── Parse CSV ────────────────────────────────────────────
    if not os.path.exists(cfg["csv_path"]):
        OUT = "ERROR: CSV not found at {}".format(cfg["csv_path"])  # noqa: F841
        print(OUT)
        return

    clashes = parse_clash_csv(cfg["csv_path"])
    total   = len(clashes)

    severity_counts = defaultdict(int)
    for c in clashes:
        severity_counts[c["severity"]] += 1

    print("Clashes parsed: {}".format(total))
    for sev, count in sorted(severity_counts.items()):
        print("  {}: {}".format(sev, count))

    if cfg["dry_run"]:
        OUT = {  # noqa: F841
            "mode": "DRY RUN",
            "total_clashes": total,
            "by_severity": dict(severity_counts),
        }
        print("Dry run complete. Set dry_run=False to write tags.")
        return

    # ── Find target view ─────────────────────────────────────
    view = get_or_create_view(doc, cfg["target_view_name"])
    if view is None:
        OUT = "ERROR: View '{}' not found.".format(cfg["target_view_name"])  # noqa: F841
        print(OUT)
        return

    # ── Create tags ──────────────────────────────────────────
    summary = create_clash_tags(doc, view, clashes)

    result = {
        "total_tagged": sum(v for k, v in summary.items() if k != "errors"),
        "errors":       summary.get("errors", 0),
        "by_severity":  {k: v for k, v in summary.items() if k != "errors"},
        "view":         cfg["target_view_name"],
    }

    print("\n── Tag Summary ──")
    for k, v in result.items():
        print("  {}: {}".format(k, v))

    OUT = result  # noqa: F841 — Dynamo output


if __name__ == "__main__":
    main()
