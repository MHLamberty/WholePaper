# Installs, upgrades, breaks, repairs and removes WholePaper, as users and accidents would. For the release workflow.
#   pwsh packaging/windows/test_setup.ps1 dist/WholePaper-0.1.0-windows-x64-setup.exe
param([Parameter(Mandatory)][string]$Setup)
$ErrorActionPreference = 'Stop'
trap { Write-Host "::error::$_"; break }        # shows the reason on the page of the run
$Setup = (Resolve-Path $Setup).Path
$to = Join-Path $env:RUNNER_TEMP ("Wh" + [char]0x00F6 + "le 50% & " + [char]0x041C + "'s")      # an unfriendly folder name
$app = Join-Path $to 'program'
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\WholePaper'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'WholePaper.lnk'

function Check($fine, $what) { if (-not $fine) { throw "FAILED: $what" }; Write-Host "ok  $what" }
function Run($file, $arguments, $wanted = 0) {
    # The app removes its note a moment before it ends.
    foreach ($n in 1..40) { if (-not (Get-Process python* | Where-Object { "$($_.Path)".StartsWith($app) })) { break }; Start-Sleep -Milliseconds 250 }
    $p = Start-Process $file -ArgumentList $arguments -Wait -PassThru
    Check ($p.ExitCode -eq $wanted) "$(Split-Path $file -Leaf) $arguments ended with $($p.ExitCode)"
}
# Not WScript, which loses letters that the old code page of the computer lacks.
function Link($file) { (New-Object -ComObject Shell.Application).NameSpace((Split-Path $file)).ParseName((Split-Path $file -Leaf)).GetLink }
function Works($what) {
    python (Join-Path $PSScriptRoot '../smoke.py') --cli "$app\wholepaper-cli.exe" --app "$app\WholePaper.exe"
    Check ($LASTEXITCODE -eq 0) $what
}

