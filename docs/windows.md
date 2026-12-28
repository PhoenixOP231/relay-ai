# Relay for Windows

## Install or upgrade

Use Windows 10 build 19041 or later, or Windows 11, on an Intel or AMD x64 PC. Allow about 6 GB of free space in addition to the installer. No separate Python, Ollama or GPU installation is required.

1. Download **Relay-Setup-x64-standard.exe** and the matching **.sha256** file from [GitHub Releases](https://github.com/PhoenixOP231/relay-ai/releases/latest). The installer is unsigned. Only use a source you trust. For offline use, also copy a compatible single-file GGUF chat model to the PC.
2. In the download folder, run the following in PowerShell. Stop if it reports a mismatch.

```powershell
$expected = ((Get-Content .\Relay-Setup-x64-standard.sha256 -Raw) -split '\s+')[0]
if ((Get-FileHash .\Relay-Setup-x64-standard.exe -Algorithm SHA256).Hash -ne $expected) {
    throw 'Installer checksum mismatch'
}
```

3. Close any open Relay window, run the installer and choose **Install**. Setup installs per Windows user. WebView2 installation can take several minutes.
4. Open **Relay** from the Start menu. Tools only is available immediately. The bundled Ollama service starts on demand and closes with the window.

## Connect your first model

Open **Settings → Models**. The **How to use** section includes step-by-step instructions.

- **API key** lets you select a provider, paste a key, click **Connect** and pick a model. For a saved key, choose **Browse models with this key** from the chat model menu or Settings. Save another model and switch between profiles in the header.
- **Local model → Installed → Connect** lists models already in Relay. For a running system installation select **Ollama on this PC (port 11434)** as the provider and connect.
- **Local model → Download** accepts a name from the [Ollama library](https://ollama.com/library), including a publisher and tag. Choose **Download model** and keep the window open.
- **Local model → Import GGUF** opens a [file picker](media/download.png). Select one complete .gguf chat model in Downloads. Use a trusted source and allow twice the file size in free space. Your original stays in place. Support depends on the bundled Ollama runtime and available RAM.

Choose **Save model → Use now**. Set **Settings → Chat → Startup model** to remember a profile for the next launch. Models without tool support can still chat. Use **Tools only** for direct commands without a model or API key.

The desktop workspace is accessible to anyone using your unlocked Windows session. The installed copy is separate from a development checkout. Hosted models and remote tools require network access.

## Upgrade and remove

The installer updates earlier Relay previews in place. Existing models remain available under Installed. Removing a profile leaves model files on disk. Back up the workspace before upgrading and keep its encryption keys private. Remove Relay through **Settings → Apps → Installed apps**. Local data can remain in `%LOCALAPPDATA%\Programs\Relay\.local` and the WebView2 profile in `%LOCALAPPDATA%\Relay\18766`.

## Build the installer

Start with the [source setup](../README.md#run-from-source) on x64 Windows. The build requires the .NET Framework x64 C# compiler and internet access to fetch build dependencies. The builder verifies pinned downloads and uses hard links on one volume.

- Extract the full Ollama Windows x64 distribution for v0.40.26 into `.local/ollama`. Keep the Vulkan directory even for CPU builds. It supplies the C++ runtime.
- Run the following commands. The installer and SHA-256 file appear under `dist/`.

```powershell
npm --prefix web run build
uv run python checks/build_installer.py
```

The root `.cmd` launchers are development shortcuts for a provisioned Windows checkout. A new clone can use the web interface immediately after [source setup](../README.md#run-from-source).
