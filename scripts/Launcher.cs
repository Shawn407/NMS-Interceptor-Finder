using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class Launcher : Form
{
    private readonly Label message = new Label();
    private Process service;
    private string address;
    private bool closing;

    [DllImport("user32.dll")]
    private static extern bool SetProcessDPIAware();

    [STAThread]
    private static void Main()
    {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Launcher());
    }

    private Launcher()
    {
        Text = "Interceptor Finder v" + Application.ProductVersion;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        ClientSize = new Size(Math.Min(area.Width-28,1360), Math.Min(area.Height-55,840));
        if (area.Height < 940 || area.Width < 1440) WindowState = FormWindowState.Maximized;
        BackColor = Color.FromArgb(15, 17, 21);
        ForeColor = Color.White;
        message.Dock = DockStyle.Fill;
        message.Font = new Font("Microsoft YaHei UI", 11);
        message.TextAlign = ContentAlignment.MiddleCenter;
        message.Text = "正在启动本机工坊…";
        Controls.Add(message);
        Shown += Launch;
    }

    private async void Launch(object sender, EventArgs args)
    {
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            var info = new ProcessStartInfo(Path.Combine(root, "runtime", "python.exe"),
                                            "-B -m src.main --desktop");
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardInput = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            if ((ModifierKeys & Keys.Shift) != 0 ||
                Array.IndexOf(Environment.GetCommandLineArgs(), "--choose-game") >= 0)
            {
                using (var picker = new FolderBrowserDialog())
                {
                    picker.Description = "选择无人深空安装目录（包含 Binaries 和 GAMEDATA）";
                    picker.ShowNewFolderButton = false;
                    if (picker.ShowDialog(this) != DialogResult.OK) { Close(); return; }
                    info.EnvironmentVariables["NMS_GAME_DIR"] = picker.SelectedPath;
                    info.Arguments += " --remember-game";
                }
            }
            service = Process.Start(info);
            service.BeginErrorReadLine();
            var first = service.StandardOutput.ReadLineAsync();
            if (await Task.WhenAny(first, Task.Delay(60000)) != first)
                throw new TimeoutException();
            if (closing) return;
            string line = await first;
            Uri uri;
            if (!Uri.TryCreate(line, UriKind.Absolute, out uri) || uri.Port <= 0 ||
                line != "http://127.0.0.1:" + uri.Port + "/")
                throw new InvalidDataException();
            address = line;
            try
            {
                await OpenWindow();
            }
            catch (Exception)
            {
                if (closing) return;
                message.BringToFront();
                WindowState = FormWindowState.Normal;
                ClientSize = new Size(540, 200);
                CenterToScreen();
                message.Text = "内置窗口不可用，已切换到系统浏览器。\n\n" +
                    "使用时请保留此窗口。保存设计后，关闭此窗口即可退出。";
                Process.Start(new ProcessStartInfo(address) { UseShellExecute = true });
            }
        }
        catch (Exception)
        {
            if (closing) return;
            MessageBox.Show(this, "无法打开本机工坊。请确认已完整解压程序文件，并重试。",
                            Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
    }

    private async Task OpenWindow()
    {
        string profile = Path.Combine(
            Environment.GetEnvironmentVariable("LOCALAPPDATA"),
            "NMS-Interceptor-Finder-Public", "gamecache", "WebView");
        var env = await CoreWebView2Environment.CreateAsync(null, profile);
        if (closing) return;
        var browser = new WebView2 { Dock = DockStyle.Fill };
        Controls.Add(browser);
        await browser.EnsureCoreWebView2Async(env);
        if (closing) return;
        var core = browser.CoreWebView2;
        core.Settings.AreDefaultScriptDialogsEnabled = true;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.IsWebMessageEnabled = false;
        core.NavigationStarting += (s, e) => { e.Cancel = e.Uri != address; };
        core.NewWindowRequested += (s, e) => { e.Handled = true; };
        core.DownloadStarting += SaveDesign;
        browser.BringToFront();
        core.Navigate(address);
    }

    private void SaveDesign(object sender, CoreWebView2DownloadStartingEventArgs e)
    {
        e.Handled = true;
        if (closing || !e.DownloadOperation.Uri.StartsWith("blob:" + address, StringComparison.Ordinal))
        {
            e.Cancel = true;
            return;
        }
        // Leave the WebView callback before entering the native modal dialog.
        var deferral = e.GetDeferral();
        BeginInvoke(new Action(delegate
        {
            try
            {
                using (var save = new SaveFileDialog())
                {
                    save.Filter = "拦截机设计 (*.nmsdesign.json)|*.nmsdesign.json";
                    save.FileName = Path.GetFileName(e.ResultFilePath);
                    save.DefaultExt = "nmsdesign.json";
                    save.OverwritePrompt = true;
                    save.RestoreDirectory = true;
                    if (!closing && save.ShowDialog(this) == DialogResult.OK)
                        e.ResultFilePath = save.FileName;
                    else
                        e.Cancel = true;
                }
            }
            catch (Exception) { e.Cancel = true; }
            finally { deferral.Complete(); }
        }));
    }

    protected override void OnFormClosing(FormClosingEventArgs args)
    {
        base.OnFormClosing(args);
        if (args.Cancel || closing) return;
        closing = true;
        if (service == null) return;
        try
        {
            if (!service.HasExited)
            {
                try { service.StandardInput.WriteLine("exit"); service.StandardInput.Close(); }
                catch (IOException) { }
                if (!service.WaitForExit(10000)) service.Kill();
            }
        }
        catch (InvalidOperationException) { }
        finally { service.Dispose(); }
    }
}
