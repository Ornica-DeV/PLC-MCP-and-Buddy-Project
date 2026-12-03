# CX-Programmer MCP Server & Real-Time Study Buddy (`v0.3.1`)

An offline **Model Context Protocol (MCP)** server and **Real-Time Socratic Study Buddy** for **Omron CX-Programmer** (CJ / CS / CP series PLCs). Built in Python with the official `mcp` SDK (`MCPServer`), it enables AI assistants to **natively open binary `.cxp` projects** (via pure-Python PKWARE DCL decompression) as well as `.cxt` files, parse & audit ladder mnemonics, validate symbol tables & memory overlaps, cross-reference logic, export Markdown documentation, generate paste-ready ladder & IEC 61131-3 Structured Text Function Blocks, lint CP1E lab constraints, and run a virtual pneumatic rig simulator + live Study Buddy HUD.

> **Full reference:** See **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** for deep walkthroughs of the Socratic Study Buddy, CP1E pinouts, and all 23 tools.

---

## Setup Protocol (New PC / Share With a Friend)

### Prerequisites
- **Windows 10/11** (recommended for `CX-P.exe` integration and optional `Ctrl+C` clipboard watch) or **Python 3.10+**
- **Git** (`git --version`)
- **`uv`** — install once in PowerShell if missing, then restart your terminal:
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- **Omron CX-Programmer** *(optional — offline inspection, validation, simulation, and HUD work even without `CX-P.exe` installed)*

---

### Option 1 — Fastest: 1-Command Windows Setup Script (`scripts/setup.ps1`)

Clone the repo and run the helper script. It checks `uv`, auto-detects `CX-P.exe`, syncs dependencies, runs tests, verifies all 23 MCP tools boot, and prints exact copy-paste JSON for your clone folder:

```powershell
git clone https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git
cd PLC-MCP-and-Buddy-Project
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Want the script to automatically add `"cx-programmer"` into your client config (creating a `.bak` backup first)? Pass `-AutoConfigure`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -AutoConfigure antigravity
# or: -AutoConfigure claude
# or: -AutoConfigure cursor
```

---

### Option 2 — Zero-Clone Quick Try via `uvx`

Run directly from GitHub without cloning the repository:

- **MCP Client JSON (`uvx`):**
  ```json
  {
    "mcpServers": {
      "cx-programmer": {
        "command": "uvx",
        "args": [
          "--from",
          "git+https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git",
          "cx-programmer-mcp"
        ]
      }
    }
  }
  ```
- **Standalone Study Buddy HUD (`uvx`):**
  ```powershell
  uvx --from git+https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git cx-programmer-buddy "C:\path\to\your_project.cxp" --exam freeform --clipboard
  ```

---

### Option 3 — Manual MCP Client Configuration

If you prefer manual setup after `git clone` + `uv sync --extra dev`, add this block (replacing `C:/path/to/PLC-MCP-and-Buddy-Project` with your actual clone folder, using forward slashes):

```json
{
  "mcpServers": {
    "cx-programmer": {
      "command": "uv",
      "args": [
        "--directory",
        "C:/path/to/PLC-MCP-and-Buddy-Project",
        "run",
        "cx-programmer-mcp"
      ],
      "env": {
        "CX_PROGRAMMER_EXE": "C:\\Program Files (x86)\\OMRON\\CX-One\\CX-Programmer\\CX-P.exe"
      }
    }
  }
}
```

Paste it under `"mcpServers"` in your client's config file:
- **Antigravity:** `%USERPROFILE%\.gemini\config\mcp_config.json` → open **Additional Options (`...`) > MCP Servers** and refresh/reload.
- **Claude Desktop:** `%APPDATA%\Claude\claude_desktop_config.json` → quit and restart Claude Desktop, then check the tools/hammer icon (`23 tools`).
- **Cursor:** `%USERPROFILE%\.cursor\mcp.json` → open **Cursor Settings > MCP** and toggle refresh until the green indicator appears.

> Remove or adjust `"env": { "CX_PROGRAMMER_EXE": ... }` if CX-Programmer is installed in another folder or not installed on that PC.

---

### Standalone Study Buddy HUD (No AI Client Required)

Run side-by-side next to CX-Programmer from any PowerShell terminal inside the cloned repo:

```powershell
uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam freeform --clipboard
```

1. Snap CX-Programmer left (`Win + Left`) and the Study Buddy HUD browser tab right (`Win + Right`).
2. Press **`Ctrl+S`** after each rung in CX-Programmer (read-only watch refreshes in ~0.35 s via SSE).
3. *(Optional)* Copy rungs in **Mnemonic View (`Ctrl+C`)** when Clipboard Watch is toggled ON to inspect snippets before saving.
4. Use **Play** on the Virtual CP1E Rig to watch cylinders `A`, `B`, `C`, lamps, timers, and counters, and expand **Hint 1 / 2 / 3** only if needed.

---

### Hardware & Exam Modes

