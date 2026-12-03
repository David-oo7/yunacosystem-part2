// Yuna - bot + kampanionni bir vaqtda ishga tushiradigan kichik launcher.
// Windows'ning o'zida (.NET Framework) keladigan csc.exe bilan kompilyatsiya
// qilinadi, shuning uchun qo'shimcha paket (PyInstaller va h.k.) kerak emas.
//
// Kompilyatsiya (loyiha ildizidan):
//   C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe `
//     /nologo /target:winexe `
//     /reference:System.Management.dll /reference:System.Windows.Forms.dll `
//     /out:Yuna_Start.exe scripts\launcher.cs
//
// Ishga tushirish: Yuna_Start.exe ni ikki marta bosish kifoya.
using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    private static void Main()
    {
        string exePath = System.Reflection.Assembly.GetExecutingAssembly().Location;
        string root = Path.GetDirectoryName(exePath);
        string loopPs1 = Path.Combine(root, "scripts", "autostart_loop.ps1");
        string companion = Path.Combine(root, "companion_desktop", "companion.py");

        if (!File.Exists(loopPs1) || !File.Exists(companion))
        {
            MessageBox.Show(
                "Loyiha fayllari topilmadi:\n\n" + loopPs1 + "\n" + companion +
                "\n\nBu .exe loyiha ildizida turgan bo'lishi kerak.",
                "Yuna launcher", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }

        // 1) Guard sikli (main.py + mutex + tarmoq kutish) - yashirin PowerShell.
        bool loopAlready = ProcessCmdlineContains(
            new[] { "powershell.exe" }, "autostart_loop.ps1");
        // Muvaffaqiyat jim ketadi - foydalanuvchi bot/kampanion oynalarini
        // o'zi ko'radi. Faqat xatoda MessageBox chiqamiz.
        if (!loopAlready && !StartHidden("powershell.exe",
                "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" +
                loopPs1 + "\"", root))
        {
            MessageBox.Show("Sikl (bot) ishga tushmadi: powershell.exe topilmadi.",
                "Yuna", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        // 2) Kampanion (GUI) - agar allaqachon ochiq bo'lmasa.
        bool compAlready = ProcessCmdlineContains(
            new[] { "pythonw.exe", "python.exe" }, "companion_desktop");
        if (!compAlready)
        {
            if (!StartHidden("pythonw.exe", "\"" + companion + "\"", root) &&
                !StartHidden("python.exe", "\"" + companion + "\"", root))
            {
                MessageBox.Show(
                    "Kampanion ishga tushmadi. Python o'rnatilganmi?\n" +
                    "(requirements-desktop.txt bo'yicha PySide6 kerak.)",
                    "Yuna", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
        }
    }

    private static bool StartHidden(string fileName, string arguments, string workDir)
    {
        try
        {
            var psi = new ProcessStartInfo(fileName, arguments)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
                WorkingDirectory = workDir
            };
            Process.Start(psi);
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static bool ProcessCmdlineContains(string[] names, string needle)
    {
        try
        {
            foreach (string n in names)
            {
                using (var searcher = new ManagementObjectSearcher(
                    "SELECT CommandLine FROM Win32_Process WHERE Name='" + n + "'"))
                using (var col = searcher.Get())
                {
                    foreach (ManagementObject mo in col)
                    {
                        object v = mo["CommandLine"];
                        string cl = v == null ? "" : v.ToString();
                        if (cl.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0)
                            return true;
                    }
                }
            }
        }
        catch
        {
            // WMI ishlamasa, dublikat chiqib qolsa ham foydalanuvchi
            // bittasini yopib qo'yadi - xavfli emas.
        }
        return false;
    }
}
