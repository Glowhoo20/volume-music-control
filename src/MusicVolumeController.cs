using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

namespace VolumeMusicControl
{
    public class SessionInfo
    {
        public int ProcessId { get; set; }
        public string ProcessName { get; set; }
        public string MatchedLabel { get; set; }
        public float Volume { get; set; }
        public bool IsMuted { get; set; }
        public bool IsActive { get; set; }

        public SessionInfo()
        {
            ProcessName = string.Empty;
            MatchedLabel = string.Empty;
        }
    }

    public class VolumeAdjustmentResult
    {
        public bool FoundTarget { get; set; }
        public int MatchedCount { get; set; }
        public float NewVolume { get; set; }
        public bool IsMuted { get; set; }
        public string TargetSummary { get; set; }

        public VolumeAdjustmentResult()
        {
            TargetSummary = string.Empty;
        }
    }

    public class MusicVolumeController
    {
        private static readonly Guid AppEventContext = new Guid("7E6E4C2B-4B6D-4B1C-9B2E-8A3F5D1E4C9A");

        private enum SessionOperation
        {
            QueryOnly = 0,
            AdjustVolume = 1,
            SetMuteState = 2
        }

        public MusicVolumeController()
        {
        }

        public VolumeAdjustmentResult AdjustVolume(AppConfig config, float delta)
        {
            AppConfig safeConfig = config != null ? config : new AppConfig();
            Dictionary<string, string> browserLabels = null;
            List<SessionInfo> matched = ProcessRenderEndpoints(
                safeConfig,
                SessionOperation.AdjustVolume,
                delta,
                false,
                ref browserLabels);

            return BuildResult(matched);
        }

        public VolumeAdjustmentResult ToggleMute(AppConfig config)
        {
            AppConfig safeConfig = config != null ? config : new AppConfig();
            Dictionary<string, string> browserLabels = null;

            List<SessionInfo> current = ProcessRenderEndpoints(
                safeConfig,
                SessionOperation.QueryOnly,
                0.0f,
                false,
                ref browserLabels);

            if (current.Count == 0)
            {
                return new VolumeAdjustmentResult();
            }

            bool targetMute = ComputeToggleMuteTarget(current);

            List<SessionInfo> updated = ProcessRenderEndpoints(
                safeConfig,
                SessionOperation.SetMuteState,
                0.0f,
                targetMute,
                ref browserLabels);

            return BuildResult(updated);
        }

        public SessionInfo[] GetMatchedSessions(AppConfig config)
        {
            AppConfig safeConfig = config != null ? config : new AppConfig();
            Dictionary<string, string> browserLabels = null;
            List<SessionInfo> matched = ProcessRenderEndpoints(
                safeConfig,
                SessionOperation.QueryOnly,
                0.0f,
                false,
                ref browserLabels);

            return matched.ToArray();
        }

        private static bool ComputeToggleMuteTarget(List<SessionInfo> sessions)
        {
            bool hasActive = false;
            bool anyActiveUnmuted = false;
            bool anyUnmuted = false;

            for (int i = 0; i < sessions.Count; i++)
            {
                SessionInfo s = sessions[i];
                if (!s.IsMuted)
                {
                    anyUnmuted = true;
                }
                if (s.IsActive)
                {
                    hasActive = true;
                    if (!s.IsMuted)
                    {
                        anyActiveUnmuted = true;
                    }
                }
            }

            if (hasActive)
            {
                return anyActiveUnmuted;
            }
            return anyUnmuted;
        }

        private static VolumeAdjustmentResult BuildResult(List<SessionInfo> matched)
        {
            VolumeAdjustmentResult result = new VolumeAdjustmentResult();
            if (matched == null || matched.Count == 0)
            {
                return result;
            }

            result.FoundTarget = true;
            result.MatchedCount = matched.Count;

            SessionInfo firstActive = null;
            float volumeSum = 0.0f;
            bool allMuted = true;
            List<string> distinctLabels = new List<string>();

            for (int i = 0; i < matched.Count; i++)
            {
                SessionInfo info = matched[i];
                volumeSum += info.Volume;
                if (!info.IsMuted)
                {
                    allMuted = false;
                }
                if (firstActive == null && info.IsActive)
                {
                    firstActive = info;
                }
                if (!string.IsNullOrEmpty(info.MatchedLabel) && !ContainsIgnoreCase(distinctLabels, info.MatchedLabel))
                {
                    distinctLabels.Add(info.MatchedLabel);
                }
            }

            if (firstActive != null)
            {
                result.NewVolume = firstActive.Volume;
                result.IsMuted = firstActive.IsMuted;
            }
            else
            {
                float avg = volumeSum / matched.Count;
                result.NewVolume = Clamp01((float)Math.Round(avg, 2, MidpointRounding.AwayFromZero));
                result.IsMuted = allMuted;
            }

            result.TargetSummary = string.Join(" + ", distinctLabels.ToArray());
            return result;
        }

