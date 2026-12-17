using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace VolumeMusicControl
{
    public class AppConfig
    {
        public int StepPercent { get; set; }
        public bool InterceptMute { get; set; }
        public bool FallbackToSystemVolume { get; set; }
        public bool ShowOsd { get; set; }
        public bool ShowTrackInOsd { get; set; }
        public string PassthroughModifier { get; set; }
        public string[] TargetProcesses { get; set; }
        public bool MatchBrowserByWindowTitle { get; set; }
        public string[] BrowserProcesses { get; set; }
        public string[] BrowserWindowTitleKeywords { get; set; }

        public AppConfig()
        {
            StepPercent = 2;
            InterceptMute = false;
            FallbackToSystemVolume = false;
            ShowOsd = true;
            ShowTrackInOsd = true;
            PassthroughModifier = "Shift";
            TargetProcesses = CreateDefaultTargetProcesses();
            MatchBrowserByWindowTitle = true;
            BrowserProcesses = CreateDefaultBrowserProcesses();
            BrowserWindowTitleKeywords = CreateDefaultBrowserKeywords();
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

        private void Normalize()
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
