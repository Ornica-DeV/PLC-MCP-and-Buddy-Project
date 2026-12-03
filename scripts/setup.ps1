<#
.SYNOPSIS
    Setup helper for CX-Programmer MCP Server & Real-Time Socratic Study Buddy on Windows.
.DESCRIPTION
    Checks uv and optional CX-P.exe, syncs Python dependencies, verifies tests and live
    stdio MCP protocol handshake, prints copy-paste MCP client snippets for this clone path,
    and can optionally auto-configure Antigravity, Claude Desktop, Cursor, VS Code, or Windsurf
    (with .bak backup).
.EXAMPLE
    .\scripts\setup.ps1
.EXAMPLE
    .\scripts\setup.ps1 -AutoConfigure antigravity
.EXAMPLE
    .\scripts\setup.ps1 -AutoConfigure vscode
#>
[CmdletBinding()]
param(
    [ValidateSet("", "antigravity", "claude", "cursor", "vscode", "windsurf")]
    [string]$AutoConfigure = "",
    [string]$ConfigPath = "",
    [switch]$InstallPlugin,
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RepoRootSlash = $RepoRoot -replace '\\', '/'

Write-Host "===============================================" -ForegroundColor Cyan
Write-Host " CX-Programmer MCP & Study Buddy Setup (v0.3.6)" -ForegroundColor Cyan
Write-Host "===============================================" -ForegroundColor Cyan
Write-Host "Repo path : $RepoRoot"

# 1. Verify uv is available
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host ""
    Write-Host "[ERROR] 'uv' was not found on PATH." -ForegroundColor Red
    Write-Host "Install uv in PowerShell, restart your terminal, then re-run this script:"
    Write-Host '  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"' -ForegroundColor Yellow
    exit 1
}

# 2. Detect Omron CX-Programmer (optional)
$CandidateCxpPaths = @(
    "C:\Program Files (x86)\OMRON\CX-One\CX-Programmer\CX-P.exe",
    "C:\Program Files\OMRON\CX-One\CX-Programmer\CX-P.exe"
)
$DetectedCxp = $null
foreach ($p in $CandidateCxpPaths) {
    if (Test-Path $p) {
        $DetectedCxp = $p
        break
    }
}
if ($DetectedCxp) {
    Write-Host "CX-P.exe  : $DetectedCxp (detected)" -ForegroundColor Green
} else {
    Write-Host "CX-P.exe  : Not found in default CX-One paths (optional; offline MCP still works)" -ForegroundColor Yellow
}

