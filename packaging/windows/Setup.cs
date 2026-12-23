// Installs WholePaper for the current user only. Needs no administrator rights.
// The program files are a zip archive added to the end of this .exe, followed by its length (8 bytes) and "WPSETUP1".
//   /S            install without questions        /D=folder   install somewhere else
//   /uninstall    remove (used by Windows Settings)
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("WholePaper Setup")]
[assembly: AssemblyProduct("WholePaper")]
[assembly: AssemblyVersion("@VERSION@.0")]

static class Setup
{
    const string Program = "WholePaper", Version = "@VERSION@", Mark = "WPSETUP1", List = "installed-files.txt";
    // Smart App Control may block our unsigned WholePaper.exe. It accepts the Python runtime, which its makers have signed.
    const string Arguments = "-I -X utf8 -m wholepaper.app.main";
    const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\WholePaper";
    static readonly string StartEntry = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Program + ".lnk");
    static readonly string Desk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Program + ".lnk");
    static string Default { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", Program); } }

    static string Self { get { return Assembly.GetExecutingAssembly().Location; } }

    [STAThread]
    static int Main(string[] args)
    {
        SetDefaultDllDirectories(0x800);             // load libraries from Windows only, not from the folder this file was downloaded to
        Application.EnableVisualStyles();
        bool first;
        var single = new Mutex(true, @"Local\WholePaperSetup", out first);
        bool quiet = args.Contains("/S", StringComparer.OrdinalIgnoreCase);
        string to = args.Where(a => a.StartsWith("/D=")).Select(a => a.Substring(3)).FirstOrDefault() ?? Installed() ?? Default;
        try
        {
            if (!first) throw new IOException("Another WholePaper setup is running. Finish that one first.");
            // Uninstall.exe is this program without an archive, so a double click on it means the same.
            if (args.Contains("/uninstall") || Path.GetFileName(Self).Equals("Uninstall.exe", StringComparison.OrdinalIgnoreCase))
            {
                string home = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
                bool itself = Path.GetFileName(Self).Equals("Uninstall.exe", StringComparison.OrdinalIgnoreCase);
                if (!itself || !Same(home, Installed()) && !Listed(home, "program") && !Listed(home, "program.old"))
                    throw new IOException("WholePaper is not installed in this folder:\n" + home + "\n\nRemove it in Windows Settings, under Apps.");
                if (!quiet && MessageBox.Show("Remove WholePaper from this computer?\n\nYour EPUBs and PDFs are not touched.", Program,
                        MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return 2;
                Uninstall(home);
                if (!quiet) MessageBox.Show("WholePaper was removed.", Program);
                Leave(home);
                return 0;
            }
            if (quiet) { string trouble = Install(to, true, false, n => { }); Console.Error.Write(trouble); return trouble == "" ? 0 : 3; }
            using (var w = new Window(to)) { Application.Run(w); return w.Done ? 0 : 2; }
        }
        catch (Exception e)
        {
            if (quiet) Console.Error.WriteLine(e.Message); else MessageBox.Show(e.Message, Program, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally { GC.KeepAlive(single); }
    }

    [DllImport("kernel32.dll")]
    static extern bool SetDefaultDllDirectories(uint flags);

    static string Installed()
    {
        using (RegistryKey k = Registry.CurrentUser.OpenSubKey(Key)) return k == null ? null : k.GetValue("InstallLocation") as string;
    }

    // The archive inside this .exe, as a stream of its own.
    static Stream Payload()
    {
        FileStream f = File.OpenRead(Self);
        // A signature, if there is one, comes after the mark, so look for the mark near the end.
        var end = new byte[(int)Math.Min(f.Length, 1 << 16)];
        f.Seek(-end.Length, SeekOrigin.End);
        for (int n, have = 0; have < end.Length && (n = f.Read(end, have, end.Length - have)) > 0; have += n) { }
        int at = System.Text.Encoding.GetEncoding(28591).GetString(end).LastIndexOf(Mark, StringComparison.Ordinal);
        long size = at < 8 ? -1 : BitConverter.ToInt64(end, at - 8), start = f.Length - end.Length + at - 8 - size;
        if (size <= 0 || start <= 0) throw new InvalidDataException("This setup file is incomplete. Download it again.");
        return new Part(f, start, size);
    }

    // Everything that setup owns lies in <folder>\program, and Uninstall.exe beside it. Files of the user in <folder> are never touched.
    // The old version is only renamed until the new one is in place, so a power cut or an error at any point can be put right.
    public static string Install(string folder, bool menu, bool desk, Action<int> progress)
    {
        folder = Path.GetFullPath(folder);
        if (Path.GetPathRoot(folder) == folder) throw new IOException("Choose a folder, not a whole drive.");
        folder = folder.TrimEnd('\\');
        if (folder.Equals(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), Program), StringComparison.OrdinalIgnoreCase))
            throw new IOException("WholePaper saves your EPUBs in that folder. Choose another one for the program:\n" + folder);
        string app = Path.Combine(folder, "program"), old = app + ".old", remover = Path.Combine(folder, "Uninstall.exe"), exe = Path.Combine(app, Program + ".exe");
        // A name with a variable in it, such as %TEMP%, would be read as something else by the shortcut.
        if (Environment.ExpandEnvironmentVariables(folder) != folder) throw new IOException("Choose a folder without % signs in its name:\n" + folder);
        if (Directory.Exists(app) && !Listed(folder, "program") && Directory.EnumerateFileSystemEntries(app).Any()
                || Directory.Exists(old) && !Listed(folder, "program.old") && Directory.EnumerateFileSystemEntries(old).Any() && !Listed(folder, "program")
                || File.Exists(remover) && FileVersionInfo.GetVersionInfo(remover).ProductName != Program)
            throw new IOException("Another program is installed in that folder. Choose a different one:\n" + folder);
        if (Running(folder)) throw new IOException("WholePaper is open. Quit it first, then try again.");

        // Put right what an earlier setup left when it was cut off.
        if (!Directory.Exists(app) && Directory.Exists(old)) MoveFolder(old, app);
        Quietly(() => Retire(old));
        ClearUnpacked(folder);
        if (Directory.Exists(old)) throw new IOException("An older version is still in use. Restart the computer and try again.");

        string fresh = Unused(app + ".new");
        try
        {
            Unpack(fresh, progress);
            if (Directory.Exists(app)) MoveFolder(app, old);
            try { MoveFolder(fresh, app); }
            catch { if (Directory.Exists(old) && !Directory.Exists(app)) MoveFolder(old, app); throw; }
        }
        catch { Quietly(() => Retire(fresh)); throw; }

        // The new version is in place. Nothing below may make setup fail as a whole.
        string trouble = "";
        Action<string, Action> tryTo = (what, act) => { try { act(); } catch (Exception e) { trouble += what + " (" + e.Message.Trim() + ")\n"; } };
        Quietly(() => Retire(old));
        // A copy of this program without the archive removes everything again.
        tryTo("The uninstaller could not be written.", () => WriteRemover(remover));
        tryTo("WholePaper is not listed in Windows Settings.", () => Register(folder, remover, exe));
        if (menu) tryTo("The Start menu entry could not be made.", () => Shortcut(StartEntry, app));
        if (desk) tryTo("The desktop icon could not be made.", () => Shortcut(Desk, app));
        return trouble;
    }

    static void Unpack(string to, Action<int> progress)
    {
        Directory.CreateDirectory(to);
        using (var zip = new ZipArchive(Payload(), ZipArchiveMode.Read))
        {
            // The list comes first and goes straight to the disk, so that a setup that is cut off knows what to clear away.
            ZipArchiveEntry[] files = zip.Entries.Where(e => !e.FullName.EndsWith("/")).ToArray();
            byte[] names = System.Text.Encoding.UTF8.GetBytes(string.Join("\r\n", files.Select(e => e.FullName.Replace('/', '\\'))));
            using (FileStream f = File.Create(Path.Combine(to, List))) { f.Write(names, 0, names.Length); f.Flush(true); }
            long total = files.Sum(e => e.Length) + 1, done = 0;
            foreach (ZipArchiveEntry e in files)
            {
                string path = Path.GetFullPath(Path.Combine(to, e.FullName));
                if (!path.StartsWith(to + "\\", StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("bad path in the archive");
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                e.ExtractToFile(path, true);
                done += e.Length;
                progress((int)(100 * done / total));
            }
        }
    }

    static void WriteRemover(string path)
    {
        using (Stream all = File.OpenRead(Self))
        using (Stream p = Payload())
        using (FileStream f = File.Create(path))
        {
            long left = ((Part)p).Start;
            var block = new byte[1 << 16];
            for (int n; left > 0 && (n = all.Read(block, 0, (int)Math.Min(left, block.Length))) > 0; left -= n) f.Write(block, 0, n);
        }
    }

    static void Register(string folder, string remover, string exe)
    {
        using (RegistryKey k = Registry.CurrentUser.CreateSubKey(Key))
        {
            k.SetValue("DisplayName", Program);
            k.SetValue("DisplayVersion", Version);
            k.SetValue("Publisher", "WholePaper contributors");
            k.SetValue("DisplayIcon", exe);
            k.SetValue("InstallLocation", folder);
            k.SetValue("UninstallString", "\"" + remover + "\" /uninstall");
            k.SetValue("QuietUninstallString", "\"" + remover + "\" /uninstall /S");
            k.SetValue("NoModify", 1);
            k.SetValue("NoRepair", 1);
            k.SetValue("EstimatedSize", (int)(File.ReadAllLines(Path.Combine(folder, "program", List)).Select(n => new FileInfo(Path.Combine(folder, "program", n)))
                .Where(x => x.Exists).Sum(x => x.Length) / 1024));
        }
    }

    static void Uninstall(string folder)
    {
        string app = Path.Combine(folder, "program");
        if (Running(folder)) throw new IOException("WholePaper is open. Quit it first, then try again.");
        bool current = Same(folder, Installed());               // or the entry belongs to a copy in another folder
        if (current) foreach (string s in new[] { StartEntry, Desk }) Quietly(() => { if (File.Exists(s)) File.Delete(s); });
        ClearUnpacked(folder);
        foreach (string d in new[] { app + ".old", app }) Clear(d);
        if (Listed(folder, "program")) throw new IOException("Some files are still in use. Restart the computer and try again.");
        if (current) Registry.CurrentUser.DeleteSubKeyTree(Key, false);
    }

    static bool Same(string a, string b) { return b != null && a.TrimEnd('\\').Equals(b.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase); }

    static bool Listed(string folder, string name) { return File.Exists(Path.Combine(folder, name, List)); }

    // What setups that were cut off had unpacked: "program.new", "program.new 2" and so on.
    static void ClearUnpacked(string folder)
    {
        if (!Directory.Exists(folder)) return;
        foreach (string d in Directory.GetDirectories(folder, "program.new*"))
            if (File.Exists(Path.Combine(d, List)) || !Directory.EnumerateFileSystemEntries(d).Any()) Quietly(() => Retire(d));
    }

    // This program cannot delete itself while it runs, so this is the very last thing it does.
    static void Leave(string folder)
    {
        string system = Environment.SystemDirectory;
        var start = new ProcessStartInfo(Path.Combine(system, "cmd.exe"),
            "/d /v:off /c \"\"" + Path.Combine(system, "ping.exe") + "\" -n 3 127.0.0.1 >nul & del \"%WHOLEPAPER_AT%\\Uninstall.exe\" & rmdir \"%WHOLEPAPER_AT%\"\"")
            { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = system };
        start.EnvironmentVariables["WHOLEPAPER_AT"] = folder;
        Process.Start(start);
    }

    // Clears a folder of ours away. What setup did not put there belongs to the user and is kept under a new name.
    static void Retire(string folder)
    {
        if (!Directory.Exists(folder)) return;
        Clear(folder);
        if (File.Exists(Path.Combine(folder, List))) return;    // a file is in use; the next setup tries again
        if (Directory.Exists(folder)) MoveFolder(folder, Unused(Path.Combine(Path.GetDirectoryName(folder), "your files")));
    }

    static string Unused(string path)
    {
        string at = path;
        for (int k = 2; Directory.Exists(at) || File.Exists(at); k++) at = path + " " + k;
        return at;
    }

    // Deletes only the files that setup put in this folder, and folders that are empty then.
    static void Clear(string folder)
    {
        string list = Path.Combine(folder, List);
        if (File.Exists(list))
        {
            bool left = false;
            foreach (string name in File.ReadAllLines(list).Where(n => n.Trim('\0', ' ').Length > 0))
                try
                {
                    string path = Path.GetFullPath(Path.Combine(folder, name));
                    if (path.StartsWith(folder + "\\", StringComparison.OrdinalIgnoreCase) && File.Exists(path)) Delete(path);
                }
                catch (ArgumentException) { }                   // a line damaged by a power cut
                catch (IOException) { left = true; }
                catch (UnauthorizedAccessException) { left = true; }
            if (left) return;                                   // the list stays until everything on it is gone
            Delete(list);
        }
        RemoveEmpty(folder);
    }

    static void Delete(string file)
    {
        File.SetAttributes(file, FileAttributes.Normal);
        File.Delete(file);
    }

    static void RemoveEmpty(string folder)
    {
        if (!Directory.Exists(folder) || (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) return;        // never through a link
        foreach (string d in Directory.GetDirectories(folder)) RemoveEmpty(d);
        if (!Directory.EnumerateFileSystemEntries(folder).Any()) Directory.Delete(folder);
    }

    // A virus scanner may hold new files for a moment.
    static void MoveFolder(string from, string to)
    {
        for (int k = 0; ; k++)
            try { Directory.Move(from, to); return; }
            catch (IOException) { if (k == 20) throw; Thread.Sleep(500); }
            catch (UnauthorizedAccessException) { if (k == 20) throw; Thread.Sleep(500); }
    }

    static void Quietly(Action act) { try { act(); } catch (Exception) { } }

    static bool Running(string folder)
    {
        string root = folder + "\\";
        foreach (Process p in Process.GetProcesses())
            try { if (p.ProcessName.StartsWith("python") && p.MainModule.FileName.StartsWith(root, StringComparison.OrdinalIgnoreCase)) return true; }
            catch { }              // other users' programs cannot be looked at
        return false;
    }

    static string Python(string app) { return Path.Combine(app, "runtime", "pythonw.exe"); }

    // The scripting object for shortcuts cannot write every name, so this uses the interface below it.
    static void Shortcut(string at, string folder)
    {
        var link = (IShellLinkW)new ShellLink();
        link.SetPath(Python(folder));
        link.SetArguments(Arguments);
        link.SetIconLocation(Path.Combine(folder, Program + ".exe"), 0);
        link.SetWorkingDirectory(folder);
        link.SetDescription("Turn research papers into EPUBs");
        ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(at, true);
    }

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLink { }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
    interface IShellLinkW
    {
        void GetPath(IntPtr file, int size, IntPtr data, uint flags);
        void GetIDList(out IntPtr id);
        void SetIDList(IntPtr id);
        void GetDescription(IntPtr name, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string name);
        void GetWorkingDirectory(IntPtr dir, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string dir);
        void GetArguments(IntPtr args, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string args);
        void GetHotkey(out short key);
        void SetHotkey(short key);
        void GetShowCmd(out int show);
        void SetShowCmd(int show);
        void GetIconLocation(IntPtr path, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
    }

    sealed class Part : Stream
    {
        readonly Stream inner; readonly long start, size; long at;
        public long Start { get { return start; } }
        public Part(Stream s, long start, long size) { inner = s; this.start = start; this.size = size; }
        public override int Read(byte[] b, int o, int n)
        {
            inner.Position = start + at;
            n = inner.Read(b, o, (int)Math.Min(n, Math.Max(0, size - at)));
            at += n;
            return n;
        }
        public override long Seek(long o, SeekOrigin w) { return at = w == SeekOrigin.Begin ? o : w == SeekOrigin.End ? size + o : at + o; }
        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return size; } }
        public override long Position { get { return at; } set { at = value; } }
        public override void Flush() { }
        public override void SetLength(long v) { throw new NotSupportedException(); }
        public override void Write(byte[] b, int o, int n) { throw new NotSupportedException(); }
        protected override void Dispose(bool d) { if (d) inner.Dispose(); base.Dispose(d); }
    }

    sealed class Window : Form
    {
        public bool Done;
        readonly TextBox place = new TextBox { Left = 24, Top = 104, Width = 372 };
        readonly Button pick = new Button { Text = "Change", Left = 404, Top = 102, Width = 92, Height = 28 };
        readonly CheckBox desk = new CheckBox { Text = "Put an icon on the desktop", Left = 24, Top = 140, Width = 400 };
        readonly ProgressBar bar = new ProgressBar { Left = 24, Top = 176, Width = 472, Height = 18, Visible = false };
        readonly Button go = new Button { Text = "Install", Left = 386, Top = 212, Width = 110, Height = 32 };

        public Window(string folder)
        {
            Text = "WholePaper " + Version;
            Font = SystemFonts.MessageBoxFont;
            AutoScaleMode = AutoScaleMode.Font;
            ClientSize = new Size(520, 262);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Quietly(() => Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath));       // not possible on a network drive
            place.Text = folder;
            Controls.Add(new Label { Text = "Install WholePaper", Left = 22, Top = 18, AutoSize = true, Font = new Font(Font.FontFamily, 15) });
            Controls.Add(new Label { Text = "Turns research paper PDFs into EPUBs for your e-reader. Installed for you only.", Left = 24, Top = 54, AutoSize = true });
            Controls.Add(new Label { Text = "Folder", Left = 24, Top = 84, AutoSize = true });
            Controls.AddRange(new Control[] { place, pick, desk, bar, go });
            AcceptButton = go;
            pick.Click += (s, e) =>
            {
                using (var d = new FolderBrowserDialog { Description = "Install WholePaper inside this folder" })
                    if (d.ShowDialog(this) == DialogResult.OK)
                        place.Text = Path.GetFileName(d.SelectedPath).Equals(Program, StringComparison.OrdinalIgnoreCase) ? d.SelectedPath : Path.Combine(d.SelectedPath, Program);
            };
            go.Click += (s, e) =>
            {
                if (!Done) { Begin(); return; }
                string app = Path.Combine(place.Text, "program");
                try { Process.Start(new ProcessStartInfo(Python(app), Arguments) { UseShellExecute = false, WorkingDirectory = app }); }
                catch (Exception x) { MessageBox.Show(this, "Windows did not open WholePaper:\n\n" + x.Message, Program, MessageBoxButtons.OK, MessageBoxIcon.Warning); }
                Close();
            };
            FormClosing += (s, e) => { if (bar.Visible && !Done) e.Cancel = true; };
        }

        void Begin()
        {
            place.Enabled = pick.Enabled = desk.Enabled = go.Enabled = false;
            bar.Visible = true;
            string folder = place.Text; bool icon = desk.Checked;
            new Thread(() =>
            {
                string wrong = null, trouble = "";
                try { trouble = Install(folder, true, icon, n => BeginInvoke((Action)(() => bar.Value = Math.Min(100, n)))); }
                catch (Exception e) { wrong = e.Message; }
                BeginInvoke((Action)(() =>
                {
                    go.Enabled = true;
                    if (wrong == null)
                    {
                        Done = true; bar.Value = 100; go.Text = "Open it";
                        if (trouble != "") MessageBox.Show(this, "WholePaper is installed, but:\n\n" + trouble, Program, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        return;
                    }
                    bar.Visible = false;
                    place.Enabled = pick.Enabled = desk.Enabled = true;
                    MessageBox.Show(this, wrong, Program, MessageBoxButtons.OK, MessageBoxIcon.Error);
                }));
            }) { IsBackground = true }.Start();
        }
    }
}
