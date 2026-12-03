// Yuna - bot + kampanionni bir vaqtda to'xtatadigan dastur.
// Windows'ning o'zida (.NET Framework) keladigan csc.exe bilan kompilyatsiya
// qilinadi, shuning uchun qo'shimcha paket (PyInstaller va h.k.) kerak emas.
//
// NEGA ESKI VERSIYA "ISHLAMASDI":
// Bot SYSTEM akkauntidagi (AI_Bot_Agent_Startup) va yuqori imtiyozli
// (AI_Bot_Agent_Autostart) jarayonlar sifatida ishlaydi. Oddiy (elevated
// bo'lmagan) dastur WMI orqali ularda CommandLine'ni KO'RA OLMAINI (null
// qaytadi) - ya'ni "men hech kimni ko'rmayapman, demak hammasi to'xtagan"
// deb xabar berardi. Kill() ham "Access is denied" bilan chalinib qolardi.
//
// SHUNING UCHUN:
//   1) Admin bo'lmasa - o'zini UAC orqali qayta ko'taradi (runas).
//   2) SeDebugPrivilege'ni yoqadi (SYSTEM jarayonlarini o'ldirish uchun).
//   3) Avval rejalashtirilgan vazifalarni schtasks /End bilan to'xtatadi
//      (eng ishonchli yo'l - Task Scheduler o'z daraxtini o'zi yopadi).
//   4) Kill ishlamasa taskkill /F /T ga chiqadi.
//   5) Oxirida qayta tekshirib, CHIN holatni ko'rsatadi (yashirmaydi).
//
// Muhim tartib: AVVAL avto-start qo'riq sikli - aks holda u 10 soniyadan
// keyin botni qayta ko'tarib yuboradi. So'ng bot (main.py) va kampanion.
//
// Kompilyatsiya (loyiha ildizidan):
//   C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe `
//     /nologo /target:winexe `
//     /win32icon:resources\aelira.ico `
//     /reference:System.Management.dll /reference:System.Windows.Forms.dll `
//     /out:Yuna_Stop.exe scripts\stopper.cs
//
// Ishga tushirish: Yuna_Stop.exe ni ikki marta bosish kifoya (UAC so'raydi).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Management;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Threading;
using System.Windows.Forms;

internal static class Stopper
{
    private const string TaskBot = "AI_Bot_Agent_Startup";
    private const string TaskAll = "AI_Bot_Agent_Autostart";

    [STAThread]
    private static void Main()
    {
        string elevationNote = "";

        // 1) Admin bo'lmasa - butun dunyo (SYSTEM jarayonlari) ko'rinmaydi va
        //    o'ldirib bo'lmaydi. Shuning uchun avval o'zimizni ko'taramiz.
        if (!IsAdmin())
        {
            if (RelaunchElevated())
                return;                     // endi yuqori imtiyozda davom etadi
            elevationNote =
                "Diqqat: UAC rad etildi. SYSTEM/elevated jarayonlarni ko'rib, " +
                "o'ldira olmadim - ular ishlayabadi." + Environment.NewLine + Environment.NewLine;
        }

        // 2. Versiyada SYSTEM jarayonlarini Kill() qila olish uchun kerak.
        EnableDebugPrivilege();

        // 3) Rejalashtirilgan vazifalarni to'xtatamiz (daraxt bilan birga).
        //    Buni sikl/bot Kill'idan oldin qilamiz - vazifalar qayta ko'tarmasin.
        List<string> ended = new List<string>();
        foreach (string task in new string[] { TaskBot, TaskAll })
            if (EndTask(task)) ended.Add(task);

        // 4) Jarayonlarni topib, to'g'ri tartibda o'ldiramiz.
        List<int> loops = new List<int>();
        List<int> bots = new List<int>();
        List<int> comps = new List<int>();
        string queryError = "";

        try
        {
            ScanProcesses(loops, bots, comps);
        }
        catch (Exception e)
        {
            queryError = "WMI so'rovi ishlamadi: " + e.Message;
        }

        List<int> notKilled = new List<int>();
        // Avval qo'riq sikl, so'ng bot, oxirida kampanion.
        KillAll(loops, notKilled);
        KillAll(bots, notKilled);
        KillAll(comps, notKilled);

        // 5) Haqiqatan o'ldirilganini tekshiramiz (bir zum kutib, qayta suraymiz).
        Thread.Sleep(700);
        List<int> retryLoops = new List<int>();
        List<int> retryBots = new List<int>();
        List<int> retryComps = new List<int>();
        try
        {
            ScanProcesses(retryLoops, retryBots, retryComps);
        }
        catch
        {
            // tekshiruvda xato bo'lsa - oldingi natijani saqlab qolamiz
        }
        List<int> survivors = MergeDistinct(retryLoops, retryBots, retryComps);
        int loopLeft = retryLoops.Count, botLeft = retryBots.Count, compLeft = retryComps.Count;
        if (survivors.Count == 0 && notKilled.Count > 0)
        {
            // Kill() xato qaytargan, lekin jarayon endi yo'q (masalan, o'zi
            // chiqib ketgan) - hisob qayta-survey asosida to'g'ri bo'ladi.
            notKilled.Clear();
        }

        ShowResult(elevationNote, queryError, ended, loops.Count, bots.Count, comps.Count,
                   survivors, loopLeft, botLeft, compLeft);
    }

