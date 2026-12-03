---
name: plc-audit
description: >-
  Run a full safety, Simple Mode / exam-rule, contact-simplicity, and virtual pneumatic
  simulation audit (/plc-audit) on any Omron CX-Programmer .cxp or .cxt project without
  modifying it. Use whenever the user asks to check, debug, find fatal flaws in, or review a
  PLC file, or invokes /plc-audit.
---

# PLC Safety & Logic Auditor (`/plc-audit`)

Perform a non-destructive, scan-verified engineering audit on any `.cxp` (binary PKWARE DCL) or `.cxt` project file.

## Steps

1. **Inspect Project & Section Logic (Read-Only):**
   - Call `inspect_cxt_project(file_path)` (supports both `.cxp` and `.cxt` natively) to extract PLC/CPU metadata, `global_symbols`, multi-word overlaps, ST lint, duplicate coils, unbreakable latches, scan-order deadlocks, mixed `OUT` + `SET`/`RSET`, and unused/undocumented symbols.
   - Call `extract_cxt_section(file_path, section_name, render_ascii=True)` when detailed rung logic or ASCII ladder inspection is needed.
2. **Resolve CP1E Hardware Map & Check Rules:**
   - Infer custom `io_map` from `global_symbols` / `bench_io.json` (matching `SW4/5`, `REED1–10`, `SOL1–8`, `LAMP1/2`).
   - Call `check_cp1e_exam_rules(file_path=..., profile=..., rig_preset=..., io_map=...)` using `"cp1e_simple"` by default (or `"cp1e_strict"` / `"cp1e_work_bits"` / `"open"` if specified by the user).
   - Capture `simplicity` metrics (`total_contacts`, `nc_contacts`, `max_contacts_per_rung`, `SIMPLIFY_RUNG`, `UNRESET_SET_COIL`, `SAME_RUNG_OPPOSING_SET`).
3. **Run Virtual Pneumatic Simulation:**
   - Call `simulate_pneumatic_ladder(file_path=..., rig_preset=..., exam_preset="simple", io_map=..., max_seconds=35.0)` (and test `press_reset_at` if a Done/hold sequence needs reset verification).
   - Inspect runtime `faults` (`SOLENOID_COLLISION`, `SPRING_CHATTER`, `SEQUENCE_STALL`) and the step-by-step `events` trace.
4. **Deliver Prioritized Audit Report (No Speculation):**
   - Group findings clearly:
     1. **Fatal / Safety Flaws** (runtime collisions, sequence stalls, unbreakable latches, scan-order deadlocks, same-rung opposing `SET`, unreset `SET` coils, duplicate coils).
     2. **Rule & Simplicity Findings** (forbidden functions/memory, >4-contact rungs, redundant `AND NOT` interlocks, contact summary).
     3. **Maintainability** (unused symbols, undocumented addresses, mixed `OUT`+`SET`/`RSET`).
   - Offer concrete fix steps (or suggest `/plc-simplify` or `/plc-buddy` for live `Ctrl+S` guided fixing).
