# Run only in a disposable offline Windows x64 guest. Use -Upgrade after a successful first run.
param(
    [Parameter(Mandatory=$true)][string]$Installer,
    [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSHA256,
    [string]$SerialPort,
    [switch]$Upgrade,
    [switch]$Standard
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\Relay'
$log = Join-Path $env:TEMP 'relay-offline-test.log'
$serial = $null
if ($SerialPort) {
    $serial = New-Object System.IO.Ports.SerialPort($SerialPort, 115200)
    $serial.Open()
}
function Write-Result([string]$Message) {
    $line = "$(Get-Date -Format s) $Message"
    Add-Content -LiteralPath $log -Value $line
    Write-Output $line
    if ($serial) { $serial.WriteLine($line) }
}
function Get-Relay {
    Get-Process -Name Relay -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq "$root\.local\desktop\Relay.exe" }
}
function Find-Control($App, $Name) {
    if (!$App) { return }
    $handle = $App.MainWindowHandle
    if ($handle -eq [IntPtr]::Zero) { return }
    $window = [Windows.Automation.AutomationElement]::FromHandle($handle)
    $condition = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::NameProperty, $Name)
    $window.FindFirst([Windows.Automation.TreeScope]::Descendants, $condition)
}
function Wait-Chat {
    $until = (Get-Date).AddMinutes(4)
    do {
        Start-Sleep -Seconds 2
        $app = Get-Relay
        if (Find-Control $app 'Message') { return $app }
    } while ((Get-Date) -lt $until)
    throw 'Chat did not open'
}
function Get-LocalJson([string]$Url) {
    $client = New-Object System.Net.WebClient
    $client.Proxy = $null
    try { $client.DownloadString($Url) | ConvertFrom-Json } finally { $client.Dispose() }
}
function Wait-Control($App, [string]$Name) {
    $until = (Get-Date).AddSeconds(25)
    do {
        $control = Find-Control $App $Name
        if ($control) { return $control }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $until)
    throw "Missing control $Name"
}
function Invoke-Control($App, [string]$Name) {
    $control = Wait-Control $App $Name
    $control.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}
