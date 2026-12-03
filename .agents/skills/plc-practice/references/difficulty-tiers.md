# PLC Practice Difficulty Tiers (Omron CP1E-N40 / CP1E-E40)

All tiers target the `AGENTS.md` Part 3 bench profile under **§3.4 Lab/Exam Mode**:
- **Allowed**: NO (`LD`, `AND`, `OR`), NC (`LD NOT`, `AND NOT`, `OR NOT`), `AND LD`, `OR LD`, `OUT` (physical outputs only), `TIM`, `CNT`, `END(001)`.
- **Forbidden**: `W`/`H`/`D`/internal `CIO` bits, `DIFU`, `DIFD`, `SET`, `RSET`, `KEEP`, `MOV`, `CMP`, `IL`/`ILC`, ST (unless explicitly unlocked in Level 5).

---

## Default Practice I/O Pinout Table

*(Users can re-address directly on the ladder diagram in CX-Programmer per §3.5.)*

| Function | Default Address | Comment | Notes |
|---|---|---|---|
| Start Pushbutton (`SW4`) | `0.00` | `PB_START` | Momentary NO (default lab pin) |
| Reset/Abort Pushbutton (`SW5`) | `0.01` | `PB_RESET` | Momentary NO (`AND NOT 0.01` stops/resets) |
| Single-Acting Cyl 1 (`REED1`/`REED2`) | `0.02` / `0.03` | `REED1 Ext` / `REED2 Ret` | `SOL1` (`100.00`) must stay ON while extended |
| Single-Acting Cyl 2 (`REED3`/`REED4`) | `0.04` / `1.00` | `REED3 Ext` / `REED4 Ret` | `SOL2` (`100.01`) must stay ON while extended |
| Double-Acting Cyl A (`REED5`/`REED6`) | `0.05` / `0.06` | `REED5 A+` / `REED6 A-` | `SOL3` (`100.03`) / `SOL4` (`100.04`) (confirmed) |
| Double-Acting Cyl B (`REED7`/`REED8`) | `0.07` / `0.08` | `REED7 B+` / `REED8 B-` | `SOL5` (`100.05`) / `SOL6` (`100.06`) (confirmed) |
| Double-Acting Cyl C (`REED9`/`REED10`) | `0.09` / `0.10` | `REED9 C+` / `REED10 C-` | `SOL7` (`101.00`) / `SOL8` (`101.01`) (confirmed) |
| Double-Acting Cyl D (`REED11`/`REED12`) | `1.01` / `1.02` | `REED11 D+` / `REED12 D-` | `SOL9` (`101.04`) / `SOL10` (`101.05`) |
| Green / Red Lamps | `101.02` / `101.03` | `LG` / `LR` | Standard status lamps |

---

## Tier Curriculum

### Level 1 — Single Cylinder & Actuator Basics
- **Focus**: Basic seal-in latches, single-acting spring-return holding vs. double-acting opposite-coil interlocks, simple `TIM` dwell, `LR`/`LG` lamp control.
- **Example Drills**:
  1. **1A — Double-Acting Dwell**: `PB_START` -> `A+` -> hold `3 sec` (`T000`) -> `A-`, `LR` ON while active.
  2. **1B — Single-Acting Clamp**: `PB_START` -> `SOL1` energizes (`REED1`) -> hold `4 sec` (`T000`) -> de-energize `SOL1` (spring return to `REED2`), `LG` ON when done.
  3. **1C — Alternating 2-Position**: `PB_START` -> `2 sec` pre-warn (`LR` ON) -> `A+` -> `A-` -> `LG` ON.