        private static List<SessionInfo> ProcessRenderEndpoints(
            AppConfig config,
            SessionOperation operation,
            float delta,
            bool targetMuteState,
            ref Dictionary<string, string> browserLabelsCache)
        {
            List<SessionInfo> results = new List<SessionInfo>();

            IMMDeviceEnumerator deviceEnumerator = null;
            IMMDevice multimediaDevice = null;
            IMMDevice consoleDevice = null;

            try
            {
                deviceEnumerator = (IMMDeviceEnumerator)new MMDeviceEnumeratorComObject();

                string multimediaId = null;
                int hrMulti = deviceEnumerator.GetDefaultAudioEndpoint(
                    EDataFlow.Render,
                    ERole.Multimedia,
                    out multimediaDevice);

                if (hrMulti >= 0 && multimediaDevice != null)
                {
                    multimediaId = GetDeviceIdSafe(multimediaDevice);
                    ProcessDeviceSessions(
                        multimediaDevice,
                        config,
                        operation,
                        delta,
                        targetMuteState,
                        ref browserLabelsCache,
                        results);
                }

                int hrConsole = deviceEnumerator.GetDefaultAudioEndpoint(
                    EDataFlow.Render,
                    ERole.Console,
                    out consoleDevice);

                if (hrConsole >= 0 && consoleDevice != null)
                {
                    string consoleId = GetDeviceIdSafe(consoleDevice);
                    bool sameDevice = !string.IsNullOrEmpty(multimediaId)
                        && !string.IsNullOrEmpty(consoleId)
                        && string.Equals(multimediaId, consoleId, StringComparison.OrdinalIgnoreCase);

                    if (!sameDevice)
                    {
                        ProcessDeviceSessions(
                            consoleDevice,
                            config,
                            operation,
                            delta,
                            targetMuteState,
                            ref browserLabelsCache,
                            results);
                    }
                }
            }
            finally
            {
                ReleaseComObjectSafe(consoleDevice);
                ReleaseComObjectSafe(multimediaDevice);
                ReleaseComObjectSafe(deviceEnumerator);
            }

            return results;
        }

