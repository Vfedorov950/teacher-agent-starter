# Установка навыков и агентов в Мультитул для текущего пользователя Windows.
# Права администратора не нужны. Поддерживается Windows PowerShell 5.1.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch {}

function New-Folder([string]$Path) {
    $null = [System.IO.Directory]::CreateDirectory($Path)
}

function Remove-ItemTree([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
}

$src = $PSScriptRoot
$stage = $null
$backup = $null
$done = New-Object System.Collections.ArrayList
$code = 0

try {
    $profileDir = $env:USERPROFILE
    if ([string]::IsNullOrWhiteSpace($profileDir)) {
        throw 'Не задана папка пользователя USERPROFILE.'
    }
    if (-not [System.IO.Path]::IsPathRooted($profileDir)) {
        throw 'USERPROFILE должен быть полным путём.'
    }
    $dest = Join-Path $profileDir '.config\gigatool'
    if (-not (Test-Path -LiteralPath (Join-Path $src 'skills\common.py'))) {
        throw 'Не найден skills\common.py. Распакуйте архив полностью и запустите установщик снова.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $src 'gigatool\agent'))) {
        throw 'Не найдена папка gigatool\agent.'
    }

    $srcFull = [System.IO.Path]::GetFullPath($src).TrimEnd('\', '/')
    $destFull = [System.IO.Path]::GetFullPath($dest).TrimEnd('\', '/')
    if ($srcFull -eq $destFull) {
        throw 'Папка набора совпадает с папкой установки.'
    }

    $items = New-Object System.Collections.ArrayList
    foreach ($dir in @(Get-ChildItem -LiteralPath (Join-Path $src 'skills') -Directory)) {
        if (Test-Path -LiteralPath (Join-Path $dir.FullName 'SKILL.md')) {
            [void]$items.Add(@{ Kind = 'skills'; Name = $dir.Name; Source = $dir.FullName })
        }
    }
    foreach ($file in @(Get-ChildItem -LiteralPath (Join-Path $src 'gigatool\agent') -File -Filter '*.md')) {
        [void]$items.Add(@{ Kind = 'agent'; Name = $file.Name; Source = $file.FullName })
    }
    $skillCount = @($items | Where-Object { $_['Kind'] -eq 'skills' }).Count
    $agentCount = @($items | Where-Object { $_['Kind'] -eq 'agent' }).Count
    if ($skillCount -eq 0 -or $agentCount -eq 0) {
        throw 'В наборе нет навыков или агентов.'
    }
    foreach ($item in $items) {
        if ($item['Name'] -notmatch '^[A-Za-z0-9._-]+$') {
            throw ('Недопустимое имя: ' + $item['Name'])
        }
    }

    foreach ($kind in @('skills', 'agent')) {
        New-Folder (Join-Path $dest $kind)
    }
    $id = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + ([guid]::NewGuid().ToString('N').Substring(0, 8))
    $stage = Join-Path $dest ('.teacher-agent-stage-' + $id)
    foreach ($kind in @('skills', 'agent')) {
        New-Folder (Join-Path $stage $kind)
    }

    foreach ($item in $items) {
        $kind = $item['Kind']
        $name = $item['Name']
        $prepared = Join-Path (Join-Path $stage $kind) $name
        if ($kind -eq 'skills') {
            New-Folder $prepared
            $base = ([System.IO.Path]::GetFullPath($item['Source'])).TrimEnd('\', '/')
            foreach ($file in @(Get-ChildItem -LiteralPath $base -Recurse -File -Force)) {
                $relative = $file.FullName.Substring($base.Length + 1)
                if ($relative -match '(^|[\\/])__pycache__([\\/]|$)' -or $file.Extension -in @('.pyc', '.pyo') -or $file.Name -eq '.DS_Store') {
                    continue
                }
                $targetFile = Join-Path $prepared $relative
                New-Folder (Split-Path -Parent $targetFile)
                [System.IO.File]::Copy($file.FullName, $targetFile, $false)
            }
            [System.IO.File]::Copy((Join-Path $src 'skills\common.py'), (Join-Path $prepared 'common.py'), $false)
            [System.IO.File]::WriteAllText((Join-Path $prepared '.teacher-agent-installed'), 'teacher-agent-starter')
        } else {
            [System.IO.File]::Copy($item['Source'], $prepared, $false)
        }
    }

    foreach ($item in $items) {
        $kind = $item['Kind']
        $name = $item['Name']
        $target = Join-Path (Join-Path $dest $kind) $name
        $prepared = Join-Path (Join-Path $stage $kind) $name
        $saved = $null
        if (Test-Path -LiteralPath $target) {
            if ($null -eq $backup) {
                $backup = Join-Path (Join-Path $profileDir '.config\gigatool-backups') $id
            }
            $backupDir = Join-Path $backup $kind
            New-Folder $backupDir
            $saved = Join-Path $backupDir $name
            Move-Item -LiteralPath $target -Destination $saved
        }
        [void]$done.Add(@{ Target = $target; Saved = $saved })
        Move-Item -LiteralPath $prepared -Destination $target
    }

    Write-Host "Готово. Установлено навыков: $skillCount, агентов: $agentCount."
    Write-Host "Папка: $dest"
    if ($null -ne $backup) {
        Write-Host "Резервная копия прежних файлов: $backup"
    }
    Write-Host 'opencode.json не изменён. Перезапустите Мультитул и откройте через Ctrl+O папку занятия: учебный агент включится автоматически.'
}
catch {
    $code = 1
    Write-Host ('Ошибка установки: ' + $_.Exception.Message) -ForegroundColor Red
    for ($i = $done.Count - 1; $i -ge 0; $i--) {
        $entry = $done[$i]
        try {
            Remove-ItemTree $entry['Target']
            if ($null -ne $entry['Saved']) {
                Move-Item -LiteralPath $entry['Saved'] -Destination $entry['Target']
            }
        } catch {
            Write-Host ('Не удалось восстановить ' + $entry['Target'] + '. Проверьте резервную копию: ' + $backup) -ForegroundColor Red
        }
    }
}
finally {
    if ($null -ne $stage) {
        try { Remove-ItemTree $stage } catch {
            Write-Host ('Не удалось удалить временную папку: ' + $stage)
        }
    }
}
exit $code
