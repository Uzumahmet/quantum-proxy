// Quantum Proxy - Yerel Kaldirici Baslatici (Uninstall.exe)
// Ayni klasordeki Inno Setup kaldiricisini (unins000.exe) baslatir ve hemen cikar.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class UninstallLauncher
{
    [STAThread]
    static void Main(string[] args)
    {
        try
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string unins = Path.Combine(baseDir, "unins000.exe");
            if (!File.Exists(unins))
            {
                MessageBox.Show(
                    "Kaldirma dosyasi (unins000.exe) bulunamadi. Uygulamayi Windows Ayarlar > Yuklu Uygulamalar bolumunden kaldirabilirsiniz.",
                    "Quantum Proxy Kaldir",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning
                );
                return;
            }
            string joinedArgs = args.Length > 0 ? string.Join(" ", args) : "";
            ProcessStartInfo psi = new ProcessStartInfo(unins, joinedArgs);
            psi.UseShellExecute = true;
            psi.WorkingDirectory = baseDir;
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "Kaldirici baslatilamadi: " + ex.Message,
                "Quantum Proxy Kaldir",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
        }
    }
}