# 3. Sync environment & verify MCP registration (+ pytest)
$uvRunFlags = @()
Push-Location $RepoRoot
try {
    Write-Host ""
    Write-Host "[1/3] Syncing dependencies with uv..." -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    uv sync --extra dev
    $syncExit = $LASTEXITCODE
    if ($syncExit -ne 0) {
        $lockedProc = Get-Process -Name "cx-programmer-mcp" -ErrorAction SilentlyContinue
        if ($lockedProc -and (Test-Path (Join-Path $RepoRoot ".venv\Scripts\python.exe"))) {
            Write-Host "  [WARN] cx-programmer-mcp.exe is currently running in an AI client (Windows file lock)." -ForegroundColor Yellow
            Write-Host "  Continuing with existing .venv (--no-sync). Close/reload your AI client and re-run setup.ps1 if upgrading dependencies." -ForegroundColor Yellow
            $uvRunFlags = @("--no-sync")
        } else {
            $ErrorActionPreference = $prevEap
            throw "uv sync failed with exit code $syncExit"
        }
    }
    $ErrorActionPreference = $prevEap

    Write-Host ""
    Write-Host "[2/3] Verifying live stdio MCP server handshake & tools..." -ForegroundColor Cyan
    uv run @uvRunFlags python scripts/verify_stdio_mcp.py
    if ($LASTEXITCODE -ne 0) { throw "Live stdio MCP verification failed" }

    if (-not $SkipTests) {
        Write-Host ""
        Write-Host "[3/3] Running test suite..." -ForegroundColor Cyan
        uv run @uvRunFlags pytest -q
        if ($LASTEXITCODE -ne 0) { throw "pytest failed with exit code $LASTEXITCODE" }
    } else {
        Write-Host ""
        Write-Host "[3/3] Skipping pytest (-SkipTests)" -ForegroundColor Yellow
    }

    # Build clean JSON snippets via Python so escaping is 100% valid
    $env:CXP_SETUP_REPO = $RepoRootSlash
    $env:CXP_SETUP_EXE = if ($DetectedCxp) { $DetectedCxp } else { "" }
    $snippetJson = (uv run @uvRunFlags python -c "import json, os; entry = {'command': 'uv', 'args': ['--directory', os.environ['CXP_SETUP_REPO'], 'run', 'cx-programmer-mcp']}; exe = os.environ.get('CXP_SETUP_EXE', ''); entry.update({'env': {'CX_PROGRAMMER_EXE': exe}}) if exe else None; print(json.dumps({'mcpServers': {'cx-programmer': entry}}, indent=2))") -join "`n"
    if ($LASTEXITCODE -ne 0) { throw "Failed to build MCP JSON snippet" }

    $snippetVscode = (uv run @uvRunFlags python -c "import json, os; entry = {'type': 'stdio', 'command': 'uv', 'args': ['--directory', os.environ['CXP_SETUP_REPO'], 'run', 'cx-programmer-mcp']}; exe = os.environ.get('CXP_SETUP_EXE', ''); entry.update({'env': {'CX_PROGRAMMER_EXE': exe}}) if exe else None; print(json.dumps({'servers': {'cx-programmer': entry}}, indent=2))") -join "`n"
    if ($LASTEXITCODE -ne 0) { throw "Failed to build VS Code MCP JSON snippet" }

    Write-Host ""
    Write-Host "Ready-to-paste MCP configuration (Antigravity / Claude Desktop / Cursor / Windsurf):" -ForegroundColor Green
    Write-Host "-----------------------------------------------"
    Write-Host $snippetJson
    Write-Host "-----------------------------------------------"
    Write-Host ""
    Write-Host "Ready-to-paste VS Code / GitHub Copilot configuration (User mcp.json or .vscode/mcp.json):" -ForegroundColor Green
    Write-Host "-----------------------------------------------"
    Write-Host $snippetVscode
    Write-Host "-----------------------------------------------"
    Write-Host ""
    Write-Host "Claude Code CLI:" -ForegroundColor Cyan
    Write-Host "  claude mcp add --transport stdio cx-programmer -- uv --directory `"$RepoRootSlash`" run cx-programmer-mcp"
    Write-Host ""
    Write-Host "OpenAI Codex CLI (or add to %USERPROFILE%\.codex\config.toml):" -ForegroundColor Cyan
    Write-Host "  codex mcp add cx-programmer -- uv --directory `"$RepoRootSlash`" run cx-programmer-mcp"
    Write-Host "  # %USERPROFILE%\.codex\config.toml:"
    Write-Host "  [mcp_servers.cx-programmer]"
    Write-Host '  command = "uv"'
    Write-Host "  args = [`"--directory`", `"$RepoRootSlash`", `"run`", `"cx-programmer-mcp`"]"
    Write-Host ""
    Write-Host "Client config file locations:" -ForegroundColor Cyan
    Write-Host "  - Antigravity   : $env:USERPROFILE\.gemini\config\mcp_config.json"
    Write-Host "  - Claude Desktop: $env:APPDATA\Claude\claude_desktop_config.json"
    Write-Host "  - Cursor        : $env:USERPROFILE\.cursor\mcp.json"
    Write-Host "  - VS Code User  : $env:APPDATA\Code\User\mcp.json"
    Write-Host "  - Windsurf      : $env:USERPROFILE\.codeium\windsurf\mcp_config.json"
    Write-Host ""
    Write-Host "Standalone Study Buddy HUD (no AI client needed):" -ForegroundColor Cyan
    Write-Host '  uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam simple --clipboard'
    Write-Host ""
    Write-Host "Global Antigravity /plc-* Slash Commands Plugin:" -ForegroundColor Cyan
    Write-Host "  .\scripts\setup.ps1 -InstallPlugin"

    # Optional Antigravity global plugin install (/plc-* slash skills in any folder)
    if ($InstallPlugin -or ($AutoConfigure -eq "antigravity")) {
        Write-Host ""
        Write-Host "Installing global Antigravity plugin (cx-programmer)..." -ForegroundColor Cyan
        uv run @uvRunFlags python scripts/install_plugin.py
        if ($LASTEXITCODE -ne 0) { throw "Antigravity plugin installation failed" }
        Write-Host "Installed /plc-buddy, /plc-solve, /plc-simplify, /plc-audit, /plc-io, /plc-practice globally!" -ForegroundColor Green
    }

    # Optional auto-configure with mandatory .bak backup
    $targetConfig = $null
    if ($ConfigPath.Trim()) {
        $targetConfig = $ConfigPath.Trim()
    } elseif ($AutoConfigure) {
        switch ($AutoConfigure) {
            "antigravity" { $targetConfig = Join-Path $env:USERPROFILE ".gemini\config\mcp_config.json" }
            "claude"      { $targetConfig = Join-Path $env:APPDATA "Claude\claude_desktop_config.json" }
            "cursor"      { $targetConfig = Join-Path $env:USERPROFILE ".cursor\mcp.json" }
            "vscode"      { $targetConfig = Join-Path $env:APPDATA "Code\User\mcp.json" }
            "windsurf"    { $targetConfig = Join-Path $env:USERPROFILE ".codeium\windsurf\mcp_config.json" }
        }
    }

    if ($targetConfig) {
        $targetDir = Split-Path -Parent $targetConfig
        if ($targetDir -and -not (Test-Path $targetDir)) {
            New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
        }
        if (Test-Path $targetConfig) {
            $backupPath = "$targetConfig.bak"
            Copy-Item -Path $targetConfig -Destination $backupPath -Force
            Write-Host ""
            Write-Host "Backup saved: $backupPath" -ForegroundColor Yellow
        }

        $isVscode = ($AutoConfigure -eq "vscode") -or ($targetConfig -match '(?i)[\\/](\.vscode|Code[\\/]User)[\\/]mcp\.json$')
        $env:CXP_SETUP_TARGET = $targetConfig
        $env:CXP_SETUP_SCHEMA = if ($isVscode) { "vscode" } else { "mcpServers" }
        uv run @uvRunFlags python -c "import json, os, pathlib; p = pathlib.Path(os.environ['CXP_SETUP_TARGET']); raw = p.read_text(encoding='utf-8-sig') if p.exists() else ''; data = json.loads(raw) if raw.strip() else {}; repo = os.environ['CXP_SETUP_REPO']; exe = os.environ.get('CXP_SETUP_EXE', ''); schema = os.environ['CXP_SETUP_SCHEMA']; key = 'servers' if schema == 'vscode' else 'mcpServers'; entry = ({'type': 'stdio'} if schema == 'vscode' else {}); entry.update({'command': 'uv', 'args': ['--directory', repo, 'run', 'cx-programmer-mcp']}); entry.update({'env': {'CX_PROGRAMMER_EXE': exe}}) if exe else None; data.setdefault(key, {})['cx-programmer'] = entry; p.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8'); print('Updated:', str(p), f'({key}):', list(data[key].keys()))"
        if ($LASTEXITCODE -ne 0) { throw "Failed to update $targetConfig" }
        Write-Host "Reload MCP servers / restart your client to activate cx-programmer." -ForegroundColor Green
    }
}
finally {
    Remove-Item Env:CXP_SETUP_REPO -ErrorAction SilentlyContinue
    Remove-Item Env:CXP_SETUP_EXE -ErrorAction SilentlyContinue
    Remove-Item Env:CXP_SETUP_TARGET -ErrorAction SilentlyContinue
    Remove-Item Env:CXP_SETUP_SCHEMA -ErrorAction SilentlyContinue
    Pop-Location
}
