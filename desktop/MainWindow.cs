using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class MainWindow : Form
{
    // Reserved domain, satisfied entirely by the window's resource handler.
    const string Origin = "https://dotmind.invalid/";
    readonly string app;
    readonly string python;
    readonly WebView2 view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Color.White };
    readonly Timer timeout = new Timer { Interval = 15000 };
    Worker worker;
    bool ready, waiting, allowExit;
    Rectangle? windowedBounds;
    FormWindowState windowedState;
    Size windowedMinimum;

    internal MainWindow(string app, string python)
    {
        this.app = app;
        this.python = python;
        Text = "DotMind";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Color.White;
        StartPosition = FormStartPosition.CenterScreen;
        var screen = Screen.PrimaryScreen.WorkingArea;
        MinimumSize = new Size(Math.Min(900, screen.Width), Math.Min(580, screen.Height));
        Size = new Size(Math.Min(1440, screen.Width * 9 / 10), Math.Min(960, screen.Height * 9 / 10));
        Controls.Add(view);
        timeout.Tick += delegate {
            timeout.Stop();
            if (ready) { SaveFailed(); return; }
            MessageBox.Show(this, "无法载入编辑器。请重新打开应用，或修复 Windows 的 WebView2 运行时。项目文件仍在原位置。",
                "DotMind", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        };
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            CoreWebView2Environment.SetLoaderDllFolderPath(app);
            worker = new Worker(app, python);
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Program.Cache, "Profile"));
            if (IsDisposed) return;
            await view.EnsureCoreWebView2Async(env);
            if (IsDisposed) return;
            var core = view.CoreWebView2;
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.IsSwipeNavigationEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = true;
            // The editor accepts file drops only on topics. Navigation stays restricted to Origin.
            view.AllowExternalDrop = true;
            core.NavigationStarting += (s, args) => args.Cancel = args.Uri != Origin;
            core.NewWindowRequested += (s, args) => {
                args.Handled = true;
                string link = args.Uri;
                if (args.IsUserInitiated) BeginInvoke(new Action(() => OpenReference(env, link)));
            };
            core.WebMessageReceived += MessageReceived;
            core.DocumentTitleChanged += delegate { Text = core.DocumentTitle; };
            core.ContainsFullScreenElementChanged += delegate { SetFullScreen(core.ContainsFullScreenElement); };
            core.DownloadStarting += Download;
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += ResourceRequested;
            timeout.Start();
            core.Navigate(Origin);
        }
        catch (Exception error)
        {
            if (IsDisposed) return;
            string message = error is WebView2RuntimeNotFoundException
                ? "缺少 Microsoft Edge WebView2 运行时，请安装或修复该 Windows 组件后重试。"
                : "无法打开应用。\n\n" + error.GetBaseException().Message;
            MessageBox.Show(this, message, "DotMind", MessageBoxButtons.OK, MessageBoxIcon.Error);
            allowExit = true;
            Close();
        }
    }

    void SetFullScreen(bool active)
    {
        if (IsDisposed || Disposing || active == windowedBounds.HasValue) return;
        SuspendLayout();
        try
        {
            if (active)
            {
                // Capture the active monitor before restoring a maximized window.
                var screen = Screen.FromControl(this);
                windowedState = WindowState;
                windowedBounds = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
                windowedMinimum = MinimumSize;
                WindowState = FormWindowState.Normal;
                MinimumSize = Size.Empty;
                FormBorderStyle = FormBorderStyle.None;
                Bounds = screen.Bounds;
            }
            else
            {
                FormBorderStyle = FormBorderStyle.Sizable;
                MinimumSize = windowedMinimum;
                Bounds = windowedBounds.Value;
                WindowState = windowedState;
                windowedBounds = null;
            }
        }
        finally { ResumeLayout(); }
    }

    static CoreWebView2WebResourceResponse Response(CoreWebView2Environment env, int status, string mime, byte[] data)
    {
        return env.CreateWebResourceResponse(new MemoryStream(data, false), status, status < 400 ? "OK" : "Error",
            "Content-Type: " + mime + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff");
    }

    async void ResourceRequested(object sender, CoreWebView2WebResourceRequestedEventArgs args)
    {
        var env = view.CoreWebView2.Environment;
        var request = args.Request;
        if (request.Uri.StartsWith("blob:" + Origin, StringComparison.Ordinal)) return;
        using (var deferral = args.GetDeferral())
        {
            try
            {
                if (!request.Uri.StartsWith(Origin, StringComparison.Ordinal)) throw new FileNotFoundException();
                var uri = new Uri(request.Uri);
                if (uri.AbsolutePath.StartsWith("/api/", StringComparison.Ordinal))
                {
                    string body = "";
                    if (request.Content != null)
                    {
                        using (var reader = new StreamReader(request.Content, Encoding.UTF8))
                            body = reader.ReadToEnd();
                    }
                    var result = await worker.Request(request.Method, uri.PathAndQuery, body);
                    if (!IsDisposed) args.Response = Response(env, result.status, "application/json; charset=utf-8",
                        Encoding.UTF8.GetBytes(result.body));
                    return;
                }
                string file = uri.AbsolutePath.TrimStart('/');
                string type;
                if (file == "") { file = "index.html"; type = "text/html; charset=utf-8"; }
                else if (file == "favicon.ico") type = "image/x-icon";
                else if (System.Text.RegularExpressions.Regex.IsMatch(file, @"^assets/[\w.-]+[.](js|css)$"))
                    type = file.EndsWith(".js") ? "text/javascript; charset=utf-8" : "text/css; charset=utf-8";
                else throw new FileNotFoundException();
                args.Response = Response(env, 200, type, File.ReadAllBytes(Path.Combine(app, "ui", file)));
            }
            catch (FileNotFoundException) { args.Response = Response(env, 404, "text/plain", new byte[0]); }
            catch (Exception)
            {
                if (!IsDisposed) args.Response = Response(env, 503, "application/json; charset=utf-8",
                    Encoding.UTF8.GetBytes("{\"error\":\"应用内部通信失败，请导出未保存的内容后重新打开。\"}"));
            }
        }
    }

    // Move modal UI outside the WebView callback to avoid a nested message loop.
    void Download(object sender, CoreWebView2DownloadStartingEventArgs args)
    {
        args.Handled = true;
        var deferral = args.GetDeferral();
        BeginInvoke(new Action(delegate {
            using (deferral)
            using (var dialog = new SaveFileDialog())
            {
                string filename = Path.GetFileName(args.ResultFilePath);
                string ext = Path.GetExtension(filename).ToLowerInvariant();
                if (ext != ".json" && ext != ".md") { args.Cancel = true; return; }
                dialog.Title = "导出文件";
                dialog.FileName = filename;
                dialog.DefaultExt = ext.TrimStart('.');
                dialog.Filter = ext == ".md" ? "Markdown (*.md)|*.md" : "JSON (*.json)|*.json";
                dialog.RestoreDirectory = true;
                if (dialog.ShowDialog(this) == DialogResult.OK) args.ResultFilePath = dialog.FileName;
                else args.Cancel = true;
            }
        }));
    }

    // Optional sources are isolated from the editor's request handler and native bridge.
    async void OpenReference(CoreWebView2Environment env, string link)
    {
        Uri uri;
        if (!Uri.TryCreate(link, UriKind.Absolute, out uri) || uri.Scheme != "https" || uri.UserInfo != "") return;
        var reader = new Form { Text = uri.Host + " · DotMind", Icon = Icon,
            StartPosition = FormStartPosition.CenterParent, Size = new Size(950, 720) };
        var page = new WebView2 { Dock = DockStyle.Fill };
        reader.Controls.Add(page);
        reader.Show(this);
        try
        {
            await page.EnsureCoreWebView2Async(env);
            if (reader.IsDisposed) return;
            var core = page.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.NewWindowRequested += (s, e) => e.Handled = true;
            core.DownloadStarting += (s, e) => e.Cancel = true;
            core.PermissionRequested += (s, e) => e.State = CoreWebView2PermissionState.Deny;
            core.NavigationStarting += (s, e) => {
                var address = new Uri(e.Uri);
                e.Cancel = address.Scheme != "https" || address.UserInfo != "";
                if (!e.Cancel) reader.Text = address.Host + " · DotMind";
            };
            core.Navigate(uri.AbsoluteUri);
        }
        catch (Exception) { if (!reader.IsDisposed) reader.Close(); }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (!ready || allowExit) return;
        e.Cancel = true;
        if (waiting) return;
        waiting = true;
        timeout.Interval = 60000;
        timeout.Start();
        try
        {
            view.Enabled = false;
            view.CoreWebView2.PostWebMessageAsString("request-close");
        }
        catch (Exception) { BeginInvoke(new Action(SaveFailed)); }
    }

    void MessageReceived(object sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (args.Source != Origin) return;
        switch (args.TryGetWebMessageAsString())
        {
            case "app-ready": ready = true; timeout.Stop(); break;
            case "video-fullscreen": SetFullScreen(true); break;
            case "video-windowed": SetFullScreen(false); break;
            case "close-ready":
                if (waiting) BeginInvoke(new Action(delegate {
                    if (!waiting) return;
                    allowExit = true;
                    Close();
                }));
                break;
            case "close-failed":
                if (waiting) BeginInvoke(new Action(SaveFailed));
                break;
        }
    }

    void SaveFailed()
    {
        if (!waiting) return;
        waiting = false;
        timeout.Stop();
        view.Enabled = true;
        if (MessageBox.Show(this, "未能确认所有修改已保存。仍要退出吗？\n选择“否”可返回编辑器重试或导出备份。",
            "DotMind", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes)
        {
            allowExit = true;
            Close();
        }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            timeout.Dispose();
            if (worker != null) { worker.Dispose(); worker = null; }
        }
        base.Dispose(disposing);
    }
}
