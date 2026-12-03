---
name: plc-simplify
description: >-
  Refactor an over-interlocked or bloated Omron .cxp or .cxt ladder program (/plc-simplify)
  into clean Simple Mode (<= 4 contacts per rung, minimal NO/NC, clean SET/RSET) with
  mandatory Before/After simulation equivalence proof. Use whenever the user asks to simplify,
  clean up redundant interlocks, reduce NC/NO contacts, or invokes /plc-simplify.
---

# Ladder Simplifier (`/plc-simplify`)

Refactor working or overly verbose Omron CP1E ladder logic into clean, minimal-contact **Simple Mode (`cp1e_simple`)** while proving 100% behavioral equivalence.

## Steps

1. **Establish Baseline Before Touching Anything:**
   - Call `inspect_cxt_project(file_path)` on the target `.cxp` or `.cxt`.
   - Extract exact hardware pinout from `GlobalVariables` (preserve every custom pin and CPU type like `CP1E-E40` or `CP1E-N40` unchanged).
   - Run `check_cp1e_exam_rules(file_path=..., profile="cp1e_simple", rig_preset=..., io_map=...)` and record baseline `simplicity` metrics (`total_contacts`, `no_contacts`, `nc_contacts`, `max_contacts_per_rung`, `SIMPLIFY_RUNG` count).
   - Run `simulate_pneumatic_ladder(file_path=..., rig_preset=..., exam_preset="simple", io_map=...)` (with full run + post-Done reset + mid-cycle reset if applicable) and record exact `events` timeline.
2. **Eliminate Over-Interlocking Cleanly:**
   - Keep instructions strictly inside `cp1e_simple` (`LD`/`AND`/`OR` NO & NC, `OUT`, `SET`, `RSET`, `TIM`, `CNT`, `END`).
   - Do **not** add redundant `AND NOT <opposing_coil>` on rungs that already `RSET <opposing_coil>` alongside `SET <coil>`.
   - Use scan order cleanly (e.g., place `CNT`, `Done`, and `PB_RST` sweeps intentionally so downstream step rungs drop stacked `ANDNOT C000` / `ANDNOT 0.01` / `ANDNOT <opposite>` guards).
   - Target **`<= 4` NO/NC contacts per rung** across all logic rungs and `0` `SIMPLIFY_RUNG` info findings.
3. **1-Shot Mandatory Equivalence & Atomic Export (`build_verified_cxt`):**
   - Call `build_verified_cxt(output_dir=..., plc_name=..., symbols=..., mnemonic_text=..., profile="cp1e_simple", rig_preset=..., exam_preset="simple", io_map=..., press_reset_at=..., test_mid_cycle_reset_at=...)` to atomically validate mnemonics + `cp1e_simple` (`error_count == 0`, `warning_count == 0`, `info_count == 0`, `max_contacts_per_rung <= 4`), prove post-Done & mid-cycle `PB_RST` simulation (`0` collisions, `0` stalls), and export the native `CXProgVer:="1.5"` `.cxt` in a single call.
   - Verify exact `events` match against the baseline (or fixed defects if original had bugs).
4. **Safe Delivery & Before/After Summary:**
   - Never modify binary `.cxp` files in place; write to a dedicated new `.cxt` filename via `build_verified_cxt` (or replace the target `.cxt` only if explicitly requested).
   - Present a crisp **Before vs After** contact comparison table, rung-by-rung explanation of removed clutter, and CX-Programmer opening steps.
