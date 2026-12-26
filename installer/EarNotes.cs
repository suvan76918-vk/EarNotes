// EarNotes.exe: the program people open, pin and see in Task Manager. It runs the app inside itself, with the Python that was
// installed beside it, so Windows shows EarNotes and its logo everywhere instead of Python.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

[assembly: AssemblyTitle("EarNotes")]
[assembly: AssemblyProduct("EarNotes")]
[assembly: AssemblyDescription("Writes down what you listen to")]

static class EarNotes
{
    const string Python = "python313.dll";

    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr AddDllDirectory(string folder);
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryEx(string file, IntPtr none, uint how);
    [DllImport(Python, CallingConvention = CallingConvention.Cdecl)] static extern void Py_SetPythonHome(IntPtr folder);
    [DllImport(Python, CallingConvention = CallingConvention.Cdecl)] static extern int Py_Main(int count, IntPtr[] words);

    [STAThread]
    static int Main()
    {
        try
        {
            string here = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location), python = Path.Combine(here, "python");
            string app = Path.Combine(here, "app", "launch.pyw");
            if (!File.Exists(Path.Combine(python, Python)) || !File.Exists(app))
                throw new Exception("Some of EarNotes' files are missing. Run EarNotes-Setup.exe again. Your recordings are safe.");
            // Windows looks for shared files beside the program, but ours are in the python folder.
            AddDllDirectory(python);
            foreach (string file in Directory.GetFiles(python, "*.dll"))
                if (LoadLibraryEx(file, IntPtr.Zero, 0x1100) == IntPtr.Zero)  // its own folder first, then the usual places
                    throw new Exception(Path.GetFileName(file) + " could not be opened. Run EarNotes-Setup.exe again. Your recordings are safe.");
            Environment.CurrentDirectory = Path.Combine(here, "app");
            Py_SetPythonHome(Marshal.StringToHGlobalUni(python));  // Python keeps using this, so it is never freed
            string[] words = { "EarNotes", "-s", "-E", app };
            IntPtr[] kept = new IntPtr[words.Length + 1];
            for (int i = 0; i < words.Length; i++) kept[i] = Marshal.StringToHGlobalUni(words[i]);
            return Py_Main(words.Length, kept);
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "EarNotes", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
