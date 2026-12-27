using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyProduct("Relay")]
[assembly: System.Reflection.AssemblyTitle("Relay")]

internal sealed class Relay : Form
{
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int mode);

    readonly int port;
    Process session;
    readonly WebView2 view = new WebView2 { Dock = DockStyle.Fill, Visible = false };
    readonly Label loading = new Label {
        Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
        Font = new Font("Segoe UI", 13), BackColor = Color.White,
        Text = "Starting Relay and connecting to local Qwen3…"
    };

    [STAThread]
    static void Main(string[] args)
    {
        int port = Array.IndexOf(args, "--postgres") >= 0 ? 8766 : 8765;
        if (File.Exists(Path.Combine(Application.StartupPath, @"..\..\.venv\Scripts\python313._pth")))
            port = 18766;
        string title = port == 8766 ? "Relay - PostgreSQL" : "Relay";
        bool first;
        using (var gate = new Mutex(true, @"Local\Relay.Workspace." + port, out first))
        {
            if (!first)
            {
                foreach (var app in Process.GetProcessesByName("Relay"))
                {
                    if (app.MainWindowTitle != title || app.MainModule.FileName != Application.ExecutablePath) continue;
                    var handle = app.MainWindowHandle;
                    if (IsIconic(handle)) ShowWindow(handle, 9);
                    SetForegroundWindow(handle);
                    break;
                }
                return;
            }
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.Run(new Relay(port, title));
        }
    }

    Relay(int port, string title)
    {
        this.port = port;
        Text = title;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        var area = Screen.FromPoint(Cursor.Position).WorkingArea;
        Size = new Size(Math.Min(1240, area.Width * 9 / 10), Math.Min(860, area.Height * 9 / 10));
        MinimumSize = new Size(400, 480);
        Controls.Add(view);
        Controls.Add(loading);
    }

    // Keep the one-time launch URL off the command line and out of browser history.
    string Prepare()
    {
        string root = Path.GetFullPath(Path.Combine(Application.StartupPath, "..", ".."));
        var start = new ProcessStartInfo {
            FileName = Path.Combine(root, @".venv\Scripts\python.exe"),
            Arguments = @"checks\native.py --prepare" + (port == 8766 ? "" : " --sqlite"),
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true
        };
        session = Process.Start(start);
        var errors = session.StandardError.ReadToEndAsync();
        string url = session.StandardOutput.ReadLine();
        if (url == null) throw new Exception(errors.Result.Trim());
        if (!url.StartsWith("http://127.0.0.1:" + port + "/#launch=", StringComparison.Ordinal))
            throw new Exception("Relay did not return a local workspace.");
        return url;
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        if (session != null) session.StandardInput.Close();
        base.OnFormClosed(e);
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                         "Relay", port.ToString(), "WebView2");
            var startup = Task.Run((Func<string>)Prepare);
            var environment = await CoreWebView2Environment.CreateAsync(null, folder);
            if (IsDisposed) return;
            await view.EnsureCoreWebView2Async(environment);
            string url = await startup;
            if (IsDisposed) return;
            var core = view.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            view.AllowExternalDrop = false;
            core.NavigationStarting += (s, nav) => {
                if (!nav.Uri.StartsWith("http://127.0.0.1:" + port + "/", StringComparison.Ordinal))
                    nav.Cancel = true;
            };
            core.NewWindowRequested += (s, request) => {
                request.Handled = true;
                Uri link;
                if (!request.IsUserInitiated || !Uri.TryCreate(request.Uri, UriKind.Absolute, out link)
                    || (link.Scheme != "https" && link.Scheme != "http")) return;
                try {
                    Process.Start(new ProcessStartInfo(link.AbsoluteUri) { UseShellExecute = true });
                } catch (System.ComponentModel.Win32Exception) {
                    MessageBox.Show(this, "Windows could not open this link.", Text);
                }
            };
            core.NavigationCompleted += (s, nav) => {
                if (nav.IsSuccess) {
                    loading.Visible = false;
                    view.Visible = true;
                    view.Focus();
                } else if (nav.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled) {
                    MessageBox.Show(this, "Could not load Relay. Reopen the shortcut.", Text);
                    Close();
                }
            };
            core.Navigate(url);
        }
        catch (Exception ex)
        {
            if (IsDisposed) return;
            MessageBox.Show(this, ex.Message, "Relay could not start", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
    }
}
