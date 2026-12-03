#!/usr/bin/env bash
# Setup helper for CX-Programmer MCP Server & Real-Time Socratic Study Buddy on macOS / Linux.
set -euo pipefail

AUTO_CONFIGURE=""
CONFIG_PATH=""
INSTALL_PLUGIN=0
SKIP_TESTS=0

usage() {
  cat <<'EOF'
Usage: ./scripts/setup.sh [OPTIONS]

Options:
  --auto-configure <client>  Auto-add cx-programmer to a client config (creates .bak backup):
                             antigravity | claude | cursor | vscode | windsurf
  --config-path <path>       Custom JSON config path to write (overrides default client path)
  --install-plugin           Install the global Antigravity cx-programmer plugin (/plc-* skills)
  --skip-tests               Skip pytest run during setup
  -h, --help                 Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --auto-configure)
      AUTO_CONFIGURE="${2:-}"
      shift 2
      ;;
    --config-path)
      CONFIG_PATH="${2:-}"
      shift 2
      ;;
    --install-plugin)
      INSTALL_PLUGIN=1
      shift
      ;;
    --skip-tests)
      SKIP_TESTS=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$AUTO_CONFIGURE" in
  ""|antigravity|claude|cursor|vscode|windsurf) ;;
  *)
    echo "[ERROR] Invalid --auto-configure client '$AUTO_CONFIGURE'. Expected: antigravity, claude, cursor, vscode, windsurf" >&2
    exit 2
    ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OS_NAME="$(uname -s)"

echo "==============================================="
echo " CX-Programmer MCP & Study Buddy Setup (v0.3.6)"
echo "==============================================="
echo "OS        : $OS_NAME"
echo "Repo path : $REPO_ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo ""
  echo "[ERROR] 'uv' was not found on PATH." >&2
  echo "Install uv, restart your shell, then re-run this script:" >&2
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  exit 1
fi

if [[ "$OS_NAME" == "Darwin" ]]; then
  if command -v pbpaste >/dev/null 2>&1; then
    echo "Clipboard : pbpaste detected (optional Study Buddy Ctrl+C/Cmd+C watch ready)"
  fi
  echo "CX-P.exe  : Windows-only (offline inspection, simulator, exam linter & Study Buddy HUD work natively)"
else
  if command -v wl-paste >/dev/null 2>&1; then
    echo "Clipboard : wl-paste detected (Wayland clipboard watch ready)"
  elif command -v xclip >/dev/null 2>&1; then
    echo "Clipboard : xclip detected (X11 clipboard watch ready)"
  elif command -v xsel >/dev/null 2>&1; then
    echo "Clipboard : xsel detected (X11 clipboard watch ready)"
  else
    echo "Clipboard : wl-paste/xclip/xsel not installed (optional; Ctrl+S watch still works)"
  fi
  echo "CX-P.exe  : Windows-only (offline inspection, simulator, exam linter & Study Buddy HUD work natively)"
fi

cd "$REPO_ROOT"

echo ""
echo "[1/3] Syncing dependencies with uv..."
uv sync --extra dev

echo ""
echo "[2/3] Verifying live stdio MCP server handshake & tools..."
uv run python scripts/verify_stdio_mcp.py

if [[ "$SKIP_TESTS" -eq 0 ]]; then
  echo ""
  echo "[3/3] Running test suite..."
  uv run pytest -q
else
  echo ""
  echo "[3/3] Skipping pytest (--skip-tests)"
fi

export CXP_SETUP_REPO="$REPO_ROOT"

SNIPPET_STD="$(uv run python -c "import json, os; entry = {'command': 'uv', 'args': ['--directory', os.environ['CXP_SETUP_REPO'], 'run', 'cx-programmer-mcp']}; print(json.dumps({'mcpServers': {'cx-programmer': entry}}, indent=2))")"
SNIPPET_VSCODE="$(uv run python -c "import json, os; entry = {'type': 'stdio', 'command': 'uv', 'args': ['--directory', os.environ['CXP_SETUP_REPO'], 'run', 'cx-programmer-mcp']}; print(json.dumps({'servers': {'cx-programmer': entry}}, indent=2))")"

echo ""
echo "Ready-to-paste MCP configuration (Antigravity / Claude Desktop / Cursor / Windsurf):"
echo "-----------------------------------------------"
printf '%s\n' "$SNIPPET_STD"
echo "-----------------------------------------------"
echo ""
echo "Ready-to-paste VS Code / GitHub Copilot configuration (User mcp.json or .vscode/mcp.json):"
echo "-----------------------------------------------"
printf '%s\n' "$SNIPPET_VSCODE"
echo "-----------------------------------------------"
echo ""
echo "Claude Code CLI:"
echo "  claude mcp add --transport stdio cx-programmer -- uv --directory \"$REPO_ROOT\" run cx-programmer-mcp"
echo ""
echo "OpenAI Codex CLI (or add to ~/.codex/config.toml):"
echo "  codex mcp add cx-programmer -- uv --directory \"$REPO_ROOT\" run cx-programmer-mcp"
echo "  # ~/.codex/config.toml:"
echo "  [mcp_servers.cx-programmer]"
echo "  command = \"uv\""
echo "  args = [\"--directory\", \"$REPO_ROOT\", \"run\", \"cx-programmer-mcp\"]"
echo ""
echo "Client config file locations ($OS_NAME):"
echo "  - Antigravity   : \$HOME/.gemini/config/mcp_config.json"
if [[ "$OS_NAME" == "Darwin" ]]; then
  echo "  - Claude Desktop: \$HOME/Library/Application Support/Claude/claude_desktop_config.json"
  echo "  - VS Code User  : \$HOME/Library/Application Support/Code/User/mcp.json"
