# CX-Programmer MCP Server (`v0.3.6`) — User Guide

**Language / ภาษา:** **English** | [ภาษาไทย (Thai)](USER_GUIDE.th.md) · [Back to README](../README.md)

Welcome to the **CX-Programmer MCP Server & Real-Time Socratic Study Buddy** guide.  
This server connects AI assistants (and a standalone floating Study Buddy HUD) across **Windows, macOS, and Linux** to **Omron CX-Programmer** (`.cxp` binary projects, `.cxt` text projects, ladder mnemonics, symbol tables, IEC 61131-3 Structured Text, CP1E-N40/E40 lab linting, and virtual pneumatic rig simulation).

---

## 1. Quick Start & MCP Client Setup

### Prerequisites
- **Windows 10/11**, **macOS**, or **Linux** with **Python 3.10+**
- [`uv`](https://docs.astral.sh/uv/) package manager
- *(Optional clipboard watch)* Works natively on Windows (`ctypes`) and macOS (`pbpaste`); on Linux uses `wl-paste`, `xclip`, or `xsel` if installed.

### Install & Sync
- **Windows (PowerShell):**
  ```powershell
  cd "<path-to-repo>"
  powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
  ```
- **macOS / Linux (`bash`/`zsh`):**
  ```bash
  cd "<path-to-repo>"
  chmod +x ./scripts/setup.sh
  ./scripts/setup.sh
  ```
- **Manual sync:**
  ```bash
  cd "<path-to-repo>"
  uv sync --extra dev
  ```

### Verify Server, Live `stdio` Handshake & Tests
```bash
uv run pytest -v
uv run python scripts/verify_stdio_mcp.py
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; print(mcp.name, len(asyncio.run(mcp.list_tools())), 'tools')"
```

### MCP Client Configuration (`mcp_config.example.json`)
Add this entry to your MCP host (**Antigravity**, **Claude Desktop**, **Cursor**, **Windsurf**) — or use `"servers"` + `"type": "stdio"` for **VS Code / Copilot**, `claude mcp add` for **Claude Code**, or `~/.codex/config.toml` for **Codex** (see the main `README.md` or run `setup.ps1` / `setup.sh` to generate exact paths):

```json
{
  "mcpServers": {
    "cx-programmer": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/PLC-MCP-and-Buddy-Project",
        "run",
        "cx-programmer-mcp"
      ]
    }
  }
}
```

> **Note:** The MCP server uses clean `stdio` JSON-RPC framing — never run `print()` to `stdout` in any custom extensions.

---

## 2. Real-Time Socratic Study Buddy Guide (`v0.3.0`)

Because CX-Programmer (`CX-P.exe`) holds unsaved edits in RAM without a live plugin API, the Study Buddy watches your `.cxp` or `.cxt` project **read-only** every time you press **`Ctrl+S`** (and optionally when you press **`Ctrl+C`** in Mnemonic View).

### Option A — Standalone Floating HUD (Side-by-Side with CX-Programmer)
Launch directly from PowerShell without even opening an AI chat:

```powershell
uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam problem_x --clipboard
```

**CLI Flags:**
- `--exam`: `freeform` (default), `problem_x`, `problem_m1`, `full_panel`, or `open`
- `--rig`: optional panel pinout preset override (`cp1e_ab_da_c_sa`, `cp1e_abc_da`, or `cp1e_full_panel`)
- `--io-map`: optional path to `bench_io.json` or inline JSON override (e.g. `'{"SOL3":"100.00","LAMP1":"101.01"}'`)
- `--clipboard`: enable optional `Ctrl+C` mnemonic clipboard watching at startup
- `--port`: HTTP port (default `8765`, or `0` for auto-pick)
- `--no-browser`: start the HTTP/SSE server without auto-opening your browser

**Recommended Side-by-Side Workflow:**
1. Snap **CX-Programmer** to the left half of your screen (`Win + Left`) and the **Study Buddy HUD** browser window to the right (`Win + Right`).
2. Write or edit a rung in CX-Programmer and press **`Ctrl+S`**.
3. Within **~0.35 seconds**, the HUD automatically unpacks your `.cxp` read-only and updates via Server-Sent Events (SSE):
   - **Health & Diff Strip:** Shows total rungs, errors, warnings, simulation pass/check status, which rungs changed, and green **`Fixed: ...`** badges whenever you resolve an issue.
   - **Virtual CP1E Rig Playback:** Click **Play** (or drag the timeline scrubber) to watch virtual Cylinders `A`, `B`, `C`, `LR` (`101.03`), `LG` (`101.02`), timers, and counters step through your sequence scan-by-scan.
   - **Socratic Coach Cards:** Gives a plain-English observation + guiding question without spoiling the answer. Need help? Expand **`Hint 1 — Concept`**, **`Hint 2 — Signal Focus`**, or **`Hint 3 — Pattern`** manually.
4. *(Optional)* Toggle **Ctrl+C Clipboard Watch** ON in the HUD top bar, then select any rung in CX-Programmer's **Mnemonic View** and press **`Ctrl+C`** to check snippets even before saving. Non-mnemonic text (URLs, notes) is ignored automatically.

### Option B — Live Study Buddy Inside AI Chat
Use these natural prompts (or call the MCP tools directly):
- **Start watching:** *"Start the Study Buddy on `C:\path\to\MyExam.cxp` in `problem_x` mode with the HUD open."* → calls `start_study_buddy(file_path, exam_preset="problem_x", launch_hud=True, open_browser=True)`.
- **Ask while editing:** *"Check my latest save — why did Rung 4 stall?"* → calls `get_study_buddy_status(reveal_hint_tier=0)`.
- **Unlock hints progressively:** *"Give me Hint 1"* / *"Give me Hint 2"* → calls `get_study_buddy_status(reveal_hint_tier=1)` or `2` / `3`.
- **Inspect resource directly:** Read `cxp://study/live-status`.
- **Stop watching:** *"Stop the Study Buddy."* → calls `stop_study_buddy()`.

### Exam Presets Summary
| Preset | Rule Profile | Work Bits | Virtual Rig | Purpose |
|---|---|---|---|---|
| `freeform` | `cp1e_strict` | None | `cp1e_ab_da_c_sa` | Default CP1E lab practice (zero internal memory bits) |
| `problem_x` | `cp1e_strict` | None | `cp1e_ab_da_c_sa` | Combined Boss Exam (`2s` warn, `3x` `A+B+ -> 3s -> A- -> 2s -> B-`, `C+` hold) |
| `problem_m1` | `cp1e_work_bits` | `W0.00-W0.07` | `cp1e_abc_da` | Memory-Bit Cascade & Double-Punch (`2x`, 1st `B+` `2s` vs 2nd `B+` immediate) |
| `full_panel` | `cp1e_strict` | None | `cp1e_full_panel` | Full 5-Cyl CP1E Trainer Panel (`SOL1–8`, `REED1–10`, `EMG`, `SW1–6`, `LAMP1–2`) |
| `open` | `open` | Unrestricted | `cp1e_ab_da_c_sa` | Safety & logic checks only |

---

## 3. CP1E-N40 / CP1E-E40 Lab Linter & Virtual Simulator

### Lab Linter (`check_cp1e_exam_rules`)
Validates either a `.cxp`/`.cxt` file (`file_path`) or raw mnemonics (`mnemonic_text`):
- **`FORBIDDEN_INSTRUCTION`**: Flags instructions outside `LD`, `LD NOT`, `AND`, `AND NOT`, `OR`, `OR NOT`, `AND LD`, `OR LD`, `OUT`, `TIM`, `CNT`, `END` (note: CX-Programmer's auto-generated `OUT TR` / `LD TR` branch relays are permitted).
- **`FORBIDDEN_MEMORY_AREA`**: Flags `W`/`H`/`D`/`E`/`A` or non-physical `CIO` addresses in `cp1e_strict`, or any work bit outside the allowlist in `cp1e_work_bits`.
- **`CP1E_INPUT_RANGE`**: Warns on `0.12`–`0.15` / `1.12`–`1.15` (built-in CP1E-N40/E40 inputs end at `.11`).
- **`MISSING_SOLENOID_INTERLOCK`**: Warns if opposing double-acting solenoid coils (`100.03`/`100.04`, `100.05`/`100.06`, `101.00`/`101.01`) lack `AND NOT` interlocks.
- **`SINGLE_ACTING_PULSE_RISK`**: Warns if a single-acting solenoid (`100.00` or `100.01`) is broken by its own extended reed (`0.02` / `0.04`), which causes spring-return chatter instead of holding extended.

### Virtual Simulator (`simulate_pneumatic_ladder`)
Runs a deterministic scan-cycle PLC engine coupled to virtual cylinders:
- **`SOLENOID_COLLISION`**: Both extend and retract coils of a double-acting valve energized in the same scan.
- **`SPRING_CHATTER`**: Rapid mid-stroke reversals on a single-acting cylinder.
- **`SEQUENCE_STALL`**: Sequence gets stuck for `> 6.0 s` before reaching Done (`LG`).
- **`EXAM_EXPECTATION_MISMATCH`**: Pinpoints exact timing, cycle count, clamp, or `PB_RST` reset failures for `problem_x` or `problem_m1`.

### Default CP1E-N40 / CP1E-E40 Bench Pinout (`cp1e_full_panel` vs Legacy Presets)
| Panel Device | `cp1e_full_panel` (5-Cyl Trainer) | Legacy Presets (`cp1e_ab_da_c_sa` / `cp1e_abc_da`) | Notes |
|---|---|---|---|
| Pushbuttons `SW4` / `SW5` | `0.00` (`PB_START`) / `0.01` (`PB_RST`) | `0.00` / `0.01` | Momentary NO |
| Cyl 1 (4/2 Spring) | `0.02`/`0.03` (`REED1`/`2`), `100.00` (`SOL1`) | `cp1e_ab_da_c_sa`: Cyl C (`0.02`/`0.03`, `100.00`) | Hold coil ON to stay extended |
| Cyl 2 (4/2 Spring) | `0.04`/`0.05` (`REED3`/`4`), `100.01` (`SOL2`) | `exam_rules` checks `0.04` / `100.01` | Hold coil ON to stay extended |
| Cyl 3 (5/2 Bistable) | `0.06`/`0.07` (`REED5`/`6`), `100.02`/`100.03` (`SOL3`/`4`) | Cyl A (`0.05`/`0.06`, `100.03`/`100.04`) | Mutual `AND NOT` interlock |
| Cyl 4 (5/2 Bistable) | `0.08`/`0.09` (`REED7`/`8`), `100.04`/`100.05` (`SOL5`/`6`) | Cyl B (`0.07`/`0.08`, `100.05`/`100.06`) | Mutual `AND NOT` interlock |
| Cyl 5 (5/2 Bistable) | `0.10`/`0.11` (`REED9`/`10`), `100.06`/`100.07` (`SOL7`/`8`) | `cp1e_abc_da`: Cyl C (`0.09`/`0.10`, `101.00`/`101.01`) | Mutual `AND NOT` interlock |
| `EMG`, `SW1–3`, `SW6` | `1.00`=`EMG`, `1.01`=`SW1`, `1.02`=`SW2`, `1.03`=`SW3`, `1.04`=`SW6` | — | Optional / unused unless patched |
| Lamps `LAMP1` / `LAMP2` | `101.00` (`LG` Green) / `101.01` (`LR` Red) | `101.02` (`LG`) / `101.03` (`LR`) | Status lamps |

> **Custom bench wiring (`io_map`):** Pass `io_map` (or a `bench_io.json` path) directly to `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, `start_study_buddy`, or `--io-map` on CLI, or specify your wiring in your prompt (e.g., *"Use LG = 101.01, LR = 101.02, SOL2 = 101.00, SOL3 = 100.00, SOL4 = 100.04"*).

---

## 4. Core CX-Programmer Workflows

### Opening a Generated `.cxt` File & Viewing Your Ladder Diagram
When the AI generates a `.cxt` file for you, CX-Programmer loads the project into the left **Project Workspace** panel with a blank canvas until you open the section manually:

1. **Switch the Open dialog filter to `*.cxt`**: Click **`File > Open`** (`Ctrl+O`), change **`CX-Programmer Files (*.cxp)`** at bottom-right to **`CX-Programmer Text Files (*.cxt)`**, and select your `.cxt` file (or call `open_in_cx_programmer`).
2. **Navigate to `Section1` and click `Open`**:
   ```text
   Project Workspace (Left Panel — press Alt+1 if hidden)
   └── NewPLC1 [CP1E]
       ├── Symbols
       ├── IO Table and Unit Setup
       └── Programs
           └── NewProgram1
               └── Section1      ← Right-click → "Open" (or double-click)
   ```
3. **Verify View Settings**: Press **`Alt+M`** (**`View > Show Mnemonics`**) to toggle Ladder/Mnemonic view, and make sure **`View > Show Comments`** is enabled to see I/O labels (`PB_START`, `SOL3`, `REED5`, etc.).
4. **Save as `.cxp`, Compile & Simulate**: Use **`File > Save As`** → `.cxp`, compile with **`Ctrl+F7`**, and test in **CX-Simulator** (`Ctrl+Shift+W`) before downloading to physical hardware.

### Auditing an Existing `.cxp` or `.cxt` File
1. Ask the AI to call `inspect_cxt_project(file_path)` directly on your binary `.cxp` (no manual CX-Programmer export needed) to get PLC model, sections, duplicate coils, unbreakable latches, scan-order deadlocks, multi-word overlaps, ST lint issues, and unused/undocumented symbols.
2. Call `unpack_cxp_to_cxt(cxp_file_path)` to extract the raw decompressed `CXProgVer:="1.5"` text.
3. Call `search_cxt_file(file_path, query)` or `extract_cxt_section(file_path, section_name, render_ascii=True)` to inspect specific rungs.
4. Call `export_cxt_documentation(file_path, output_markdown_path=...)` to generate an as-built Markdown report.

### Generating & Pasting Ladder Logic Back Into CX-Programmer
> **Tip:** For existing binary `.cxp` files, paste generated TSV and mnemonics via clipboard (`Ctrl+V`) rather than hand-editing raw `.cxt` exports so internal CX-P cross-references stay intact.

1. Generate from a template (`generate_ladder_pattern`) or custom mnemonics.
2. Validate using `parse_and_validate_mnemonics`, `parse_and_validate_symbols`, `check_address_overlaps`, `cross_reference_mnemonics`, and preview with `render_ladder_diagram`.
3. Export clipboard text via:
   - `format_mnemonics_for_cxp(..., include_comments=False)` → paste straight into **Mnemonic View (`Ctrl+V`)**.
   - `generate_symbol_table(..., output_format="tsv", include_header=False)` → paste straight into **Symbol Table (`Ctrl+V`)**.
   - Or `create_cxt_project(...)` (`cxt_format="omron_cxt"` default, native `CXProgVer:="1.5"` openable in CX-Programmer, or `"simplified"`) to write companion `.cxt`, `.tsv`, and `_mnemonics.txt` files to a fresh folder.

### Structured Text (ST) Function Blocks
- `generate_st_function_block(template, fb_name=...)`: Starter FBs for `analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`.
- `lint_structured_text(st_code)`: Catches `//` comments, `==`/`!=`, missing semicolons, `=` vs `:=`, unclosed `(* ... *)`, and unbalanced `IF`/`FOR`/`WHILE`/`CASE` blocks.

---

## 5. Workspace Subagents & Skills

### Subagents (`.agents/agents/`)
| Subagent | Best Used For |
|---|---|
| `plc-safety-auditor` | Read-only safety & scan-order audit of `.cxp`/`.cxt` projects |
| `plc-ladder-architect` | Designing validated ladder rungs & paste-ready symbol/mnemonic exports |
| `plc-st-engineer` | Authoring and linting IEC 61131-3 Structured Text Function Blocks |
| `plc-doc-writer` | Turning `.cxp`/`.cxt` projects into Markdown manuals and I/O tables |
| `mcp-qa-tester` | Verifying server tests, `stdio` tool calls, and domain edge cases |

### Slash Commands & Skills (`.agents/skills/` or Global Antigravity Plugin)

Install the global Antigravity plugin so all 6 **`/plc-*`** commands work in **any** folder (`uv run python scripts/install_plugin.py` or `setup.ps1 -InstallPlugin` / `setup.sh --install-plugin`):

- **`/plc-buddy`**: Launches the Real-Time Study Buddy Live HUD in Simple Mode with auto-detected `io_map` / `bench_io.json`.
- **`/plc-solve`**: Converts whiteboard timing diagrams, FSMs, or sequence specs into Simple Mode native `CXProgVer 1.5` `.cxt` files with teaching notes.
- **`/plc-simplify`**: Refactors over-interlocked ladders into minimal `<= 4` contacts/rung Simple Mode with simulation equivalence proof.
- **`/plc-audit`**: Runs full safety, CP1E rule, contact-simplicity, and virtual pneumatic rig simulation audits on `.cxp`/`.cxt` files.
- **`/plc-io`**: Configures custom `bench_io.json` / `io_map` wiring overrides or remaps an existing `.cxt` safely using `remap_cxt_io.py`.
- **`/plc-practice`**: Generates SVG timing diagrams, Mermaid FSMs, bug-hunt `.cxt` drills, 3-tier hints, and automated grading.

---

## 6. Complete Tool, Resource & Prompt Reference (24 Tools, 3 Resources, 7 Prompts)

### Tools
| Category | Tool Name | Purpose |
|---|---|---|
| **Addressing** | `parse_omron_addresses` | Validate/normalize CIO/W/H/A/D/EM/T/C/IR/DR, `P_*`, `#`/`&` constants |
| | `check_address_overlaps` | Detect exact duplicates, bit-vs-word, and `DINT`/`REAL`/`LREAL` overlaps |
| **Mnemonics** | `parse_and_validate_mnemonics` | Parse & audit latches, deadlocks, duplicate coils, BCD vs binary `TIM`/`CNT` |
| | `render_ladder_diagram` | Render mnemonics as readable ASCII ladder rungs |
| | `format_mnemonics_for_cxp` | Format tab-separated text for CX-P Mnemonic View `Ctrl+V` |
| | `generate_ladder_pattern` | Generate validated boilerplate patterns (`start_stop_latch`, `scaling`, etc.) |
| **Symbols** | `parse_and_validate_symbols` | Validate TSV/CSV symbol tables |
| | `generate_symbol_table` | Format validated symbol tables for CX-P Symbol Table `Ctrl+V` |
| | `cross_reference_mnemonics` | Map reads/writes, unused symbols, undocumented addresses, duplicate coils |
| **Projects** | `unpack_cxp_to_cxt` | Decompress native binary `.cxp` (PKWARE DCL) into `.cxt` text |
| | `inspect_cxt_project` | Full metadata, section breakdown, overlaps, ST lint, and safety audit |
| | `search_cxt_file` | Substring search across symbols, comments, rungs, and ST |
| | `extract_cxt_section` | Extract clipboard mnemonics / ST and ASCII diagram for one section |
| | `export_cxt_documentation` | Generate Markdown project documentation |
| | `create_cxt_project` | Safely export native `CXProgVer 1.5` (or simplified) `.cxt`, `.tsv`, and `_mnemonics.txt` |
| | `build_verified_cxt` | 1-shot validate + `cp1e_simple` + simulate (+ mid-cycle reset) + atomic `.cxt` export |
| | `open_in_cx_programmer` | Launch `CX-P.exe` on Windows to open a project |
| **ST / FB** | `generate_st_function_block` | Generate validated Omron ST Function Blocks |
| | `lint_structured_text` | Lint IEC 61131-3 ST syntax for CX-Programmer compatibility |
| **Study Buddy (`v0.3.0`)** | `check_cp1e_exam_rules` | Check CP1E instruction/memory lab constraints & pneumatic interlocks |
| | `simulate_pneumatic_ladder` | Simulate scan cycles + virtual `A`/`B`/`C` cylinders & verify exam specs |
| | `start_study_buddy` | Start `Ctrl+S` + optional `Ctrl+C` watcher and floating Live HUD |
| | `get_study_buddy_status` | Fetch latest save diff, simulation trace, and gated Socratic hints (`0`–`3`) |
| | `stop_study_buddy` | Stop watcher threads and shut down Live HUD cleanly |

### Resources & Prompts
- **`cxp://reference/memory-areas`** — Omron memory areas & `P_*` system flags
- **`cxp://reference/instructions`** — Supported ladder instruction reference
- **`cxp://study/live-status`** — Live JSON snapshot of the active Study Buddy session
- **`review_plc_program`** *(Prompt)* — Guided safety & quality audit prompt for `.cxp`/`.cxt` files
- **`plc_buddy` / `plc_solve` / `plc_simplify` / `plc_audit` / `plc_io` / `plc_practice`** *(Prompts)* — Cross-client MCP prompts mirroring all 6 `/plc-*` workflows (available in Claude Code, Cursor, Claude Desktop, and `uvx`)

---

## 7. Troubleshooting & Safety Boundaries

- **"Nothing updates while I draw contacts in CX-Programmer"**: Press **`Ctrl+S`** so CX-Programmer writes your `.cxp` file to disk (or turn on **Ctrl+C Clipboard Watch** and copy rungs in Mnemonic View).
- **"`CX-P.exe not found` when calling `open_in_cx_programmer`"**: Set the `CX_PROGRAMMER_EXE` environment variable to your installed `CX-P.exe` path.
- **No live PLC writes**: By design, this server works **offline and read-only** on `.cxp`/`.cxt` files; it never writes directly to live PLCs over FINS/USB.
- **Commissioning Safety**: Offline MCP checks and virtual cylinder simulation do **not** replace compiling in CX-Programmer (`Ctrl+F7`), verifying in **CX-Simulator**, or hardwired **E-Stop / safety relay** circuits on real machinery.
