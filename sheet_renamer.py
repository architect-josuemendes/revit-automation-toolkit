"""
sheet_renamer.py — pyRevit script
Batch rename and renumber Revit sheets according to ISO 19650 Annex C naming convention.

Usage (pyRevit button or Run Script):
    - Select sheets in Project Browser, or run on all sheets
    - Configure PREFIX, DISCIPLINE_CODE, and START_NUMBER below
    - Script renames Number and Name fields in batch

Tested: Revit 2022–2024, pyRevit 4.8+, IronPython 2.7
Author: Josue Mendes
License: MIT
"""

# ── pyRevit imports ──────────────────────────────────────────────────────────
from pyrevit import revit, DB, forms, script

# ── Standard lib ────────────────────────────────────────────────────────────
import re
from datetime import datetime

# ============================================================
# CONFIGURATION — edit per project BEP
# ============================================================

# ISO 19650 Annex C sheet number format:
# {PROJECT}-{ORIGINATOR}-{VOLUME}-{LEVEL}-{TYPE}-{ROLE}-{NUMBER}
# Example: ROC-AJM-ZZ-ZZ-DR-A-{NNNN}

CONFIG = {
    "project_code":    "ROC",        # max 5 chars
    "originator":      "AJM",        # originator code
    "volume":          "ZZ",         # volume/zone
    "level":           "ZZ",         # level
    "type_code":       "DR",         # document type (DR = Drawing)
    "role_code":       "A",          # discipline (A=Arch, S=Struct, M=MEP...)
    "start_number":    1,            # first sheet number
    "number_padding":  4,            # zero-pad width → 0001
    "dry_run":         False,        # True = preview only, no changes written
}

# Name template — applied to sheet Name (not Number)
# Available tokens: {discipline}, {number}, {date}
NAME_TEMPLATE = "{discipline} Sheet {number}"

# Discipline label per role code
DISCIPLINE_MAP = {
    "A": "Architecture",
    "S": "Structure",
    "M": "Mechanical",
    "E": "Electrical",
    "P": "Plumbing",
    "F": "Fire Protection",
    "C": "Civil",
    "L": "Landscape",
}


# ============================================================
# HELPERS
# ============================================================

def build_sheet_number(cfg: dict, seq: int) -> str:
    """Construct ISO 19650-compliant sheet number string."""
    num = str(seq).zfill(cfg["number_padding"])
    return "-".join([
        cfg["project_code"],
        cfg["originator"],
        cfg["volume"],
        cfg["level"],
        cfg["type_code"],
        cfg["role_code"],
        num,
    ])


def build_sheet_name(cfg: dict, seq: int) -> str:
    """Construct sheet name from template."""
    discipline = DISCIPLINE_MAP.get(cfg["role_code"], cfg["role_code"])
    number = str(seq).zfill(cfg["number_padding"])
    return NAME_TEMPLATE.format(
        discipline=discipline,
        number=number,
        date=datetime.today().strftime("%Y-%m-%d"),
    )


def get_all_sheets(doc):
    """Collect all ViewSheet instances sorted by current sheet number."""
    collector = DB.FilteredElementCollector(doc)\
                  .OfClass(DB.ViewSheet)\
                  .ToElements()
    return sorted(collector, key=lambda s: s.SheetNumber)


def get_selected_sheets(uidoc):
    """Return ViewSheet elements currently selected in the UI."""
    selection = uidoc.Selection.GetElementIds()
    doc = uidoc.Document
    sheets = []
    for eid in selection:
        el = doc.GetElement(eid)
        if isinstance(el, DB.ViewSheet):
            sheets.append(el)
    return sheets


# ============================================================
# PREVIEW TABLE
# ============================================================

def build_preview(sheets, cfg):
    """Return list of (old_number, old_name, new_number, new_name) tuples."""
    rows = []
    for i, sheet in enumerate(sheets, start=cfg["start_number"]):
        rows.append((
            sheet.SheetNumber,
            sheet.Name,
            build_sheet_number(cfg, i),
            build_sheet_name(cfg, i),
        ))
    return rows


# ============================================================
# CORE RENAME LOGIC
# ============================================================

def rename_sheets(doc, sheets, cfg, logger):
    """
    Rename sheets inside a single Revit transaction.
    Returns (success_count, error_count).
    """
    success = 0
    errors = 0

    with revit.Transaction("ISO 19650 Batch Sheet Rename"):
        for i, sheet in enumerate(sheets, start=cfg["start_number"]):
            new_number = build_sheet_number(cfg, i)
            new_name   = build_sheet_name(cfg, i)
            try:
                sheet.SheetNumber = new_number
                sheet.Name        = new_name
                logger.debug("Renamed: {} → {}".format(sheet.SheetNumber, new_number))
                success += 1
            except Exception as e:
                logger.error("Failed on sheet {}: {}".format(sheet.SheetNumber, str(e)))
                errors += 1

    return success, errors


# ============================================================
# MAIN ENTRY POINT
# ============================================================

def main():
    doc   = revit.doc
    uidoc = revit.uidoc
    logger = script.get_logger()
    output = script.get_output()

    # ── Scope: selected sheets or all sheets ────────────────
    selected = get_selected_sheets(uidoc)
    if selected:
        sheets = sorted(selected, key=lambda s: s.SheetNumber)
        scope_label = "{} selected sheets".format(len(sheets))
    else:
        sheets = get_all_sheets(doc)
        scope_label = "all {} sheets".format(len(sheets))

    if not sheets:
        forms.alert("No sheets found in document.", exitscript=True)

    # ── Preview ──────────────────────────────────────────────
    preview = build_preview(sheets, CONFIG)

    output.print_md("## Sheet Renamer — ISO 19650")
    output.print_md("**Scope:** {}".format(scope_label))
    output.print_md("**Mode:** {}".format("DRY RUN — no changes" if CONFIG["dry_run"] else "LIVE"))
    output.print_md("\n| # | Old Number | Old Name | New Number | New Name |")
    output.print_md("|---|---|---|---|---|")
    for old_num, old_name, new_num, new_name in preview:
        output.print_md("| | `{}` | {} | `{}` | {} |".format(
            old_num, old_name, new_num, new_name))

    if CONFIG["dry_run"]:
        output.print_md("\n**Dry run complete. Set `dry_run = False` to apply changes.**")
        return

    # ── Confirm ──────────────────────────────────────────────
    confirmed = forms.alert(
        "Rename {} sheets?\nThis cannot be undone automatically.".format(len(sheets)),
        ok=True, cancel=True
    )
    if not confirmed:
        output.print_md("**Cancelled.**")
        return

    # ── Execute ──────────────────────────────────────────────
    t_start = datetime.now()
    success, errors = rename_sheets(doc, sheets, CONFIG, logger)
    elapsed = (datetime.now() - t_start).total_seconds()

    output.print_md("\n---")
    output.print_md("## Result")
    output.print_md("- ✅ Renamed: **{}**".format(success))
    output.print_md("- ❌ Errors:  **{}**".format(errors))
    output.print_md("- ⏱ Elapsed: **{:.2f}s**".format(elapsed))
    output.print_md("\n_{} sheets processed in {:.2f} seconds._".format(
        success, elapsed))


if __name__ == "__main__":
    main()
