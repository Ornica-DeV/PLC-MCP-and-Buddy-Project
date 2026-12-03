# Whiteboard-to-`.cxt` Design Patterns & CP1E Playbook

Quick reference for reading whiteboard PLC diagrams and avoiding classic Omron CP1E-N40/E40 sequence bugs.

---

## 1. Reading Whiteboard Notation Accurately

| Whiteboard Notation | Meaning in Ladder Logic | Omron CP1E Implementation |
|---|---|---|
| `A+` / `A-` | Cylinder A extends / retracts | Double-acting: energize `SOL_EXT` until `REED_EXT` (or next step); Single-acting: hold `SOL` ON for `A+`, OFF for `A-` |
| Arrow `A+ --(3s)--> B+` | Delay 3 seconds **after** `A` finishes extending before starting `B+` | `AND REED_A_EXT` feeds `TIM 000 #30`; next step triggers on `T000` |
| Diagonal slash `/(2s)` on transition | Dwell/delay before moving on | `TIM` driven while current state active |
| Parallel `A+B+` at the same step | Both `A+` and `B+` command simultaneously | Wait for `REED_A_EXT AND REED_B_EXT` before starting downstream timer/next step! |
| Repeat brace `} 3x` or `CNT < 3` | Loop core sequence 3 times (`N` branch when counter done) | `CNT C000 #3`; loop condition checks `ANDNOT C000`; final step (`C+` or `LG`) triggers on `AND C000` |
| `CNT < 2` with `Y` back / `N` forward | Run 2 times (`1st` pass count=1->loop, `2nd` pass count=0->exit `N`) | `CNT C000 #2` (preset `#2`, NOT `#1` or `#3`!) |
| Trapezoid `LR` spanning entire cycle | Run lamp stays ON from `PB_START` until end of final repeat (`LG ON`) | `LR` latched on `PB_START` at Home, broken by `ANDNOT LG` and `ANDNOT PB_RST` |

---

## 2. Trapped-Signal Recipes (Zero-Memory vs `SET`/`RSET` vs `W`-Bit)

A **trapped signal** (signal memory conflict) happens when the same physical reed-switch combination appears in **two different steps** (e.g., `A- B-` at Idle AND `A- B-` between `1st` and `2nd` cycle, or `A+ B+` twice).

### A. Simple Mode (`cp1e_simple`: Minimal NO/NC + `SET`/`RSET`/`TIM`/`CNT`) — **Default**
Clean, compact (typically 1–4 contacts per rung), and immune to long `AND NOT` seal-in chains:
1. **Minimal-Contact Rule (No Over-Interlocking):** Do **not** stack `AND NOT` contacts for every reed and opposing coil when `SET`/`RSET` already tracks step state:
   ```text
   ; Minimal transition: wait for A+ reed & run lamp, then command B+ and drop A+
   LD 0.05       ; REED5 (A+)
   AND 101.01    ; LR Running
   SET 100.05    ; SOL5 (B+)
   RSET 100.03   ; SOL3 (A+)
   ```
   > **Note:** On rungs that execute both `SET <coil>` and `RSET <opposing_coil>`, do **not** add a redundant `AND NOT <opposing_coil>` — keep the rung clean and verify `0` collisions with `simulate_pneumatic_ladder(exam_preset="simple")`.
2. **Every `SET` Needs an `RSET`:** Make sure every coil turned ON via `SET` has a matching `RSET` either on the next transition rung or on the `PB_RST` reset rung (`UNRESET_SET_COIL` check).
3. **Never `OUT` + `SET`/`RSET` the Same Coil:** Use `SET`/`RSET` consistently on latched coils and `OUT` only on non-latched coils/timers/counters.
4. **Single-Acting `C+` Clamp:** `SET SOL_C` turns ON the spring valve cleanly and stays held until `PB_RST` executes `RSET SOL_C`.
5. **Mandatory `PB_RST` Sweep:** Pressing `PB_RST` MUST `RSET` all `EXT` coils (`SOL3`, `SOL5`, `SOL7`, single-acting `SOL1/2`), `RSET LR`/`LG`, and `SET` retract coils (`SOL4`, `SOL6`, `SOL8`) for any cylinder not yet at its retracted reed (`ANDNOT REED_RET`), plus reset `CNT` via the counter reset input (`LD ... OR PB_RST -> CNT`).

### B. Strict Zero-Memory Basic (`cp1e_strict`: NO/NC/`OUT`/`TIM`/`CNT` only)
When the user requests strict no-`SET`/`RSET` lab mode, carry state using existing physical flags:
1. **`LR` (Run Lamp) & `LG` (Done Lamp):** Separates *Idle at Home* (`LR=0, LG=0`) from *Active Cycle at Home* (`LR=1`) and *Finished Hold* (`LG=1`).
2. **Bistable Double-Acting Hold Trick:** A 5/2 double-solenoid stays in position even after you drop coil power, **or** keep a coil sealed in slightly longer until a downstream reed breaks it. Conversely, **do not** seal-in `OUT SOL_EXT` in a way that fights `OUT SOL_RET` on a later step (`SOLENOID_COLLISION`).
3. **`TIM` / `CNT` Completion Flags (`T000`, `C000`):** Distinguish *"before delay/count"* (`ANDNOT T000`) from *"after delay/count"* (`AND T000`), avoiding duplicate steps.
4. **Warning Gate:** If a diagram visits the *exact same* cylinder pose, timer state, AND counter state in two distinct steps with different outputs, flag that strict `cp1e_strict` cannot disambiguate it cleanly and recommend **Simple Mode (`cp1e_simple`)** or **`W`-bit Cascade (`cp1e_work_bits`)**.

### C. `W`-Bit Cascade (`cp1e_work_bits`: `W0.00–W0.07`)
Assign 1 bit per FSM state (`W0.00` = Pre-warn, `W0.01` = `A+`, `W0.02` = `B+`, ...):
- Top block: Step transition seal-in or `SET`/`RSET` rungs (`W0.00 -> W0.01 -> ...`), broken globally by `ANDNOT PB_RST`.
- Bottom block: Physical outputs `OUT` simply `OR` the active step bits (`LD W0.01 -> OUT SOL3_EXT`) with mutual `ANDNOT` interlocks!

---

## 3. Classic Omron CP1E Pitfalls Checklist

- **Decimal vs `#BCD` Timers:** Writing `TIM 000 20` instead of `TIM 000 #20` means **`0x20` hex = 3.2 s** instead of **2.0 s** in BCD mode (`TIM`)! Always prefix `TIM`/`CNT` presets with `#` (and verify zero `BCD_VS_BINARY_TC` warnings).
- **Chattering Single-Acting Valve:** Never put `ANDNOT REED_SA_EXT` directly in series with a single-acting solenoid coil unless pulsing is desired — once the cylinder hits the reed, the coil drops, the spring pushes it back off the reed, coil re-energizes, and it oscillates (`SPRING_CHATTER`).
- **Counter Pulse Trigger Edge:** `CNT` counts **rising-edge (`OFF -> ON`)** transitions on its CP line! Make sure the reed + solenoid condition truly goes `OFF` on reset/next cycle and transitions cleanly `0 -> 1` once per cycle — never twice in the same cycle.
- **Keep `END(001)` in a Final Section:** When generating native `omron_cxt`, `create_cxt_project` automatically places `END(001)` into the dedicated final `END` section so `Section1` stays clean in CX-Programmer.