By default, [AGENTS.md](AGENTS.md) Part 3 configures the **Omron CP1E-N40 / CP1E-E40 Pneumatic Lab Bench** (`0.00–0.11`, `1.00–1.11`, `100.00–100.07`, `101.00–101.07`) for classmates:
- **`freeform`** *(default)* / **`problem_x`**: Strict lab mode (`cp1e_strict` — zero internal memory bits; only `NO`/`NC`/`OUT`/`TIM`/`CNT`).
- **`problem_m1`**: Cascade mode (`cp1e_work_bits` — unlocks `W0.00–W0.07`).
- **`open`**: General **CJ / CS / CP** mode (pneumatic safety & logic checks only; internal memory and advanced instructions unrestricted). Tell your AI assistant *"use open mode"* or select **`Open Mode`** in the HUD dropdown.

---

### Verification & Troubleshooting

```powershell
# Run all unit & MCP integration tests (should report 100% passing)
uv run pytest -v

# Verify MCP server boots and registers all tools/resources/prompts
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; tools = asyncio.run(mcp.list_tools()); res = asyncio.run(mcp.list_resources()); prm = asyncio.run(mcp.list_prompts()); print(f'{mcp.name}: {len(tools)} tools, {len(res)} resources, {len(prm)} prompts')"
```

- **`'uv' is not recognized`**: Run the `uv` installer from Prerequisites and open a new PowerShell window.
- **`setup.ps1 cannot be loaded because running scripts is disabled`**: Run with `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1`.
- **`CX-P.exe not found`**: Set `CX_PROGRAMMER_EXE` in your MCP JSON `env` (or environment variable) to your `CX-P.exe` path.
- **Safety Reminder**: Offline MCP analysis and virtual rig simulation never replace compiling in CX-Programmer (`Ctrl+F7`), verifying in **CX-Simulator**, or hardwired **E-Stop / safety relay** circuits on real machinery.

---

## Features Overview

### 1. Native `.cxp` & `.cxt` Project Tools
- **`unpack_cxp_to_cxt`**: Decompresses a binary Omron `.cxp` project (PKWARE DCL) into plain-text CX-Programmer `.cxt` format (`CXProgVer:="1.5"`) without needing CX-Programmer open.
- **`inspect_cxt_project`**: Opens **either `.cxp` or `.cxt`** files directly and extracts PLC model, CPU, network, CX-P version, programs, sections, symbols/I/O comments, multi-word overlaps, ST lint results, duplicate coils, unbreakable latches, scan-order deadlocks, unused symbols, and undocumented addresses.
- **`search_cxt_file`**: Searches symbols, I/O comments, rung comments, instructions, operands, and ST code inside `.cxp` or `.cxt` files.
- **`extract_cxt_section`**: Extracts a specific section from `.cxp` or `.cxt` as clipboard-ready mnemonics (or ST) and optional ASCII ladder.
- **`export_cxt_documentation`**: Generates full Markdown engineering documentation for a `.cxp` or `.cxt` project.
- **`create_cxt_project`**: Writes a structured `.cxt` file alongside companion clipboard-ready `.tsv` (symbols) and `_mnemonics.txt` files (with path-traversal protection).
- **`open_in_cx_programmer`**: Launches `CX-P.exe` on Windows to open a `.cxp` or `.cxt` project.

### 2. Omron Address & Memory Validation
- **`parse_omron_addresses`**: Parses and validates Omron addresses (`CIO`/`0.00`, `W`, `H`, `A`, `D`, `E0_100`, `T`/`C` 3- and 4-digit, `IR`/`DR` including `,IR0+` and `DR0,IR0`), `P_*` system flags, and constants (`#BCD`, `&UINT`, `+INT`, `REAL`).
- **`check_address_overlaps`**: Detects exact collisions, bit-vs-word overlaps (e.g., `W0` vs `W0.05`), and multi-word `DINT`/`REAL`/`LREAL` overlaps (e.g., `D100` overlapping `D101`).

### 3. Ladder Mnemonic Analysis & Generation
- **`parse_and_validate_mnemonics`**: Parses both clipboard mnemonics and native `.cxp` compact mnemonics (`LDNOT`, `ANDNOT`, `ORNOT`, `ORLD`, `ANDLD`, `LD >=`, `AND <=`, `LD UP`, `MOV(021)`, `END(001)`). Checks syntax, operand counts, address ranges, BCD vs binary timers (`TIM` vs `TIMX`), `IL`/`ILC` & `JMP`/`JME` pairing, **duplicate coils**, **mixed `OUT`+`SET`/`RSET`**, **unbreakable self-latches**, and **adjacent-rung scan-order deadlocks**.
- **`render_ladder_diagram`**: Renders mnemonic logic as readable ASCII ladder diagrams.
- **`format_mnemonics_for_cxp`**: Formats mnemonics into exact tab-separated text ready to paste into CX-Programmer's **Mnemonic View** (`Ctrl+V`).
- **`generate_ladder_pattern`**: Generates validated mnemonics, ASCII previews, and symbols for common PLC patterns (`start_stop_latch`, `motor_starter`, `on_delay_timer`, `off_delay_timer`, `counter`, `one_shot_toggle`, `analog_alarm`, `scaling`).

