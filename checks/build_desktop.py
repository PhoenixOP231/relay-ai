"""Build the local x64 Windows app with the installed .NET Framework compiler."""

import hashlib
import os
import subprocess
from pathlib import Path
from zipfile import ZipFile

import httpx
from native import LOCAL, ROOT

VERSION = "1.0.4402.50"
SHA256 = "ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b"
PACKAGE = "microsoft.web.webview2"


def build(output=LOCAL / "desktop"):
    output.mkdir(parents=True, exist_ok=True)
    sdk = LOCAL / f"{PACKAGE}.{VERSION}.nupkg"
    if not sdk.exists():
        url = f"https://api.nuget.org/v3-flatcontainer/{PACKAGE}/{VERSION}/{sdk.name}"
        sdk.write_bytes(httpx.get(url, timeout=60).raise_for_status().content)
    if hashlib.sha256(sdk.read_bytes()).hexdigest() != SHA256:
        raise RuntimeError(f"Unexpected WebView2 package checksum for {sdk}")
    libraries = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"]
    with ZipFile(sdk) as archive:
        for member in [
            *(f"lib/net462/{name}" for name in libraries),
            "runtimes/win-x64/native/WebView2Loader.dll",
            "LICENSE.txt",
        ]:
            (output / Path(member).name).write_bytes(archive.read(member))
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            "/out:Relay.exe",
            f"/win32icon:{ROOT / 'desktop/relay.ico'}",
            *(f"/reference:{name}" for name in libraries),
            ROOT / "desktop/Relay.cs",
        ],
        cwd=output,
        check=True,
    )
    print(output / "Relay.exe")


if __name__ == "__main__":
    build()
