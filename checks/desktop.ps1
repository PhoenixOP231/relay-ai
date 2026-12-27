# Windows smoke test. Open the installed shortcut without submitting a message.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$shortcut = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Relay.lnk'
$exe = (Resolve-Path (Join-Path $PSScriptRoot '..\.local\desktop\Relay.exe')).Path
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
if ($link.TargetPath -ne $exe -or $link.Arguments) { throw 'Unexpected Relay shortcut target' }

function Get-RelayWindow {
    Get-Process -Name Relay -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $exe -and $_.MainWindowTitle -eq 'Relay' }
}

Invoke-Item -LiteralPath $shortcut
$deadline = (Get-Date).AddSeconds(90)
do {
    Start-Sleep -Milliseconds 500
    $app = Get-RelayWindow
    if (!$app) { continue }
    $window = [Windows.Automation.AutomationElement]::FromHandle($app.MainWindowHandle)
    $items = $window.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition)
    $model = $items | Where-Object { $_.Current.Name -eq 'Model' }
    $inputBox = $items | Where-Object { $_.Current.Name -eq 'Message' }
    if ($model -and $inputBox) { break }
} while ((Get-Date) -lt $deadline)
if (!$inputBox -or !$model) { throw 'Relay chat did not load' }
$value = $model.GetCurrentPropertyValue([Windows.Automation.ValuePattern]::ValueProperty)
if ($value -notlike 'Qwen3 * Local') { throw 'Local Qwen3 is not selected' }
Invoke-Item -LiteralPath $shortcut
Start-Sleep -Seconds 1
$windows = @(Get-RelayWindow)
if ($windows.Count -ne 1 -or $windows[0].Id -ne $app.Id) { throw 'Window was not reused' }
Write-Output "Relay window $($app.Id) loaded with $value and was reused."
