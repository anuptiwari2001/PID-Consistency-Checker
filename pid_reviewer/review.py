"""Design review: relief, control loops, fail positions, isolation, line list and PFD alignment.

Each item is one of:
  Finding - the drawing (or the line list / PFD) shows a gap
  Verify  - evidence is there but cannot be proven from the drawing; an engineer must look
  OK      - the required item was found on the drawing
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path

from openpyxl import load_workbook

from .extract import Sheet, LINE_RE, LINE_PARTIAL_RE
from .rules_engine import sheet_unit

MAIN_PT = 5.5  # shorter symbols are vent / drain valves
CHECKS = ["Relief", "Control loops", "Fail position", "Isolation", "Line list", "PFD"]

EQUIP_LINE_RE = re.compile(r'^(TK|[VCTDRSEPKFH])-(\d{3,5})([A-Z](?:/[A-Z])*)?$')
DATA_BLOCK_RE = re.compile(r'\b(SIZE|DESIGN|CAPACITY|DUTY|MATERIAL|RATED)\b', re.I)
VESSEL_PREFIX = {"V", "C", "T", "TK", "D", "R", "S"}
FAIL_RE = re.compile(r'^(FC|FO|FL|FI|FAI|FL\s?\([COI]\))$')
CONTROL_VALVE_RE = re.compile(r'^(F|L|P|T|PD|A)(V|CV)$')
# xCV is usually a self-acting regulator: no controller or fail position expected
ACTUATED_RE = re.compile(r'^(?:(?:F|L|P|T|PD|A|H)V|XV|UV|KV|SDV|BDV|ESDV)$')
LOOP_RE = re.compile(r'^(PD|[FLPTAH])(IT|T|TE|IC|C|V|CV|I|G|S[HL]{0,2}|A[HL]{0,2}|R|IA|S)$')


@dataclass
class Item:
    check: str
    status: str
    severity: str
    sheet: str
    file: str
    page: int
    tag: str
    message: str
    evidence: str = ""

    def to_dict(self):
        return asdict(self)


def _item(sh: Sheet, check, status, tag, msg, sev="-", ev=""):
    return Item(check, status, sev, sh.sheet_id, sh.file, sh.page, tag, msg, ev)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ------------------------------------------------------------ equipment
def _expand(tag: str) -> list[str]:
    """P-24602A/B/C -> P-24602A, P-24602B, P-24602C"""
    m = EQUIP_LINE_RE.match(tag)
    if not m or not m[3]:
        return [tag]
    return [f"{m[1]}-{m[2]}{s}" for s in m[3].split("/")]


def equipment_tags(sh: Sheet, owned_only: bool) -> set[str]:
    """Tags standing alone on the sheet. owned_only keeps equipment actually drawn here
    (tag repeated, or with a data block below it), not just referenced."""
    hits = defaultdict(list)
    for l in sh.lines:
        t = l.text.strip().upper()
        if EQUIP_LINE_RE.match(t):
            hits[t].append(l)
    out = set()
    for tag, ls in hits.items():
        has_block = any(DATA_BLOCK_RE.search(o.text) and 0 < o.cy - l.cy < 80 and abs(o.cx - l.cx) < 160
                        for l in ls for o in sh.lines)
        if not owned_only or len(ls) > 1 or has_block:
            out.update(_expand(tag))
    return out


# ------------------------------------------------------------ relief
def check_relief(sheets, cfg):
    funcs = set(cfg.get("relief_functions") or ["RV", "PSV", "PRV", "PSE", "RD", "PVRV", "PVSV", "VSV"])
    out = []
    for sh in sheets:
        vessels = sorted(t for t in equipment_tags(sh, True) if t.split("-")[0] in VESSEL_PREFIX)
        relief = sorted({i.tag for i in sh.instruments if i.func in funcs})
        for v in vessels:
            if not relief:
                out.append(_item(sh, "Relief", "Finding", v,
                                 "No relief device is shown on this vessel's sheet. Add one, or note where the vessel is protected.",
                                 "High"))
            elif len(relief) < len(vessels):
                out.append(_item(sh, "Relief", "Verify", v,
                                 f"{len(vessels)} vessels on the sheet but only {len(relief)} relief device(s). Confirm this one is protected.",
                                 "High", ", ".join(relief)))
            else:
                out.append(_item(sh, "Relief", "Verify", v,
                                 "Relief device on the same sheet. Confirm it connects to this vessel with no block valve that can isolate it.",
                                 "Low", ", ".join(relief)))
    return out


# ------------------------------------------------------------ control loops
def check_loops(sheets):
    loops = defaultdict(dict)  # (unit, variable, number) -> {function: sheet}
    for sh in sheets:
        unit = sheet_unit(sh)
        for it in sh.instruments:
            m = LOOP_RE.match(it.func)
            if m:
                num = re.sub(r"[A-Z]$", "", it.num)
                loops[(unit, m[1], num)].setdefault(it.func, sh)
    out = []
    for (unit, var, num), funcs in sorted(loops.items()):
        rest = {f[len(var):]: f for f in funcs}
        sensor = [rest[r] for r in ("T", "IT", "TE") if r in rest]
        ctrl = [rest[r] for r in ("C", "IC") if r in rest]
        valve = [rest[r] for r in ("V",) if r in rest]
        readout = [f for r, f in rest.items() if r in ("I", "R", "IA", "C", "IC") or r[0] in "SA"]
        sh = funcs[sorted(funcs)[0]]
        name = f"{unit + '-' if unit else ''}{var}-{num}"
        members = ", ".join(f"{f}-{num}" for f in sorted(funcs))
        issues = []
        if ctrl and not sensor and var != "H":
            issues.append(("Finding", "Medium", "Controller has no transmitter or element with the same loop number."))
        if ctrl and not valve:
            issues.append(("Verify", "Medium", "Controller has no control valve with this number. Confirm it drives a cascade setpoint, a VFD or another final element."))
        if valve and not ctrl and not (var == "H" and "S" in rest):
            issues.append(("Finding", "Medium", "Control valve has no controller with the same loop number."))
        if sensor and not readout and not valve:
            issues.append(("Verify", "Low", "Transmitter has no indicator, controller, alarm or trip with the same number."))
        for status, sev, msg in issues:
            out.append(_item(sh, "Control loops", status, name, msg, sev, members))
        if not issues and ctrl and valve:
            out.append(_item(sh, "Control loops", "OK", name, "Sensor, controller and final element are all shown."
                             if sensor else "Manual controller and valve are shown.", ev=members))
    return out


# ------------------------------------------------------------ valves
def _fail_texts(sh: Sheet):
    """Stand-alone FC / FO / FL labels. Skips the top half of FC / FO instrument bubbles and the
    vent arrow label beside a solenoid ('S' box), which is not the valve's fail position."""
    nums = [l for l in sh.lines if re.match(r'^\d{3,5}[A-Z]?$', l.text.strip())]
    solenoids = [(l.cx, l.cy) for l in sh.lines if l.text.strip() == "S"]
    out = []
    for l in sh.lines:
        t = l.text.strip().upper()
        if not FAIL_RE.match(t):
            continue
        if any(abs(l.cx - n.cx) <= 5 and -2 <= n.y0 - l.y1 <= 7 for n in nums):
            continue
        if any(_dist((l.cx, l.cy), s) <= 24 for s in solenoids):
            continue
        out.append((t, l.cx, l.cy))
    return out


