---
name: whiteboard-to-cxt
description: >-
  Converts whiteboard photos, displacement-step timing diagrams, Finite State Machine (FSM)
  diagrams, or text sequence specs into validated, simplified, directly CX-Programmer-openable
  native Omron CXProgVer 1.5 .cxt files with rung-by-rung Thai/English teaching explanations.
  Use whenever the user uploads a whiteboard PLC diagram, timing chart, state machine photo,
  or asks to create a .cxt solution from a pneumatic sequence.
---

# Whiteboard-to-`.cxt` Engineering Pipeline (`whiteboard-to-cxt`)

Turn whiteboard timing diagrams, FSM flowcharts, or pneumatic sequence descriptions into **validated, simplified, native `CXProgVer:="1.5"` `.cxt` projects** that open cleanly in **Omron CX-Programmer**, plus clear Thai or English teaching notes.

See [design-patterns.md](./references/design-patterns.md) for timing/FSM notation rules, trapped-signal recipes across all 3 ladder styles, and CP1E pitfalls.

## 7-Stage Pipeline

### Stage 1 — Extract & Confirm the Spec
Inspect the whiteboard photo or sequence specification carefully before writing a single mnemonic:
1. **Actuators & Valve Types:** Identify every cylinder (`A`, `B`, `C`, `D`, `E`) and whether it is **Double-Acting (5/2 bistable)** or **Single-Acting (4/2 spring-return)**.
2. **Idle / Home State:** Identify initial retracted states (`A- B- C-`), initial lamp state (`LR OFF`, `LG OFF`), and trigger switch (`PB_START`).
3. **Timers & Delays:** Convert seconds on arrows/brackets into **Omron `#BCD` units (`0.1 s` per count)**: e.g., `2s -> TIM 000 #20`, `3s -> TIM 001 #30` (or `#020`, `#030`).
4. **Loops / Counters:** Convert repeat braces (`3x`, `CNT < 2`, `CNT < 3`) carefully:
   - Wait: verify `CNT` meaning on the board! Both `3x` brace and `CNT < 3` (branch `Y` back when count `< 3`, exit `N` after 3 runs) mean `#3`; `CNT < 2` means **2 loops (`#2`)**!
5. **End / Hold / Reset State:** Check which lamp stays ON at completion (`LG ON`, `LR OFF`), whether a clamp (`C+` or `A+`) must hold until `PB_RST`, and what `PB_RST` must do both **after completion** and **mid-cycle**.
6. **Ambiguity Gate:** If any whiteboard time, switch name, or cylinder letter is blurry/illegible, ask a concise clarifying question before assuming.

### Stage 2 — Resolve Bench I/O Pinout (`cp1e-io-mapper`)
Determine the exact physical CP1E-N40 / CP1E-E40 addresses:
1. Apply any explicit addresses given by the user in their prompt first, or load their `bench_io.json` profile if provided.
2. Otherwise use `cp1e_full_panel` (5-cyl trainer), `cp1e_ab_da_c_sa` (legacy `A/B` DA + `C` SA), or `cp1e_abc_da` (3 DA).
3. Validate **every** address using `parse_omron_addresses` (inputs `0.00–0.11`/`1.00–1.11`; outputs `100.00–100.07`/`101.00–101.07`; zero collisions).

### Stage 3 — Select Ladder Style & Check for Trapped Signals
Support all **3** Omron CP1E styles cleanly:
- **Mode 1 (Default — Simple Mode `cp1e_simple` / `simple` per `AGENTS.md` §3.4):**
  - Permitted **ONLY**: `LD`, `LD NOT`, `AND`, `AND NOT`, `OR`, `OR NOT`, `AND LD`, `OR LD`, `OUT`, `SET`, `RSET`, `TIM`, `CNT`, `END(001)` (never mix `OUT` + `SET`/`RSET` on the same coil; forbid `KEEP`, `DIFU`/`DIFD`, `@`/`%` edge modifiers, `MOV`, `CMP`, `IL`/`ILC`).
  - **Memory:** Physical I/O (`0.xx`/`1.xx`, `100.xx`/`101.xx`) + `TIM` + `CNT` ONLY by default (no `W`/`H`/`D`/internal `CIO`; only opt into `allowed_work_bits` if the sequence has a true trapped signal).
  - **Anti-Over-Interlock Style:** Target **`<= 4` NO/NC contacts per rung**. Prefer clean `SET` + opposing `RSET` transitions and a dedicated `PB_RST` reset rung instead of stacked `AND NOT` chains or redundant `AND NOT <opposing_coil>` when already executing `RSET <opposing_coil>` in the same rung.