try {
    $os = Get-CimInstance Win32_OperatingSystem
    $gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
    $nics = @(Get-CimInstance Win32_NetworkAdapter | Where-Object PhysicalAdapter)
    $gateways = @(Get-CimInstance Win32_NetworkAdapterConfiguration | Where-Object DefaultIPGateway)
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $tools = @(Get-Command python.exe,python3.exe,ollama.exe -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notlike '*\Microsoft\WindowsApps\*' })
    $runtime = Get-ItemPropertyValue -Path 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -Name pv -ErrorAction SilentlyContinue
    Write-Result "$($os.Caption) $($os.Version) RAM=$($os.TotalVisibleMemorySize)KB graphics=$gpu physicalNICs=$($nics.Count) preinstalledTools=$($tools.Count) WebView2=$runtime"
    Write-Result "Default gateways=$($gateways.Count) elevated=$admin"
    # The bundled Ollama creates a profile directory on first launch.
    if ($tools.Count -or $nics.Count -or $gateways.Count -or (!$Upgrade -and (Test-Path "$env:USERPROFILE\.ollama"))) {
        throw 'An offline Windows guest without Python or Ollama is required'
    }
    if ($Upgrade) {
        if ((Get-Relay) -or !(Test-Path "$root\.local\relay.sqlite3")) { throw 'Close the existing test installation first' }
        $keyFile = "$root\.local\VAULT_KEY"
        $vaultHash = (Get-FileHash -LiteralPath $keyFile).Hash
        Write-Result 'Testing in-place upgrade'
    } elseif (Test-Path $root) {
        throw 'A fresh profile is required'
    }
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
    $digest = (Get-FileHash -LiteralPath $Installer).Hash
    Write-Result "Installer SHA256 $digest"
    if ($ExpectedSHA256 -and $digest -ne $ExpectedSHA256) { throw 'Unexpected installer hash' }
    $setup = Start-Process -FilePath $Installer -ArgumentList "/LOG=""$env:TEMP\relay-setup.log""" -PassThru
    $until = (Get-Date).AddMinutes(3)
    while (!$setup.HasExited -and (Get-Date) -lt $until) {
        Start-Sleep -Seconds 1
        $wizard = Get-Process | Where-Object { $_.MainWindowTitle -like 'Setup - Relay*' } | Select-Object -First 1
        if (Find-Control $wizard 'Install') {
            $shell = New-Object -ComObject WScript.Shell
            if ($shell.AppActivate($wizard.Id)) {
                [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
                Write-Result 'Clicked Install'
                break
            }
        }
    }
    if (!$setup.WaitForExit(600000) -or $setup.ExitCode -ne 0) { throw "Setup failed $($setup.ExitCode)" }
    Write-Result 'Setup completed'
    $desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Relay.lnk'
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Relay.lnk'
    if (!(Test-Path $desktop) -or !(Test-Path $menu)) { throw 'Missing shortcut' }
    $app = Wait-Chat
    if ($Upgrade) {
        if ((Get-FileHash -LiteralPath $keyFile).Hash -ne $vaultHash) { throw 'Changed vault key' }
        $window = [Windows.Automation.AutomationElement]::FromHandle($app.MainWindowHandle)
        $elements = $window.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition)
        if (!($elements | Where-Object { $_.Current.Name -like 'Use the calculate MCP tool*' })) { throw 'Previous chat missing' }
        Write-Result 'Previous conversation and vault key preserved'
    }
    $model = (Find-Control $app 'Model').GetCurrentPropertyValue([Windows.Automation.ValuePattern]::ValueProperty)
    if ($Standard) {
        if ($model -ne 'Tools only') { throw "Unexpected model $model" }
        if (Get-Process ollama -ErrorAction SilentlyContinue) { throw 'Ollama started before use' }
        Invoke-Control $app 'Use an API key'
        $null = Wait-Control $app 'API key'
        Invoke-Control $app 'Close'
        Invoke-Control $app 'Use a local model'
        $null = Wait-Control $app 'Import GGUF'
        Invoke-Control $app 'Close'
        Write-Result 'API and model download setup available, no local runtime started'
    } elseif ($model -notlike 'Qwen3 * Local') { throw "Unexpected model $model" }
    $status = Get-LocalJson 'http://127.0.0.1:18766/healthz'
    if (!$status.desktop -or !$status.ok) { throw 'Desktop health check failed' }
    Write-Result "App launched, both shortcuts present, model=$model"
    $box = Wait-Control $app 'Message'
    $query = 'Use the calculate MCP tool to compute 1487 * 93. Call the tool, then report just the numeric result.'
    if ($Standard) { $query = 'Calculate 1487 * 93' }
    $box.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($query)
    Start-Sleep -Seconds 1
    $btn = Find-Control $app 'Send message'
    $runLog = "$root\.local\relay-18766.log"
    $offset = (Get-Content -LiteralPath $runLog | Measure-Object).Count
    $btn.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    Write-Result 'Submitted calculation'
    $until = (Get-Date).AddMinutes(5)
    do {
        Start-Sleep -Seconds 3
        $last = Get-Content -LiteralPath $runLog | Select-Object -Skip $offset
        if ($last -match 'run\.completed') { break }
        if ($last -match 'run\.failed') { throw 'Agent run failed' }
    } while ((Get-Date) -lt $until)
    if (!($last -match 'run\.completed')) { throw 'No new completed run' }
    if ($Standard) {
        if (Get-Process ollama -ErrorAction SilentlyContinue) { throw 'Unexpected model load' }
        Write-Result 'No model loaded or required for Tools only'
    } else {
        $models = @( (Get-LocalJson 'http://127.0.0.1:11435/api/ps').models )
        if (!$models.Count -or $models[0].name -ne 'qwen3:1.7b' -or $models[0].size_vram -ne 0) { throw 'CPU-only inference not verified' }
        Write-Result "Loaded $($models[0].name) VRAM=$($models[0].size_vram)"
    }
    # Use only the freshly installed runtime, after the UI has finished running.
    $check = "import sqlite3,json; db=sqlite3.connect('.local/relay.sqlite3'); s,a,e=db.execute('select status,answer,events from agent_run order by created desc limit 1').fetchone(); assert s=='completed' and '138291' in a.replace(',',''); assert any(t.get('name')=='calculate' and t.get('status')=='success' for t in json.loads(e))"
    Push-Location $root
    try {
        & "$root\.venv\Scripts\python.exe" -c $check
        if ($LASTEXITCODE) { throw 'Missing calculation or MCP success event' }
    } finally { Pop-Location }
    Write-Result 'MCP calculate returned 138291'
    if (!$app.CloseMainWindow() -or !$app.WaitForExit(15000)) { throw 'Window failed to close' }
    Start-Sleep -Seconds 4
    if (Get-Process python,ollama -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$root\*" }) {
        throw 'Bundled processes remained open'
    }
    Invoke-Item -LiteralPath $desktop
    $app = Wait-Chat
    $window = [Windows.Automation.AutomationElement]::FromHandle($app.MainWindowHandle)
    $elements = $window.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition)
    $prefix = $query.Substring(0, 14)
    if (!($elements | Where-Object { $_.Current.Name -like "$prefix*" })) { throw 'Missing history' }
    Write-Result "PASS: offline installation, $model, MCP, shutdown, shortcut and persisted chat"
} catch {
    Write-Result "FAIL line $($_.InvocationInfo.ScriptLineNumber) $($_.Exception.Message)"
    foreach ($file in @("$root\.local\relay-18766.log", "$root\.local\ollama.log", "$env:TEMP\relay-setup.log")) {
        if (Test-Path $file) { Get-Content $file -Tail 5 | ForEach-Object { Write-Result $_ } }
    }
    throw
} finally {
    if ($serial) { $serial.Close() }
}
