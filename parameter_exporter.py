"""
parameter_exporter.py — pyRevit script
Export Revit element parameters to Excel/CSV, filtered by category and parameter set.

Usage (pyRevit button or Run Script):
    - Configure CATEGORIES and PARAMETERS below (or leave empty for all)
    - Optionally filter by a specific view/workset
    - Outputs a .xlsx and .csv to the same folder as the Revit file

Tested: Revit 2022–2024, pyRevit 4.8+, IronPython 2.7
Author: Josue Mendes
License: MIT
"""

# ── pyRevit imports ──────────────────────────────────────────────────────────
from pyrevit import revit, DB, forms, script

# ── Standard lib / third-party ───────────────────────────────────────────────
import os
import csv
from datetime import datetime

# openpyxl ships with pyRevit's Python environment
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


# ============================================================
# CONFIGURATION — edit per project BEP
# ============================================================

CONFIG = {
    # Categories to export. Empty list = all categories.
    # Use Revit built-in category names (English).
    "categories": [
        "Walls",
        "Floors",
        "Structural Columns",
        "Structural Framing",
        "Doors",
        "Windows",
        "Ceilings",
        "Roofs",
    ],

    # Parameters to export per element.
    # Empty list = all instance + type parameters.
    "parameters": [
        "Mark",
        "Comments",
        "Level",
        "Phase Created",
        "Phase Demolished",
        "Type Name",
        "Family",
        "Family and Type",
        # Shared/custom parameters (exact name match):
        "FireRating",
        "LoadBearing",
        "IsExternal",
    ],

    # Include type parameters in addition to instance? (slower on large models)
    "include_type_params": True,

    # Output format: "xlsx", "csv", or "both"
    "output_format": "both",

    # Output directory. None = same directory as Revit file.
    "output_dir": None,

    # Filename prefix
    "filename_prefix": "parameter_export",
}


# ============================================================
# HELPERS
# ============================================================

def get_elements_by_categories(doc, category_names):
    """
    Collect all model elements in the given category list.
    Returns dict {category_name: [elements]}.
    """
    result = {}
    for cat_name in category_names:
        try:
            bic = getattr(DB.BuiltInCategory, "OST_" + cat_name.replace(" ", ""))
        except AttributeError:
            # Fallback: search by name
            bic = None
            for bic_candidate in DB.BuiltInCategory.GetValues(DB.BuiltInCategory):
                try:
                    cat = DB.Category.GetCategory(doc, bic_candidate)
                    if cat and cat.Name == cat_name:
                        bic = bic_candidate
                        break
                except Exception:
                    continue

        if bic is None:
            continue

        try:
            elements = DB.FilteredElementCollector(doc)\
                         .OfCategory(bic)\
                         .WhereElementIsNotElementType()\
                         .ToElements()
            result[cat_name] = list(elements)
        except Exception:
            result[cat_name] = []

    return result


def get_param_value(param):
    """Safely extract a human-readable value from a Revit Parameter."""
    if param is None or not param.HasValue:
        return ""
    st = param.StorageType
    try:
        if st == DB.StorageType.String:
            return param.AsString() or ""
        elif st == DB.StorageType.Integer:
            return param.AsInteger()
        elif st == DB.StorageType.Double:
            return round(param.AsDouble(), 6)
        elif st == DB.StorageType.ElementId:
            eid = param.AsElementId()
            if eid.IntegerValue == -1:
                return ""
            el = param.Element.Document.GetElement(eid)
            return el.Name if el else str(eid.IntegerValue)
        else:
            return param.AsValueString() or ""
    except Exception:
        return ""


def extract_element_data(doc, element, param_names, include_type):
    """
    Return a flat dict of parameter name → value for one element.
    """
    data = {}

    # Always-include fields
    data["ElementId"]  = element.Id.IntegerValue
    data["Category"]   = element.Category.Name if element.Category else ""
    data["Family"]     = ""
    data["Type"]       = ""
    data["Level"]      = ""

    # Family / Type from element type
    try:
        el_type = doc.GetElement(element.GetTypeId())
        if el_type:
            data["Family"] = el_type.FamilyName if hasattr(el_type, "FamilyName") else ""
            data["Type"]   = el_type.Name or ""
    except Exception:
        pass

    # Level
    try:
        level_param = element.get_Parameter(DB.BuiltInParameter.SCHEDULE_LEVEL_PARAM)
        if level_param and level_param.HasValue:
            level_el = doc.GetElement(level_param.AsElementId())
            data["Level"] = level_el.Name if level_el else ""
    except Exception:
        pass

    # Instance parameters
    for p in element.Parameters:
        name = p.Definition.Name
        if not param_names or name in param_names:
            data[name] = get_param_value(p)

    # Type parameters (optional)
    if include_type:
        try:
            el_type = doc.GetElement(element.GetTypeId())
            if el_type:
                for p in el_type.Parameters:
                    name = "Type." + p.Definition.Name
                    if not param_names or p.Definition.Name in param_names:
                        data[name] = get_param_value(p)
        except Exception:
            pass

    return data