- **Mode 2 (Strict Zero-Memory Exam Mode `cp1e_strict` — when user forbids `SET`/`RSET`):**
  - Permitted: `LD`, `LD NOT`, `AND`, `AND NOT`, `OR`, `OR NOT`, `AND LD`, `OR LD`, `OUT`, `TIM`, `CNT`, `END(001)` (plus physical outputs, `T`, `C` completion bits). No `W`/`H`/`D` and no `SET`/`RSET`.
  - *Trapped-Signal Rule:* If the sequence visits the same reed state twice in one cycle or needs mid-cycle memory that cannot be carried cleanly by `LR`, `TIM`/`CNT`, or holding a bistable solenoid until a later reed, **explicitly explain the trapped signal** and ask whether to unlock **Mode 1 (`cp1e_simple` `SET`/`RSET`)** or **Mode 3 (`W0.00–W0.07`)**.
- **Mode 3 (`W`-Bit Cascade Mode — `cp1e_work_bits`):**
  - Use `W0.00–W0.07` step coils (`OUT` seal-in latches in `cp1e_work_bits`, or `SET`/`RSET` via `cp1e_simple` + `allowed_work_bits`) cleanly driving output rungs at the bottom.

### Stage 4 — Mandatory Validation & Virtual Simulation Gate
Before finalizing any `.cxt`:
1. Call `parse_and_validate_mnemonics` → fix **all errors** and inspect **all warnings** (especially duplicate coils, `#BCD` timer values, unbreakable latches, scan-order deadlocks, mixed `OUT` + `SET`/`RSET`).
2. Call `check_cp1e_exam_rules` with the matching `profile` (`"cp1e_simple"` by default, or `"cp1e_strict"` / `"cp1e_work_bits"`), `rig_preset`, and `io_map` → confirm `0` errors (`FORBIDDEN_INSTRUCTION`, `FORBIDDEN_MEMORY_AREA`, `SAME_RUNG_OPPOSING_SET`), `0` `UNRESET_SET_COIL` warnings, and check `simplicity` (`max_contacts_per_rung <= 4`, zero `SIMPLIFY_RUNG` hints in Simple Mode).
3. Call `simulate_pneumatic_ladder` (with `rig_preset`, matching `exam_preset="simple"`/`"problem_x"`/etc., `io_map`, and `max_seconds` long enough to cover full cycles + `PB_RST` reset) → verify:
   - `0` `SOLENOID_COLLISION`, `0` `SPRING_CHATTER`, `0` `SEQUENCE_STALL`.
   - Exact timer delays (e.g., `2.0 s`, `3.0 s`), exact cycle count, expected `LG`/`LR` state, and full return to Home on `PB_RST`.

### Stage 5 — Simplification Pass + Equivalence Proof
Review the working rungs to eliminate redundant contacts, duplicate conditions, over-interlocked `AND NOT` chains, or unnecessary helper timers:
- Aim for `<= 4` contacts per rung and zero `SIMPLIFY_RUNG` info findings without breaking safety interlocks or exam rules; **re-run `simulate_pneumatic_ladder`** and confirm the simulated cylinder/lamp event sequence and timings remain identical.

### Stage 6 — Export Native Omron `.cxt` (`CXProgVer:="1.5"`)
Follow `AGENTS.md` §3.5:
1. Write **raw physical addresses** (`0.00`, `100.03`, `T000`, `C000`) in every ladder rung.
2. Put human-readable labels into `symbols` as **comment-only entries** (`{"name": "", "address": "0.00", "comment": "SW4 PB_START"}`), producing `,0.00,BOOL,,SW4 PB_START;` inside `GlobalVariables`.
3. Call `create_cxt_project(..., device_type="CP1E", cpu_type="N40", cxt_format="omron_cxt")` writing to a clean dedicated path/filename (never overwriting unrelated `.cxp` files).
4. Re-check the saved `.cxt` with `inspect_cxt_project` if any final verification is needed.

### Stage 7 — Deliver Full Student Teaching Package
Respond in the user's language (**Thai** or **English**) with all 5 items:
1. **Extracted Spec & I/O Pinout Table** (switches, cylinders, reeds, solenoids, lamps, timers/counters).
2. **Saved Native `.cxt` Path** (+ note if any companion `.tsv`/`_mnemonics.txt` files were created).
3. **Simulation Verification Summary** (confirmed delays, cycle count, reset behavior, 0 collisions/stalls).
4. **Rung-by-Rung Teaching Breakdown** (plain explanation of *what each rung does* and *why each contact/interlock is there*).
5. **CX-Programmer Opening Reminder**:
   - **`File > Open`** (`Ctrl+O`) → switch filter to **`CX-Programmer Text Files (*.cxt)`** → open the file.
   - Left **Project Workspace** (`Alt+1` if hidden) → expand **`NewPLC1 [CP1E]` → `Programs` → `NewProgram1` → `Section1`** → right-click **`Open`** (or double-click).
   - Enable **`View > Show Comments`**, **`File > Save As`** `.cxp`, **`Ctrl+F7`** compile, **`Ctrl+Shift+W`** CX-Simulator.
   - *(Only call `open_in_cx_programmer` if the user explicitly asks to launch CX-Programmer.)*
