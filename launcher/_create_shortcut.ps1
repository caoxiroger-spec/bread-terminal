$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$launcherDir = Join-Path $root "launcher"
$desktop = [Environment]::GetFolderPath("Desktop")
$icon = Join-Path $launcherDir "bread.ico"
$exe = Join-Path $launcherDir "Bread-terminal.exe"
$pythonw = Join-Path $root "backend\.venv\Scripts\pythonw.exe"
$script = Join-Path $launcherDir "bread_terminal_app.py"

if (Test-Path -LiteralPath $exe) {
  $target = $exe
  $arguments = ""
  $description = "Bread-terminal investment research terminal"
} elseif (Test-Path -LiteralPath $pythonw) {
  $target = $pythonw
  $arguments = "`"$script`""
  $description = "Bread-terminal investment research terminal (Python launcher)"
} else {
  throw "Bread-terminal.exe and backend Python are both missing. Build the app first."
}

$shell = New-Object -ComObject WScript.Shell
function New-BreadShortcut([string]$path) {
  if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
  $shortcut = $shell.CreateShortcut($path)
  $shortcut.TargetPath = $target
  $shortcut.Arguments = $arguments
  $shortcut.WorkingDirectory = $root
  $shortcut.IconLocation = "$icon,0"
  $shortcut.Description = $description
  $shortcut.WindowStyle = 1
  $shortcut.Save()
}

$desktopLink = Join-Path $desktop "Bread-terminal.lnk"
$projectLink = Join-Path $launcherDir "Bread-terminal.lnk"
New-BreadShortcut $desktopLink
New-BreadShortcut $projectLink
Write-Host "Desktop shortcut: $desktopLink"
Write-Host "Project shortcut: $projectLink"
