# Relay for Windows

## Choose an installer

Use Windows 10 build 19041 or later, or Windows 11, on an Intel or AMD x64 PC. Allow about 6 GB of free space in addition to the installer. No separate Python, Ollama or GPU installation is required.

1. Download **Relay-Setup-x64-standard.exe** and its matching **.sha256** file from GitHub Releases. For a PC without internet, choose **Relay-Setup-x64-cpu.exe** and its checksum to include Qwen3. Replace `standard` with `cpu` in the commands below for that package. These previews are unsigned. Only use a source you trust.
2. In the download folder, run the following in PowerShell. Stop if it reports a mismatch.

```powershell
$expected = ((Get-Content .\Relay-Setup-x64-standard.sha256 -Raw) -split '\s+')[0]
if ((Get-FileHash .\Relay-Setup-x64-standard.exe -Algorithm SHA256).Hash -ne $expected) {
    throw 'Installer checksum mismatch'
}
```

3. Close any open Relay window, run the installer and choose **Install**. Setup installs per Windows user. WebView2 installation and the first model startup can take several minutes.
4. Open **Relay** from the Start menu. The packaged app starts private local services and closes them with the window.

## Connect your first model

- **Use an API key** to select a provider, enter the key, choose **Connect**, pick a model and save it. Select it at the top of chat. The composer displays the destination before sending.
- **Use a local model** to pick a model and click **Download model**. Keep Settings open while Ollama downloads and checks it. Save the profile and choose it in chat. The downloaded model works offline. Return to **Settings → Add model → Ollama** to download more or choose **Connect** to see installed models.
- **Tools only** runs utilities such as the calculator without a model, key or network.

Set a preferred **Startup model** in Settings. The offline package opens with Qwen3 1.7B. Standard recognizes the same model after a download or upgrade. Existing local model files stay in place when switching installers.

The desktop workspace is accessible to anyone using your unlocked Windows session. The installed copy is separate from a development checkout. Hosted models and remote tools require network access.

## Upgrade and remove

Both installer variants use the same app ID and install directory. Back up the workspace before upgrading and keep its encryption keys private. Remove Relay through **Settings → Apps → Installed apps**. Local data can remain in `%LOCALAPPDATA%\Programs\Relay\.local` and the WebView2 profile in `%LOCALAPPDATA%\Relay\18766`.

## Build the installer

Start with the [source setup](../README.md#run-from-source) on x64 Windows. The build requires the .NET Framework x64 C# compiler and internet access to fetch build dependencies. The builder verifies pinned downloads and uses hard links on one volume.

- Extract the full Ollama Windows x64 distribution for v0.40.26 into `.local/ollama`. Keep the Vulkan directory even for CPU builds. It supplies the C++ runtime.
- For builds that include Qwen3, populate `.local/models` with the `qwen3:1.7b` manifest and blobs using a local Ollama server with `OLLAMA_MODELS` pointing at that directory. Run `ollama pull qwen3:1.7b`. The [builder](../checks/build_installer.py) checks the exact manifest and blob digests.
- Run the commands below for Standard. Replace `--no-model` with `--cpu-only` for offline CPU or omit the flag for the full GPU-capable package. The installer and SHA-256 file appear under `dist/`.

```powershell
npm --prefix web run build
uv run python checks/build_installer.py --no-model
```

The root `.cmd` launchers are development shortcuts for a provisioned Windows checkout. A new clone can use the web interface immediately after [source setup](../README.md#run-from-source).
