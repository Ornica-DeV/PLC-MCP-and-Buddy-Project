# Timing Diagram JSON Spec & FSM Mermaid Template

## 1. JSON Schema for `scripts/render_timing_svg.py`

Pass a `.json` file with `--spec` to generate a clean, whiteboard-style displacement-step SVG diagram.

### Top-Level Fields
| Field | Type | Required | Description |
|---|---|---|---|
| `title` | `string` | Yes | Main heading (e.g., `"Problem B — 2-Cylinder Cycle with Startup Delay"`). |
| `subtitle` | `string` | No | Secondary line (e.g., `"CP1E-N40/E40 | NO Memory Bits | NO/NC/OUT/TIM/CNT Only"`). |
| `badge` | `string` | No | Short label inside top-left circle (e.g., `"B"`, `"L3"`). Defaults to `"P"`. |
| `steps` | `integer` | Yes | Total horizontal step grid columns (`>= 2`). |
| `start_step` | `number` | No | Step column where the `"START"` marker is drawn above the grid (defaults to `0`). |
| `cycle_repeat` | `string` | No | Optional right-hand curly brace label spanning all tracks (e.g., `"3x"`, `"2x"`). |
| `tracks` | `array` | Yes | Ordered list of track objects (top to bottom). |
| `timers` | `array` | No | List of under-grid bracket annotations (e.g., `{"from_step": 0, "to_step": 1, "label": "2 sec"}`). |

### Track Object
| Field | Type | Required | Description |
|---|---|---|---|
| `label` | `string` | Yes | Left-hand track label (e.g., `"A"`, `"B"`, `"SOL1"`, `"LG"`, `"LR"`). |
| `type` | `"cylinder"` \| `"digital"` | Yes | `"cylinder"` draws sloped trapezoidal ramps; `"digital"` draws crisp 90-degree square transitions. |
| `points` | `[[step, val], ...]` | Yes | Sequence of `[step, value]` pairs where `step` is `0..steps` and `value` is `0` (retracted/OFF) or `1` (extended/ON). For `"digital"`, repeating the same `step` with a new `value` (or jumping directly) produces a vertical edge. |
| `color` | `string` | No | Optional hex color override (defaults to `#0284c7` for cylinders, `#16a34a` if label starts with `LG`, `#dc2626` if `LR`, `#7c3aed` otherwise). |

### Timer Bracket Object
| Field | Type | Required | Description |
|---|---|---|---|
| `from_step` | `number` | Yes | Start step coordinate (`0..steps`). |
| `to_step` | `number` | Yes | End step coordinate (`from_step < to_step <= steps`). |
| `label` | `string` | Yes | Bracket text (e.g., `"2 sec"`, `"4 sec"`). |

---

## 2. Example JSON Spec (Reproducing `Problem_B`)

```json
{
  "badge": "B",
  "title": "Problem B — 2-Cylinder Sequence with Startup Delay",
  "subtitle": "CP1E-N40/E40 | Zero Memory Bits | NO / NC / OUT / TIM / CNT Only",
  "steps": 6,
  "start_step": 0,
  "cycle_repeat": "3x",
  "tracks": [
    {
      "label": "A",
      "type": "cylinder",
      "points": [[0, 0], [1, 0], [2, 1], [3, 1], [4, 0], [6, 0]]
    },
    {
      "label": "B",
      "type": "cylinder",
      "points": [[0, 0], [2, 0], [3, 1], [4, 1], [5, 0], [6, 0]]
    },
    {
      "label": "LG",
      "type": "digital",
      "points": [[0, 0], [5, 0], [5, 1], [6, 1]]
    },
    {
      "label": "LR",
      "type": "digital",
      "points": [[0, 0], [0, 1], [5, 1], [5, 0], [6, 0]]
    }
  ],
  "timers": [
    { "from_step": 0, "to_step": 1, "label": "2 sec" }
  ]
}
```

---

## 3. Mermaid FSM Template (Finite State Machine Mode)

Always quote labels containing special characters (`+`, `-`, `(`, `)`, `:`, `/`) per artifact Mermaid guidelines:

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> PreWarn : "PB_START (0.00) & Home -> LR ON"
    PreWarn --> CylA_Ext : "T000 Done (2.0s)"
    CylA_Ext --> CylB_Ext : "REED5 (0.05) -> A Extended"
    CylB_Ext --> CylA_Ret : "REED7 (0.07) -> B Extended"
    CylA_Ret --> CylB_Ret : "REED6 (0.06) -> A Home"
    CylB_Ret --> CylA_Ext : "REED8 (0.08) & C000 < 3"
    CylB_Ret --> Done : "REED8 (0.08) & C000 = 3 -> LR OFF, LG ON"
    Done --> PreWarn : "PB_START (0.00) & Home"
    PreWarn --> Idle : "PB_RESET (0.01)"
    CylA_Ext --> Idle : "PB_RESET (0.01)"
    CylB_Ext --> Idle : "PB_RESET (0.01)"
    CylA_Ret --> Idle : "PB_RESET (0.01)"
    CylB_Ret --> Idle : "PB_RESET (0.01)"
    Done --> Idle : "PB_RESET (0.01)"
```
