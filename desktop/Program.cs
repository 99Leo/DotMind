using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("DotMind")]
[assembly: AssemblyProduct("DotMind")]
[assembly: AssemblyDescription("思维导图")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class Program
{
    internal static readonly string Home = AppDomain.CurrentDomain.BaseDirectory;
    internal static readonly string Cache = CacheDirectory();

    static string CacheDirectory()
    {
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        // Installed model environments refer to their Python engine by absolute path.
        var existing = Path.Combine(local, "SparkMind");
        return Directory.Exists(Path.Combine(existing, "packages")) ? existing : Path.Combine(local, "DotMind");
    }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            // Keep the event ID stable across renames so two versions cannot edit the same workspace.
            string key;
            using (var sha = SHA256.Create())
                key = BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Home.ToUpperInvariant())), 0, 12);
            bool first;
            using (var activate = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\SparkMind-" + key, out first))
            {
                if (!first) { activate.Set(); return; }
                string app = Unpack("app-");
                string python = Path.Combine(Unpack("engine-"), "python", "python.exe");
                AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs args) {
                    string name = new AssemblyName(args.Name).Name;
                    if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms") return null;
                    return Assembly.LoadFrom(Path.Combine(app, name + ".dll"));
                };
                Run(app, python, activate);
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show("无法启动 DotMind。\n\n" + ex.GetBaseException().Message,
                "DotMind", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    // The CLR must not resolve WebView2 until its bundled assemblies are available.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Run(string app, string python, EventWaitHandle activate)
    {
        using (var window = new MainWindow(app, python))
        {
            var registration = ThreadPool.RegisterWaitForSingleObject(activate, delegate {
                if (!window.IsHandleCreated || window.IsDisposed) return;
                try {
                    window.BeginInvoke(new Action(delegate {
                        if (window.WindowState == FormWindowState.Minimized) window.WindowState = FormWindowState.Normal;
                        window.Activate();
                    }));
                } catch (InvalidOperationException) { }
            }, null, Timeout.Infinite, false);
            try { Application.Run(window); }
            finally { registration.Unregister(null); }
        }
    }

    // Each resource name includes its build digest. UI updates reuse the Python installation.
    static string Unpack(string prefix)
    {
        var assembly = Assembly.GetExecutingAssembly();
        string name = assembly.GetManifestResourceNames().Single(n => n.StartsWith(prefix, StringComparison.Ordinal));
        string packages = Path.Combine(Cache, "packages");
        using (var stream = assembly.GetManifestResourceStream(name))
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
        {
            string destination = Path.Combine(packages, name);
            // A disk cleanup can leave only part of the cache. Do not overwrite files in use.
            for (int copy = 1; Directory.Exists(destination); ++copy)
            {
                bool complete = zip.Entries.All(entry => {
                    var file = new FileInfo(Path.Combine(destination, entry.FullName));
                    return file.Exists && file.Length == entry.Length;
                });
                if (complete) return destination;
                destination = Path.Combine(packages, name + "-" + copy);
            }
            string staging = Path.Combine(packages, Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(staging);
            try
            {
                zip.ExtractToDirectory(staging);
                try { Directory.Move(staging, destination); }
                catch (IOException) { if (!Directory.Exists(destination)) throw; }
                return destination;
            }
            finally
            {
                if (Directory.Exists(staging)) Directory.Delete(staging, true);
            }
        }
    }
}
