// The EarNotes installer, and (built without the parts inside it) its uninstaller.
// Installs for this person only, so no administrator password is needed. Recordings are never touched.
// /update: started by EarNotes itself. It waits for EarNotes to close, installs without questions and opens it again.
// /stay: with /update, when the person closed EarNotes: it is not opened again.
// For testing: /quiet /dir=<folder> /icons=<folder> /nomodels /noregister, and for the uninstaller /remove=<folder>.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("EarNotes Setup")]
[assembly: AssemblyProduct("EarNotes")]

static class Program
{
    public const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\EarNotes";
    public const string Marker = "earnotes-install.txt";
    public static readonly string[] Ours = { "python", "app", "models", "update", "EarNotes.exe", "Uninstall.exe", "setup-log.txt" };

    public static string Option(string[] args, string name)
    {
        foreach (string arg in args)
            if (arg.StartsWith("/" + name + "=", StringComparison.OrdinalIgnoreCase)) return arg.Substring(name.Length + 2).Trim('"');
        return null;
    }

    public static bool Has(string[] args, string name)
    {
        return Array.Exists(args, arg => arg.Equals("/" + name, StringComparison.OrdinalIgnoreCase));
    }

    [STAThread]
    static int Main(string[] args)
    {
        Environment.CurrentDirectory = Path.GetTempPath();  // never stand in a folder that is about to be replaced
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            if (Assembly.GetExecutingAssembly().GetManifestResourceInfo("payload.zip") == null) return Uninstall.Run(args);
            if (!Environment.Is64BitOperatingSystem || Environment.OSVersion.Version.Major < 6)
                throw new Exception("EarNotes needs 64-bit Windows 10 or 11.");
            Installer work = new Installer(args);
            if (Has(args, "quiet"))
            {
                work.Files(delegate { });
                return work.Models == null ? 0 : work.Download(delegate { }) ? 0 : 2;
            }
            Application.Run(new SetupWindow(work, Has(args, "update"), Has(args, "stay")));
            return 0;
        }
        catch (Exception error)
        {
            if (Has(args, "quiet")) { Console.Error.WriteLine(error); return 1; }
            MessageBox.Show(error.Message, "EarNotes", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    public static bool Running(string folder)
    {
        string inside = Path.Combine(folder, "python") + "\\", program = Path.Combine(folder, "EarNotes.exe");
        foreach (string name in new[] { "EarNotes", "pythonw", "python" })  // versions before 1.2 ran as pythonw
            foreach (Process one in Process.GetProcessesByName(name))
                try
                {
                    string file = one.MainModule.FileName;
                    if (file.StartsWith(inside, StringComparison.OrdinalIgnoreCase) || file.Equals(program, StringComparison.OrdinalIgnoreCase)) return true;
                }
                catch (Exception) { }  // someone else's program
        return false;
    }

    public static void Delete(string path)
    {
        for (int attempt = 0; ; attempt++)
            try
            {
                if (Directory.Exists(path)) Directory.Delete(path, true);
                else if (File.Exists(path)) File.Delete(path);
                return;
            }
            catch (Exception)
            {
                if (attempt == 9) throw;
                Thread.Sleep(300);  // a virus scanner may be looking at it
            }
    }

    public static string[] Icons(string folder)
    {
        return folder != null
            ? new[] { Path.Combine(folder, "EarNotes.lnk") }
            : new[] { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "EarNotes.lnk"),
                      Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "EarNotes.lnk") };
    }

    // What this person pinned to the taskbar.
    public static string[] Pins(string icons)
    {
        string folder = icons != null ? Path.Combine(icons, "pins")
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), @"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar");
        return Directory.Exists(folder) ? Directory.GetFiles(folder, "*.lnk") : new string[0];
    }

    public static bool PointsInto(string icon, string folder)
    {
        Type type = Type.GetTypeFromProgID("WScript.Shell");
        object link = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, Activator.CreateInstance(type), new object[] { icon });
        string target = (string)link.GetType().InvokeMember("TargetPath", BindingFlags.GetProperty, null, link, null);
        return target.StartsWith(folder + "\\", StringComparison.OrdinalIgnoreCase);
    }}