### 4. Symbol Tables & Cross-Referencing
- **`parse_and_validate_symbols`**: Parses TSV (direct copy-paste from CX-Programmer Symbol Table) or CSV symbol tables and checks identifier syntax, address validity, duplicate I/O comments, and memory overlaps.
- **`generate_symbol_table`**: Produces validated, clipboard-ready TSV or CSV symbol tables.
- **`cross_reference_mnemonics`**: Maps every read/write reference across ladder logic, flagging **duplicate coils**, **unused symbols**, and **undocumented addresses**.

### 5. Structured Text (ST) & Function Blocks
- **`generate_st_function_block`**: Generates Omron CX-Programmer ST Function Blocks (`analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`).
- **`lint_structured_text`**: String- and comment-aware IEC 61131-3 ST linter checking missing semicolons, `=` vs `:=`, `:=` inside conditions, `==`/`!=`, `//` comments, unclosed `(*` comments, missing `THEN`/`DO`, and unbalanced `IF`/`FOR`/`WHILE`/`CASE` blocks.

### 6. Real-Time Study Buddy, CP1E Exam Linter & Virtual Simulator (`v0.3.x`)
- **`check_cp1e_exam_rules`**: Validates `.cxp`/`.cxt` or mnemonics against CP1E-N40/E40 lab rules (`cp1e_strict` zero-memory mode, `cp1e_work_bits` allowlisted `W0.00-W0.07`, or `open` mode) plus double-acting solenoid interlock and single-acting hold safety checks.
- **`simulate_pneumatic_ladder`**: Runs an offline Omron scan-cycle engine against virtual CP1E cylinders (`A`, `B`, `C`), reeds, `LR`/`LG` lamps, `TIM`/`CNT`, detecting runtime solenoid collisions, spring chatter, sequence stalls, and verifying `problem_x` / `problem_m1` exam expectations.
- **`start_study_buddy` / `get_study_buddy_status` / `stop_study_buddy`**: Watches your active `.cxp`/`.cxt` read-only on every `Ctrl+S` save (plus optional `Ctrl+C` mnemonic clipboard monitoring), diffs changed rungs, surfaces Socratic coaching nudges with 3-tier locked hints, and pushes live updates to the floating Study Buddy HUD (`http://127.0.0.1`).

### 7. MCP Resources & Prompts
- `cxp://reference/memory-areas` — Omron memory areas & `P_*` system flags reference.
- `cxp://reference/instructions` — Ladder mnemonic instruction reference.
- `cxp://study/live-status` — Live JSON snapshot of the active Real-Time Study Buddy session.
- `review_plc_program` — Guided audit prompt for reviewing a `.cxp` or `.cxt` project.

---

## Workflow Tip: Working With Existing `.cxp` Projects

1. **Inspect directly**: Point `inspect_cxt_project`, `search_cxt_file`, `extract_cxt_section`, `export_cxt_documentation`, or `unpack_cxp_to_cxt` straight at your `.cxp` file—no manual export needed.
2. **Generate & validate changes**: Build and validate new rungs, symbols, or ST Function Blocks using the MCP validation gates.
3. **Import back into CX-Programmer**: Paste generated TSV directly into the **Symbol Table** (`Ctrl+V`) and generated mnemonics directly into **Mnemonic View** (`Ctrl+V`), then compile (`Ctrl+F7`) and test in **CX-Simulator** before downloading to hardware.

## Workspace Subagents (`.agents/agents/`)

This repository ships 5 specialized Antigravity subagents in `.agents/agents/`:

| Subagent | Role | Access |
|---|---|---|
| `plc-safety-auditor` | Read-only safety & logic reviewer for `.cxp`/`.cxt` projects and mnemonics | Read-only + MCP |
| `plc-ladder-architect` | Designs validated ladder, step-sequences, and paste-ready symbol/mnemonic outputs | Read/Write + MCP |
| `plc-st-engineer` | Authors and lints IEC 61131-3 Structured Text Function Blocks for CX-Programmer | Read/Write + MCP |
| `plc-doc-writer` | Generates as-built Markdown manuals, I/O maps, and punch lists from `.cxp`/`.cxt` | Read/Write + MCP |
| `mcp-qa-tester` | Verifies the MCP server via `pytest`, live `stdio` client fuzzing, and domain tests | Read/Run *(no repo edits)* |

## Workspace Skills (`.agents/skills/`)

- **`plc-practice-generator`**: Generates Omron CP1E-N40/E40 practice problems (whiteboard-style displacement-step SVG timing diagrams, Mermaid FSMs, and bug-hunt `.cxt` drills), gives 3-tier hints, and grades `.cxp`/`.cxt` submissions via the MCP server.
