using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace VolumeMusicControl
{
    internal static class Program
    {
        private const string SingleInstanceMutexName = @"Local\VolumeMusicControl_SingleInstance";

        [STAThread]
        private static void Main()
        {
            bool createdNew;
            using (Mutex mutex = new Mutex(true, SingleInstanceMutexName, out createdNew))
            {
                if (!createdNew)
                {
                    return;
                }

                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new TrayApplicationContext());
            }
        }
    }

    internal sealed class TrayApplicationContext : ApplicationContext
    {
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool DestroyIcon(IntPtr hIcon);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetProcessWorkingSetSize(
            IntPtr hProcess,
            IntPtr dwMinimumWorkingSetSize,
            IntPtr dwMaximumWorkingSetSize);

        private readonly string _configPath;
        private volatile AppConfig _config;
        private readonly MusicVolumeController _controller;
        private readonly KeyboardHook _hook;
        private readonly VolumeOsdForm _osdForm;

        private readonly NotifyIcon _trayIcon;
        private Icon _trayIconObject;
        private IntPtr _trayIconHandle;

        private readonly ContextMenuStrip _menu;
        private readonly ToolStripMenuItem _statusItem;
        private readonly ToolStripMenuItem _enabledItem;
        private readonly ToolStripMenuItem _osdItem;
        private readonly ToolStripMenuItem _interceptMuteItem;
        private readonly ToolStripMenuItem _startupItem;
        private readonly ToolStripMenuItem _modifierHintItem;
        private SettingsForm _openSettingsForm;

        private readonly AutoResetEvent _workerWake;
        private readonly Thread _workerThread;
        private int _pendingSteps;
        private int _pendingMute;
        private volatile bool _stopping;

        public TrayApplicationContext()
        {
            _configPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "config.json");
            _config = AppConfig.Load(_configPath);
            _controller = new MusicVolumeController();

            _osdForm = new VolumeOsdForm();
            _osdForm.EnsureHandle();

            _workerWake = new AutoResetEvent(false);
            _workerThread = new Thread(WorkerLoop);
            _workerThread.SetApartmentState(ApartmentState.MTA);
            _workerThread.IsBackground = true;
            _workerThread.Name = "VolumeWorker";
            _workerThread.Start();

            _statusItem = new ToolStripMenuItem("Aktif müzik uygulaması yok");
            _statusItem.Enabled = false;

            _enabledItem = new ToolStripMenuItem("Aktif (Ses Tuşlarını Yakala)", null, OnToggleEnabled);
            _osdItem = new ToolStripMenuItem("Ses Göstergesi (OSD)", null, OnToggleOsd);
            _interceptMuteItem = new ToolStripMenuItem("Sessize Alma Tuşunu da Yakala", null, OnToggleInterceptMute);
            _startupItem = new ToolStripMenuItem("Windows ile Başlat", null, OnToggleStartup);
            _modifierHintItem = new ToolStripMenuItem(FormatModifierHint(_config.PassthroughModifier));
            _modifierHintItem.Enabled = false;

            ToolStripMenuItem settingsItem = new ToolStripMenuItem("Ayarlar ve Tuş Atamaları...", null, OnOpenSettings);
            ToolStripMenuItem openConfigItem = new ToolStripMenuItem("Ayarları Aç (config.json)", null, OnOpenConfig);
            ToolStripMenuItem reloadConfigItem = new ToolStripMenuItem("Ayarları Yenile", null, OnReloadConfig);
            ToolStripMenuItem exitItem = new ToolStripMenuItem("Çıkış", null, OnExit);

            _menu = new ContextMenuStrip();
            _menu.Items.Add(_statusItem);
            _menu.Items.Add(_enabledItem);
            _menu.Items.Add(_osdItem);
            _menu.Items.Add(_interceptMuteItem);
            _menu.Items.Add(_startupItem);
            _menu.Items.Add(new ToolStripSeparator());
            _menu.Items.Add(_modifierHintItem);
            _menu.Items.Add(settingsItem);
            _menu.Items.Add(openConfigItem);
            _menu.Items.Add(reloadConfigItem);
            _menu.Items.Add(new ToolStripSeparator());
            _menu.Items.Add(exitItem);
            _menu.Opening += OnMenuOpening;

            _trayIconObject = CreateTrayIcon(out _trayIconHandle);
            _trayIcon = new NotifyIcon();
            _trayIcon.Icon = _trayIconObject;
            _trayIcon.Text = "VolumeMusicControl";
            _trayIcon.ContextMenuStrip = _menu;
            _trayIcon.Visible = true;

            _hook = new KeyboardHook();
            _hook.IsEnabled = true;
            _hook.ApplyBindings(_config);
            _hook.VolumeKeyPressed += OnVolumeKeyPressed;
            _hook.Install();

            SyncMenuCheckStates();
            TrimWorkingSet();
        }

        private void OnVolumeKeyPressed(VolumeKeyAction action)
        {
            if (_stopping)
            {
                return;
            }

            switch (action)
            {
                case VolumeKeyAction.VolumeUp:
                    Interlocked.Increment(ref _pendingSteps);
                    _workerWake.Set();
                    break;
                case VolumeKeyAction.VolumeDown:
                    Interlocked.Decrement(ref _pendingSteps);
                    _workerWake.Set();
                    break;
                case VolumeKeyAction.VolumeMute:
                    Interlocked.Exchange(ref _pendingMute, 1);
                    _workerWake.Set();
                    break;
            }
        }

        private void WorkerLoop()
        {
            bool roInit = MediaInfoProvider.RoInitializeMta();
            MediaInfoProvider mediaProvider = new MediaInfoProvider(1.5);
            try
            {
                while (!_stopping)
                {
                    _workerWake.WaitOne();
                    if (_stopping)
                    {
                        break;
                    }

                    int steps = Interlocked.Exchange(ref _pendingSteps, 0);
                    int mute = Interlocked.Exchange(ref _pendingMute, 0);
                    if (steps == 0 && mute == 0)
                    {
                        continue;
                    }

                    AppConfig cfg = _config;

                    try
                    {
                        if (steps != 0)
                        {
                            float delta = steps * (cfg.StepPercent / 100.0f);
                            VolumeAdjustmentResult result = _controller.AdjustVolume(cfg, delta);
                            if (result != null && result.FoundTarget)
                            {
                                if (cfg.ShowOsd)
                                {
                                    int percent = (int)Math.Round(result.NewVolume * 100.0f);
                                    string track = cfg.ShowTrackInOsd
                                        ? mediaProvider.GetActiveTrack(cfg)
                                        : string.Empty;
                                    PostOsdUpdate(result.TargetSummary, percent, result.IsMuted, track);
                                }
                            }
                            else if (cfg.FallbackToSystemVolume)
                            {
                                VolumeKeyAction fallbackAction = steps > 0
                                    ? VolumeKeyAction.VolumeUp
                                    : VolumeKeyAction.VolumeDown;
                                int count = Math.Abs(steps);
                                for (int i = 0; i < count; i++)
                                {
                                    KeyboardHook.InjectSystemVolumeKey(fallbackAction);
                                }
                            }
                        }

                        if (mute != 0)
                        {
                            VolumeAdjustmentResult muteResult = _controller.ToggleMute(cfg);
                            if (muteResult != null && muteResult.FoundTarget)
                            {
                                if (cfg.ShowOsd)
                                {
                                    int percent = (int)Math.Round(muteResult.NewVolume * 100.0f);
                                    string track = cfg.ShowTrackInOsd
                                        ? mediaProvider.GetActiveTrack(cfg)
                                        : string.Empty;
                                    PostOsdUpdate(muteResult.TargetSummary, percent, muteResult.IsMuted, track);
                                }
                            }
                            else if (cfg.FallbackToSystemVolume)
                            {
                                KeyboardHook.InjectSystemVolumeKey(VolumeKeyAction.VolumeMute);
                            }
                        }
                    }
                    catch
                    {
                        // Keep worker thread resilient against transient audio device switches.
                    }
                }
            }
            finally
            {
                try
                {
                    mediaProvider.Dispose();
                }
                finally
                {
                    MediaInfoProvider.RoUninitializeSafe(roInit);
                }
            }
        }

        private void PostOsdUpdate(string title, int percent, bool isMuted, string track)
        {
            if (_stopping || _osdForm.IsDisposed || !_osdForm.IsHandleCreated)
            {
                return;
            }

            try
            {
                _osdForm.BeginInvoke(new Action(delegate
                {
                    if (!_stopping && !_osdForm.IsDisposed)
                    {
                        _osdForm.ShowVolume(title, percent, isMuted, track);
                    }
                }));
            }
            catch
            {
                // Ignore if UI thread is shutting down.
            }
        }

        private void OnMenuOpening(object sender, CancelEventArgs e)
        {
            SyncMenuCheckStates();
            _statusItem.Text = BuildStatusText();
        }

        private string BuildStatusText()
        {
            try
            {
                SessionInfo[] sessions = _controller.GetMatchedSessions(_config);
                if (sessions == null || sessions.Length == 0)
                {
                    return "Aktif müzik uygulaması yok";
                }

                Dictionary<string, SessionInfo> grouped = new Dictionary<string, SessionInfo>(StringComparer.OrdinalIgnoreCase);
                List<string> orderedLabels = new List<string>();

                for (int i = 0; i < sessions.Length; i++)
                {
                    SessionInfo s = sessions[i];
                    if (s == null)
                    {
                        continue;
                    }

                    string label = string.IsNullOrWhiteSpace(s.MatchedLabel) ? s.ProcessName : s.MatchedLabel;
                    if (string.IsNullOrWhiteSpace(label))
                    {
                        label = "Müzik";
                    }

                    SessionInfo existing;
                    if (!grouped.TryGetValue(label, out existing))
                    {
                        grouped[label] = s;
                        orderedLabels.Add(label);
                    }
                    else if (s.IsActive && !existing.IsActive)
                    {
                        grouped[label] = s;
                    }
                }

                if (orderedLabels.Count == 0)
                {
                    return "Aktif müzik uygulaması yok";
                }

                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < orderedLabels.Count; i++)
                {
                    if (i > 0)
                    {
                        sb.Append(" | ");
                    }

                    string label = orderedLabels[i];
                    SessionInfo info = grouped[label];
                    int percent = (int)Math.Round(info.Volume * 100.0f);
                    sb.Append(label);
                    sb.Append(": %");
                    sb.Append(percent);
                    if (info.IsMuted)
                    {
                        sb.Append(" (Sessiz)");
                    }
                }

                return sb.ToString();
            }
            catch
            {
                return "Aktif müzik uygulaması yok";
            }
        }

        private void SyncMenuCheckStates()
        {
            AppConfig cfg = _config;
            _enabledItem.Checked = _hook.IsEnabled;
            _osdItem.Checked = cfg.ShowOsd;
            _interceptMuteItem.Checked = cfg.InterceptMute;
            _startupItem.Checked = StartupManager.IsEnabled();
            _modifierHintItem.Text = FormatModifierHint(cfg.PassthroughModifier);
            _trayIcon.Text = _hook.IsEnabled
                ? "VolumeMusicControl (Aktif)"
                : "VolumeMusicControl (Devre Dışı)";
        }

        private static string FormatModifierHint(string modifier)
        {
            if (string.Equals(modifier, "None", StringComparison.OrdinalIgnoreCase))
            {
                return "Sistem Sesi Kısayolu: Kapalı";
            }

            string label = string.IsNullOrWhiteSpace(modifier) ? "Shift" : modifier;
            return label + " + Ses / Mute = Sistem Sesi";
        }

        private void OnToggleEnabled(object sender, EventArgs e)
        {
            _hook.IsEnabled = !_hook.IsEnabled;
            SyncMenuCheckStates();
        }

        private void OnToggleOsd(object sender, EventArgs e)
        {
            AppConfig cfg = _config;
            cfg.ShowOsd = !cfg.ShowOsd;
            SaveConfigSafe(cfg);
            SyncMenuCheckStates();
        }

        private void OnToggleInterceptMute(object sender, EventArgs e)
        {
            AppConfig cfg = _config;
            cfg.InterceptMute = !cfg.InterceptMute;
            _hook.ApplyBindings(cfg);
            SaveConfigSafe(cfg);
            SyncMenuCheckStates();
        }

        private void OnToggleStartup(object sender, EventArgs e)
        {
            try
            {
                bool targetState = !StartupManager.IsEnabled();
                StartupManager.SetEnabled(targetState);
            }
            catch
            {
                // Ignore registry write failures.
            }

            SyncMenuCheckStates();
        }

        private void OnOpenSettings(object sender, EventArgs e)
        {
            if (_openSettingsForm != null && !_openSettingsForm.IsDisposed)
            {
                if (_openSettingsForm.WindowState == FormWindowState.Minimized)
                {
                    _openSettingsForm.WindowState = FormWindowState.Normal;
                }
                _openSettingsForm.Activate();
                return;
            }

            using (SettingsForm form = new SettingsForm(
                _config,
                delegate(bool paused)
                {
                    _hook.IsCapturePaused = paused;
                }))
            {
                _openSettingsForm = form;
                try
                {
                    DialogResult result = form.ShowDialog();
                    if (result == DialogResult.OK && form.ResultConfig != null)
                    {
                        _config = form.ResultConfig;
                        SaveConfigSafe(_config);
                        _hook.ApplyBindings(_config);
                        SyncMenuCheckStates();
                    }
                }
                finally
                {
                    _hook.IsCapturePaused = false;
                    _openSettingsForm = null;
                }
            }

            TrimWorkingSet();
        }

        private void OnOpenConfig(object sender, EventArgs e)
        {
            try
            {
                if (!File.Exists(_configPath))
                {
                    _config.Save(_configPath);
                }

                Process.Start("notepad.exe", "\"" + _configPath + "\"");
            }
            catch
            {
                // Ignore launch failure.
            }
        }

        private void OnReloadConfig(object sender, EventArgs e)
        {
            AppConfig reloaded = AppConfig.Load(_configPath);
            _config = reloaded;
            _hook.ApplyBindings(reloaded);
            SyncMenuCheckStates();
        }

        private void SaveConfigSafe(AppConfig cfg)
        {
            try
            {
                cfg.Save(_configPath);
            }
            catch
            {
                // Ignore save errors.
            }
        }

        private void OnExit(object sender, EventArgs e)
        {
            Shutdown();
            ExitThread();
        }

        private void Shutdown()
        {
            if (_stopping)
            {
                return;
            }

            _stopping = true;

            if (_openSettingsForm != null && !_openSettingsForm.IsDisposed)
            {
                _openSettingsForm.Close();
            }

            _hook.VolumeKeyPressed -= OnVolumeKeyPressed;
            _hook.Dispose();

            _workerWake.Set();
            if (_workerThread.IsAlive)
            {
                _workerThread.Join(500);
            }
            _workerWake.Close();

            _trayIcon.Visible = false;
            _trayIcon.Dispose();

            if (_trayIconObject != null)
            {
                _trayIconObject.Dispose();
                _trayIconObject = null;
            }

            if (_trayIconHandle != IntPtr.Zero)
            {
                DestroyIcon(_trayIconHandle);
                _trayIconHandle = IntPtr.Zero;
            }

            _menu.Dispose();
            _osdForm.Dispose();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                Shutdown();
            }

            base.Dispose(disposing);
        }

        private static Icon CreateTrayIcon(out IntPtr hIcon)
        {
            using (Bitmap bmp = new Bitmap(32, 32))
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.Clear(Color.Transparent);

                using (SolidBrush bgBrush = new SolidBrush(Color.FromArgb(255, 24, 26, 32)))
                using (Pen borderPen = new Pen(Color.FromArgb(255, 62, 68, 82), 1.5f))
                {
                    g.FillEllipse(bgBrush, 1.5f, 1.5f, 29.0f, 29.0f);
                    g.DrawEllipse(borderPen, 1.5f, 1.5f, 29.0f, 29.0f);
                }

                // Speaker + sound wave in vibrant emerald green
                using (SolidBrush speakerBrush = new SolidBrush(Color.FromArgb(255, 30, 215, 96)))
                using (Pen wavePen = new Pen(Color.FromArgb(255, 30, 215, 96), 2.2f))
                {
                    wavePen.StartCap = LineCap.Round;
                    wavePen.EndCap = LineCap.Round;

                    PointF[] speaker = new PointF[]
                    {
                        new PointF(7.0f, 12.5f),
                        new PointF(11.0f, 12.5f),
                        new PointF(16.0f, 8.0f),
                        new PointF(16.0f, 24.0f),
                        new PointF(11.0f, 19.5f),
                        new PointF(7.0f, 19.5f)
                    };
                    g.FillPolygon(speakerBrush, speaker);

                    g.DrawArc(wavePen, 15.5f, 11.5f, 6.0f, 9.0f, -55, 110);
                    g.DrawArc(wavePen, 17.5f, 8.5f, 8.5f, 15.0f, -55, 110);
                }

                hIcon = bmp.GetHicon();
                return Icon.FromHandle(hIcon);
            }
        }

        private static void TrimWorkingSet()
        {
            try
            {
                using (Process current = Process.GetCurrentProcess())
                {
                    SetProcessWorkingSetSize(current.Handle, (IntPtr)(-1), (IntPtr)(-1));
                }
            }
            catch
            {
                // Non-critical optimization.
            }
        }
    }
}
