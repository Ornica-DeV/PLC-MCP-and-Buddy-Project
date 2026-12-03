# CX-Programmer MCP Server (`v0.3.6`) — คู่มือการใช้งานฉบับเต็ม

**ภาษา / Language:** [English](USER_GUIDE.md) | **ภาษาไทย (Thai)** · [กลับหน้าหลัก README.th.md](../README.th.md)

ยินดีต้อนรับสู่คู่มือ **CX-Programmer MCP Server & Real-Time Socratic Study Buddy**  
Server นี้เชื่อมต่อผู้ช่วย AI (และหน้าต่าง Live Study Buddy HUD แบบแยกเดี่ยว) บน **Windows, macOS และ Linux** เข้ากับงานวิศวกรรม **Omron CX-Programmer** (ทั้งไฟล์ `.cxp` ไบนารี, ไฟล์ `.cxt`, Ladder Mnemonics, Symbol Table, IEC 61131-3 Structured Text, กฎห้องแล็บ CP1E-N40/E40 และ Virtual Pneumatic Rig Simulator)

---

## 1. เริ่มต้นใช้งานและตั้งค่า MCP Client

### สิ่งที่ต้องเตรียม
- **Windows 10/11**, **macOS** หรือ **Linux** พร้อม **Python 3.10+**
- โปรแกรมจัดการแพ็กเกจ [`uv`](https://docs.astral.sh/uv/)
- *(กรณีใช้ Clipboard Watch เสริม)* ทำงานอัตโนมัติบน Windows (`ctypes`) และ macOS (`pbpaste`); บน Linux จะเรียกใช้ `wl-paste`, `xclip` หรือ `xsel` หากติดตั้งไว้ในเครื่อง

### ติดตั้งและ Sync แพ็กเกจ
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
- **Sync แบบ Manual:**
  ```bash
  cd "<path-to-repo>"
  uv sync --extra dev
  ```

### ทดสอบ Server, Live `stdio` Handshake และชุดเทสต์
```bash
uv run pytest -v
uv run python scripts/verify_stdio_mcp.py
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; print(mcp.name, len(asyncio.run(mcp.list_tools())), 'tools')"
```

### ตั้งค่า MCP Client (`mcp_config.example.json`)
เพิ่มบล็อกนี้ในไฟล์ Config ของโปรแกรม AI ที่ใช้ (**Antigravity**, **Claude Desktop**, **Cursor**, **Windsurf**) — หรือใช้ `"servers"` + `"type": "stdio"` สำหรับ **VS Code / Copilot**, `claude mcp add` สำหรับ **Claude Code**, หรือ `~/.codex/config.toml` สำหรับ **Codex** (ดู Path ครบทุก OS ได้ใน [README.th.md](../README.th.md) หรือให้ `setup.ps1` / `setup.sh` พิมพ์ให้):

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

> **หมายเหตุ:** MCP Server ใช้การสื่อสาร JSON-RPC ผ่าน `stdio` — ห้ามใส่ `print()` ออก `stdout` ในโค้ดส่วนเสริมเด็ดขาด

---

## 2. คู่มือ Real-Time Socratic Study Buddy (`v0.3.x`)

เนื่องจาก CX-Programmer (`CX-P.exe`) เก็บวงจรที่ยังไม่เซฟไว้ใน RAM และไม่มี Plugin API แบบเรียลไทม์ ตัว Study Buddy จึงใช้วิธีเฝ้าอ่านไฟล์ `.cxp` หรือ `.cxt` แบบ **Read-Only** ทุกครั้งที่เรากด **`Ctrl+S`** (และสามารถเปิดโหมดอ่าน Clipboard เวลาเรากด **`Ctrl+C`** ใน Mnemonic View เสริมได้ด้วย)

### วิธี A — เปิด Standalone Floating HUD (วางคู่ข้างจอ CX-Programmer)
รันตรงๆ จาก Terminal โดยไม่ต้องเปิดแชต AI:

```powershell
uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam problem_x --clipboard
```

**CLI Flags ที่รองรับ:**
- `--exam`: `freeform` (ค่าเริ่มต้น), `problem_x`, `problem_m1`, `full_panel` หรือ `open`
- `--rig`: เปลี่ยน Preset แผงฝึก (`cp1e_ab_da_c_sa`, `cp1e_abc_da` หรือ `cp1e_full_panel`)
- `--io-map`: ระบุไฟล์ `bench_io.json` หรือ JSON string เพื่อตั้งขา I/O ตามโต๊ะฝึกจริง
- `--clipboard`: เปิดโหมดตรวจจับ `Ctrl+C` Mnemonics ตั้งแต่เริ่มต้น
- `--port`: ระบุพอร์ต HTTP (ค่าเริ่มต้น `8765`, หรือใส่ `0` เพื่อสุ่มพอร์ตว่างอัตโนมัติ)
- `--no-browser`: รันเซิร์ฟเวอร์ HTTP/SSE โดยไม่เปิดหน้าเบราว์เซอร์อัตโนมัติ

**วิธีจัดหน้าจอฝึกเขียนแบบแนะนำ:**
1. วาง **CX-Programmer** ครึ่งจอซ้าย (`Win + Left`) และวางหน้าต่างเบราว์เซอร์ **Study Buddy HUD** ครึ่งจอขวา (`Win + Right`)
2. เขียนหรือแก้ Rung ใน CX-Programmer แล้วกด **`Ctrl+S`**
3. ภายใน **~0.35 วินาที** HUD จะอ่านและแตกไฟล์ `.cxp` แบบ Read-Only แล้วอัปเดตผ่าน Server-Sent Events (SSE) ทันที:
   - **Health & Diff Strip:** แสดงจำนวน Rung, Error, Warning, ผลการจำลอง, Rung ไหนที่เพิ่งแก้ไข และขึ้นป้ายสีเขียว **`Fixed: ...`** เมื่อแก้บั๊กสำเร็จ
   - **Virtual CP1E Rig Playback:** กดปุ่ม **Play** (หรือลากแถบเวลา Timeline) เพื่อดูแอนิเมชันกระบอกลม `A`, `B`, `C`, หลอดไฟ `LR` (`101.03`), `LG` (`101.02`), Timer และ Counter เดินทีละสแกนไซเคิล
   - **Socratic Coach Cards:** แจ้งจุดสังเกตและคำถามชวนคิดแบบไม่สปอยล์คำตอบ ถ้าคิดไม่ออกค่อยกดเปิด **`Hint 1 — Concept`**, **`Hint 2 — Signal Focus`** หรือ **`Hint 3 — Pattern`** ทีละขั้นเอง
4. *(ตัวเลือกเสริม)* เปิดสวิตช์ **Ctrl+C Clipboard Watch** ด้านบน HUD แล้วคลุมดำ Rung ใน **Mnemonic View** ของ CX-Programmer กด **`Ctrl+C`** เพื่อตรวจดูอาการก่อนเซฟ (ข้อความทั่วไปอย่าง URL หรือโน้ตจะถูกข้ามอัตโนมัติ)

### วิธี B — ใช้งาน Study Buddy ผ่านแชต AI
พิมพ์สั่ง AI ด้วยภาษาธรรมชาติได้เลย:
- **เริ่มเฝ้าดูไฟล์:** *"ช่วยเปิด Study Buddy ดูไฟล์ `C:\path\to\MyExam.cxp` โหมด `problem_x` พร้อม HUD ให้หน่อย"* → เรียก `start_study_buddy(file_path, exam_preset="problem_x", launch_hud=True, open_browser=True)`
- **ถามระหว่างทำ:** *"เช็กไฟล์ที่เพิ่งเซฟล่าสุดให้หน่อย ทำไม Rung 4 มันค้าง?"* → เรียก `get_study_buddy_status(reveal_hint_tier=0)`
- **ขอคำใบ้ทีละขั้น:** *"ขอ Hint 1"* / *"ขอ Hint 2"* → เรียก `get_study_buddy_status(reveal_hint_tier=1)` หรือ `2` / `3`
- **ดู Snapshot โดยตรง:** อ่าน Resource `cxp://study/live-status`
- **หยุดทำงาน:** *"ปิด Study Buddy ให้หน่อย"* → เรียก `stop_study_buddy()`

### สรุป Exam Presets
| Preset | Rule Profile | Work Bits | Virtual Rig | จุดประสงค์ |
|---|---|---|---|---|
| `freeform` | `cp1e_strict` | ไม่ให้ใช้ | `cp1e_ab_da_c_sa` | โจทย์ฝึกห้องแล็บ CP1E ทั่วไป (ห้ามใช้ Internal Memory Bit) |
| `problem_x` | `cp1e_strict` | ไม่ให้ใช้ | `cp1e_ab_da_c_sa` | โจทย์สอบใหญ่ (`2s` เตือน, วน `3x` `A+B+ -> 3s -> A- -> 2s -> B-`, ค้าง `C+`) |
| `problem_m1` | `cp1e_work_bits` | `W0.00-W0.07` | `cp1e_abc_da` | โจทย์ Cascade ใช้ Work Bits (`2x`, รอบแรก `B+` รอ `2s` รอบสอง `B+` ทันที) |
| `full_panel` | `cp1e_strict` | ไม่ให้ใช้ | `cp1e_full_panel` | แผงฝึก 5 กระบอกลมเต็มรูปแบบ (`SOL1–8`, `REED1–10`, `EMG`, `SW1–6`, `LAMP1–2`) |
| `open` | `open` | ไม่จำกัด | `cp1e_ab_da_c_sa` | ตรวจความปลอดภัยและ Logic หลักเท่านั้น |

---

## 3. กฎห้องแล็บ CP1E-N40 / CP1E-E40 & Virtual Simulator

### ตัวตรวจกฎห้องแล็บ (`check_cp1e_exam_rules`)
รับได้ทั้งไฟล์ `.cxp`/`.cxt` (`file_path`) หรือข้อความ Mnemonics (`mnemonic_text`):
- **`FORBIDDEN_INSTRUCTION`**: เตือนเมื่อใช้คำสั่งนอกเหนือจาก `LD`, `LD NOT`, `AND`, `AND NOT`, `OR`, `OR NOT`, `AND LD`, `OR LD`, `OUT`, `TIM`, `CNT`, `END` *(หมายเหตุ: `OUT TR` / `LD TR` ที่ CX-Programmer สร้างอัตโนมัติตอนแยกกิ่งสาขาถือว่าอนุญาต)*
- **`FORBIDDEN_MEMORY_AREA`**: เตือนการใช้ `W`/`H`/`D`/`E`/`A` หรือ CIO ภายในในโหมด `cp1e_strict` หรือใช้บิตนอกเหนือ Allowlist ในโหมด `cp1e_work_bits`
- **`CP1E_INPUT_RANGE`**: เตือนบิต `0.12`–`0.15` / `1.12`–`1.15` (เพราะ Input จริงบนบอร์ด CP1E-N40/E40 1 คำมี `.00`–`.11`)
- **`MISSING_SOLENOID_INTERLOCK`**: เตือนหาก Coil ยืด/หด ของวาล์ว Double-Acting (`100.03`/`100.04`, `100.05`/`100.06`, `101.00`/`101.01`) ขาดการ Interlock ด้วย `AND NOT`
- **`SINGLE_ACTING_PULSE_RISK`**: เตือนหากโซลินอยด์ Single-Acting (`100.00` หรือ `100.01`) ถูกตัดด้วย Reed Switch ขาออกของตัวเอง (`0.02` / `0.04`) ซึ่งจะทำให้สปริงดีดกลับจนก้านสั่นกระตุก

### Virtual Simulator (`simulate_pneumatic_ladder`)
จำลองการทำงานแบบ Scan-Cycle ต่อเนื่องกับกระบอกลมเสมือน:
- **`SOLENOID_COLLISION`**: สั่งเปิดทั้ง Coil ยืดและหดของกระบอก Double-Acting พร้อมกันในสแกนเดียว
- **`SPRING_CHATTER`**: กระบอก Single-Acting กลับทิศถี่ผิดปกติกลางระยะชัก
- **`SEQUENCE_STALL`**: ลำดับงานค้างนิ่งเกิน `6.0 s` โดยยังไม่ถึงจุดจบ (`LG`)
- **`EXAM_EXPECTATION_MISMATCH`**: ชี้จุดผิดพลาดเรื่องเวลา, จำนวนรอบ CNT, การค้างก้าน C+ หรือการรีเซ็ตด้วย `PB_RST` สำหรับ `problem_x` และ `problem_m1`

### ตาราง Pinout มาตรฐานบนชุดฝึก CP1E-N40 / CP1E-E40 (`cp1e_full_panel` เทียบโหมดเดิม)
| อุปกรณ์บนแผง | `cp1e_full_panel` (แผง 5 กระบอกลม) | โหมดโจทย์เดิม (`cp1e_ab_da_c_sa` / `cp1e_abc_da`) | หมายเหตุ |
|---|---|---|---|
| ปุ่ม `SW4` / `SW5` | `0.00` (`PB_START`) / `0.01` (`PB_RST`) | `0.00` / `0.01` | ปุ่มกดติดปล่อยดับ (NO) |
| Cyl 1 (4/2 Spring) | `0.02`/`0.03` (`REED1`/`2`), `100.00` (`SOL1`) | `cp1e_ab_da_c_sa`: Cyl C (`0.02`/`0.03`, `100.00`) | เลี้ยงคอยล์ค้างไว้ให้ยืด |
| Cyl 2 (4/2 Spring) | `0.04`/`0.05` (`REED3`/`4`), `100.01` (`SOL2`) | `exam_rules` ตรวจ `0.04` / `100.01` | เลี้ยงคอยล์ค้างไว้ให้ยืด |
| Cyl 3 (5/2 Bistable) | `0.06`/`0.07` (`REED5`/`6`), `100.02`/`100.03` (`SOL3`/`4`) | Cyl A (`0.05`/`0.06`, `100.03`/`100.04`) | ใส่ Interlock `AND NOT` |
| Cyl 4 (5/2 Bistable) | `0.08`/`0.09` (`REED7`/`8`), `100.04`/`100.05` (`SOL5`/`6`) | Cyl B (`0.07`/`0.08`, `100.05`/`100.06`) | ใส่ Interlock `AND NOT` |
| Cyl 5 (5/2 Bistable) | `0.10`/`0.11` (`REED9`/`10`), `100.06`/`100.07` (`SOL7`/`8`) | `cp1e_abc_da`: Cyl C (`0.09`/`0.10`, `101.00`/`101.01`) | ใส่ Interlock `AND NOT` |
| `EMG`, `SW1–3`, `SW6` | `1.00`=`EMG`, `1.01`=`SW1`, `1.02`=`SW2`, `1.03`=`SW3`, `1.04`=`SW6` | — | ใช้เสริมตามต้องการ |
| หลอด `LAMP1` / `LAMP2` | `101.00` (`LG` เขียว) / `101.01` (`LR` แดง) | `101.02` (`LG`) / `101.03` (`LR`) | หลอดแสดงสถานะ |

> **ต่อสายชุดฝึกไม่ตรงค่าเริ่มต้น (`io_map`)?** ส่ง `io_map` (หรือไฟล์ `bench_io.json`) ให้ `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, `start_study_buddy` หรือ `--io-map` ใน CLI หรือระบุขาใน Prompt ได้เลย (เช่น *"ใช้ LG = 101.01, LR = 101.02, SOL2 = 101.00, SOL3 = 100.00, SOL4 = 100.04"*)

---

## 4. ขั้นตอนการทำงานหลักกับ CX-Programmer

### วิธีเปิดไฟล์ `.cxt` ที่ AI สร้างให้ เพื่อดู Ladder Diagram
เวลา AI สร้างไฟล์ `.cxt` ให้ ตัวโปรแกรม CX-Programmer จะโหลดโครงสร้างเข้าแถบ **Project Workspace** ด้านซ้ายโดยหน้าจอหลักยังว่างสีเทา จนกว่าเราจะเข้าไปเปิด Section เอง:

1. **เปลี่ยนตัวกรอง Open Dialog เป็น `*.cxt`**: กด **`File > Open`** (`Ctrl+O`) แล้วเปลี่ยนช่องนามสกุลมุมขวาล่างจาก **`CX-Programmer Files (*.cxp)`** เป็น **`CX-Programmer Text Files (*.cxt)`** จากนั้นเลือกเปิดไฟล์ (หรือให้ AI เรียก `open_in_cx_programmer`)
2. **เข้าไปที่ `Section1` แล้วกด `Open`**:
   ```text
   Project Workspace (แถบด้านซ้าย — กด Alt+1 หากมองไม่เห็น)
   └── NewPLC1 [CP1E]
       ├── Symbols
       ├── IO Table and Unit Setup
       └── Programs
           └── NewProgram1
               └── Section1      ← คลิกขวา → "Open" (หรือดับเบิลคลิก)
   ```
3. **เช็กการแสดงผล**: กด **`Alt+M`** (**`View > Show Mnemonics`**) เพื่อสลับดู Ladder Diagram / Mnemonic View และตรวจว่าเปิด **`View > Show Comments`** แล้วเพื่อให้เห็นชื่อขา (`PB_START`, `SOL3`, `REED5` ฯลฯ)
4. **เซฟเป็น `.cxp`, Compile และจำลอง**: กด **`File > Save As`** → บันทึกเป็น `.cxp`, กด **`Ctrl+F7`** เพื่อ Compile และกด **`Ctrl+Shift+W`** เปิด **CX-Simulator** ก่อนโหลดลงบอร์ดจริง

### การตรวจ Audit ไฟล์ `.cxp` หรือ `.cxt` เดิม
1. ให้ AI เรียก `inspect_cxt_project(file_path)` ชี้ตรงไปที่ไฟล์ `.cxp` ไบนารีได้เลย (ไม่ต้อง Export ด้วยมือ) เพื่อดูรุ่น PLC, Section, Duplicate Coils, Unbreakable Latches, Scan-Order Deadlocks, Multi-word Overlaps, ST Lint และ Symbol ที่ไม่ได้ใช้งาน
2. เรียก `unpack_cxp_to_cxt(cxp_file_path)` หากอยากได้ข้อความดิบ `CXProgVer:="1.5"`
3. เรียก `search_cxt_file(file_path, query)` หรือ `extract_cxt_section(file_path, section_name, render_ascii=True)` เพื่อส่องเฉพาะ Rung ที่สนใจ
4. เรียก `export_cxt_documentation(file_path, output_markdown_path=...)` เพื่อออกคู่มือ Markdown ประกอบโปรเจกต์

### การสร้างและวาง Ladder Logic กลับเข้า CX-Programmer
> **คำแนะนำ:** สำหรับไฟล์โปรเจกต์ `.cxp` เดิมที่มีงานอยู่แล้ว ให้ใช้วิธี Copy-Paste ผ่าน Clipboard (`Ctrl+V`) จาก TSV และ Mnemonics จะปลอดภัยกว่าการแก้ไฟล์ `.cxt` ดิบด้วยมือ เพื่อไม่ให้ Cross-Reference ภายในของ CX-P เสียหาย

1. สร้างวงจรจาก Pattern (`generate_ladder_pattern`) หรือเขียน Mnemonics เอง
2. ผ่านด่านตรวจด้วย `parse_and_validate_mnemonics`, `parse_and_validate_symbols`, `check_address_overlaps`, `cross_reference_mnemonics` และเช็กภาพด้วย `render_ladder_diagram`
3. ส่งออกข้อความพร้อมวาง:
   - `format_mnemonics_for_cxp(..., include_comments=False)` → วางตรงเข้า **Mnemonic View (`Ctrl+V`)**
   - `generate_symbol_table(..., output_format="tsv", include_header=False)` → วางตรงเข้า **Symbol Table (`Ctrl+V`)**
   - หรือใช้ `create_cxt_project(...)` (ค่าเริ่มต้น `cxt_format="omron_cxt"` แบบ Omron `CXProgVer:="1.5"` แท้ หรือ `"simplified"`) เพื่อสร้างไฟล์ `.cxt`, `.tsv` และ `_mnemonics.txt` ลงในโฟลเดอร์แยก

### Structured Text (ST) Function Blocks
- `generate_st_function_block(template, fb_name=...)`: มี Template พร้อมใช้สำหรับ `analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`
- `lint_structured_text(st_code)`: ดักจับ `//` comment, `==`/`!=`, ลืม `;`, ใช้ `=` แทน `:=`, คอมเมนต์ `(* ... *)` ไม่ปิด และการปิดบล็อก `IF`/`FOR`/`WHILE`/`CASE` ไม่ครบ

---

## 5. Workspace Subagents และ Skills

### Subagents (`.agents/agents/`)
| Subagent | เหมาะกับงาน |
|---|---|
| `plc-safety-auditor` | ตรวจเช็กความปลอดภัยและ Scan-order ของ `.cxp`/`.cxt` แบบ Read-Only |
| `plc-ladder-architect` | ออกแบบวงจร Ladder ที่ผ่าน Validation แล้วพร้อมไฟล์วาง TSV/Mnemonics |
| `plc-st-engineer` | เขียนและ Lint Function Block ภาษา IEC 61131-3 Structured Text |
| `plc-doc-writer` | แปลงโปรเจกต์ `.cxp`/`.cxt` เป็นเอกสารคู่มือ Markdown และตาราง I/O |
| `mcp-qa-tester` | รันชุดเทสต์, ทดสอบ `stdio` MCP และเช็ก Edge-case ด้าน Omron PLC |

### คำสั่ง Slash `/plc-*` และ Skills (`.agents/skills/` หรือ Global Antigravity Plugin)

ติดตั้ง Global Antigravity Plugin เพื่อใช้คำสั่ง **`/plc-*`** ได้ครบทั้ง 6 คำสั่งใน **ทุกโฟลเดอร์** (`uv run python scripts/install_plugin.py` หรือ `setup.ps1 -InstallPlugin` / `setup.sh --install-plugin`):

- **`/plc-buddy`**: เปิด Live Study Buddy HUD ใน Simple Mode พร้อมตรวจจับ `io_map` / `bench_io.json` ให้อัตโนมัติ
- **`/plc-solve`**: แปลงภาพ Timing Diagram, FSM หรือโจทย์ลำดับงานเป็นไฟล์ `.cxt` แท้ (`CXProgVer 1.5`) แบบ Simple Mode พร้อมสอนทีละ Rung
- **`/plc-simplify`**: ย่อวงจรที่ซ้อน Interlock เยอะเกินจำเป็นให้เหลือ `<= 4` Contact/Rung ใน Simple Mode พร้อมจำลองเทียบยืนยันพฤติกรรมเดิม 100%
- **`/plc-audit`**: ตรวจความปลอดภัย, กฎ CP1E, ความกระชับของ Contact และการจำลองกระบอกลมเต็มรูปแบบกับไฟล์ `.cxp`/`.cxt`
- **`/plc-io`**: ตั้งค่าสายจัมเปอร์ `bench_io.json` / `io_map` หรือแปลงไฟล์ `.cxt` ข้ามแผงฝึกอย่างปลอดภัยด้วย `remap_cxt_io.py`
- **`/plc-practice`**: สร้างโจทย์ SVG Timing Diagram, แผนภาพ Mermaid FSM, ไฟล์ `.cxt` ฝึกหาบั๊ก, คำใบ้ 3 ระดับ และตรวจให้คะแนนอัตโนมัติ

---

## 6. ตารางอ้างอิง Tool, Resource และ Prompt ทั้งหมด (24 Tools, 3 Resources, 7 Prompts)

### Tools
| หมวดหมู่ | ชื่อ Tool | หน้าที่ |
|---|---|---|
| **Addressing** | `parse_omron_addresses` | ตรวจและจัดรูปแบบ CIO/W/H/A/D/EM/T/C/IR/DR, `P_*`, `#`/`&` Constants |
| | `check_address_overlaps` | เช็ก Address ซ้ำ, Bit ชน Word และ `DINT`/`REAL`/`LREAL` ทับซ้อน |
| **Mnemonics** | `parse_and_validate_mnemonics` | แยกวิเคราะห์และจับบั๊ก Latch, Deadlock, Duplicate Coil, `TIM`/`CNT` BCD vs Binary |
| | `render_ladder_diagram` | วาดภาพ ASCII Ladder Diagram อ่านง่าย |
| | `format_mnemonics_for_cxp` | จัดข้อความคั่น Tab สำหรับ `Ctrl+V` เข้า CX-P Mnemonic View |
| | `generate_ladder_pattern` | เจนวงจรมาตรฐาน (`start_stop_latch`, `scaling` ฯลฯ) พร้อมผลตรวจ |
| **Symbols** | `parse_and_validate_symbols` | ตรวจสอบตาราง Symbol Table แบบ TSV/CSV |
| | `generate_symbol_table` | จัดรูป Symbol Table พร้อม `Ctrl+V` เข้า CX-P |
| | `cross_reference_mnemonics` | สรุปการอ่าน/เขียนทุกตัวแปร, Unused Symbols, Undocumented และ Duplicate Coils |
| **Projects** | `unpack_cxp_to_cxt` | แตกไฟล์ `.cxp` ไบนารี (PKWARE DCL) เป็นข้อความ `.cxt` |
| | `inspect_cxt_project` | ตรวจข้อมูลโปรเจกต์, Section, Overlaps, ST Lint และ Safety Audit ครบชุด |
| | `search_cxt_file` | ค้นหา Symbol, Comment, Rung และโค้ด ST |
| | `extract_cxt_section` | ดึง Mnemonics/ST และภาพ ASCII ของ Section ที่ระบุ |
| | `export_cxt_documentation` | ส่งออกเอกสารสรุปโปรเจกต์เป็น Markdown |
| | `create_cxt_project` | สร้างไฟล์ `.cxt` แท้ (`CXProgVer 1.5` หรือ `simplified`), `.tsv` และ `_mnemonics.txt` อย่างปลอดภัย |
| | `build_verified_cxt` | ตรวจ Syntax + กฎ `cp1e_simple` + จำลอง (+ Mid-cycle Reset) แล้วเขียนไฟล์ `.cxt` ในคำสั่งเดียวแบบ Atomic |
| | `open_in_cx_programmer` | สั่งเปิดไฟล์ใน `CX-P.exe` บน Windows |
| **ST / FB** | `generate_st_function_block` | สร้าง Omron ST Function Block ที่ผ่าน Lint แล้ว |
| | `lint_structured_text` | ตรวจสอบ Syntax IEC 61131-3 ST สำหรับ CX-Programmer |
| **Study Buddy (`v0.3.x`)** | `check_cp1e_exam_rules` | ตรวจข้อจำกัดห้องแล็บ CP1E และความปลอดภัย Interlock นิวแมติกส์ |
| | `simulate_pneumatic_ladder` | จำลอง Scan-Cycle + กระบอก `A`/`B`/`C` และตรวจตามสเปกโจทย์ |
| | `start_study_buddy` | เริ่มตัวจับ `Ctrl+S` + (ตัวเลือก) `Ctrl+C` และเปิด Live HUD |
| | `get_study_buddy_status` | ดึงสถานะ Diff, Simulation และคำใบ้ Socratic (ระดับ `0`–`3`) |
| | `stop_study_buddy` | หยุด Background Watcher และปิด Live HUD |

### Resources & Prompts
- **`cxp://reference/memory-areas`** — ตารางพื้นที่หน่วยความจำ Omron และระบบ Flag `P_*`
- **`cxp://reference/instructions`** — รายการคำสั่ง Ladder Mnemonic ที่รองรับ
- **`cxp://study/live-status`** — JSON สถานะสดของ Study Buddy Session ที่รันอยู่
- **`review_plc_program`** *(Prompt)* — Prompt สำเร็จรูปสำหรับตรวจโปรเจกต์ `.cxp`/`.cxt`
- **`plc_buddy` / `plc_solve` / `plc_simplify` / `plc_audit` / `plc_io` / `plc_practice`** *(Prompts)* — MCP Prompts ครบทั้ง 6 เวิร์กโฟลว์สำหรับใช้งานข้าม Client (`Claude Code`, `Cursor`, `Claude Desktop`, `uvx`)

---

## 7. การแก้ปัญหาเบื้องต้นและข้อควรระวังด้านความปลอดภัย

- **"วาด Contact ใน CX-Programmer แล้วไม่เห็นหน้า HUD อัปเดต"**: ต้องกด **`Ctrl+S`** เพื่อเซฟไฟล์ `.cxp` ลงดิสก์ก่อน (หรือเปิด **Ctrl+C Clipboard Watch** แล้วก๊อปปี้จาก Mnemonic View)
- **ขึ้น "`CX-P.exe not found`" ตอนเรียก `open_in_cx_programmer`**: ตั้ง Environment Variable `CX_PROGRAMMER_EXE` ให้ชี้ไปที่ไฟล์ `CX-P.exe` บนเครื่อง Windows ของเรา
- **ไม่มีการเขียนทับ PLC จริง (Read-Only Offline Design)**: ตัว MCP Server ทำงานแบบ **ออฟไลน์และอ่านอย่างเดียว** กับไฟล์ `.cxp`/`.cxt` ไม่มีการเขียนคำสั่งลง PLC จริงผ่าน FINS/USB
- **ข้อควรระวังหน้างานจริง**: การตรวจด้วย MCP ออฟไลน์และการจำลองกระบอกลมเสมือน **ไม่สามารถใช้แทน** การ Compile ใน CX-Programmer (`Ctrl+F7`), การทดสอบใน **CX-Simulator** หรือระบบ **E-Stop / Safety Relay แบบฮาร์ดแวร์** บนเครื่องจักรจริงได้