    // ------------------------------- natija ---------------------------------

    private static void ShowResult(string elevationNote, string queryError,
                                   List<string> ended, int loops, int bots, int comps,
                                   List<int> survivors,
                                   int loopLeft, int botLeft, int compLeft)
    {
        int killed = (loops - loopLeft) + (bots - botLeft) + (comps - compLeft);
        string text = elevationNote;
        if (!string.IsNullOrEmpty(queryError))
            text += queryError + Environment.NewLine + Environment.NewLine;

        if (ended.Count > 0)
            text += "Rejalashtirilgan vazifalar to'xtatildi: " + string.Join(", ", ended.ToArray()) +
                    Environment.NewLine;

        if (loops == 0 && bots == 0 && comps == 0 && survivors.Count == 0)
        {
            text += Environment.NewLine +
                "Ishlab turgan bot, kampanion yoki qo'riq sikl topilmadi - " +
                "hammasi allaqachon to'xtatilgan.";
            MessageBox.Show(text, "Yuna to'xtatish", MessageBoxButtons.OK,
                            MessageBoxIcon.Information);
            return;
        }

        text += string.Format(
            "{0}• Qo'riq sikl: {1} ta o'ldirildi, {2} ta qoldi{3}" +
            "• Bot (main.py): {4} ta o'ldirildi, {5} ta qoldi{6}" +
            "• Kampanion: {7} ta o'ldirildi, {8} ta qoldi{9}",
            Environment.NewLine,
            loops - loopLeft, loopLeft, Environment.NewLine,
            bots - botLeft, botLeft, Environment.NewLine,
            comps - compLeft, compLeft, Environment.NewLine);

        if (survivors.Count > 0)
        {
            text += Environment.NewLine + "TO'XTATIB BO'LMAGAN PID: " +
                    string.Join(", ", survivors.ToArray()) + Environment.NewLine +
                    "Sabab: ular SYSTEM akkauntida va bizning imtiyozimiz yetmadi." +
                    Environment.NewLine +
                    "Yechim: administrator PowerShell'da: schtasks /End /TN " + TaskBot;
            MessageBox.Show(text, "Yuna to'xtatish - qisman", MessageBoxButtons.OK,
                            MessageBoxIcon.Warning);
        }
        else
        {
            text += Environment.NewLine + "Hammasi to'xtatildi (" + killed + " ta jarayon).";
            MessageBox.Show(text, "Yuna to'xtatish", MessageBoxButtons.OK,
                            MessageBoxIcon.Information);
        }
    }

    // --------------------------- jarayonlarni topish ------------------------

    private static void ScanProcesses(List<int> loops, List<int> bots, List<int> comps)
    {
        using (var searcher = new ManagementObjectSearcher(
            "SELECT ProcessId, Name, CommandLine FROM Win32_Process"))
        using (var col = searcher.Get())
        {
            foreach (ManagementObject mo in col)
            {
                string name = Str(mo["Name"]);
                string cl = Str(mo["CommandLine"]);
                int pid = Int(mo["ProcessId"]);
                if (pid <= 0 || string.IsNullOrEmpty(name))
                    continue;

                bool isLoop =
                    (name.Equals("powershell.exe", StringComparison.OrdinalIgnoreCase)
                        && Contains(cl, "autostart_loop.ps1")) ||
                    (name.Equals("cmd.exe", StringComparison.OrdinalIgnoreCase)
                        && Contains(cl, "autostart_all.bat"));
                bool isPy = name.Equals("python.exe", StringComparison.OrdinalIgnoreCase)
                    || name.Equals("pythonw.exe", StringComparison.OrdinalIgnoreCase);
                bool isBot = isPy && Contains(cl, "main.py");
                bool isComp = isPy && Contains(cl, "companion_desktop");

                if (isLoop) loops.Add(pid);
                else if (isBot) bots.Add(pid);
                else if (isComp) comps.Add(pid);
            }
        }
    }