Run $Setup @('/S', "`"/D=$to`"")
Check (Test-Path $key) 'listed in Windows Settings'
Check (Test-Path $menu) 'in the Start menu'
Works 'the installed program converts a paper and opens'
$link = (Link $menu).Path
Check ($link -eq (Join-Path $app 'runtime\pythonw.exe') -and (Test-Path -LiteralPath $link)) 'the Start menu entry starts the signed Python'
Check ((Get-AuthenticodeSignature -LiteralPath $link).Status -eq 'Valid') 'whose signature is valid'
Start-Process $menu
$opened = $null
foreach ($n in 1..60) { $opened = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { "$($_.Path)".StartsWith($app) }; if ($opened) { break }; Start-Sleep -Milliseconds 500 }
Check ($null -ne $opened) 'the Start menu entry opens the program'
Start-Sleep 3
Check (-not $opened.HasExited) 'and it stays open'
$opened | Stop-Process -Force

# An upgrade, with files of the user in both places, one of them read-only.
Set-Content -LiteralPath (Join-Path $to 'my notes.txt') 'keep'
Set-Content -LiteralPath (Join-Path $app 'my list.txt') 'keep'
Set-ItemProperty -LiteralPath (Join-Path $app 'LICENSE.txt') -Name IsReadOnly -Value $true
Run $Setup @('/S')
Check (Test-Path -LiteralPath (Join-Path $to 'my notes.txt')) 'the upgrade left the notes alone'
Check (Test-Path -LiteralPath (Join-Path $to 'your files\my list.txt')) 'the upgrade kept a file from the program folder'
Check (-not (Test-Path -LiteralPath "$app.old")) 'no old version left'

# Power cut between the two renames: the program is gone, the old one waits, the new one is unpacked.
Copy-Item -LiteralPath $app "$app.new" -Recurse
Rename-Item -LiteralPath $app 'program.old'
Run $Setup @('/S')
Check (@(Get-ChildItem -LiteralPath $to -Directory -Filter 'program.new*').Count -eq 0) 'nothing unpacked is left over'
Check (Test-Path -LiteralPath (Join-Path $app 'WholePaper.exe')) 'repaired after a cut between the renames'
# Power cut after them: both are there.
Copy-Item -LiteralPath $app "$app.old" -Recurse
Run $Setup @('/S')
Check (-not (Test-Path -LiteralPath "$app.old")) 'cleaned up after a cut behind the renames'

# A file in use: setup must give up, and the old version must still be there and work.
$held = [IO.File]::Open((Join-Path $app 'LICENSE.txt'), 'Open', 'Read', 'None')
Run $Setup @('/S') 1
$held.Close()
Check (@(Get-ChildItem -LiteralPath $to -Directory -Filter 'program.new*').Count -eq 0) 'the failed upgrade left nothing behind'
Works 'the old version converts a paper and opens after a failed upgrade'

# Power cut while a first install was unpacking.
$cut = Join-Path $env:RUNNER_TEMP 'cut short'
New-Item -ItemType Directory (Join-Path $cut 'program.new') | Out-Null
Set-Content (Join-Path $cut 'program.new\installed-files.txt') "WholePaper.exe`r`nother.txt"
Set-Content (Join-Path $cut 'program.new\other.txt') 'x'
Run $Setup @('/S', "`"/D=$cut`"")
Check ((Get-ChildItem $cut -Directory).Name -eq 'program') 'a first install that was cut short can be repeated'
Run (Join-Path $cut 'Uninstall.exe') @('/uninstall', '/S')
Start-Sleep 6
Check (-not (Test-Path $cut)) 'and removed without a trace'
Run $Setup @('/S', "`"/D=$to`"")              # listed in Settings again

# Folders that must be refused.
$full = Join-Path $env:RUNNER_TEMP 'someone elses folder'
New-Item -ItemType Directory $full | Out-Null
New-Item -ItemType Directory (Join-Path $full 'program') | Out-Null
Set-Content (Join-Path $full 'program\a.txt') 'x'
Run $Setup @('/S', "`"/D=$full`"") 1
Run $Setup @('/S', "`"/D=$([Environment]::GetFolderPath('MyDocuments'))\WholePaper`"") 1
Check (@(Get-ChildItem $full -Recurse -File).Count -eq 1) 'the folder of another program was left alone'
Run $Setup @('/uninstall', '/S') 1               # the setup file itself is not installed anywhere

Run (Join-Path $to 'Uninstall.exe') @('/uninstall', '/S')
Start-Sleep 6
Check (-not (Test-Path $key)) 'no longer listed in Windows Settings'
Check (-not (Test-Path $menu)) 'no longer in the Start menu'
$left = @(Get-ChildItem -LiteralPath $to -Recurse -File | ForEach-Object Name | Sort-Object)
Check ("$left" -eq 'my list.txt my notes.txt') "only the files of the user are left: $left"
Run $Setup @('/S', "`"/D=$to`"")
Run (Join-Path $to 'Uninstall.exe') @('/uninstall', '/S')

# The window, pressed by hand as it were: Install, then "Open it".
# Straight to the button, because UI Automation finds it but may refuse to press it ("Unsupported Pattern").
Add-Type -TypeDefinition @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
public static class Buttons
{
    delegate bool Each(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, Each each, IntPtr data);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder name, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr size, StringBuilder text);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, uint message, IntPtr a, IntPtr b);
    static string Text(IntPtr window) { var s = new StringBuilder(500); SendMessage(window, 0x000D, (IntPtr)500, s); return s.ToString(); }       // WM_GETTEXT
    static string Class(IntPtr window) { var s = new StringBuilder(200); GetClassName(window, s, 200); return s.ToString(); }

    // Presses the button and returns null, or returns every text in the windows of that program.
    public static string Press(int process, string label)
    {
        var seen = new List<string>(); IntPtr found = IntPtr.Zero;
        Each child = (w, d) =>
        {
            string text = Text(w);
            if (text != "") seen.Add(text);
            if (text == label && Class(w).ToUpperInvariant().Contains("BUTTON") && IsWindowVisible(w) && IsWindowEnabled(w)) found = w;
            return true;
        };
        EnumWindows((w, d) => { uint p; GetWindowThreadProcessId(w, out p); if (p == process && IsWindowVisible(w)) EnumChildWindows(w, child, IntPtr.Zero); return true; }, IntPtr.Zero);
        if (found == IntPtr.Zero) return string.Join(" | ", seen);
        PostMessage(found, 0x00F5, IntPtr.Zero, IntPtr.Zero);       // BM_CLICK
        return null;
    }
}
'@
function Press($id, $label) {
    foreach ($n in 1..240) {
        $seen = [Buttons]::Press($id, $label)
        if ($null -eq $seen) { return }
        Start-Sleep -Milliseconds 500
    }
    throw "FAILED: no button '$label', only: $seen"
}
$p = Start-Process $Setup "`"/D=$to`"" -PassThru
Press $p.Id 'Install'
Press $p.Id 'Open it'
$opened = $null
foreach ($n in 1..60) { $opened = Get-Process python* | Where-Object { "$($_.Path)".StartsWith($app) }; if ($opened) { break }; Start-Sleep -Milliseconds 500 }
Check ($null -ne $opened) '"Open it" opens the program'
$opened | Stop-Process -Force
$p.WaitForExit(20000) | Out-Null
Run (Join-Path $to 'Uninstall.exe') @('/uninstall', '/S')
Write-Host 'The installer works.'