class Installer
{
    public readonly string Folder, Models;
    readonly string icons;
    readonly bool register, update;
    Process download;
    public volatile bool Stopped;

    public Installer(string[] args)
    {
        Folder = Path.GetFullPath(Program.Option(args, "dir") ??
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "EarNotes"));
        Models = Program.Has(args, "nomodels") ? null : Path.Combine(Folder, "models");
        icons = Program.Option(args, "icons");
        register = !Program.Has(args, "noregister");
        update = Program.Has(args, "update");
    }

    public void Files(Action<int> percent)
    {
        bool again = File.Exists(Path.Combine(Folder, Program.Marker));
        if (!again && Directory.Exists(Folder) && Directory.GetFileSystemEntries(Folder).Length > 0)
            throw new Exception("The folder " + Folder + " already has other files in it.");
        for (int wait = 0; update && wait < 120 && Program.Running(Folder); wait++) Thread.Sleep(500);  // it is closing
        if (Program.Running(Folder)) throw new Exception("EarNotes is open. Close it, then try again.");
        long free = new DriveInfo(Path.GetPathRoot(Folder)).AvailableFreeSpace;
        if (free < (again ? 1L : 3L) << 30)
            throw new Exception("EarNotes needs " + (again ? 1 : 3) + " GB of free space. This laptop has " + (free / 1e9).ToString("0.0") + " GB free.");
        Directory.CreateDirectory(Folder);
        Hide(false);
        File.WriteAllText(Path.Combine(Folder, Program.Marker), "EarNotes was installed here. Its uninstaller needs this file.");
        string fresh = Path.Combine(Folder, "models", "new-version");  // inside one of our own folders, so it is always cleaned up
        Program.Delete(fresh);
        Directory.CreateDirectory(fresh);
        using (Stream parts = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (ZipArchive zip = new ZipArchive(parts, ZipArchiveMode.Read))
        {
            int done = 0;
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string target = Path.Combine(fresh, entry.FullName.Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                entry.ExtractToFile(target, true);
                percent(++done * 100 / zip.Entries.Count);
            }
        }
        // Only when everything is unpacked does it take the place of an older version, which comes back if anything goes wrong.
        if (Program.Running(Folder)) throw new Exception("EarNotes was opened again. Close it, then try again.");
        string old = Path.Combine(Folder, "models", "old-version");
        Program.Delete(old);
        Directory.CreateDirectory(old);
        string[] parts_ = { "python", "app", "EarNotes.exe", "Uninstall.exe" };
        List<string> aside = new List<string>(), placed = new List<string>();
        try
        {
            foreach (string name in parts_)
                if (Exists(Path.Combine(Folder, name))) { Move(Path.Combine(Folder, name), Path.Combine(old, name)); aside.Add(name); }
            foreach (string name in parts_) { Move(Path.Combine(fresh, name), Path.Combine(Folder, name)); placed.Add(name); }
        }
        catch (Exception)
        {
            foreach (string name in placed) Program.Delete(Path.Combine(Folder, name));
            foreach (string name in aside) Move(Path.Combine(old, name), Path.Combine(Folder, name));
            throw;
        }
        try { Program.Delete(old); } catch (Exception) { }  // the next update tries again
        Program.Delete(fresh);
        foreach (string icon in Program.Icons(icons))
            if (!update || File.Exists(icon)) Shortcut(icon);  // an update does not bring back an icon that was thrown away
        foreach (string pin in Program.Pins(icons))
            if (Program.PointsInto(pin, Folder)) Shortcut(pin);  // pinned from a version before 1.2, which ran as Python
        if (register) Register();
        Hide(true);
        SHChangeNotify(0x08000000, 0, IntPtr.Zero, IntPtr.Zero);  // so Windows draws the new icons now
    }

    [System.Runtime.InteropServices.DllImport("shell32")] static extern void SHChangeNotify(int what, uint how, IntPtr one, IntPtr two);

    // Someone who opens the folder sees EarNotes and its uninstaller, not the parts inside.
    void Hide(bool hidden)
    {
        foreach (string name in new[] { "python", "app", "models", Program.Marker, "setup-log.txt" })
            try
            {
                string path = Path.Combine(Folder, name);
                if (!Exists(path)) continue;
                FileAttributes now = File.GetAttributes(path);
                File.SetAttributes(path, hidden ? now | FileAttributes.Hidden : now & ~FileAttributes.Hidden);
            }
            catch (Exception) { if (!hidden) throw; }  // only the looks
    }

    static bool Exists(string path) { return File.Exists(path) || Directory.Exists(path); }

    static void Move(string from, string to)
    {
        for (int attempt = 0; ; attempt++)
            try { if (Directory.Exists(from)) Directory.Move(from, to); else File.Move(from, to); return; }
            catch (Exception) { if (attempt == 19) throw; Thread.Sleep(300); }  // a virus scanner may be looking at it
    }

    string Python(string name) { return Path.Combine(Folder, "python", name); }

    void Shortcut(string path)
    {
        Type type = Type.GetTypeFromProgID("WScript.Shell");
        object shell = Activator.CreateInstance(type);
        object link = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
        Action<string, object> set = (name, value) => link.GetType().InvokeMember(name, BindingFlags.SetProperty, null, link, new[] { value });
        set("TargetPath", Path.Combine(Folder, "EarNotes.exe"));
        set("Arguments", "");
        set("WorkingDirectory", Folder);
        set("IconLocation", Path.Combine(Folder, "EarNotes.exe") + ",0");
        set("Description", "Writes down what you listen to");
        link.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, link, null);
    }

    void Register()
    {
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(Program.Key))
        {
            key.SetValue("DisplayName", "EarNotes");
            key.SetValue("DisplayVersion", Assembly.GetExecutingAssembly().GetName().Version.ToString(3));
            key.SetValue("Publisher", "EarNotes");
            key.SetValue("DisplayIcon", Path.Combine(Folder, "EarNotes.exe"));
            key.SetValue("InstallLocation", Folder);
            key.SetValue("UninstallString", "\"" + Path.Combine(Folder, "Uninstall.exe") + "\"");
            key.SetValue("EstimatedSize", 2200000, RegistryValueKind.DWord);
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
    }

    public bool Download(Action<long> megabytes)
    {
        ProcessStartInfo start = new ProcessStartInfo(Python("python.exe"), "-s -E \"" + Path.Combine(Folder, "app", "get_models.py") + "\"");
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardError = start.RedirectStandardOutput = true;
        start.EnvironmentVariables["HF_HOME"] = Models;
        start.EnvironmentVariables["HF_HUB_DISABLE_XET"] = "1";
        start.EnvironmentVariables["HF_HUB_DISABLE_TELEMETRY"] = "1";
        start.EnvironmentVariables["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1";
        start.EnvironmentVariables["HF_HUB_DISABLE_PROGRESS_BARS"] = "1";
        Hide(false);  // Windows does not write over a hidden file
        try { return Fetch(start, megabytes); }
        finally { Hide(true); }
    }

    bool Fetch(ProcessStartInfo start, Action<long> megabytes)
    {
        using (StreamWriter log = new StreamWriter(Path.Combine(Folder, "setup-log.txt")))
        {
            DataReceivedEventHandler write = (sender, line) => { if (line.Data != null) lock (start) try { log.WriteLine(line.Data); } catch (ObjectDisposedException) { } };
            download = Process.Start(start);
            download.OutputDataReceived += write;
            download.ErrorDataReceived += write;
            download.BeginOutputReadLine();
            download.BeginErrorReadLine();
            if (Stopped) Stop();
            while (!download.WaitForExit(500)) megabytes(Size(Models) >> 20);
            download.WaitForExit();
            return download.ExitCode == 0;
        }
    }

    public void Stop()
    {
        Stopped = true;
        try { if (download != null) download.Kill(); } catch (Exception) { }  // already finished
    }

    static long Size(string folder)
    {
        long total = 0;
        try
        {
            foreach (string file in Directory.GetFiles(folder, "*", SearchOption.AllDirectories))
                using (FileStream one = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) total += one.Length;
        }
        catch (Exception) { }  // a file was just moved: the next look counts it
        return total;
    }

    public Process Open()
    {
        ProcessStartInfo start = new ProcessStartInfo(Path.Combine(Folder, "EarNotes.exe"));
        start.WorkingDirectory = Folder;
        start.UseShellExecute = false;
        return Process.Start(start);
    }
}

