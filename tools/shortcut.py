"""Makes the shortcuts that start the dash as an application: its own icon and
no terminal. Used by make-shortcut.bat.

    python tools/shortcut.py [folder ...]       (default: desktop, Start menu)

Windows only makes shortcuts through its own scripting object, so PowerShell
does it. The paths go there as environment variables, never as script text.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "Ultimate Strategy Dash.lnk"

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$folders = if ($env:USD_FOLDERS) { $env:USD_FOLDERS -split '\|' } else {
    [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs') }
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in $folders) {
    $link = $shell.CreateShortcut((Join-Path $folder $env:USD_NAME))
    $link.TargetPath = $env:USD_PYTHON
    $link.Arguments = '-m lmufuel'
    $link.WorkingDirectory = $env:USD_ROOT
    $link.IconLocation = $env:USD_ICON + ',0'
    $link.Description = 'Live fuel strategy for Le Mans Ultimate and RaceRoom'
    $link.Save()
    'made ' + $link.FullName
}
"""


def windowless_python() -> str:
    """The pythonw.exe beside the Python this runs on."""
    path = os.path.join(sys.base_prefix, "pythonw.exe")
    if not os.path.exists(path):
        raise SystemExit(f"no pythonw.exe in {sys.base_prefix}")
    return path


def make(folders: list[str]) -> int:
    env = dict(os.environ, USD_NAME=NAME, USD_ROOT=ROOT,
               USD_PYTHON=windowless_python(), USD_FOLDERS="|".join(folders),
               USD_ICON=os.path.join(ROOT, "lmufuel", "dash.ico"))
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                           "-Command", SCRIPT], env=env).returncode


if __name__ == "__main__":
    sys.exit(make([os.path.abspath(f) for f in sys.argv[1:]]))