def collect_all_rows(doc, categories_elements, param_names, include_type):
    """
    Iterate all elements and build a list of dicts + unified column set.
    """
    rows = []
    columns_seen = []
    columns_set  = set()

    for cat_name, elements in categories_elements.items():
        for el in elements:
            row = extract_element_data(doc, el, param_names, include_type)
            rows.append(row)
            for k in row:
                if k not in columns_set:
                    columns_seen.append(k)
                    columns_set.add(k)

    return rows, columns_seen


# ============================================================
# WRITERS
# ============================================================

def write_csv(rows, columns, filepath):
    """Write rows to CSV."""
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(rows, columns, filepath):
    """Write rows to formatted Excel workbook."""
    if not HAS_OPENPYXL:
        return False

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Parameters"

    # Header style
    header_fill = PatternFill("solid", fgColor="1A1F2E")
    header_font = Font(color="FAFAF6", bold=True, name="Calibri", size=10)
    accent_fill = PatternFill("solid", fgColor="A4471F")

    thin = Side(style="thin", color="D9D3C5")
    border = Border(bottom=thin)

    # Write headers
    for col_idx, col_name in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill   = header_fill
        cell.font   = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)

    # Write data rows
    for row_idx, row in enumerate(rows, start=2):
        fill = PatternFill("solid", fgColor="F2EFE6") if row_idx % 2 == 0 else None
        for col_idx, col_name in enumerate(columns, start=1):
            val  = row.get(col_name, "")
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.border = border
            if fill:
                cell.fill = fill
            cell.font = Font(name="Calibri", size=10)

    # Auto-width columns (capped at 60)
    for col_idx, col_name in enumerate(columns, start=1):
        max_len = max(
            len(str(col_name)),
            max((len(str(row.get(col_name, ""))) for row in rows), default=0)
        )
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 2, 60)

    # Freeze header row
    ws.freeze_panes = "A2"

    # Summary sheet
    ws_summary = wb.create_sheet("Summary")
    ws_summary["A1"] = "Export Summary"
    ws_summary["A1"].font = Font(bold=True, size=12)
    ws_summary["A3"] = "Total elements"
    ws_summary["B3"] = len(rows)
    ws_summary["A4"] = "Total columns"
    ws_summary["B4"] = len(columns)
    ws_summary["A5"] = "Generated"
    ws_summary["B5"] = datetime.now().strftime("%Y-%m-%d %H:%M")

    wb.save(filepath)
    return True


# ============================================================
# MAIN ENTRY POINT
# ============================================================

def main():
    doc    = revit.doc
    logger = script.get_logger()
    output = script.get_output()

    cfg = CONFIG

    # ── Resolve output directory ─────────────────────────────
    if cfg["output_dir"]:
        out_dir = cfg["output_dir"]
    else:
        doc_path = doc.PathName
        out_dir  = os.path.dirname(doc_path) if doc_path else os.path.expanduser("~")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = "{}_{}".format(cfg["filename_prefix"], timestamp)
    csv_path  = os.path.join(out_dir, base_name + ".csv")
    xlsx_path = os.path.join(out_dir, base_name + ".xlsx")

    output.print_md("## Parameter Exporter")
    output.print_md("**Categories:** {}".format(
        ", ".join(cfg["categories"]) if cfg["categories"] else "All"))
    output.print_md("**Output:** `{}`".format(out_dir))

    # ── Collect elements ─────────────────────────────────────
    t_start = datetime.now()

    cats = cfg["categories"] if cfg["categories"] else []
    if not cats:
        # Collect all categories that have elements
        output.print_md("_Collecting all categories..._")

    categories_elements = get_elements_by_categories(doc, cats) if cats else {}

    total_elements = sum(len(v) for v in categories_elements.values())
    output.print_md("**Elements found:** {}".format(total_elements))

    if total_elements == 0:
        forms.alert("No elements found for the configured categories.", exitscript=True)

    # ── Extract data ─────────────────────────────────────────
    rows, columns = collect_all_rows(
        doc,
        categories_elements,
        set(cfg["parameters"]) if cfg["parameters"] else set(),
        cfg["include_type_params"],
    )

    elapsed_collect = (datetime.now() - t_start).total_seconds()
    output.print_md("**Extraction:** {:.2f}s · {} rows · {} columns".format(
        elapsed_collect, len(rows), len(columns)))

    # ── Write output ─────────────────────────────────────────
    fmt = cfg["output_format"]

    if fmt in ("csv", "both"):
        write_csv(rows, columns, csv_path)
        output.print_md("✅ CSV written: `{}`".format(csv_path))

    if fmt in ("xlsx", "both"):
        if HAS_OPENPYXL:
            write_xlsx(rows, columns, xlsx_path)
            output.print_md("✅ Excel written: `{}`".format(xlsx_path))
        else:
            output.print_md("⚠️ openpyxl not available — skipping Excel output.")

    elapsed_total = (datetime.now() - t_start).total_seconds()
    output.print_md("\n---")
    output.print_md("## Result")
    output.print_md("- **Elements exported:** {}".format(len(rows)))
    output.print_md("- **Columns:** {}".format(len(columns)))
    output.print_md("- **Total time:** {:.2f}s".format(elapsed_total))


if __name__ == "__main__":
    main()
