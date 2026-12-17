using System;
using System.Windows.Forms;
using Microsoft.Win32;

namespace VolumeMusicControl
{
    public static class StartupManager
    {
        private const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
        private const string AppValueName = "VolumeMusicControl";

        public static bool IsEnabled()
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RunKeyPath, false))
                {
                    if (key == null)
                    {
                        return false;
                    }

                    object rawValue = key.GetValue(AppValueName);
                    string value = rawValue as string;
                    if (string.IsNullOrWhiteSpace(value))
                    {
                        return false;
                    }

                    string normalized = value.Trim().Trim('"');
                    return string.Equals(normalized, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase);
                }
            }
            catch
            {
                return false;
            }
        }

        public static void SetEnabled(bool enabled)
        {
            RegistryKey key = null;
            try
            {
                key = Registry.CurrentUser.OpenSubKey(RunKeyPath, true);
                if (key == null && enabled)
                {
                    key = Registry.CurrentUser.CreateSubKey(RunKeyPath);
                }

                if (key == null)
                {
                    return;
                }

                if (enabled)
                {
                    string command = "\"" + Application.ExecutablePath + "\"";
                    key.SetValue(AppValueName, command, RegistryValueKind.String);
                }
                else
                {
                    key.DeleteValue(AppValueName, false);
                }
            }
            finally
            {
                if (key != null)
                {
                    key.Dispose();
                }
            }
        }
    }
}
