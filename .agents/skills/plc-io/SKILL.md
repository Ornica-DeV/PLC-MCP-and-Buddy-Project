---
name: plc-io
description: >-
  Configure, override, and remap physical I/O channels on the Omron CP1E-N40 / CP1E-E40
  5-cylinder trainer patchboard (EMG, SW1-SW6, REED1-10, SOL1-8, LAMP1 Green, LAMP2 Red).
  Use whenever a student uses custom bench wiring, wants to save a bench_io.json profile,
  wants Study Buddy/simulator io_map overrides, wants to convert a friend's .cxt file, or
  invokes /plc-io.
---

# CP1E I/O Mapper (`/plc-io`)

Safely map, validate, override, and remap CP1E-N40 / CP1E-E40 trainer panel I/O channels without breaking exam constraints or existing `.cxt` projects.

## 1. Real 5-Cylinder CP1E Trainer Panel Reference (`cp1e_full_panel`)

- **Physical PLC Limits:** Inputs `0.00–0.11`, `1.00–1.11` (24 pts) · Outputs `100.00–100.07`, `101.00–101.07` (16 pts)
- **Inputs (17 devices):**
  - `SW4` (`PB_START`): `0.00`
  - `SW5` (`PB_RST`): `0.01`
  - `REED1` / `REED2` (Cyl 1 Spring Ext/Ret): `0.02` / `0.03`
  - `REED3` / `REED4` (Cyl 2 Spring Ext/Ret): `0.04` / `0.05`
  - `REED5` / `REED6` (Cyl 3 Bistable Ext/Ret): `0.06` / `0.07`
  - `REED7` / `REED8` (Cyl 4 Bistable Ext/Ret): `0.08` / `0.09`
  - `REED9` / `REED10` (Cyl 5 Bistable Ext/Ret): `0.10` / `0.11`
  - `EMG` (E-Stop): `1.00`
  - `SW1` (Red PB), `SW2` (Selector), `SW3` (Selector), `SW6` (Green PB): `1.01`, `1.02`, `1.03`, `1.04`
- **Outputs (10 devices):**
  - `SOL1` (Cyl 1 Spring), `SOL2` (Cyl 2 Spring): `100.00`, `100.01`
  - `SOL3` / `SOL4` (Cyl 3 Bistable Ext/Ret): `100.02` / `100.03`
  - `SOL5` / `SOL6` (Cyl 4 Bistable Ext/Ret): `100.04` / `100.05`
  - `SOL7` / `SOL8` (Cyl 5 Bistable Ext/Ret): `100.06` / `100.07`
  - `LAMP1` (`LG` Green), `LAMP2` (`LR` Red): `101.00`, `101.01`

*(For legacy class Problem X / Problem M1 defaults, see presets `cp1e_ab_da_c_sa` and `cp1e_abc_da`.)*

## 2. Canonical `bench_io.json` Profile Format

Save custom student/bench wiring in a dedicated output folder (never inside system/repo internals) as `bench_io.json`:

```json
{
  "rig_preset": "cp1e_full_panel",
  "io_map": {
    "SW4": "0.00",
    "SW5": "0.01",
    "SOL3": "100.00",
    "SOL4": "100.04",
    "LAMP1": "101.01",
    "LAMP2": "101.02"
  }
}
```

## 3. Workflow A — Set / Override Custom Wiring in MCP Tools

1. **Extract devices & addresses** from the user's Thai/English prompt or trainer panel photo (remember aliases like `PB_START` → `SW4`, `PB_RST` → `SW5`, `LG` → `LAMP1`, `LR` → `LAMP2`, `R1`..`R10` → `REED1`..`REED10`, `Z1`..`Z8` → `SOL1`..`SOL8`).
2. **Validate every address** via `parse_omron_addresses` (inputs must be `0.00–0.11` or `1.00–1.11`; outputs must be `100.00–100.07` or `101.00–101.07`; no duplicate addresses).
3. **Pass `io_map` directly** into existing MCP tools (inline dict or path to `bench_io.json`):
   - `check_cp1e_exam_rules(..., profile="cp1e_simple", rig_preset="cp1e_ab_da_c_sa" | "cp1e_full_panel", io_map=...)`
   - `simulate_pneumatic_ladder(..., exam_preset="simple", rig_preset="cp1e_ab_da_c_sa" | "cp1e_full_panel", io_map=...)`
   - `start_study_buddy(..., exam_preset="simple" | "freeform" | "full_panel", rig_preset=..., io_map=...)`
   - Or CLI HUD: `uv run cx-programmer-buddy "<file.cxp>" --exam simple --io-map "<bench_io.json>"`

## 4. Workflow B — Safely Remap a Friend's `.cxt` File to Your Own Bench Wiring

Never overwrite a student's original `.cxt` in place. Write a remapped copy using the 2-pass remapper script ([remap_cxt_io.py](./scripts/remap_cxt_io.py)) located in this skill's `scripts/` directory (works from either `<repo>/.agents/skills/plc-io/` or the global plugin `~/.gemini/config/plugins/cx-programmer/skills/plc-io/`):

- **Option 1 — Using two `bench_io.json` files (`--from-io` and `--to-io`):**
  ```powershell
  python "<skill_dir>/scripts/remap_cxt_io.py" `
    --input "friend_solution.cxt" `
    --output "my_bench_solution.cxt" `
    --from-io "friend_bench_io.json" `
    --to-io "my_bench_io.json"
  ```
- **Option 2 — Direct address swap JSON (`--map`, supports cyclic swaps cleanly):**
  ```powershell
  python "<skill_dir>/scripts/remap_cxt_io.py" `
    --input "friend_solution.cxt" `
    --output "my_bench_solution.cxt" `
    --map '{"100.00": "100.03", "100.03": "100.00", "101.01": "101.02", "101.02": "101.01"}'
  ```
- **Mandatory Post-Remap Gate:** Always run `inspect_cxt_project` and `check_cp1e_exam_rules` on the newly written `.cxt` file before handing it back.