### Level 2 — Conflict-Free 2-Cylinder Gray-Code + Counter
- **Focus**: `A+ B+ A- B-` or `B+ A+ B- A-` (no trapped reed switches), startup delay timer, `CNT` (`2x`–`5x`), `LR` run latch + `LG` completion lamp, `PB_RESET` abort.
- **Example Drills**:
  1. **2A (Problem B Pattern)**: `PB_START` -> `LR` ON + `2 sec` delay -> `3x [A+ -> B+ -> A- -> B-]` -> `LR` OFF & `LG` ON.
  2. **2B — Single + Double Gray-Code**: `PB_START` -> `4x [SOL1+ -> A+ -> SOL1- -> A-]` (`SOL1` stays latched until `A+` reaches `REED5`), `LG` ON after 4 cycles.

### Level 3 — Trapped-Signal / Cascade Sequences (Zero Memory Bits)
- **Focus**: Sequences like `A+ B+ B- A-` or `A+ C+ [2s C-] || [B+ 4s B-] A-` (3-cylinder staggered retract) where releasing a reed switch could re-trigger an earlier output.
- **Zero-Memory-Bit State-Carrier Patterns** (must be verified when designing Level 3/4 drills):
  1. **Hold-Coil Differentiation**: Keep an earlier double-acting extend coil (e.g., `SOL3` `100.03`) energized past its own cylinder stroke until a later reed switch (`REED9`) clears it; gate the downstream start condition with `AND SOL3`, and gate `A-` with `AND NOT SOL3`.
  2. **Run-Lamp (`LR`) / Timer (`T000`) Gate**: Use `LR` (`101.03`) to gate active rungs and `T000` (`#020`) to separate pre-start idle from active cycle start.
  3. **Counter (`C000`) Completion Cutoff**: Use `AND NOT C000` on the cycle-restart branch to stop cleanly after `N` cycles without needing a separate step bit.

### Level 4 — Parallel Branches, 3–4 Cylinders & Flashing Indicators
- **Focus**: Simultaneous motions (`A+ & B+`), parallel timer branches joining before `C-`, mixing single-acting (`SOL1`/`SOL2`) + double-acting (`SOL3–10`), `TIM` blink oscillator (`0.5s ON / 0.5s OFF` on `LR`), multi-cycle counters + mid-cycle `PB_RESET`.
- **Example Drills**:
  1. **4A — Parallel Clamp & Punch**: `PB_START` -> `SOL1+` (clamp holds) -> `[A+ & B+ simultaneously]` -> `2 sec` dwell -> `[A- & B-]` -> `SOL1-` release, `2x`, `LR` blinks during cycle.
  2. **4B — 3-Cylinder Staggered Retract (Advanced)**: `A+ -> C+ -> (T000 2s -> C-) || (B+ -> T001 4s -> B-) -> A-`, `2x`, `LG` ON on completion.

### Level 5 — Finite State Machines & Bug-Hunt `.cxt` Drills
- **Focus**: Multi-mode FSM design (`Idle`, `Pre-Warn`, `Auto Run`, `Cycle Complete`, `Reset/Abort`) and debugging broken `.cxt` files.
- **Bug-Hunt `.cxt` Drills**: Generate a native `CXProgVer:="1.5"` `.cxt` in a dedicated output folder (e.g. `./practice_out/` or the user's chosen folder) with **2–4 realistic Omron bugs**:
  - Unbreakable self-latch (`OR 100.03` after `ANDNOT C000` with no break contact).
  - Adjacent-rung scan deadlock (Rung `N` kills `100.06` on `0.08`, Rung `N+1` requires `0.08 AND 100.06`).
  - Trapped reed switch re-energizing `C+` during `C-`.
  - Counter preset off-by-one (`#1` instead of `#2`, firing before Cycle 1 finishes).
  - Single-acting solenoid (`SOL1`) unlatched at `REED1` before hold timer finishes (drops cylinder early!).
  - Swapped timer or duplicate solenoid comments in `GlobalVariables`.
- *(Optional unlock for Level 5 FSM only)*: If the user explicitly asks to practice advanced state machines with memory bits (`W0.00`..`W0.xx`), state that §3.4 is temporarily unlocked for that drill.