    private static int KillAll(List<int> pids, List<int> failed)
    {
        int done = 0;
        foreach (int pid in pids)
        {
            if (Kill(pid)) done++;
            else failed.Add(pid);
        }
        return done;
    }

    private static List<int> MergeDistinct(List<int> a, List<int> b, List<int> c)
    {
        List<int> all = new List<int>();
        all.AddRange(a);
        all.AddRange(b);
        all.AddRange(c);
        all.Sort();
        List<int> unique = new List<int>();
        for (int i = 0; i < all.Count; i++)
            if (i == 0 || all[i] != all[i - 1]) unique.Add(all[i]);
        return unique;
    }

    /// Kill() ishlamasa taskkill /F /T ga chiqamiz (u o'zi SeDebugPrivilege
    /// bilan ishlaydi va daraxtni ham yopadi).
    private static bool Kill(int pid)
    {
        try
        {
            Process.GetProcessById(pid).Kill();
            return true;
        }
        catch
        {
            // e'tibor bermaymiz - pastda taskkill bilan urinamiz
        }
        try
        {
            var psi = new ProcessStartInfo("taskkill.exe", "/F /T /PID " + pid)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using (var p = Process.Start(psi))
            {
                if (p == null) return false;
                p.WaitForExit(4000);
                return p.HasExited && p.ExitCode == 0;
            }
        }
        catch
        {
            return false;
        }
    }

    // ----------------------- rejalashtirilgan vazifalar ---------------------

    private static bool EndTask(string taskName)
    {
        try
        {
            var psi = new ProcessStartInfo("schtasks.exe", "/End /TN " + taskName)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using (var p = Process.Start(psi))
            {
                if (p == null) return false;
                p.WaitForExit(5000);
                return p.HasExited && p.ExitCode == 0;
            }
        }
        catch
        {
            return false;
        }
    }

    // ---------------------------- imtiyozlar --------------------------------

    private static bool IsAdmin()
    {
        try
        {
            using (WindowsIdentity id = WindowsIdentity.GetCurrent())
            {
                WindowsPrincipal principal = new WindowsPrincipal(id);
                return principal.IsInRole(WindowsBuiltInRole.Administrator);
            }
        }
        catch
        {
            return false;
        }
    }

    private static bool RelaunchElevated()
    {
        try
        {
            var psi = new ProcessStartInfo(Application.ExecutablePath)
            {
                UseShellExecute = true,
                Verb = "runas",
                WindowStyle = ProcessWindowStyle.Hidden
            };
            Process.Start(psi);
            return true;
        }
        catch
        {
            // foydalanuvchi UAC'ni rad etdi yoki bo'sha kelmadi
            return false;
        }
    }

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool OpenProcessToken(IntPtr processHandle, uint access,
                                               out IntPtr tokenHandle);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool LookupPrivilegeValue(string systemName, string name,
                                                   out Luid luid);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool AdjustTokenPrivileges(IntPtr tokenHandle,
                                                    bool disableAllPrivileges,
                                                    ref TokenPrivilege newState,
                                                    uint bufferLength,
                                                    IntPtr previousState,
                                                    IntPtr returnLength);

    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    private struct Luid
    {
        public uint LowPart;
        public int HighPart;
    }

    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    private struct TokenPrivilege
    {
        public int Count;
        public Luid Luid;
        public uint Attributes;
    }

    private const uint TOKEN_ADJUST_PRIVILEGES = 0x0020;
    private const uint TOKEN_QUERY = 0x0008;
    private const uint SE_PRIVILEGE_ENABLED = 0x0002;

    private static void EnableDebugPrivilege()
    {
        try
        {
            IntPtr token;
            if (!OpenProcessToken(Process.GetCurrentProcess().Handle,
                                  TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, out token))
                return;
            Luid luid;
            if (!LookupPrivilegeValue(null, "SeDebugPrivilege", out luid))
                return;
            TokenPrivilege tp = new TokenPrivilege();
            tp.Count = 1;
            tp.Luid = luid;
            tp.Attributes = SE_PRIVILEGE_ENABLED;
            AdjustTokenPrivileges(token, false, ref tp, 0, IntPtr.Zero, IntPtr.Zero);
        }
        catch
        {
            // imtiyoz bo'lmasa - oddiy Kill/Taskkill yo'li bilan davom etamiz
        }
    }

    // ---------------------------- yordamchilar ------------------------------

    private static bool Contains(string haystack, string needle)
    {
        return !string.IsNullOrEmpty(haystack) &&
               haystack.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0;
    }

    private static string Str(object v)
    {
        return v == null ? "" : v.ToString();
    }

    private static int Int(object v)
    {
        try { return Convert.ToInt32(v); }
        catch { return 0; }
    }
}
