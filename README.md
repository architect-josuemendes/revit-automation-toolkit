# revit-automation-toolkit

> **Three production-ready pyRevit / Dynamo scripts that eliminate manual BIM administration overhead.**
> ISO 19650-aligned · IronPython 2.7 · Revit 2022–2024

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-IronPython%202.7-blue.svg)](https://www.python.org)
[![Platform](https://img.shields.io/badge/Platform-pyRevit%20%C2%B7%20Dynamo-A4471F)](https://pyrevitlabs.notion.site)
[![Standard](https://img.shields.io/badge/Standard-ISO%2019650-15803D)](https://www.iso.org/standard/68078.html)

---

## TL;DR

Three scripts. Three manual-overhead problems solved.

| Script | What it does | Time: manual → automated |
|---|---|---|
| `sheet_renamer.py` | Batch rename Revit sheets to ISO 19650 Annex C convention | 45 min → 4 sec |
| `parameter_exporter.py` | Export element parameters to Excel/CSV by category | 2 hrs → 8 sec |
| `clash_zone_tagger.py` | Read Navisworks clash CSV → TextNote tags in Revit | 3 hrs → 2 min |

---

## Scripts

### S1 — Sheet Renamer (pyRevit)

Renames and renumbers all sheets (or a selection) to comply with ISO 19650 Annex C:

```
{PROJECT}-{ORIGINATOR}-{VOLUME}-{LEVEL}-{TYPE}-{ROLE}-{NUMBER}
→ ROC-AJM-ZZ-ZZ-DR-A-0001
```

Features:
- Configurable project code, originator, volume, level, type, and role codes
- Dry-run mode: preview all changes before writing
- Works on selection or all sheets
- Prints structured summary: renamed / errors / elapsed time

### S2 — Parameter Exporter (pyRevit)

Exports element parameters from any IFC category to `.xlsx` and `.csv`:

- Configurable category list (Walls, Floors, Doors, etc.)
- Configurable parameter filter (export only the params you need)
- Optional type-parameter inclusion
- Formatted Excel output: header styling, alternating rows, auto-column width, frozen header, Summary sheet
- Outputs to same directory as the Revit file, timestamped

### S3 — Clash Zone Tagger (Dynamo)

Reads a Navisworks Clash Detective CSV export and places `TextNote` tags in a Revit coordination view:

- One tag per active clash (resolved/approved clashes skipped)
- Tags positioned at grid intersection (parsed from `GridLocation` column)
- Severity classification by keyword matching: Critical / Major / Minor
- Fallback grid layout when no grid location is available
- Compatible as Dynamo Python Script node (`IN[0]` = CSV path) or pyRevit button

---

## Quickstart

```bash
git clone https://github.com/architect-josuemendes/revit-automation-toolkit.git
```

**S1 and S2 — pyRevit:**
1. Open pyRevit's Script Editor (Extensions tab → Script Editor)
2. Open the `.py` file
3. Edit the `CONFIG` dict at the top (project codes, output path, etc.)
4. Click Run

**S3 — Dynamo:**
1. Open Dynamo inside Revit
2. Create a Python Script node
3. Paste the contents of `clash_zone_tagger.py`
4. Wire your CSV path string to `IN[0]`
5. Run

---

## Configuration

Each script has a single `CONFIG` dict at the top. That's the only section you need to edit for standard use:

```python
# sheet_renamer.py
CONFIG = {
    "project_code":    "ROC",   # max 5 chars
    "originator":      "AJM",
    "role_code":       "A",     # A=Arch, S=Struct, M=MEP...
    "start_number":    1,
    "number_padding":  4,       # → 0001
    "dry_run":         False,   # True = preview only
}
```

```python
# parameter_exporter.py
CONFIG = {
    "categories":  ["Walls", "Floors", "Doors", "Windows"],
    "parameters":  ["Mark", "FireRating", "LoadBearing", "IsExternal"],
    "output_format": "both",    # "xlsx", "csv", or "both"
    "output_dir":  None,        # None = same folder as .rvt file
}
```

---

## Repository structure

```
.
├── README.md
├── LICENSE
├── sheet_renamer.py          # S1 — pyRevit sheet batch rename
├── parameter_exporter.py     # S2 — pyRevit parameter export to Excel/CSV
├── clash_zone_tagger.py      # S3 — Dynamo clash CSV → Revit TextNote tags
└── index.html                # Case study page (Vercel deploy)
```

---

## Related projects

- [bim-clash-analytics-caracas](https://github.com/architect-josuemendes/bim-clash-analytics-caracas) — CS1: data-driven coordination, 340 → 20 clashes (94% reduction)
- [ifc-auditor](https://github.com/architect-josuemendes/ifc-auditor) — CS2: IFC model validation against BEP/EIR rules before CDE upload

Script 03 (`clash_zone_tagger.py`) is the Revit-side automation complement to CS1's Navisworks analytics workflow.

---

## Author

**Josue Mendes** — Diplom-Architekt · BIM Lead · Munich
Specializing in BIM coordination, AEC data automation, and federated digital twin systems.

- Portfolio: [josuemendes.vercel.app](https://josuemendes.vercel.app)
- Research (SILVIA federated Digital Twin): [zenodo.org/records/19616669](https://zenodo.org/records/19616669)
- Email: josuemendesv@gmail.com

Available for AEC-niche freelance work: BIM coordination, Revit/Dynamo automation, openBIM validation, Python scripting, AI/LLM integration.

---

## License

MIT — see [`LICENSE`](LICENSE). Use freely, adapt to your projects.