        private static void ProcessDeviceSessions(
            IMMDevice device,
            AppConfig config,
            SessionOperation operation,
            float delta,
            bool targetMuteState,
            ref Dictionary<string, string> browserLabelsCache,
            List<SessionInfo> results)
        {
            object activatedObj = null;
            IAudioSessionManager2 sessionManager = null;
            IAudioSessionEnumerator sessionEnumerator = null;

            try
            {
                Guid iid = CoreAudioNative.IID_IAudioSessionManager2;
                int hr = device.Activate(ref iid, CoreAudioNative.CLSCTX_ALL, IntPtr.Zero, out activatedObj);
                if (hr < 0 || activatedObj == null)
                {
                    return;
                }

                sessionManager = activatedObj as IAudioSessionManager2;
                if (sessionManager == null)
                {
                    return;
                }

                hr = sessionManager.GetSessionEnumerator(out sessionEnumerator);
                if (hr < 0 || sessionEnumerator == null)
                {
                    return;
                }

                int count = 0;
                hr = sessionEnumerator.GetCount(out count);
                if (hr < 0 || count <= 0)
                {
                    return;
                }

                for (int i = 0; i < count; i++)
                {
                    IAudioSessionControl sessionControl = null;
                    IAudioSessionControl2 sessionControl2 = null;
                    ISimpleAudioVolume simpleVolume = null;

                    try
                    {
                        hr = sessionEnumerator.GetSession(i, out sessionControl);
                        if (hr < 0 || sessionControl == null)
                        {
                            continue;
                        }

                        sessionControl2 = sessionControl as IAudioSessionControl2;
                        if (sessionControl2 == null)
                        {
                            continue;
                        }

                        AudioSessionState state;
                        hr = sessionControl2.GetState(out state);
                        if (hr < 0 || state == AudioSessionState.Expired)
                        {
                            continue;
                        }

                        uint pid = 0;
                        hr = sessionControl2.GetProcessId(out pid);
                        if (hr < 0 || pid == 0)
                        {
                            continue;
                        }

                        if (sessionControl2.IsSystemSoundsSession() == 0)
                        {
                            continue;
                        }

                        string processName = ResolveProcessName(pid, sessionControl2);
                        string displayName = GetSessionDisplayName(sessionControl2);

                        string matchedLabel = MatchSession(
                            processName,
                            displayName,
                            config,
                            ref browserLabelsCache);

                        if (string.IsNullOrEmpty(matchedLabel))
                        {
                            continue;
                        }

                        simpleVolume = sessionControl as ISimpleAudioVolume;
                        if (simpleVolume == null)
                        {
                            continue;
                        }

                        float currentVolume = 0.0f;
                        hr = simpleVolume.GetMasterVolume(out currentVolume);
                        if (hr < 0)
                        {
                            continue;
                        }

                        bool isMuted = false;
                        hr = simpleVolume.GetMute(out isMuted);
                        if (hr < 0)
                        {
                            isMuted = false;
                        }

                        Guid ctx = AppEventContext;
                        if (operation == SessionOperation.AdjustVolume)
                        {
                            float newVolume = Clamp01((float)Math.Round(currentVolume + delta, 2, MidpointRounding.AwayFromZero));
                            hr = simpleVolume.SetMasterVolume(newVolume, ref ctx);
                            if (hr >= 0)
                            {
                                currentVolume = newVolume;
                            }

                            if (delta > 0.0f && isMuted)
                            {
                                hr = simpleVolume.SetMute(false, ref ctx);
                                if (hr >= 0)
                                {
                                    isMuted = false;
                                }
                            }
                        }
                        else if (operation == SessionOperation.SetMuteState)
                        {
                            hr = simpleVolume.SetMute(targetMuteState, ref ctx);
                            if (hr >= 0)
                            {
                                isMuted = targetMuteState;
                            }
                        }

                        SessionInfo info = new SessionInfo();
                        info.ProcessId = (int)pid;
                        info.ProcessName = processName;
                        info.MatchedLabel = matchedLabel;
                        info.Volume = Clamp01(currentVolume);
                        info.IsMuted = isMuted;
                        info.IsActive = (state == AudioSessionState.Active);
                        results.Add(info);
                    }
                    finally
                    {
                        if (simpleVolume != null
                            && !object.ReferenceEquals(simpleVolume, sessionControl2)
                            && !object.ReferenceEquals(simpleVolume, sessionControl))
                        {
                            ReleaseComObjectSafe(simpleVolume);
                        }
                        if (sessionControl2 != null && !object.ReferenceEquals(sessionControl2, sessionControl))
                        {
                            ReleaseComObjectSafe(sessionControl2);
                        }
                        ReleaseComObjectSafe(sessionControl);
                    }
                }
            }
            finally
            {
                ReleaseComObjectSafe(sessionEnumerator);
                if (sessionManager != null)
                {
                    ReleaseComObjectSafe(sessionManager);
                }
                else
                {
                    ReleaseComObjectSafe(activatedObj);
                }
            }
        }

        private static string GetDeviceIdSafe(IMMDevice device)
        {
            if (device == null)
            {
                return string.Empty;
            }
            IntPtr idPtr = IntPtr.Zero;
            int hr = device.GetId(out idPtr);
            if (hr < 0)
            {
                if (idPtr != IntPtr.Zero)
                {
                    Marshal.FreeCoTaskMem(idPtr);
                }
                return string.Empty;
            }
            return CoreAudioNative.PtrToStringAndFree(idPtr);
        }

