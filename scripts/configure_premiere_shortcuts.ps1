# Ensures the 16 cmd.edit.label.N commands plus cmd.edit.labelgroup and cmd.clip.nestify have a
# keyboard shortcut bound in the user's active Premiere Pro keyboard profile (.kys), assigning an
# obscure internal one (Ctrl+Alt+Shift+<letter/digit/F13-F24>) to whichever of those commands don't
# already have one. Timeline-clip Label/Label-group has no DOM API on either CEP or UXP - the real
# product (companion/app.py's find_premiere_command_shortcut/send_native_shortcut) always worked by
# resolving one of these commands out of the .kys file and synthesizing the matching keystroke, so
# this script exists purely to guarantee that keystroke exists to resolve in the first place.
#
# Ported from the stable CEP product's packaging/runtime/configure_premiere.ps1 (read-only reference,
# never modified) - same logic, adapted only in how it locates a log destination, since this repo has
# no installer/InstallDir concept yet (it runs from source, not from an installed location).

param(
    [string]$LogDir = (Join-Path $PSScriptRoot "..\companion\data"),
    [string]$PremiereRoot = ""
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$logFile = Join-Path $LogDir "premiere_shortcut_configuration.log"

function Write-InstallLog([string]$Message) {
    $line = "{0:u} {1}" -f (Get-Date), $Message
    Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
    Write-Host $Message
}

function New-ShortcutCandidate([int]$Vk, [bool]$Ctrl, [bool]$Alt, [bool]$Shift) {
    return [pscustomobject]@{ Vk = $Vk; Ctrl = $Ctrl; Alt = $Alt; Shift = $Shift }
}

function Get-ShortcutKey($Candidate) {
    return "{0}:{1}:{2}:{3}" -f $Candidate.Vk, $Candidate.Ctrl, $Candidate.Alt, $Candidate.Shift
}

function Get-ShortcutDisplay($Candidate) {
    $keyName = $null
    if ($Candidate.Vk -ge 0x41 -and $Candidate.Vk -le 0x5A) { $keyName = [char]$Candidate.Vk }
    elseif ($Candidate.Vk -ge 0x30 -and $Candidate.Vk -le 0x39) { $keyName = [char]$Candidate.Vk }
    elseif ($Candidate.Vk -ge 0x7C -and $Candidate.Vk -le 0x87) { $keyName = "F" + (13 + ($Candidate.Vk - 0x7C)) }
    else { $keyName = "VK0x{0:X2}" -f $Candidate.Vk }
    $modifiers = @()
    if ($Candidate.Ctrl) { $modifiers += "Ctrl" }
    if ($Candidate.Alt) { $modifiers += "Alt" }
    if ($Candidate.Shift) { $modifiers += "Shift" }
    return (($modifiers + $keyName) -join "+")
}

try {
    Write-InstallLog "Starting Premiere profile configuration."
    if (-not $PremiereRoot) {
        $PremiereRoot = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Adobe\Premiere Pro"
    }
    $kysFile = Get-ChildItem -LiteralPath $PremiereRoot -Filter "*.kys" -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notlike "*.fxpalette-*" } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1

    if (-not $kysFile) {
        Write-InstallLog "No Premiere .kys profile found. Launch Premiere once, create or select a keyboard preset, then run this script again."
        exit 0
    }

    [xml]$xml = Get-Content -LiteralPath $kysFile.FullName -Raw -Encoding UTF8
    $globalContexts = $xml.SelectNodes("//context.global")
    if (-not $globalContexts -or $globalContexts.Count -eq 0) {
        Write-InstallLog "The newest .kys file has no context.global node: $($kysFile.FullName)"
        exit 0
    }

    function Test-ValidKysRawVk([string]$rawText, [ref]$outVk) {
        [int64]$rawVk = 0
        if (-not [int64]::TryParse($rawText, [ref]$rawVk) -or $rawVk -le 0) {
            return $false
        }
        if ($rawVk -ge 0x80000000) {
            $code = [int]($rawVk - 0x80000000)
            if ($code -lt 0x20 -or $code -gt 0x7A) { return $false }
        } else {
            $code = [int]($rawVk -band 0xFFFF)
        }
        if ($code -ge 0x61 -and $code -le 0x7A) { $code = $code - 0x20 }
        if ($code -le 0 -or $code -gt 0xFF) { return $false }
        $outVk.Value = $code
        return $true
    }

    $existingCommandShortcuts = @{}
    $usedShortcuts = @{}
    foreach ($node in $xml.SelectNodes("//*[virtualkey and commandname]")) {
        $vk = 0
        if (Test-ValidKysRawVk ([string]$node.virtualkey) ([ref]$vk)) {
            $command = [string]$node.commandname
            $candidate = New-ShortcutCandidate -Vk $vk `
                -Ctrl ([string]$node.'modifier.ctrl' -eq "true") `
                -Alt ([string]$node.'modifier.alt' -eq "true") `
                -Shift ([string]$node.'modifier.shift' -eq "true")
            $usedShortcuts[(Get-ShortcutKey $candidate)] = $command
            if ($command -and -not $existingCommandShortcuts.ContainsKey($command)) {
                $existingCommandShortcuts[$command] = $candidate
            }
        }
    }

    $commands = @("cmd.clip.nestify")
    0..15 | ForEach-Object { $commands += "cmd.edit.label.$_" }
    $commands += "cmd.edit.labelgroup"
    # Native-keystroke fallback for when every existing Timeline track is occupied. The direct,
    # no-dialog cmd.sequence.addtrack was tried and rejected (host-confirmed: it always inserts
    # right above track 1, shifting every other track's index - exactly what an automated fallback
    # must not do). cmd.sequence.addtracks opens the "Add Tracks..." dialog instead, whose own
    # default Placement already targets "after the highest track" without disturbing anything below
    # it - confirmed real (present in the user's own .kys file), not yet bound to any shortcut.
    $commands += "cmd.sequence.addtracks"

    $candidatePool = New-Object System.Collections.Generic.List[object]
    # Premiere stores 0x80000000 + ASCII for A..Z and 0..9 (ABNT2-safe uppercase letters first).
    foreach ($char in ([char[]]"PRSTUVXYZABDFGHIJKLMNOQWEC7890123456")) {
        $code = [int]$char
        $candidatePool.Add([pscustomobject]@{ StoredCode = $code; Vk = $code; Ctrl = $true; Alt = $true; Shift = $true })
    }

    $chosenByCommand = @{}
    foreach ($command in $commands) {
        if ($existingCommandShortcuts.ContainsKey($command)) {
            $existing = $existingCommandShortcuts[$command]
            $chosenByCommand[$command] = [pscustomobject]@{ StoredCode = $existing.Vk; Vk = $existing.Vk; Ctrl = $existing.Ctrl; Alt = $existing.Alt; Shift = $existing.Shift }
            continue
        }
        $candidate = $candidatePool | Where-Object { -not $usedShortcuts.ContainsKey((Get-ShortcutKey $_)) } | Select-Object -First 1
        if (-not $candidate) {
            Write-InstallLog "No free internal shortcut candidate for: $command"
            continue
        }
        $chosenByCommand[$command] = $candidate
        $usedShortcuts[(Get-ShortcutKey $candidate)] = $command
    }

    $updatedCommands = @{}
    foreach ($globalContext in $globalContexts) {
        $boundInContext = @{}
        $placeholderInContext = @{}
        $highestItem = 0
        foreach ($node in $globalContext.ChildNodes) {
            if ($node.Name -match '^item\.(\d+)$') {
                $highestItem = [Math]::Max($highestItem, [int]$Matches[1])
            }
            $command = [string]$node.commandname
            if (-not $command) { continue }
            $vk = 0
            if (Test-ValidKysRawVk ([string]$node.virtualkey) ([ref]$vk)) {
                $boundInContext[$command] = $true
            } elseif (-not $placeholderInContext.ContainsKey($command)) {
                $placeholderInContext[$command] = $node
            }
        }

        foreach ($command in $commands) {
            if ($boundInContext.ContainsKey($command) -or -not $chosenByCommand.ContainsKey($command)) {
                continue
            }
            $candidate = $chosenByCommand[$command]
            $values = [ordered]@{
                "virtualkey" = ([int64]0x80000000 + [int64]$candidate.StoredCode).ToString()
                "modifier.ctrl" = $candidate.Ctrl.ToString().ToLowerInvariant()
                "modifier.alt" = $candidate.Alt.ToString().ToLowerInvariant()
                "modifier.shift" = $candidate.Shift.ToString().ToLowerInvariant()
                "commandname" = $command
            }
            if ($placeholderInContext.ContainsKey($command)) {
                $item = $placeholderInContext[$command]
                $item.RemoveAll()
                $item.SetAttribute("Version", "1")
            } else {
                $highestItem++
                $item = $xml.CreateElement("item.$highestItem")
                $item.SetAttribute("Version", "1")
                [void]$globalContext.AppendChild($item)
            }
            foreach ($entry in $values.GetEnumerator()) {
                $child = $xml.CreateElement($entry.Key)
                $child.InnerText = $entry.Value
                [void]$item.AppendChild($child)
            }
            $updatedCommands[$command] = $true
            Write-InstallLog "Added internal Premiere binding: $command -> $(Get-ShortcutDisplay $candidate)"
        }
    }
    $added = $updatedCommands.Count

    if ($added -gt 0) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backup = "$($kysFile.FullName).fxpalette-installer-$stamp.bak"
        Copy-Item -LiteralPath $kysFile.FullName -Destination $backup -Force
        $settings = New-Object System.Xml.XmlWriterSettings
        $settings.Indent = $true
        $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
        $writer = [System.Xml.XmlWriter]::Create($kysFile.FullName, $settings)
        try { $xml.Save($writer) } finally { $writer.Dispose() }
        Write-InstallLog "Added $added bindings to $($kysFile.FullName). Backup: $backup"
    } else {
        Write-InstallLog "Premiere profile already configured; no .kys changes required."
    }
} catch {
    Write-InstallLog "Configuration failed: $($_.Exception.Message)"
    exit 0
}

exit 0
