# Relay for Windows

## Install the offline preview

Use Windows 10 build 19041 or later, or Windows 11, on an Intel or AMD x64 PC. Allow about 6 GB of free space in addition to the installer. No separate Python, Ollama or GPU installation is required.

1. Get `Relay-Setup-x64-cpu.exe` and `Relay-Setup-x64-cpu.sha256` from the same GitHub release. Preview drafts are visible to repository maintainers. The installer is unsigned. Only use a source you trust.
2. In the download folder, run the following in PowerShell. Stop if it reports a mismatch.

```powershell
$expected = ((Get-Content .\Relay-Setup-x64-cpu.sha256 -Raw) -split '\s+')[0]
if ((Get-FileHash .\Relay-Setup-x64-cpu.exe -Algorithm SHA256).Hash -ne $expected) {
    throw 'Installer checksum mismatch'
}
```

3. Close any open Relay window, run the installer and choose **Install**. Setup installs per Windows user. WebView2 installation and the first model startup can take several minutes.
4. Open **Relay** from the Start menu and check for **Qwen3 · Local**. Run a calculation and expand the tool receipt. The packaged app starts private local services and closes them with the window.

The desktop workspace is accessible to anyone using your unlocked Windows session. The installed copy is separate from a development checkout. Hosted models and remote tools require network access.

## Upgrade and remove

Both installer variants use the same app ID and install directory. Back up the workspace before upgrading and keep its encryption keys private. Remove Relay through **Settings → Apps → Installed apps**. Local data can remain in `%LOCALAPPDATA%\Programs\Relay\.local` and the WebView2 profile in `%LOCALAPPDATA%\Relay\18766`.

## Build the installer

Start with the [source setup](../README.md#run-from-source) on x64 Windows. The build requires the .NET Framework x64 C# compiler and internet access to fetch build dependencies. The builder verifies pinned downloads and uses hard links on one volume.

- Extract the full Ollama Windows x64 distribution for v0.40.26 into `.local/ollama`. Keep the Vulkan directory even for CPU builds. It supplies the C++ runtime.
- Populate `.local/models` with the `qwen3:1.7b` manifest and blobs using a local Ollama server with `OLLAMA_MODELS` pointing at that directory. Run `ollama pull qwen3:1.7b`. The [builder](../checks/build_installer.py) checks the exact manifest and blob digests.
- Run the commands below. Omit `--cpu-only` for the full GPU-capable package. Both produce an installer and SHA-256 file under `dist/`.

```powershell
npm --prefix web run build
uv run python checks/build_installer.py --cpu-only
```

The root `.cmd` launchers are development shortcuts for a provisioned Windows checkout. A new clone can use the web interface immediately after [source setup](../README.md#run-from-source).
