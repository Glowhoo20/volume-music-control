using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace VolumeMusicControl
{
    public static class KeyBindingHelper
    {
        public const int ModNone = 0;
        public const int ModCtrl = 1;
        public const int ModAlt = 2;
        public const int ModShift = 4;

        public const int VkVolumeMute = 0xAD;
        public const int VkVolumeDown = 0xAE;
        public const int VkVolumeUp = 0xAF;

        private static readonly Dictionary<string, int> NameToVk;
        private static readonly Dictionary<int, string> VkToName;

        static KeyBindingHelper()
        {
            NameToVk = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            VkToName = new Dictionary<int, string>();

            RegisterKey("VolumeUp", VkVolumeUp);
            RegisterKey("VolumeDown", VkVolumeDown);
            RegisterKey("VolumeMute", VkVolumeMute);

            for (int i = 1; i <= 24; i++)
            {
                RegisterKey("F" + i.ToString(CultureInfo.InvariantCulture), 0x6F + i);
            }

            RegisterKey("Up", 0x26);
            RegisterKey("Down", 0x28);
            RegisterKey("Left", 0x25);
            RegisterKey("Right", 0x27);
            RegisterKey("PageUp", 0x21);
            RegisterKey("PageDown", 0x22);
            RegisterKey("Home", 0x24);
            RegisterKey("End", 0x23);
            RegisterKey("Insert", 0x2D);
            RegisterKey("Delete", 0x2E);
            RegisterKey("Space", 0x20);

            for (int i = 0; i < 26; i++)
            {
                char ch = (char)('A' + i);
                RegisterKey(ch.ToString(), 0x41 + i);
            }

            for (int i = 0; i <= 9; i++)
            {
                RegisterKey(i.ToString(CultureInfo.InvariantCulture), 0x30 + i);
                RegisterKey("Numpad" + i.ToString(CultureInfo.InvariantCulture), 0x60 + i);
            }

            RegisterKey("Add", 0x6B);
            RegisterKey("Subtract", 0x6D);
            RegisterKey("MediaNext", 0xB0);
            RegisterKey("MediaPrev", 0xB1);
            RegisterKey("MediaPlayPause", 0xB3);
        }

        private static void RegisterKey(string name, int vk)
        {
            NameToVk[name] = vk;
            if (!VkToName.ContainsKey(vk))
            {
                VkToName[vk] = name;
            }
        }

        public static bool IsModifierVk(int vk)
        {
            return vk == 0x10 || vk == 0x11 || vk == 0x12 ||
                   vk == 0xA0 || vk == 0xA1 ||
                   vk == 0xA2 || vk == 0xA3 ||
                   vk == 0xA4 || vk == 0xA5 ||
                   vk == 0x5B || vk == 0x5C;
        }

        public static int ModifierNameToMask(string modifier)
        {
            if (string.IsNullOrWhiteSpace(modifier))
            {
                return ModNone;
            }

            string trimmed = modifier.Trim();
            if (string.Equals(trimmed, "Shift", StringComparison.OrdinalIgnoreCase))
            {
                return ModShift;
            }
            if (string.Equals(trimmed, "Alt", StringComparison.OrdinalIgnoreCase))
            {
                return ModAlt;
            }
            if (string.Equals(trimmed, "Ctrl", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(trimmed, "Control", StringComparison.OrdinalIgnoreCase))
            {
                return ModCtrl;
            }

            return ModNone;
        }

        public static void ParseBinding(string spec, int defaultVk, out int vk, out int modMask)
        {
            vk = defaultVk;
            modMask = ModNone;

            if (string.IsNullOrWhiteSpace(spec))
            {
                return;
            }

            string[] parts = spec.Split('+');
            int parsedMod = ModNone;
            string keyToken = null;

            for (int i = 0; i < parts.Length; i++)
            {
                string token = parts[i].Trim();
                if (token.Length == 0)
                {
                    continue;
                }

                if (i < parts.Length - 1)
                {
                    if (string.Equals(token, "Ctrl", StringComparison.OrdinalIgnoreCase) ||
                        string.Equals(token, "Control", StringComparison.OrdinalIgnoreCase))
                    {
                        parsedMod |= ModCtrl;
                        continue;
                    }
                    if (string.Equals(token, "Alt", StringComparison.OrdinalIgnoreCase))
                    {
                        parsedMod |= ModAlt;
                        continue;
                    }
                    if (string.Equals(token, "Shift", StringComparison.OrdinalIgnoreCase))
                    {
                        parsedMod |= ModShift;
                        continue;
                    }
                }

                keyToken = token;
            }

            if (string.IsNullOrEmpty(keyToken))
            {
                return;
            }

            int parsedVk;
            if (!TryParseKeyToken(keyToken, out parsedVk))
            {
                return;
            }

            if (parsedVk <= 0 || parsedVk > 0xFE || IsModifierVk(parsedVk))
            {
                return;
            }

            vk = parsedVk;
            modMask = parsedMod;
        }

        public static string FormatBinding(int vk, int modMask)
        {
            StringBuilder sb = new StringBuilder();
            if ((modMask & ModCtrl) != 0)
            {
                sb.Append("Ctrl+");
            }
            if ((modMask & ModAlt) != 0)
            {
                sb.Append("Alt+");
            }
            if ((modMask & ModShift) != 0)
            {
                sb.Append("Shift+");
            }

            string keyName;
            if (VkToName.TryGetValue(vk, out keyName))
            {
                sb.Append(keyName);
            }
            else
            {
                sb.Append("VK_0x");
                sb.Append(vk.ToString("X2", CultureInfo.InvariantCulture));
            }

            return sb.ToString();
        }

        public static string NormalizeBinding(string spec, int defaultVk)
        {
            int vk;
            int modMask;
            ParseBinding(spec, defaultVk, out vk, out modMask);
            return FormatBinding(vk, modMask);
        }

        private static bool TryParseKeyToken(string token, out int vk)
        {
            if (NameToVk.TryGetValue(token, out vk))
            {
                return true;
            }

            if (token.StartsWith("VK_0x", StringComparison.OrdinalIgnoreCase) && token.Length > 5)
            {
                string hex = token.Substring(5);
                if (int.TryParse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out vk))
                {
                    return vk > 0 && vk <= 0xFE;
                }
            }

            vk = 0;
            return false;
        }
    }

    public class AppConfig
    {
        public int StepPercent { get; set; }
        public bool InterceptMute { get; set; }
        public bool FallbackToSystemVolume { get; set; }
        public bool ShowOsd { get; set; }
        public bool ShowTrackInOsd { get; set; }
        public string PassthroughModifier { get; set; }
        public string KeyVolumeUp { get; set; }
        public string KeyVolumeDown { get; set; }
        public string KeyVolumeMute { get; set; }
        public string[] TargetProcesses { get; set; }
        public bool MatchBrowserByWindowTitle { get; set; }
        public string[] BrowserProcesses { get; set; }
        public string[] BrowserWindowTitleKeywords { get; set; }

        public AppConfig()
        {
            StepPercent = 2;
            InterceptMute = true;
            FallbackToSystemVolume = false;
            ShowOsd = true;
            ShowTrackInOsd = true;
            PassthroughModifier = "Shift";
            KeyVolumeUp = "VolumeUp";
            KeyVolumeDown = "VolumeDown";
            KeyVolumeMute = "VolumeMute";
            TargetProcesses = CreateDefaultTargetProcesses();
            MatchBrowserByWindowTitle = true;
            BrowserProcesses = CreateDefaultBrowserProcesses();
            BrowserWindowTitleKeywords = CreateDefaultBrowserKeywords();
        }

        public AppConfig Clone()
        {
            AppConfig copy = new AppConfig();
            copy.StepPercent = StepPercent;
            copy.InterceptMute = InterceptMute;
            copy.FallbackToSystemVolume = FallbackToSystemVolume;
            copy.ShowOsd = ShowOsd;
            copy.ShowTrackInOsd = ShowTrackInOsd;
            copy.PassthroughModifier = PassthroughModifier;
            copy.KeyVolumeUp = KeyVolumeUp;
            copy.KeyVolumeDown = KeyVolumeDown;
            copy.KeyVolumeMute = KeyVolumeMute;
            copy.TargetProcesses = CopyArray(TargetProcesses);
            copy.MatchBrowserByWindowTitle = MatchBrowserByWindowTitle;
            copy.BrowserProcesses = CopyArray(BrowserProcesses);
            copy.BrowserWindowTitleKeywords = CopyArray(BrowserWindowTitleKeywords);
            copy.Normalize();
            return copy;
        }

        private static string[] CopyArray(string[] source)
        {
            if (source == null)
            {
                return null;
            }

            string[] copy = new string[source.Length];
            Array.Copy(source, copy, source.Length);
            return copy;
        }

        private static string[] CreateDefaultTargetProcesses()
        {
            return new string[]
            {
                "spotify",
                "youtube music",
                "youtube-music-desktop-app",
                "youtubemusic",
                "ytmdesktop",
                "youtube music desktop app",
                "pear-desktop"
            };
        }

        private static string[] CreateDefaultBrowserProcesses()
        {
            return new string[]
            {
                "chrome",
                "msedge",
                "brave",
                "opera",
                "vivaldi",
                "firefox",
                "zen"
            };
        }

        private static string[] CreateDefaultBrowserKeywords()
        {
            return new string[]
            {
                "youtube music",
                "spotify"
            };
        }

        public static AppConfig Load(string path)
        {
            if (string.IsNullOrEmpty(path) || !File.Exists(path))
            {
                AppConfig defaults = new AppConfig();
                defaults.TrySave(path);
                return defaults;
            }

            try
            {
                string json = File.ReadAllText(path, Encoding.UTF8);
                if (string.IsNullOrWhiteSpace(json))
                {
                    AppConfig defaults = new AppConfig();
                    defaults.TrySave(path);
                    return defaults;
                }

                JavaScriptSerializer serializer = new JavaScriptSerializer();
                AppConfig loaded = serializer.Deserialize<AppConfig>(json);
                if (loaded == null)
                {
                    AppConfig defaults = new AppConfig();
                    defaults.TrySave(path);
                    return defaults;
                }

                loaded.Normalize();
                return loaded;
            }
            catch
            {
                AppConfig defaults = new AppConfig();
                defaults.TrySave(path);
                return defaults;
            }
        }

        public void Save(string path)
        {
            if (string.IsNullOrEmpty(path))
            {
                return;
            }

            Normalize();

            string dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
            {
                Directory.CreateDirectory(dir);
            }

            JavaScriptSerializer serializer = new JavaScriptSerializer();
            string rawJson = serializer.Serialize(this);
            string formattedJson = FormatJson(rawJson);
            File.WriteAllText(path, formattedJson, new UTF8Encoding(false));
        }

        private void TrySave(string path)
        {
            try
            {
                Save(path);
            }
            catch
            {
                // Ignore disk write errors during fallback initialization.
            }
        }

        public void Normalize()
        {
            if (StepPercent < 1)
            {
                StepPercent = 2;
            }
            else if (StepPercent > 100)
            {
                StepPercent = 100;
            }

            PassthroughModifier = NormalizeModifier(PassthroughModifier);
            KeyVolumeUp = KeyBindingHelper.NormalizeBinding(KeyVolumeUp, KeyBindingHelper.VkVolumeUp);
            KeyVolumeDown = KeyBindingHelper.NormalizeBinding(KeyVolumeDown, KeyBindingHelper.VkVolumeDown);
            KeyVolumeMute = KeyBindingHelper.NormalizeBinding(KeyVolumeMute, KeyBindingHelper.VkVolumeMute);
            TargetProcesses = CleanStringArray(TargetProcesses, CreateDefaultTargetProcesses());
            BrowserProcesses = CleanStringArray(BrowserProcesses, CreateDefaultBrowserProcesses());
            BrowserWindowTitleKeywords = CleanStringArray(BrowserWindowTitleKeywords, CreateDefaultBrowserKeywords());
        }

        private static string NormalizeModifier(string modifier)
        {
            if (string.IsNullOrWhiteSpace(modifier))
            {
                return "Shift";
            }

            string trimmed = modifier.Trim();
            if (string.Equals(trimmed, "Shift", StringComparison.OrdinalIgnoreCase))
            {
                return "Shift";
            }
            if (string.Equals(trimmed, "Alt", StringComparison.OrdinalIgnoreCase))
            {
                return "Alt";
            }
            if (string.Equals(trimmed, "Ctrl", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(trimmed, "Control", StringComparison.OrdinalIgnoreCase))
            {
                return "Ctrl";
            }
            if (string.Equals(trimmed, "None", StringComparison.OrdinalIgnoreCase))
            {
                return "None";
            }

            return "Shift";
        }

        private static string[] CleanStringArray(string[] input, string[] fallback)
        {
            if (input == null || input.Length == 0)
            {
                return fallback;
            }

            List<string> cleaned = new List<string>(input.Length);
            for (int i = 0; i < input.Length; i++)
            {
                string item = input[i];
                if (!string.IsNullOrWhiteSpace(item))
                {
                    cleaned.Add(item.Trim());
                }
            }

            if (cleaned.Count == 0)
            {
                return fallback;
            }

            return cleaned.ToArray();
        }

        private static string FormatJson(string json)
        {
            if (string.IsNullOrEmpty(json))
            {
                return "{}";
            }

            StringBuilder sb = new StringBuilder(json.Length * 2);
            int indent = 0;
            bool inString = false;
            bool escaped = false;

            for (int i = 0; i < json.Length; i++)
            {
                char ch = json[i];

                if (inString)
                {
                    sb.Append(ch);
                    if (escaped)
                    {
                        escaped = false;
                    }
                    else if (ch == '\\')
                    {
                        escaped = true;
                    }
                    else if (ch == '"')
                    {
                        inString = false;
                    }
                    continue;
                }

                if (char.IsWhiteSpace(ch))
                {
                    continue;
                }

                switch (ch)
                {
                    case '"':
                        inString = true;
                        sb.Append(ch);
                        break;
                    case '{':
                    case '[':
                        sb.Append(ch);
                        if (i + 1 < json.Length && ((ch == '{' && json[i + 1] == '}') || (ch == '[' && json[i + 1] == ']')))
                        {
                            sb.Append(json[i + 1]);
                            i++;
                        }
                        else
                        {
                            indent++;
                            sb.AppendLine();
                            AppendIndent(sb, indent);
                        }
                        break;
                    case '}':
                    case ']':
                        indent--;
                        if (indent < 0)
                        {
                            indent = 0;
                        }
                        sb.AppendLine();
                        AppendIndent(sb, indent);
                        sb.Append(ch);
                        break;
                    case ',':
                        sb.Append(',');
                        sb.AppendLine();
                        AppendIndent(sb, indent);
                        break;
                    case ':':
                        sb.Append(": ");
                        break;
                    default:
                        sb.Append(ch);
                        break;
                }
            }

            sb.AppendLine();
            return sb.ToString();
        }

        private static void AppendIndent(StringBuilder sb, int indent)
        {
            for (int i = 0; i < indent; i++)
            {
                sb.Append("  ");
            }
        }
    }
}
