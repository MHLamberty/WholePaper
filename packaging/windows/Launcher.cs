// Starts WholePaper with the Python runtime beside it. Built twice: once for the window, once for the command line.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;

[assembly: AssemblyTitle("WholePaper")]
[assembly: AssemblyProduct("WholePaper")]
[assembly: AssemblyVersion("@VERSION@.0")]

static class Launcher
{
    // Quotes one argument the way Windows programs read it back.
    static string Quote(string a)
    {
        var s = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in a)
        {
            if (c == '\\') { slashes++; continue; }
            s.Append('\\', c == '"' ? 2 * slashes + 1 : slashes);
            slashes = 0;
            s.Append(c);
        }
        return s.Append('\\', 2 * slashes).Append('"').ToString();
    }

    [STAThread]
    static int Main(string[] args)
    {
        string home = AppDomain.CurrentDomain.BaseDirectory;
        var command = new StringBuilder();
#if WINDOW
        string python = Path.Combine(home, "runtime", "pythonw.exe");
        command.Append("-I -X utf8 -m wholepaper.app.main");
#else
        string python = Path.Combine(home, "runtime", "python.exe");
        command.Append("-I -X utf8 -m wholepaper.cli");
#endif
        foreach (string a in args) command.Append(' ').Append(Quote(a));
        try
        {
            using (Process p = Process.Start(new ProcessStartInfo(python, command.ToString()) { UseShellExecute = false }))
            {
#if WINDOW
                return 0;
#else
                p.WaitForExit();
                return p.ExitCode;
#endif
            }
        }
        catch (Exception e)
        {
            string text = "WholePaper could not start. Installing it again may help.\n\n" + e.Message;
#if WINDOW
            System.Windows.Forms.MessageBox.Show(text, "WholePaper");
#else
            Console.Error.WriteLine(text);
#endif
            return 1;
        }
    }
}