class SetupWindow : Form
{
    const int Total = 1627;  // megabytes of models
    readonly Installer work;
    readonly Label title = new Label(), words = new Label();
    readonly ProgressBar bar = new ProgressBar();
    readonly Button go = new Button();
    readonly bool update, stay;
    bool busy, filesDone;

    public SetupWindow(Installer work, bool update, bool stay)
    {
        this.work = work;
        this.update = update;
        this.stay = stay;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(500, 270);
        Font = new Font("Segoe UI", 10);
        Text = "EarNotes Setup";
        BackColor = Color.FromArgb(12, 5, 20);
        ForeColor = Color.FromArgb(246, 242, 250);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        title.SetBounds(30, 24, 440, 46);
        title.Font = new Font("Segoe UI Light", 22);
        words.SetBounds(32, 78, 436, 96);
        bar.SetBounds(32, 180, 436, 8);
        bar.Visible = false;
        go.SetBounds(298, 208, 170, 40);
        go.FlatStyle = FlatStyle.Flat;
        go.FlatAppearance.BorderSize = 0;
        go.BackColor = Color.White;
        go.ForeColor = Color.FromArgb(20, 8, 31);
        go.Font = new Font("Segoe UI Semibold", 10);
        go.Click += delegate { Start(); };
        Controls.AddRange(new Control[] { title, words, bar, go });
        AcceptButton = go;
        Say("Install EarNotes", "EarNotes writes down what you listen to on this laptop.\n\nIt needs the internet once, to download about 1.6 GB. "
            + "After that your recordings and notes stay on this laptop. EarNotes opens by itself when it is ready.", "Install");
        FormClosing += Closed_;
        if (update) Shown += delegate { Start(); };
    }

