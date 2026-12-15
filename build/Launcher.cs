// Copyright (c) 2026 Num58
// SPDX-License-Identifier: MIT
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("AI兵器谱")]
[assembly: AssemblyDescription("个人 AI 工具库")]
[assembly: AssemblyProduct("AI兵器谱")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

internal static class Launcher
{
    [STAThread]
    private static int Main(string[] args)
    {
        string extracted = null;
        try
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string data = Path.Combine(baseDir, "data");
            if (args.Length == 2 && args[0] == "--data-dir")
                data = Path.GetFullPath(args[1]);
            else if (args.Length != 0)
                throw new ArgumentException("用法：AI兵器谱.exe [--data-dir 目录]");

            string temp = Path.GetFullPath(Path.GetTempPath());
            extracted = Path.Combine(temp, "AIArsenal-" + Process.GetCurrentProcess().Id + "-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(extracted);
            using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("AIArsenal.Runtime"))
            using (var zip = new ZipArchive(payload, ZipArchiveMode.Read))
                zip.ExtractToDirectory(extracted);

            int trailingSlashes = data.Length - data.TrimEnd('\\').Length;
            var start = new ProcessStartInfo(Path.Combine(extracted, "pythonw.exe"),
                "-E -s -B \"Desktop.pyw\" --data-dir \"" + data + new string('\\', trailingSlashes) + "\"");
            start.WorkingDirectory = extracted;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            using (Process app = Process.Start(start))
            {
                app.WaitForExit();
                return app.ExitCode;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "无法启动 AI兵器谱", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally
        {
            if (extracted != null)
            {
                try { Directory.Delete(extracted, true); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }
    }
}