def _valve_symbol(sh: Sheet, bubble, fails, reach):
    """The drawn valve an actuator bubble refers to: a full-size valve symbol near the bubble
    that has a fail label beside it. None when that cannot be established."""
    near = [v for v in sh.valves if max(v[2], v[3]) >= MAIN_PT and _dist(v, bubble) <= reach
            and any(_dist(v, (x, y)) <= 8 for _, x, y in fails)]  # label sits against the body
    # the valve closest to the label is the actuated one; its neighbour is often a block valve
    return min(near, key=lambda v: (min(_dist(v, (x, y)) for _, x, y in fails), _dist(v, bubble))) if near else None


def _side_valves(sh: Sheet, v, reach):
    """Valves on the same centre line, before and after v."""
    axis = 0 if v[2] >= v[3] else 1
    before = after = False
    for o in sh.valves:
        if o == v or max(o[2], o[3]) < MAIN_PT or (o[2] >= o[3]) != (axis == 0):
            continue
        along, across = o[axis] - v[axis], o[1 - axis] - v[1 - axis]
        if abs(across) <= 3 and 8 < abs(along) <= reach:
            before |= along < 0
            after |= along > 0
    return before, after


def check_valves(sheets, cfg):
    reach = float(cfg.get("valve_reach_pt", 60))
    iso_reach = float(cfg.get("isolation_reach_pt", 140))
    out = []
    for sh in sheets:
        fails, seen = _fail_texts(sh), set()
        for it in sh.instruments:
            actuated = bool(ACTUATED_RE.match(it.func))
            if not (actuated or CONTROL_VALVE_RE.match(it.func)) or it.tag in seen:
                continue
            seen.add(it.tag)
            bubble = (it.x, it.y)
            sym = _valve_symbol(sh, bubble, fails, reach)
            near = sorted((_dist(bubble, (x, y)), t) for t, x, y in fails
                          if _dist(bubble, (x, y)) <= 60 or (sym and _dist(sym, (x, y)) <= 22))
            if not actuated:
                pass  # self-acting regulator: isolation only
            elif near:
                out.append(_item(sh, "Fail position", "OK", it.tag, f"Fail position {near[0][1]} shown.", ev=near[0][1]))
            else:
                out.append(_item(sh, "Fail position", "Finding", it.tag,
                                 "No fail position (FC / FO / FL) found beside this valve.", "High",
                                 f"at ({it.x:.0f},{it.y:.0f})"))
            if not CONTROL_VALVE_RE.match(it.func):
                continue
            if not sym:
                out.append(_item(sh, "Isolation", "Verify", it.tag,
                                 "Valve symbol could not be located. Check block valves and bypass by eye.", "Medium"))
                continue
            before, after = _side_valves(sh, sym, iso_reach)
            if before and after:
                out.append(_item(sh, "Isolation", "OK", it.tag, "Block valves found on both sides of the control valve."))
            else:
                missing = "either side" if not (before or after) else "one side"
                out.append(_item(sh, "Isolation", "Finding", it.tag,
                                 f"No block valve found on {missing} of the control valve. It cannot be removed for maintenance as drawn.",
                                 "Medium", f"valve at ({sym[0]:.0f},{sym[1]:.0f})"))
    return out