    void Say(string heading, string text, string button)
    {
        title.Text = heading;
        words.Text = text;
        go.Visible = button != null;
        if (button != null) { go.Text = button; go.Focus(); }
    }

    void Show_(Action what)
    {
        try { if (!IsDisposed) BeginInvoke(what); } catch (InvalidOperationException) { }  // the window was closed
    }

    void Start()
    {
        busy = true;
        bar.Visible = true;
        Say(update ? "Updating" : "Installing", update ? "Putting the new version in place. Your recordings and notes stay as they are."
                + (stay ? "\n\nThis window closes by itself. After that you can open EarNotes again." : "")
            : "Unpacking EarNotes…", null);
        Thread thread = new Thread(Work);
        thread.IsBackground = true;
        thread.Start();
    }

    void Work()
    {
        try
        {
            if (!filesDone)
            {
                int last = -1;
                work.Files(percent => { if (percent != last) { last = percent; Show_(delegate { bar.Value = percent / 10; }); } });
                filesDone = true;
            }
            if (!update) Show_(delegate { words.Text = "Connecting…"; });
            bool all = work.Models == null || work.Download(have => Show_(delegate
            {
                have = Math.Min(have, Total);
                bar.Value = 10 + (int)(have * 90 / Total);
                words.Text = "Downloading the speech and summary models: " + have.ToString("N0") + " of " + Total.ToString("N0")
                    + " MB.\n\nThis can take a while. You can use the laptop meanwhile, but keep it switched on.";
            }));
            if (work.Stopped) return;
            Show_(delegate
            {
                busy = false;
                if (all) { bar.Value = 100; if (stay) Close(); else Open(); }
                else Say("The download stopped", "Check the internet connection, then press Try again. It carries on where it stopped.", "Try again");
            });
        }
        catch (Exception error)
        {
            Show_(delegate { busy = false; bar.Visible = false; Say("Not installed yet", error.Message, "Try again"); });
        }
    }