        private static string GetSessionDisplayName(IAudioSessionControl2 sessionControl2)
        {
            IntPtr namePtr = IntPtr.Zero;
            int hr = sessionControl2.GetDisplayName(out namePtr);
            if (hr < 0)
            {
                if (namePtr != IntPtr.Zero)
                {
                    Marshal.FreeCoTaskMem(namePtr);
                }
                return string.Empty;
            }
            return CoreAudioNative.PtrToStringAndFree(namePtr);
        }

        private static string ResolveProcessName(uint pid, IAudioSessionControl2 sessionControl2)
        {
            try
            {
                using (Process proc = Process.GetProcessById((int)pid))
                {
                    if (!string.IsNullOrEmpty(proc.ProcessName))
                    {
                        return proc.ProcessName;
                    }
                }
            }
            catch
            {
                // Process may have exited or denied access; fall back to session identifier.
            }

            IntPtr idPtr = IntPtr.Zero;
            int hr = sessionControl2.GetSessionIdentifier(out idPtr);
            if (hr >= 0)
            {
                string sessionId = CoreAudioNative.PtrToStringAndFree(idPtr);
                return ExtractProcessNameFromSessionId(sessionId);
            }
            if (idPtr != IntPtr.Zero)
            {
                Marshal.FreeCoTaskMem(idPtr);
            }

            return string.Empty;
        }