def check_relief_isolation(sheets, cfg):
    """A valve next to a relief device must be shown locked or car-sealed open."""
    funcs = set(cfg.get("relief_functions") or ["RV", "PSV", "PRV"])
    out = []
    for sh in sheets:
        locked = [(l.cx, l.cy) for l in sh.lines if re.match(r'^(CSO|LO|L\.O\.)$', l.text.strip().upper())]
        for it in {i.tag: i for i in sh.instruments if i.func in funcs}.values():
            p = (it.x, it.y)
            if not any(max(v[2], v[3]) >= MAIN_PT and _dist(v, p) <= 70 for v in sh.valves):
                continue
            if any(_dist(c, p) <= 90 for c in locked):
                out.append(_item(sh, "Isolation", "OK", it.tag, "Valve near the relief device is marked locked / car-sealed open."))
            else:
                out.append(_item(sh, "Isolation", "Verify", it.tag,
                                 "Valve near the relief device with no CSO / LO mark. Confirm it cannot block the relief path.", "High"))
    return out


def check_equipment_isolation(sheets):
    out = []
    for sh in sheets:
        for tag in sorted(t for t in equipment_tags(sh, True) if t.split("-")[0] in {"P", "K", "E"}):
            out.append(_item(sh, "Isolation", "Verify", tag,
                             "Check block valves (and blinds / drains) on every connection. Equipment nozzles are not traced automatically.",
                             "Medium"))
    return out


# ------------------------------------------------------------ line list
def _norm_size(s) -> str:
    s = re.sub(r'(?i)\s*(IN|NB|INCH)\b|["\u201d\u2033]', "", str(s or "")).strip()
    return re.sub(r"\.0+$", "", s).replace(" ", "-")


def _rows(path: Path):
    if path.suffix.lower() == ".csv":
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            yield from csv.reader(f)
    else:
        wb = load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                yield ["" if c is None else str(c) for c in row]
        wb.close()


def read_line_list(path: Path) -> dict[str, dict]:
    """{fluid-seq: {sizes, specs}} from any row holding a full or part line number.
    A header with 'size' / 'spec' (or 'class') columns is used when present."""
    out: dict[str, dict] = {}
    size_col = spec_col = None
    for row in _rows(path):
        low = [c.strip().lower() for c in row]
        if any("line" in c for c in low) and not any(LINE_PARTIAL_RE.search(c.upper()) for c in row):
            size_col = next((i for i, c in enumerate(low) if "size" in c or c in ("nps", "dn")), None)
            spec_col = next((i for i, c in enumerate(low) if "spec" in c or "class" in c), None)
            continue
        for cell in row:
            text = cell.upper()
            m = LINE_RE.search(text) or LINE_PARTIAL_RE.search(text)
            if not m:
                continue
            g = m.groupdict()
            rec = out.setdefault(f"{g['fluid']}-{g['seq']}", {"sizes": set(), "specs": set()})
            size = row[size_col] if size_col is not None and size_col < len(row) else g["size"]
            spec = row[spec_col] if spec_col is not None and spec_col < len(row) else g.get("spec")
            if _norm_size(size):
                rec["sizes"].add(_norm_size(size))
            if spec and spec.strip():
                rec["specs"].add(re.sub(r"\(.*", "", spec.strip().upper()))
            break
    return out


