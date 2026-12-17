using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

namespace VolumeMusicControl
{
    public class MediaInfoProvider : IDisposable
    {
        private const int RO_INIT_MULTITHREADED = 1;
        private const int S_OK = 0x00000000;
        private const int S_FALSE = 0x00000001;
        private const int RPC_E_CHANGED_MODE = unchecked((int)0x80010106);
        private const int CO_E_NOTINITIALIZED = unchecked((int)0x800401F0);

        private const string SmtcManagerClassName =
            "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager";

        private static readonly Guid IidSmtcManagerStatics =
            new Guid("2050c4ee-11a0-57de-aed7-c97c70338245");

        private static readonly Guid IidIAsyncInfo =
            new Guid("00000036-0000-0000-C000-000000000046");

        private static readonly string[] DefaultMatchTokens = new string[]
        {
            "spotify",
            "youtube",
            "ytm",
            "pear",
            "chrome",
            "msedge",
            "brave",
            "opera",
            "vivaldi",
            "firefox",
            "zen",
            "cinhimbnkk"
        };

        private const double AsyncTimeoutSeconds = 0.15;
        private const int AsyncPollIntervalMs = 2;

        [DllImport("combase.dll", ExactSpelling = true)]
        private static extern int RoInitialize(int initType);

        [DllImport("combase.dll", ExactSpelling = true)]
        private static extern void RoUninitialize();

        [DllImport("combase.dll", ExactSpelling = true)]
        private static extern int RoGetActivationFactory(
            IntPtr activatableClassId,
            ref Guid iid,
            out IntPtr factory);