        private static string ExtractProcessNameFromSessionId(string sessionId)
        {
            if (string.IsNullOrEmpty(sessionId))
            {
                return string.Empty;
            }

            string pathPart = sessionId;
            int pipeIndex = pathPart.IndexOf('|');
            if (pipeIndex >= 0 && pipeIndex + 1 < pathPart.Length)
            {
                pathPart = pathPart.Substring(pipeIndex + 1);
            }

            int percentBIndex = pathPart.IndexOf("%b", StringComparison.OrdinalIgnoreCase);
            if (percentBIndex >= 0)
            {
                pathPart = pathPart.Substring(0, percentBIndex);
            }

            pathPart = pathPart.Trim();
            if (pathPart.Length == 0 || pathPart.StartsWith("@", StringComparison.Ordinal))
            {
                return string.Empty;
            }

            int lastSlash = pathPart.LastIndexOfAny(new char[] { '\\', '/' });
            string fileName = (lastSlash >= 0 && lastSlash + 1 < pathPart.Length)
                ? pathPart.Substring(lastSlash + 1)
                : pathPart;

            if (fileName.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
            {
                fileName = fileName.Substring(0, fileName.Length - 4);
            }

            return fileName.Trim();
        }

        private static string MatchSession(
            string processName,
            string displayName,
            AppConfig config,
            ref Dictionary<string, string> browserLabelsCache)
        {
            string[] targets = config.TargetProcesses;
            if (targets != null)
            {
                for (int i = 0; i < targets.Length; i++)
                {
                    string rawTarget = targets[i];
                    if (string.IsNullOrEmpty(rawTarget))
                    {
                        continue;
                    }

                    string target = NormalizeExecutableName(rawTarget);
                    if (target.Length == 0)
                    {
                        continue;
                    }

                    if (!string.IsNullOrEmpty(processName)
                        && string.Equals(processName, target, StringComparison.OrdinalIgnoreCase))
                    {
                        return FormatDirectLabel(processName, target);
                    }
                }
            }

            if (!string.IsNullOrEmpty(displayName) && !displayName.StartsWith("@", StringComparison.Ordinal))
            {
                if (targets != null)
                {
                    for (int i = 0; i < targets.Length; i++)
                    {
                        string rawTarget = targets[i];
                        if (string.IsNullOrEmpty(rawTarget))
                        {
                            continue;
                        }
                        string target = NormalizeExecutableName(rawTarget);
                        if (target.Length > 0
                            && displayName.IndexOf(target, StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            return FormatDirectLabel(processName, target);
                        }
                    }
                }

                string[] keywords = config.BrowserWindowTitleKeywords;
                if (keywords != null)
                {
                    for (int i = 0; i < keywords.Length; i++)
                    {
                        string kw = keywords[i];
                        if (!string.IsNullOrEmpty(kw)
                            && displayName.IndexOf(kw, StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            return FormatDirectLabel(processName, kw);
                        }
                    }
                }
            }

            if (config.MatchBrowserByWindowTitle
                && !string.IsNullOrEmpty(processName)
                && IsBrowserProcess(processName, config.BrowserProcesses))
            {
                if (browserLabelsCache == null)
                {
                    browserLabelsCache = BuildBrowserWindowMatchMap(
                        config.BrowserProcesses,
                        config.BrowserWindowTitleKeywords);
                }

                string matchedLabel;
                if (browserLabelsCache.TryGetValue(processName.ToLowerInvariant(), out matchedLabel))
                {
                    return matchedLabel;
                }
            }

            return string.Empty;
        }

        private static bool IsBrowserProcess(string processName, string[] browserProcesses)
        {
            if (string.IsNullOrEmpty(processName) || browserProcesses == null)
            {
                return false;
            }

            for (int i = 0; i < browserProcesses.Length; i++)
            {
                string raw = browserProcesses[i];
                if (string.IsNullOrEmpty(raw))
                {
                    continue;
                }
                string candidate = NormalizeExecutableName(raw);
                if (string.Equals(processName, candidate, StringComparison.OrdinalIgnoreCase))
                {
                    return true;
                }
            }
            return false;
        }

        private static Dictionary<string, string> BuildBrowserWindowMatchMap(
            string[] browserProcesses,
            string[] windowKeywords)
        {
            Dictionary<string, string> result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

            if (browserProcesses == null || browserProcesses.Length == 0
                || windowKeywords == null || windowKeywords.Length == 0)
            {
                return result;
            }

            HashSet<string> browserSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < browserProcesses.Length; i++)
            {
                string normalized = NormalizeExecutableName(browserProcesses[i]);
                if (normalized.Length > 0)
                {
                    browserSet.Add(normalized);
                }
            }

            if (browserSet.Count == 0)
            {
                return result;
            }

            Dictionary<uint, string> browserPidToName = new Dictionary<uint, string>();
            Process[] allProcesses = null;
            try
            {
                allProcesses = Process.GetProcesses();
                for (int i = 0; i < allProcesses.Length; i++)
                {
                    Process p = allProcesses[i];
                    try
                    {
                        string name = p.ProcessName;
                        if (!string.IsNullOrEmpty(name) && browserSet.Contains(name))
                        {
                            browserPidToName[(uint)p.Id] = name.ToLowerInvariant();
                        }
                    }
                    catch
                    {
                        // Ignore inaccessible or exited process.
                    }
                }
            }
            catch
            {
                return result;
            }
            finally
            {
                if (allProcesses != null)
                {
                    for (int i = 0; i < allProcesses.Length; i++)
                    {
                        if (allProcesses[i] != null)
                        {
                            allProcesses[i].Dispose();
                        }
                    }
                }
            }

            if (browserPidToName.Count == 0)
            {
                return result;
            }

            Dictionary<string, List<string>> matchedKeywordsByBrowser =
                new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);

            CoreAudioNative.EnumWindowsProc callback = delegate(IntPtr hWnd, IntPtr lParam)
            {
                uint winPid = 0;
                CoreAudioNative.GetWindowThreadProcessId(hWnd, out winPid);

                string browserName;
                if (winPid == 0 || !browserPidToName.TryGetValue(winPid, out browserName))
                {
                    return true;
                }

                if (!CoreAudioNative.IsWindowVisible(hWnd))
                {
                    return true;
                }

                int length = CoreAudioNative.GetWindowTextLength(hWnd);
                if (length <= 0)
                {
                    return true;
                }

                StringBuilder sb = new StringBuilder(length + 1);
                int copied = CoreAudioNative.GetWindowText(hWnd, sb, sb.Capacity);
                if (copied <= 0)
                {
                    return true;
                }

                string title = sb.ToString();
                for (int i = 0; i < windowKeywords.Length; i++)
                {
                    string kw = windowKeywords[i];
                    if (string.IsNullOrEmpty(kw))
                    {
                        continue;
                    }

                    if (title.IndexOf(kw, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        List<string> list;
                        if (!matchedKeywordsByBrowser.TryGetValue(browserName, out list))
                        {
                            list = new List<string>();
                            matchedKeywordsByBrowser[browserName] = list;
                        }

                        string formattedKw = FormatKeywordLabel(kw);
                        if (!ContainsIgnoreCase(list, formattedKw))
                        {
                            list.Add(formattedKw);
                        }
                    }
                }

                return true;
            };

            CoreAudioNative.EnumWindows(callback, IntPtr.Zero);
            GC.KeepAlive(callback);

            foreach (KeyValuePair<string, List<string>> entry in matchedKeywordsByBrowser)
            {
                if (entry.Value.Count > 0)
                {
                    string browserDisplay = FormatBrowserName(entry.Key);
                    string joinedKeywords = string.Join(" + ", entry.Value.ToArray());
                    result[entry.Key] = string.Format("{0} ({1})", joinedKeywords, browserDisplay);
                }
            }

            return result;
        }

        private static string NormalizeExecutableName(string raw)
        {
            if (string.IsNullOrEmpty(raw))
            {
                return string.Empty;
            }
            string trimmed = raw.Trim();
            if (trimmed.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
            {
                trimmed = trimmed.Substring(0, trimmed.Length - 4);
            }
            return trimmed.Trim();
        }

        private static string FormatDirectLabel(string processName, string matchedText)
        {
            string probe = !string.IsNullOrEmpty(matchedText) ? matchedText : processName;
            if (!string.IsNullOrEmpty(probe))
            {
                if (probe.IndexOf("spotify", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    return "Spotify";
                }
                if (probe.IndexOf("youtube", StringComparison.OrdinalIgnoreCase) >= 0
                    || probe.IndexOf("ytmdesktop", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    return "YouTube Music";
                }
                if (string.Equals(probe, "pear-desktop", StringComparison.OrdinalIgnoreCase))
                {
                    return "Pear Desktop";
                }
            }

            if (string.IsNullOrEmpty(processName))
            {
                return FormatKeywordLabel(matchedText);
            }

            return CapitalizeFirst(processName);
        }

        private static string FormatKeywordLabel(string keyword)
        {
            if (string.IsNullOrEmpty(keyword))
            {
                return string.Empty;
            }

            if (string.Equals(keyword, "youtube music", StringComparison.OrdinalIgnoreCase))
            {
                return "YouTube Music";
            }
            if (string.Equals(keyword, "spotify", StringComparison.OrdinalIgnoreCase))
            {
                return "Spotify";
            }

            return CultureInfo.InvariantCulture.TextInfo.ToTitleCase(keyword.Trim().ToLowerInvariant());
        }

        private static string FormatBrowserName(string browserProcessName)
        {
            if (string.IsNullOrEmpty(browserProcessName))
            {
                return string.Empty;
            }

            string lower = browserProcessName.ToLowerInvariant();
            if (lower == "chrome")
            {
                return "Chrome";
            }
            if (lower == "msedge")
            {
                return "Edge";
            }
            if (lower == "brave")
            {
                return "Brave";
            }
            if (lower == "opera")
            {
                return "Opera";
            }
            if (lower == "vivaldi")
            {
                return "Vivaldi";
            }
            if (lower == "firefox")
            {
                return "Firefox";
            }
            if (lower == "zen")
            {
                return "Zen";
            }

            return CapitalizeFirst(browserProcessName);
        }

        private static string CapitalizeFirst(string value)
        {
            if (string.IsNullOrEmpty(value))
            {
                return string.Empty;
            }
            if (value.Length == 1)
            {
                return value.ToUpperInvariant();
            }
            return char.ToUpperInvariant(value[0]) + value.Substring(1);
        }

        private static bool ContainsIgnoreCase(List<string> items, string candidate)
        {
            for (int i = 0; i < items.Count; i++)
            {
                if (string.Equals(items[i], candidate, StringComparison.OrdinalIgnoreCase))
                {
                    return true;
                }
            }
            return false;
        }

        private static float Clamp01(float value)
        {
            if (value < 0.0f)
            {
                return 0.0f;
            }
            if (value > 1.0f)
            {
                return 1.0f;
            }
            return value;
        }

        private static void ReleaseComObjectSafe(object comObject)
        {
            if (comObject != null && Marshal.IsComObject(comObject))
            {
                try
                {
                    Marshal.ReleaseComObject(comObject);
                }
                catch
                {
                    // Ignore release errors during cleanup.
                }
            }
        }
    }
}