def check_line_list(sheets, listed: dict):
    drawn = defaultdict(list)
    for sh in sheets:
        for ln in sh.line_nos:
            drawn[ln.key].append((sh, ln))
    out = []
    for key, items in sorted(drawn.items()):
        sh, ln = items[0]
        rec = listed.get(key)
        if not rec:
            out.append(_item(sh, "Line list", "Finding", key, "Line is on the P&ID but not in the line list.", "High", ln.raw))
            continue
        sizes = {_norm_size(l.size) for _, l in items}
        specs = {l.spec for _, l in items if l.spec}
        bad = []
        if rec["sizes"] and not sizes & rec["sizes"]:
            bad.append(f"size: P&ID {'/'.join(sorted(sizes))}, list {'/'.join(sorted(rec['sizes']))}")
        if rec["specs"] and specs and not specs & rec["specs"]:
            bad.append(f"spec: P&ID {'/'.join(sorted(specs))}, list {'/'.join(sorted(rec['specs']))}")
        if bad:
            out.append(_item(sh, "Line list", "Finding", key, "Line differs from the line list.", "High", "; ".join(bad)))
        else:
            out.append(_item(sh, "Line list", "OK", key, "Matches the line list.", ev=ln.raw))
    for key in sorted(set(listed) - set(drawn)):
        out.append(Item("Line list", "Finding", "Medium", "-", "-", 0, key,
                        "Line is in the line list but was not found on any uploaded P&ID."))
    return out


# ------------------------------------------------------------ PFD
def check_pfd(sheets, pfd_sheets):
    pfd_eq = {t: sh for sh in pfd_sheets for t in equipment_tags(sh, False)}
    pid_any = set().union(*(equipment_tags(s, False) for s in sheets)) if sheets else set()
    pid_own = {t: sh for sh in sheets for t in equipment_tags(sh, True)}
    out = []
    if not pfd_eq:
        return [Item("PFD", "Verify", "High", "-", "-", 0, "-", "No equipment tags could be read from the PFD, so nothing was compared.")]
    for tag, sh in sorted(pfd_eq.items()):
        if tag in pid_any:
            out.append(_item(pid_own.get(tag, sh), "PFD", "OK", tag, "Equipment is on both the PFD and the P&ID."))
        else:
            out.append(_item(sh, "PFD", "Finding", tag, "Equipment is on the PFD but not on any uploaded P&ID.", "High"))
    for tag, sh in sorted(pid_own.items()):
        if tag not in pfd_eq:
            out.append(_item(sh, "PFD", "Finding", tag, "Equipment is on the P&ID but not on the PFD.", "Medium"))
    pid_loops = {(m[1], i.num) for s in sheets for i in s.instruments if (m := LOOP_RE.match(i.func))}
    done = set()
    for sh in pfd_sheets:
        for i in sh.instruments:
            m = LOOP_RE.match(i.func)
            if m and (m[1], i.num) not in pid_loops and (m[1], i.num) not in done:
                done.add((m[1], i.num))
                out.append(_item(sh, "PFD", "Finding", i.tag, "Instrument loop shown on the PFD was not found on the P&IDs.", "Medium"))
    return out


# ------------------------------------------------------------ entry
def run_review(sheets: list[Sheet], rules: dict, line_list: Path | None = None,
               pfd_sheets: list[Sheet] | None = None) -> dict:
    cfg = rules.get("review", {}) or {}
    usable = [s for s in sheets if s.has_text]
    items, skipped = [], []
    for s in sheets:
        if not s.has_text:
            skipped.append(f"{s.sheet_id}: no text layer, not reviewed")
    items += check_relief(usable, cfg)
    items += check_loops(usable)
    items += check_valves(usable, cfg)
    items += check_relief_isolation(usable, cfg)
    items += check_equipment_isolation(usable)
    if line_list:
        listed = read_line_list(line_list)
        if listed:
            items += check_line_list(usable, listed)
        else:
            skipped.append(f"Line list {line_list.name}: no line numbers recognised, not compared")
    else:
        skipped.append("Line list: none uploaded, not compared")
    if pfd_sheets:
        items += check_pfd(usable, [s for s in pfd_sheets if s.has_text])
    else:
        skipped.append("PFD: none uploaded, not compared")
    rank = {"Finding": 0, "Verify": 1, "OK": 2}
    items.sort(key=lambda i: (CHECKS.index(i.check), rank[i.status], i.sheet, i.tag))
    return {"items": [i.to_dict() for i in items], "skipped": skipped}
