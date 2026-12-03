---
name: plc-buddy
description: >-
  Launch the Real-Time CX-Programmer Study Buddy Live HUD (/plc-buddy) on any .cxp or .cxt
  project in Simple Mode with auto-detected CP1E I/O pinout, Ctrl+S rung diffing, virtual
  pneumatic simulation, and Socratic coaching. Use whenever the user says "start my buddy",
  wants live Ctrl+S monitoring, or invokes /plc-buddy.
---

# Study Buddy Live HUD (`/plc-buddy`)

Start real-time `Ctrl+S` (and optional `Ctrl+C`) watching on a user's active Omron CX-Programmer project without modifying it.

## Steps

1. **Locate Target Project File:**
   - Use the `.cxp` or `.cxt` path provided by the user (or check the most recent `.cxp`/`.cxt` in the active workspace if obvious; ask the user concisely if ambiguous).
2. **Auto-Detect Custom Bench Pinout (`io_map` & `rig_preset`):**
   - Call `inspect_cxt_project(file_path)` to read `global_symbols` / I/O comments (e.g. `LG`, `LR`, `SOL3–SOL8`, `REED1–REED10`, `PB_START`, `PB_RST`).
   - Check if a `bench_io.json` exists next to the project file or if the user specified custom pins in chat.
   - Build `io_map` (and choose `rig_preset="cp1e_full_panel"` if 5 cylinders / `SOL1+SOL7+SOL8` appear, or `"cp1e_ab_da_c_sa"` / `"cp1e_abc_da"` otherwise).
3. **Select Mode (`simple` Default):**
   - Default to `exam_preset="simple"` (`cp1e_simple`: allows `SET`/`RSET`/`OUT`/`TIM`/`CNT`, enforces minimal NO/NC, catches unreset `SET` coils & runtime collisions).
   - Switch to `freeform`, `problem_x`, `problem_m1`, `full_panel`, or `open` only if the user asks for that specific mode.
4. **Launch Live Session:**
   - Call `start_study_buddy(file_path=..., exam_preset=..., rig_preset=..., io_map=..., watch_clipboard=True, launch_hud=True, open_browser=True)`.
5. **Report Clearly:**
   - Share the clickable `hud_url` (`http://127.0.0.1:<port>/`), clickable project link, active `exam_preset` + detected `io_map`, initial snapshot stats (`rungs`, `errors`, `warnings`, `sim_passed`, top Socratic nudge), and quick workflow tip (`Win + Left` for CX-Programmer, `Win + Right` for Study Buddy HUD, press `Ctrl+S` after each edit).