    // Windows checks new files the first time they run, which can take half a minute. Stay visible until the app is there.
    void Open()
    {
        Say("Opening EarNotes", "The first time can take up to a minute.", null);
        Process app = work.Open();
        Thread wait = new Thread(delegate()
        {
            for (int i = 0; i < 360; i++)
            {
                app.Refresh();
                if (app.HasExited || app.MainWindowHandle != IntPtr.Zero) break;
                Thread.Sleep(250);
            }
            Show_(Close);
        });
        wait.IsBackground = true;
        wait.Start();
    }

    void Closed_(object sender, FormClosingEventArgs e)
    {
        if (!busy) return;
        if (!filesDone) { e.Cancel = true; return; }  // a few seconds: let it finish
        if (e.CloseReason == CloseReason.UserClosing && MessageBox.Show(this, "Stop the download? Open this setup again later and it carries on where it stopped.",
            "EarNotes Setup", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) { e.Cancel = busy; return; }
        work.Stop();
    }
}

static class Uninstall
{
    public static int Run(string[] args)
    {
        bool quiet = Program.Has(args, "quiet");
        string folder = Program.Option(args, "remove"), here = Path.GetDirectoryName(Application.ExecutablePath);
        if (folder == null)
        {
            if (!File.Exists(Path.Combine(here, Program.Marker))) throw new Exception("EarNotes is not installed in this folder.");
            if (!quiet && MessageBox.Show("Remove EarNotes from this laptop?\n\nYour recordings and notes are kept, in the EarNotes folder of your user folder.",
                "EarNotes", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return 0;
            // A program cannot delete itself, so a copy in the temporary folder does the work.
            string copy = Path.Combine(Path.GetTempPath(), "EarNotes-Uninstall-" + Guid.NewGuid().ToString("N") + ".exe");
            File.Copy(Application.ExecutablePath, copy);
            ProcessStartInfo next = new ProcessStartInfo(copy, "/remove=\"" + here + "\" " + string.Join(" ", Array.ConvertAll(args, arg => "\"" + arg + "\"")));
            next.UseShellExecute = false;
            next.WorkingDirectory = Path.GetTempPath();
            Process.Start(next);
            return 0;
        }
        if (!File.Exists(Path.Combine(folder, Program.Marker))) throw new Exception("EarNotes is not installed in this folder.");
        while (Program.Running(folder))
        {
            if (quiet) throw new Exception("EarNotes is open.");
            if (MessageBox.Show("EarNotes is open. Close it, then press Retry.", "EarNotes", MessageBoxButtons.RetryCancel) != DialogResult.Retry) return 0;
        }
        foreach (string icon in Program.Icons(Program.Option(args, "icons")))
            if (File.Exists(icon) && Program.PointsInto(icon, folder)) Program.Delete(icon);
        foreach (string name in Program.Ours) Program.Delete(Path.Combine(folder, name));  // only what setup put there
        Program.Delete(Path.Combine(folder, Program.Marker));
        if (Directory.GetFileSystemEntries(folder).Length == 0) Directory.Delete(folder);
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(Program.Key))
            if (key != null && folder.Equals(key.GetValue("InstallLocation") as string, StringComparison.OrdinalIgnoreCase))
                Registry.CurrentUser.DeleteSubKeyTree(Program.Key, false);
        if (!quiet) MessageBox.Show("EarNotes was removed. Your recordings and notes are still there.", "EarNotes");
        return 0;
    }

}