else
  echo "  - Claude Desktop: \$HOME/.config/Claude/claude_desktop_config.json"
  echo "  - VS Code User  : \$HOME/.config/Code/User/mcp.json"
fi
echo "  - Cursor        : \$HOME/.cursor/mcp.json"
echo "  - Windsurf      : \$HOME/.codeium/windsurf/mcp_config.json"
echo ""
echo "Standalone Study Buddy HUD (no AI client needed):"
echo "  uv run cx-programmer-buddy \"/path/to/your_project.cxp\" --exam simple"
echo ""
echo "Global Antigravity /plc-* Slash Commands Plugin:"
echo "  ./scripts/setup.sh --install-plugin"

if [[ "$INSTALL_PLUGIN" -eq 1 ]] || [[ "$AUTO_CONFIGURE" == "antigravity" ]]; then
  echo ""
  echo "Installing global Antigravity plugin (cx-programmer)..."
  uv run python scripts/install_plugin.py
  echo "Installed /plc-buddy, /plc-solve, /plc-simplify, /plc-audit, /plc-io, /plc-practice globally!"
fi

TARGET_CONFIG=""
if [[ -n "${CONFIG_PATH// }" ]]; then
  TARGET_CONFIG="$CONFIG_PATH"
elif [[ -n "$AUTO_CONFIGURE" ]]; then
  case "$AUTO_CONFIGURE" in
    antigravity)
      TARGET_CONFIG="$HOME/.gemini/config/mcp_config.json"
      ;;
    claude)
      if [[ "$OS_NAME" == "Darwin" ]]; then
        TARGET_CONFIG="$HOME/Library/Application Support/Claude/claude_desktop_config.json"
      else
        TARGET_CONFIG="$HOME/.config/Claude/claude_desktop_config.json"
      fi
      ;;
    cursor)
      TARGET_CONFIG="$HOME/.cursor/mcp.json"
      ;;
    vscode)
      if [[ "$OS_NAME" == "Darwin" ]]; then
        TARGET_CONFIG="$HOME/Library/Application Support/Code/User/mcp.json"
      else
        TARGET_CONFIG="$HOME/.config/Code/User/mcp.json"
      fi
      ;;
    windsurf)
      TARGET_CONFIG="$HOME/.codeium/windsurf/mcp_config.json"
      ;;
  esac
fi

if [[ -n "$TARGET_CONFIG" ]]; then
  TARGET_DIR="$(dirname "$TARGET_CONFIG")"
  mkdir -p "$TARGET_DIR"
  if [[ -f "$TARGET_CONFIG" ]]; then
    cp "$TARGET_CONFIG" "${TARGET_CONFIG}.bak"
    echo ""
    echo "Backup saved: ${TARGET_CONFIG}.bak"
  fi

  SCHEMA="mcpServers"
  if [[ "$AUTO_CONFIGURE" == "vscode" ]] || [[ "$TARGET_CONFIG" =~ (\.vscode|Code/User)/mcp\.json$ ]]; then
    SCHEMA="vscode"
  fi

  export CXP_SETUP_TARGET="$TARGET_CONFIG"
  export CXP_SETUP_SCHEMA="$SCHEMA"
  uv run python -c "import json, os, pathlib; p = pathlib.Path(os.environ['CXP_SETUP_TARGET']); raw = p.read_text(encoding='utf-8-sig') if p.exists() else ''; data = json.loads(raw) if raw.strip() else {}; repo = os.environ['CXP_SETUP_REPO']; schema = os.environ['CXP_SETUP_SCHEMA']; key = 'servers' if schema == 'vscode' else 'mcpServers'; entry = {'type': 'stdio', 'command': 'uv', 'args': ['--directory', repo, 'run', 'cx-programmer-mcp']} if schema == 'vscode' else {'command': 'uv', 'args': ['--directory', repo, 'run', 'cx-programmer-mcp']}; data.setdefault(key, {})['cx-programmer'] = entry; p.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8'); print('Updated:', str(p), f'({key}):', list(data[key].keys()))"
  echo "Reload MCP servers / restart your client to activate cx-programmer."
fi

unset CXP_SETUP_REPO CXP_SETUP_TARGET CXP_SETUP_SCHEMA || true