        [DllImport("combase.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
        private static extern int WindowsCreateString(
            string sourceString,
            uint length,
            out IntPtr hstring);

        [DllImport("combase.dll", ExactSpelling = true)]
        private static extern int WindowsDeleteString(IntPtr hstring);

        [DllImport("combase.dll", ExactSpelling = true)]
        private static extern IntPtr WindowsGetStringRawBuffer(
            IntPtr hstring,
            out uint length);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int QueryInterfaceDelegate(
            IntPtr thisPtr,
            ref Guid riid,
            out IntPtr ppvObject);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int GetOutPtrDelegate(
            IntPtr thisPtr,
            out IntPtr outPtr);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int GetStatusDelegate(
            IntPtr thisPtr,
            out int status);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int VectorGetAtDelegate(
            IntPtr thisPtr,
            uint index,
            out IntPtr itemPtr);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int VectorGetSizeDelegate(
            IntPtr thisPtr,
            out uint size);

        private readonly double _cacheTtlSeconds;
        private IntPtr _managerPtr;
        private string _cachedTrack;
        private long _cacheExpiresTicks;
        private bool _ownsRoInit;
        private int _roThreadId;
        private bool _disposed;

        public MediaInfoProvider(double cacheTtlSeconds = 1.5)
        {
            _cacheTtlSeconds = cacheTtlSeconds > 0.0 ? cacheTtlSeconds : 0.0;
            _managerPtr = IntPtr.Zero;
            _cachedTrack = string.Empty;
            _cacheExpiresTicks = 0;
            _ownsRoInit = false;
            _roThreadId = 0;
            _disposed = false;
        }

        public static bool RoInitializeMta()
        {
            try
            {
                int hr = RoInitialize(RO_INIT_MULTITHREADED);
                if (hr == S_OK || hr == S_FALSE)
                {
                    return true;
                }
                if (hr == RPC_E_CHANGED_MODE)
                {
                    return false;
                }
                return false;
            }
            catch
            {
                return false;
            }
        }

        public static void RoUninitializeSafe(bool shouldUninit)
        {
            if (!shouldUninit)
            {
                return;
            }

            try
            {
                RoUninitialize();
            }
            catch
            {
                // Ignore uninitialization errors during shutdown.
            }
        }

        public string GetActiveTrack(AppConfig config)
        {
            if (_disposed)
            {
                return string.Empty;
            }

            long nowTicks = Stopwatch.GetTimestamp();
            if (_cacheExpiresTicks > 0 && nowTicks < _cacheExpiresTicks)
            {
                return _cachedTrack;
            }

            string track;
            try
            {
                track = FetchActiveTrack(config);
            }
            catch
            {
                ReleaseManager();
                track = string.Empty;
            }

            _cachedTrack = track != null ? track : string.Empty;
            if (_cacheTtlSeconds > 0.0)
            {
                long ttlTicks = (long)(_cacheTtlSeconds * Stopwatch.Frequency);
                _cacheExpiresTicks = Stopwatch.GetTimestamp() + ttlTicks;
            }
            else
            {
                _cacheExpiresTicks = 0;
            }

            return _cachedTrack;
        }

        public void Dispose()
        {
            if (_disposed)
            {
                return;
            }

            _disposed = true;
            ReleaseManager();
        }

        private void ReleaseManager()
        {
            if (_managerPtr != IntPtr.Zero)
            {
                IntPtr ptr = _managerPtr;
                _managerPtr = IntPtr.Zero;
                ReleaseSafe(ptr);
            }

            if (_ownsRoInit && _roThreadId == Thread.CurrentThread.ManagedThreadId)
            {
                _ownsRoInit = false;
                _roThreadId = 0;
                RoUninitializeSafe(true);
            }
        }

        private string FetchActiveTrack(AppConfig config)
        {
            IntPtr managerPtr = EnsureManager();
            if (managerPtr == IntPtr.Zero)
            {
                return string.Empty;
            }

            string[] tokens = BuildMatchTokens(config);
            IntPtr sessionPtr = SelectSession(managerPtr, tokens);
            if (sessionPtr == IntPtr.Zero)
            {
                return string.Empty;
            }

            try
            {
                return ReadSessionTrack(sessionPtr);
            }
            finally
            {
                ReleaseSafe(sessionPtr);
            }
        }

        private IntPtr EnsureManager()
        {
            if (_managerPtr != IntPtr.Zero)
            {
                return _managerPtr;
            }

            IntPtr classHstr = IntPtr.Zero;
            IntPtr factoryPtr = IntPtr.Zero;
            IntPtr asyncOpPtr = IntPtr.Zero;

            try
            {
                classHstr = CreateHString(SmtcManagerClassName);
                Guid iid = IidSmtcManagerStatics;
                int hr = RoGetActivationFactory(classHstr, ref iid, out factoryPtr);

                if (hr == CO_E_NOTINITIALIZED)
                {
                    if (RoInitializeMta())
                    {
                        _ownsRoInit = true;
                        _roThreadId = Thread.CurrentThread.ManagedThreadId;
                    }

                    iid = IidSmtcManagerStatics;
                    hr = RoGetActivationFactory(classHstr, ref iid, out factoryPtr);
                }

                if (hr < 0 || factoryPtr == IntPtr.Zero)
                {
                    throw new COMException("RoGetActivationFactory failed.", hr);
                }

                // IGlobalSystemMediaTransportControlsSessionManagerStatics::RequestAsync (slot 6)
                asyncOpPtr = CallGetPtr(factoryPtr, 6, "RequestAsync");
                if (asyncOpPtr == IntPtr.Zero)
                {
                    throw new InvalidOperationException("RequestAsync returned null IAsyncOperation.");
                }

                IntPtr managerPtr = AwaitAsyncOp(asyncOpPtr, AsyncTimeoutSeconds);
                if (managerPtr == IntPtr.Zero)
                {
                    throw new InvalidOperationException("RequestAsync completed with null session manager.");
                }

                _managerPtr = managerPtr;
                return _managerPtr;
            }
            finally
            {
                ReleaseSafe(asyncOpPtr);
                ReleaseSafe(factoryPtr);
                DeleteHStringSafe(classHstr);
            }
        }

        private IntPtr SelectSession(IntPtr managerPtr, string[] tokens)
        {
            // IGlobalSystemMediaTransportControlsSessionManager::GetCurrentSession (slot 6)
            IntPtr currentSession = CallGetPtr(managerPtr, 6, "GetCurrentSession");
            if (currentSession != IntPtr.Zero)
            {
                try
                {
                    string aumid = CallGetHString(currentSession, 6, "get_SourceAppUserModelId");
                    if (MatchesAumid(aumid, tokens))
                    {
                        return currentSession;
                    }
                }
                catch
                {
                    ReleaseSafe(currentSession);
                    currentSession = IntPtr.Zero;
                }
            }

            // IGlobalSystemMediaTransportControlsSessionManager::GetSessions (slot 7)
            IntPtr sessionsView = IntPtr.Zero;
            try
            {
                sessionsView = CallGetPtr(managerPtr, 7, "GetSessions");
                if (sessionsView != IntPtr.Zero)
                {
                    // IVectorView::get_Size (slot 7)
                    VectorGetSizeDelegate getSize = (VectorGetSizeDelegate)GetVtableDelegate(
                        sessionsView,
                        7,
                        typeof(VectorGetSizeDelegate));
                    uint size;
                    int hrSize = getSize(sessionsView, out size);

                    if (hrSize >= 0 && size > 0)
                    {
                        // IVectorView::GetAt (slot 6)
                        VectorGetAtDelegate getAt = (VectorGetAtDelegate)GetVtableDelegate(
                            sessionsView,
                            6,
                            typeof(VectorGetAtDelegate));

                        for (uint i = 0; i < size; i++)
                        {
                            IntPtr sessionPtr;
                            int hrAt = getAt(sessionsView, i, out sessionPtr);
                            if (hrAt < 0 || sessionPtr == IntPtr.Zero)
                            {
                                continue;
                            }

                            try
                            {
                                string aumid = CallGetHString(sessionPtr, 6, "get_SourceAppUserModelId");
                                if (MatchesAumid(aumid, tokens))
                                {
                                    ReleaseSafe(currentSession);
                                    return sessionPtr;
                                }
                            }
                            catch
                            {
                                // Ignore unreadable session and continue scanning.
                            }

                            ReleaseSafe(sessionPtr);
                        }
                    }
                }
            }
            catch
            {
                ReleaseSafe(currentSession);
                throw;
            }
            finally
            {
                ReleaseSafe(sessionsView);
            }

            return currentSession;
        }

        private string ReadSessionTrack(IntPtr sessionPtr)
        {
            IntPtr asyncOpPtr = IntPtr.Zero;
            IntPtr propsPtr = IntPtr.Zero;

            try
            {
                // IGlobalSystemMediaTransportControlsSession::TryGetMediaPropertiesAsync (slot 7)
                asyncOpPtr = CallGetPtr(sessionPtr, 7, "TryGetMediaPropertiesAsync");
                if (asyncOpPtr == IntPtr.Zero)
                {
                    return string.Empty;
                }

                propsPtr = AwaitAsyncOp(asyncOpPtr, AsyncTimeoutSeconds);
                if (propsPtr == IntPtr.Zero)
                {
                    return string.Empty;
                }

                // IGlobalSystemMediaTransportControlsSessionMediaProperties::get_Title (slot 6)
                string title = CallGetHString(propsPtr, 6, "get_Title");
                // IGlobalSystemMediaTransportControlsSessionMediaProperties::get_Artist (slot 9)
                string artist = CallGetHString(propsPtr, 9, "get_Artist");
                return FormatTrack(artist, title);
            }
            finally
            {
                ReleaseSafe(propsPtr);
                ReleaseSafe(asyncOpPtr);
            }
        }

        private static IntPtr AwaitAsyncOp(IntPtr asyncOpPtr, double timeoutSeconds)
        {
            IntPtr asyncInfoPtr = QueryInterface(asyncOpPtr, IidIAsyncInfo);
            try
            {
                // IAsyncInfo::get_Status (slot 7)
                GetStatusDelegate getStatus = (GetStatusDelegate)GetVtableDelegate(
                    asyncInfoPtr,
                    7,
                    typeof(GetStatusDelegate));

                long deadlineTicks = Stopwatch.GetTimestamp() + (long)(timeoutSeconds * Stopwatch.Frequency);
                while (true)
                {
                    int status;
                    int hr = getStatus(asyncInfoPtr, out status);
                    if (hr < 0)
                    {
                        throw new COMException("IAsyncInfo.get_Status failed.", hr);
                    }

                    if (status == 1)
                    {
                        // AsyncStatus.Completed
                        break;
                    }

                    if (status == 2 || status == 3)
                    {
                        // AsyncStatus.Canceled or AsyncStatus.Error
                        throw new InvalidOperationException("WinRT async operation failed.");
                    }

                    if (Stopwatch.GetTimestamp() >= deadlineTicks)
                    {
                        throw new TimeoutException("WinRT async operation timed out.");
                    }

                    Thread.Sleep(AsyncPollIntervalMs);
                }
            }
            finally
            {
                ReleaseSafe(asyncInfoPtr);
            }

            // IAsyncOperation::GetResults (slot 8)
            return CallGetPtr(asyncOpPtr, 8, "IAsyncOperation.GetResults");
        }

        private static Delegate GetVtableDelegate(IntPtr comPtr, int slot, Type delegateType)
        {
            if (comPtr == IntPtr.Zero)
            {
                throw new InvalidOperationException("Null COM pointer.");
            }

            IntPtr vtablePtr = Marshal.ReadIntPtr(comPtr);
            if (vtablePtr == IntPtr.Zero)
            {
                throw new InvalidOperationException("Null COM vtable pointer.");
            }

            IntPtr fnPtr = Marshal.ReadIntPtr(vtablePtr, slot * IntPtr.Size);
            if (fnPtr == IntPtr.Zero)
            {
                throw new InvalidOperationException("Null COM vtable slot.");
            }

            return Marshal.GetDelegateForFunctionPointer(fnPtr, delegateType);
        }

        private static IntPtr QueryInterface(IntPtr comPtr, Guid iid)
        {
            QueryInterfaceDelegate qi = (QueryInterfaceDelegate)GetVtableDelegate(
                comPtr,
                0,
                typeof(QueryInterfaceDelegate));

            Guid localIid = iid;
            IntPtr outPtr;
            int hr = qi(comPtr, ref localIid, out outPtr);
            if (hr < 0 || outPtr == IntPtr.Zero)
            {
                throw new COMException("QueryInterface failed.", hr);
            }

            return outPtr;
        }

        private static IntPtr CallGetPtr(IntPtr objPtr, int slot, string operationName)
        {
            GetOutPtrDelegate fn = (GetOutPtrDelegate)GetVtableDelegate(
                objPtr,
                slot,
                typeof(GetOutPtrDelegate));

            IntPtr outPtr;
            int hr = fn(objPtr, out outPtr);
            if (hr < 0)
            {
                throw new COMException(operationName + " failed.", hr);
            }

            return outPtr;
        }

        private static string CallGetHString(IntPtr objPtr, int slot, string operationName)
        {
            IntPtr hstr = CallGetPtr(objPtr, slot, operationName);
            try
            {
                return HStringToString(hstr);
            }
            finally
            {
                DeleteHStringSafe(hstr);
            }
        }

        private static IntPtr CreateHString(string text)
        {
            string value = text != null ? text : string.Empty;
            IntPtr hstr;
            int hr = WindowsCreateString(value, (uint)value.Length, out hstr);
            if (hr < 0)
            {
                throw new COMException("WindowsCreateString failed.", hr);
            }

            return hstr;
        }

        private static string HStringToString(IntPtr hstr)
        {
            if (hstr == IntPtr.Zero)
            {
                return string.Empty;
            }

            uint length;
            IntPtr bufPtr = WindowsGetStringRawBuffer(hstr, out length);
            if (bufPtr == IntPtr.Zero || length == 0)
            {
                return string.Empty;
            }

            return Marshal.PtrToStringUni(bufPtr, (int)length);
        }

        private static void ReleaseSafe(IntPtr ptr)
        {
            if (ptr != IntPtr.Zero)
            {
                try
                {
                    Marshal.Release(ptr);
                }
                catch
                {
                    // Ignore COM release errors.
                }
            }
        }

        private static void DeleteHStringSafe(IntPtr hstr)
        {
            if (hstr != IntPtr.Zero)
            {
                try
                {
                    WindowsDeleteString(hstr);
                }
                catch
                {
                    // Ignore HSTRING deletion errors.
                }
            }
        }

        private static string[] BuildMatchTokens(AppConfig config)
        {
            if (config == null)
            {
                return DefaultMatchTokens;
            }

            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            List<string> tokens = new List<string>(DefaultMatchTokens.Length + 16);

            for (int i = 0; i < DefaultMatchTokens.Length; i++)
            {
                string t = DefaultMatchTokens[i];
                if (seen.Add(t))
                {
                    tokens.Add(t);
                }
            }

            AddConfigTokens(config.TargetProcesses, seen, tokens);
            AddConfigTokens(config.BrowserProcesses, seen, tokens);
            return tokens.ToArray();
        }

        private static void AddConfigTokens(string[] items, HashSet<string> seen, List<string> tokens)
        {
            if (items == null)
            {
                return;
            }

            for (int i = 0; i < items.Length; i++)
            {
                string raw = items[i];
                if (string.IsNullOrWhiteSpace(raw))
                {
                    continue;
                }

                string token = raw.Trim().ToLowerInvariant();
                if (token.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
                {
                    token = token.Substring(0, token.Length - 4);
                }

                if (token.Length > 0 && seen.Add(token))
                {
                    tokens.Add(token);
                }
            }
        }

        private static bool MatchesAumid(string aumid, string[] tokens)
        {
            if (string.IsNullOrEmpty(aumid) || tokens == null)
            {
                return false;
            }

            string lowered = aumid.ToLowerInvariant();
            for (int i = 0; i < tokens.Length; i++)
            {
                if (lowered.IndexOf(tokens[i], StringComparison.Ordinal) >= 0)
                {
                    return true;
                }
            }

            return false;
        }

        private static string FormatTrack(string artist, string title)
        {
            string cleanArtist = string.IsNullOrWhiteSpace(artist) ? string.Empty : artist.Trim();
            string cleanTitle = string.IsNullOrWhiteSpace(title) ? string.Empty : title.Trim();

            if (cleanArtist.Length > 0 && cleanTitle.Length > 0)
            {
                string prefix = cleanArtist + " - ";
                if (cleanTitle.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                {
                    return cleanTitle;
                }
                return cleanArtist + " - " + cleanTitle;
            }

            if (cleanTitle.Length > 0)
            {
                return cleanTitle;
            }

            return string.Empty;
        }
    }
}
