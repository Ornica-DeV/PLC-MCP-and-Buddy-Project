---
name: plc-practice
description: >-
  Generates Omron CP1E-N40 / CP1E-E40 PLC practice problems—including whiteboard-style
  displacement-step timing diagrams, Finite State Machine (FSM) diagrams, combined exam
  sheets, and bug-hunt .cxt drills—offers progressive 3-tier hints, and grades user
  .cxp/.cxt solutions using the cx-programmer MCP server. Use whenever the user asks for a
  PLC practice problem, timing diagram, state machine exercise, pneumatic sequence drill,
  feedback/grading on a practice ladder file, or invokes /plc-practice.
---

# PLC Practice Generator (`/plc-practice`)

Generate realistic lab/exam pneumatic & lamp-control exercises aligned with `AGENTS.md` Part 3, render crisp diagrams, provide progressive hints, and grade user `.cxp`/`.cxt` submissions.

## Steps

### 1. Choose Mode & Difficulty Tier
Read [difficulty-tiers.md](./references/difficulty-tiers.md) and select a tier (default to **Level 2** or **Level 3** if the user does not specify, or pick the next level above their recent drills):
- **Modes**:
  - **Timing Diagram**: Displacement-step chart (cylinders A/B/C + lamps `LR`/`LG` + timer brackets + repeat brace).
  - **Finite State Machine (FSM)**: State-transition diagram (Idle, Pre-Warn, Sequence Steps, Hold, Done, Reset).
  - **Combined Exam Sheet**: Both Timing Diagram + FSM + I/O pinout + behavioral specification.
  - **Bug-Hunt `.cxt` Drill**: A flawed `.cxt` file saved to a new filename in a dedicated output folder (e.g. `./practice_out/` or the user's chosen folder) with 2–4 planted Omron bugs for the user to diagnose and fix.

### 2. Enforce Hardware & §3.4 Solvability Check
Design every exercise strictly around `AGENTS.md` Part 3:
- **PLC**: Omron **CP1E-N40 / CP1E-E40** (`0.00–0.11`, `1.00–1.11`, `100.00–100.07`, `101.00–101.07`).
- **Actuators**: Single-acting (`SOL1–2` / `REED1–4`, coil stays ON while extended) and/or double-acting (`SOL3–10` / `REED5–10+`, odd=Extend, even=Retract).
- **Pushbuttons**: `SW4` (`PB_START` on `0.00`), `SW5` (`PB_RESET` on `0.01`, momentary NO).
- **Lab Constraint (`AGENTS.md` §3.4)**:
  - **Simple Mode (`cp1e_simple`, recommended default for clean `SET`/`RSET` drills)**: Zero internal bits (`W`/`H`/`D`/internal `CIO`) by default, minimal NO/NC contacts (`<= 4` per rung), only NO/NC + `OUT` + `SET` + `RSET` + `TIM` + `CNT` + `END(001)` allowed (no `KEEP`/`DIFU`/`DIFD`/compare/math/`@`).
  - **Strict Exam Mode (`cp1e_strict`)**: Zero internal memory bits AND no `SET`/`RSET` (unless Level 5 explicitly unlocks `W` bits).
- **Solvability Gate**: Before presenting any problem, verify (or quick-simulate with `simulate_pneumatic_ladder`) that it solves cleanly under the chosen mode (`cp1e_simple` or `cp1e_strict`). Never assign an unsolvable sequence.

### 3. Render the Visual Problem Diagram
- **Timing / Displacement-Step Diagram**:
  1. Read [diagram-spec.md](./references/diagram-spec.md) and write a JSON spec file in your scratch directory.
  2. Run the SVG renderer ([render_timing_svg.py](./scripts/render_timing_svg.py)) from this skill's directory (works from `<repo>/.agents/skills/plc-practice/` or the global plugin `~/.gemini/config/plugins/cx-programmer/skills/plc-practice/`):
     ```powershell
     python "<skill_dir>/scripts/render_timing_svg.py" --spec "<spec.json>" --out "<diagram.svg>"
     ```
  3. Copy or write the SVG into the conversation artifact directory and present it inside a Markdown artifact (`![Timing Diagram](file:///.../diagram.svg)`) or link it cleanly.
- **Finite State Machine (FSM)**:
  - Render a valid Mermaid `stateDiagram-v2` block (quote any state/transition labels containing parentheses, brackets, `+`, `-`, `/`, or `:`, e.g., `S1["Step 1 (A+ Extend)"]`).

### 4. Present the Problem Without Spoiling the Solution
Include:
1. Problem badge/title and difficulty level.
2. Rendered visual diagram (SVG timing chart and/or Mermaid FSM).
3. I/O Pinout Table (raw addresses + short labels per `AGENTS.md` §3.5).
4. Behavioral requirements (idle state, startup delay, cycle count, end/done state, `PB_RESET` behavior).
5. Constraint reminder (`CP1E-N40/E40`, NO memory bits, and whether Simple Mode `SET`/`RSET`/`OUT`/`TIM`/`CNT` or Strict NO/NC/`OUT`/`TIM`/`CNT` applies).

Do **not** include ladder mnemonics, rung logic, or `.cxt` solutions unless the user asks for hints, an answer key, or Bug-Hunt mode.

### 5. Progressive Hints, Grading & Answer Key
- **3-Tier Hint Loop** (only when asked):
  - *Tier 1 (Concept)*: Point out where a trapped limit switch, spring-return hold, or counter reset edge occurs.
  - *Tier 2 (State Carrier)*: Name which physical output/lamp/timer/counter bit can carry memory across that step.
  - *Tier 3 (Rung Outline)*: List the rung-by-rung structure and break contacts without giving verbatim copy-paste mnemonics.
- **Grading User `.cxp` / `.cxt` Submissions**:
  1. Call `inspect_cxt_project(file_path)` and `extract_cxt_section(file_path, section_name, render_ascii=True)` via the `cx-programmer` MCP server.
  2. Check `AGENTS.md` §3.4 compliance (reject any `W`/`H`/`D`/internal bits or forbidden instructions if lab mode is active).
  3. Trace scan order against the problem spec (opposing solenoid interlocks, trapped reeds, single-acting hold, counter preset & reset condition, `LR`/`LG` lamp logic).
  4. Report pass/fail per requirement plus exact rung-level fixes.
- **Generating Answer Key (or Bug-Hunt `.cxt`)**:
  - Use raw addresses + comment-only `GlobalVariables` (`AGENTS.md` §3.5).
  - Validate with `inspect_cxt_project` (answer keys must have 0 errors, 0 warnings, 0 duplicate coils, 0 unused symbols, 0 undocumented addresses) + scan-by-scan Python simulation.
  - Save to a **new** filename in a dedicated output folder (e.g. `./practice_out/` or the user's chosen folder) — never overwrite existing user files.
