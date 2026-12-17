using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace VolumeMusicControl
{
    public sealed class SettingsForm : Form
    {
        private static readonly Color BgDark = Color.FromArgb(24, 26, 32);
        private static readonly Color SurfaceDark = Color.FromArgb(30, 33, 41);
        private static readonly Color InputDark = Color.FromArgb(40, 44, 54);
        private static readonly Color BorderDark = Color.FromArgb(62, 68, 82);
        private static readonly Color TextPrimary = Color.FromArgb(236, 240, 245);
        private static readonly Color TextSecondary = Color.FromArgb(160, 168, 184);
        private static readonly Color AccentGreen = Color.FromArgb(30, 215, 96);
        private static readonly Color AccentGreenText = Color.FromArgb(14, 22, 18);
        private static readonly Color CaptureHighlight = Color.FromArgb(255, 196, 61);

        private readonly Action<bool> _setCaptureMode;
        private readonly Font _fontRegular;
        private readonly Font _fontBold;
        private readonly Font _fontMono;
        private readonly Font _fontHint;

        private TabControl _tabControl;

        // Genel controls
        private NumericUpDown _numStepPercent;
        private CheckBox _chkInterceptMute;
        private CheckBox _chkFallbackSystem;
        private CheckBox _chkShowOsd;
        private CheckBox _chkShowTrackInOsd;
        private ComboBox _cmbPassthroughModifier;
        private Label _lblPassthroughHint;

        // Tus Atamalari controls
        private Label _lblBindUp;
        private Button _btnBindUp;
        private Label _lblBindDown;
        private Button _btnBindDown;
        private Label _lblBindMute;
        private Button _btnBindMute;
        private Label _lblCaptureStatus;

        private string _keyVolumeUp;
        private string _keyVolumeDown;
        private string _keyVolumeMute;
        private VolumeKeyAction? _capturingAction;
        private bool _captureModeActive;

        // Hedef Uygulamalar controls
        private TextBox _txtTargetProcesses;
        private CheckBox _chkMatchBrowser;
        private TextBox _txtBrowserProcesses;
        private TextBox _txtBrowserKeywords;

        public AppConfig ResultConfig { get; private set; }

        public SettingsForm(AppConfig currentConfig, Action<bool> setCaptureMode)
        {
            _setCaptureMode = setCaptureMode;

            _fontRegular = new Font("Segoe UI", 9.5f, FontStyle.Regular);
            _fontBold = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _fontMono = new Font("Consolas", 9.5f, FontStyle.Bold);
            _fontHint = new Font("Segoe UI", 8.5f, FontStyle.Regular);

            Text = "Ayarlar ve Tuş Atamaları";
            ClientSize = new Size(560, 456);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ShowInTaskbar = true;
            KeyPreview = true;
            BackColor = BgDark;
            ForeColor = TextPrimary;
            Font = _fontRegular;

            BuildUi();

            AppConfig source = currentConfig != null ? currentConfig.Clone() : new AppConfig();
            LoadFromConfig(source);
        }

        private void BuildUi()
        {
            _tabControl = new TabControl();
            _tabControl.Location = new Point(14, 14);
            _tabControl.Size = new Size(532, 382);
            _tabControl.DrawMode = TabDrawMode.OwnerDrawFixed;
            _tabControl.SizeMode = TabSizeMode.Fixed;
            _tabControl.ItemSize = new Size(168, 30);
            _tabControl.DrawItem += OnTabControlDrawItem;
            _tabControl.SelectedIndexChanged += OnTabChanged;

            TabPage tabGeneral = CreateTabPage("Genel");
            TabPage tabBindings = CreateTabPage("Tuş Atamaları");
            TabPage tabTargets = CreateTabPage("Hedef Uygulamalar");

            BuildGeneralTab(tabGeneral);
            BuildBindingsTab(tabBindings);
            BuildTargetsTab(tabTargets);

            _tabControl.TabPages.Add(tabGeneral);
            _tabControl.TabPages.Add(tabBindings);
            _tabControl.TabPages.Add(tabTargets);
            Controls.Add(_tabControl);

            Button btnResetDefaults = CreateStyledButton("Varsayılanlara Sıfırla", new Point(14, 410), new Size(168, 32), false);
            btnResetDefaults.Click += OnResetAllDefaults;

            Button btnCancel = CreateStyledButton("İptal", new Point(358, 410), new Size(88, 32), false);
            btnCancel.Click += OnCancelClick;

            Button btnSave = CreateStyledButton("Kaydet", new Point(454, 410), new Size(92, 32), true);
            btnSave.Click += OnSaveClick;

            Controls.Add(btnResetDefaults);
            Controls.Add(btnCancel);
            Controls.Add(btnSave);
        }

        private TabPage CreateTabPage(string title)
        {
            TabPage page = new TabPage(title);
            page.BackColor = SurfaceDark;
            page.ForeColor = TextPrimary;
            page.Padding = new Padding(12);
            return page;
        }

        private void BuildGeneralTab(TabPage page)
        {
            int y = 20;

            Label lblStep = new Label();
            lblStep.Text = "Ses adımı (%):";
            lblStep.Location = new Point(18, y + 3);
            lblStep.AutoSize = true;
            lblStep.ForeColor = TextPrimary;
            page.Controls.Add(lblStep);

            _numStepPercent = new NumericUpDown();
            _numStepPercent.Minimum = 1;
            _numStepPercent.Maximum = 25;
            _numStepPercent.Location = new Point(220, y);
            _numStepPercent.Size = new Size(76, 26);
            _numStepPercent.BackColor = InputDark;
            _numStepPercent.ForeColor = TextPrimary;
            _numStepPercent.BorderStyle = BorderStyle.FixedSingle;
            page.Controls.Add(_numStepPercent);

            y += 42;
            _chkInterceptMute = CreateCheckBox("Sessize alma (Mute) tuşunu müzik uygulaması için yakala", 18, y);
            page.Controls.Add(_chkInterceptMute);

            y += 34;
            _chkFallbackSystem = CreateCheckBox("Aktif müzik uygulaması yoksa Windows sesini kontrol et", 18, y);
            page.Controls.Add(_chkFallbackSystem);

            y += 34;
            _chkShowOsd = CreateCheckBox("Ses değiştirirken ekranda gösterge (OSD) göster", 18, y);
            page.Controls.Add(_chkShowOsd);

            y += 34;
            _chkShowTrackInOsd = CreateCheckBox("OSD üzerinde çalan parça bilgisini göster", 18, y);
            page.Controls.Add(_chkShowTrackInOsd);

            y += 46;
            Label lblModifier = new Label();
            lblModifier.Text = "Windows sesi geçiş tuşu:";
            lblModifier.Location = new Point(18, y + 4);
            lblModifier.AutoSize = true;
            lblModifier.ForeColor = TextPrimary;
            page.Controls.Add(lblModifier);

            _cmbPassthroughModifier = new ComboBox();
            _cmbPassthroughModifier.DropDownStyle = ComboBoxStyle.DropDownList;
            _cmbPassthroughModifier.FlatStyle = FlatStyle.Flat;
            _cmbPassthroughModifier.BackColor = InputDark;
            _cmbPassthroughModifier.ForeColor = TextPrimary;
            _cmbPassthroughModifier.Location = new Point(220, y);
            _cmbPassthroughModifier.Size = new Size(130, 26);
            _cmbPassthroughModifier.Items.AddRange(new object[] { "Shift", "Alt", "Ctrl", "None" });
            _cmbPassthroughModifier.SelectedIndexChanged += OnPassthroughModifierChanged;
            page.Controls.Add(_cmbPassthroughModifier);

            y += 38;
            _lblPassthroughHint = new Label();
            _lblPassthroughHint.Text = "Shift + Ses / Mute tuşu Windows sesini kontrol eder.";
            _lblPassthroughHint.Location = new Point(18, y);
            _lblPassthroughHint.Size = new Size(484, 34);
            _lblPassthroughHint.ForeColor = TextSecondary;
            _lblPassthroughHint.Font = _fontHint;
            page.Controls.Add(_lblPassthroughHint);
        }

        private void BuildBindingsTab(TabPage page)
        {
            Label lblIntro = new Label();
            lblIntro.Text = "Müzik sesini kontrol etmek için kullanılan tuş atamaları:";
            lblIntro.Location = new Point(18, 18);
            lblIntro.Size = new Size(486, 22);
            lblIntro.ForeColor = TextSecondary;
            page.Controls.Add(lblIntro);

            BuildBindingRow(
                page,
                56,
                "Ses Aç",
                VolumeKeyAction.VolumeUp,
                out _lblBindUp,
                out _btnBindUp);

            BuildBindingRow(
                page,
                116,
                "Ses Kıs",
                VolumeKeyAction.VolumeDown,
                out _lblBindDown,
                out _btnBindDown);

            BuildBindingRow(
                page,
                176,
                "Sessize Al (Mute)",
                VolumeKeyAction.VolumeMute,
                out _lblBindMute,
                out _btnBindMute);

            _lblCaptureStatus = new Label();
            _lblCaptureStatus.Location = new Point(18, 248);
            _lblCaptureStatus.Size = new Size(486, 56);
            _lblCaptureStatus.ForeColor = TextSecondary;
            _lblCaptureStatus.Font = _fontHint;
            _lblCaptureStatus.Text = "Bir tuş atamak için 'Tuş Ata...' düğmesine tıklayın ve istediğiniz tuş veya kombinasyona basın (örn. VolumeUp, Ctrl+F10, Alt+Up). İptal için Esc.";
            page.Controls.Add(_lblCaptureStatus);
        }

        private void BuildBindingRow(
            TabPage page,
            int y,
            string title,
            VolumeKeyAction action,
            out Label bindingLabel,
            out Button captureButton)
        {
            Label lblTitle = new Label();
            lblTitle.Text = title;
            lblTitle.Font = _fontBold;
            lblTitle.ForeColor = TextPrimary;
            lblTitle.Location = new Point(18, y + 7);
            lblTitle.Size = new Size(138, 24);
            page.Controls.Add(lblTitle);

            bindingLabel = new Label();
            bindingLabel.Location = new Point(160, y + 2);
            bindingLabel.Size = new Size(146, 30);
            bindingLabel.BackColor = InputDark;
            bindingLabel.ForeColor = AccentGreen;
            bindingLabel.Font = _fontMono;
            bindingLabel.TextAlign = ContentAlignment.MiddleCenter;
            bindingLabel.BorderStyle = BorderStyle.FixedSingle;
            page.Controls.Add(bindingLabel);

            captureButton = CreateStyledButton("Tuş Ata...", new Point(316, y + 1), new Size(96, 32), false);
            VolumeKeyAction capturedAction = action;
            captureButton.Click += delegate
            {
                OnCaptureButtonClick(capturedAction);
            };
            page.Controls.Add(captureButton);

            Button btnDefault = CreateStyledButton("Varsayılan", new Point(420, y + 1), new Size(86, 32), false);
            btnDefault.Click += delegate
            {
                OnResetSingleBinding(capturedAction);
            };
            page.Controls.Add(btnDefault);
        }

        private void BuildTargetsTab(TabPage page)
        {
            Label lblTargets = new Label();
            lblTargets.Text = "Hedef müzik uygulamaları (her satırda bir işlem adı):";
            lblTargets.Location = new Point(16, 12);
            lblTargets.AutoSize = true;
            lblTargets.ForeColor = TextPrimary;
            page.Controls.Add(lblTargets);

            _txtTargetProcesses = CreateMultilineTextBox(new Point(16, 34), new Size(490, 90));
            page.Controls.Add(_txtTargetProcesses);

            _chkMatchBrowser = CreateCheckBox("Tarayıcı sekmelerini pencere başlığına göre eşleştir", 16, 134);
            _chkMatchBrowser.CheckedChanged += OnMatchBrowserCheckedChanged;
            page.Controls.Add(_chkMatchBrowser);

            Label lblBrowsers = new Label();
            lblBrowsers.Text = "Tarayıcı işlemleri (her satırda bir işlem adı):";
            lblBrowsers.Location = new Point(16, 166);
            lblBrowsers.AutoSize = true;
            lblBrowsers.ForeColor = TextPrimary;
            page.Controls.Add(lblBrowsers);

            _txtBrowserProcesses = CreateMultilineTextBox(new Point(16, 188), new Size(236, 136));
            page.Controls.Add(_txtBrowserProcesses);

            Label lblKeywords = new Label();
            lblKeywords.Text = "Pencere başlığı anahtar kelimeleri:";
            lblKeywords.Location = new Point(268, 166);
            lblKeywords.AutoSize = true;
            lblKeywords.ForeColor = TextPrimary;
            page.Controls.Add(lblKeywords);

            _txtBrowserKeywords = CreateMultilineTextBox(new Point(268, 188), new Size(238, 136));
            page.Controls.Add(_txtBrowserKeywords);
        }

        private CheckBox CreateCheckBox(string text, int x, int y)
        {
            CheckBox chk = new CheckBox();
            chk.Text = text;
            chk.Location = new Point(x, y);
            chk.AutoSize = true;
            chk.ForeColor = TextPrimary;
            chk.BackColor = SurfaceDark;
            return chk;
        }

        private TextBox CreateMultilineTextBox(Point location, Size size)
        {
            TextBox tb = new TextBox();
            tb.Multiline = true;
            tb.ScrollBars = ScrollBars.Vertical;
            tb.AcceptsReturn = true;
            tb.Location = location;
            tb.Size = size;
            tb.BackColor = InputDark;
            tb.ForeColor = TextPrimary;
            tb.BorderStyle = BorderStyle.FixedSingle;
            tb.Font = _fontRegular;
            return tb;
        }

        private Button CreateStyledButton(string text, Point location, Size size, bool isPrimary)
        {
            Button btn = new Button();
            btn.Text = text;
            btn.Location = location;
            btn.Size = size;
            btn.FlatStyle = FlatStyle.Flat;
            btn.FlatAppearance.BorderSize = 1;
            btn.Cursor = Cursors.Hand;

            if (isPrimary)
            {
                btn.BackColor = AccentGreen;
                btn.ForeColor = AccentGreenText;
                btn.Font = _fontBold;
                btn.FlatAppearance.BorderColor = AccentGreen;
            }
            else
            {
                btn.BackColor = InputDark;
                btn.ForeColor = TextPrimary;
                btn.Font = _fontRegular;
                btn.FlatAppearance.BorderColor = BorderDark;
            }

            return btn;
        }

        private void OnTabControlDrawItem(object sender, DrawItemEventArgs e)
        {
            TabPage page = _tabControl.TabPages[e.Index];
            bool selected = (e.Index == _tabControl.SelectedIndex);
            Rectangle bounds = e.Bounds;

            using (SolidBrush bgBrush = new SolidBrush(selected ? SurfaceDark : BgDark))
            using (SolidBrush textBrush = new SolidBrush(selected ? AccentGreen : TextSecondary))
            using (Pen borderPen = new Pen(BorderDark))
            {
                e.Graphics.FillRectangle(bgBrush, bounds);
                e.Graphics.DrawRectangle(borderPen, bounds.X, bounds.Y, bounds.Width - 1, bounds.Height - 1);

                StringFormat sf = new StringFormat();
                sf.Alignment = StringAlignment.Center;
                sf.LineAlignment = StringAlignment.Center;
                e.Graphics.DrawString(page.Text, selected ? _fontBold : _fontRegular, textBrush, bounds, sf);
                sf.Dispose();
            }
        }

        private void LoadFromConfig(AppConfig cfg)
        {
            int clampedStep = cfg.StepPercent;
            if (clampedStep < 1)
            {
                clampedStep = 1;
            }
            else if (clampedStep > 25)
            {
                clampedStep = 25;
            }

            _numStepPercent.Value = clampedStep;
            _chkInterceptMute.Checked = cfg.InterceptMute;
            _chkFallbackSystem.Checked = cfg.FallbackToSystemVolume;
            _chkShowOsd.Checked = cfg.ShowOsd;
            _chkShowTrackInOsd.Checked = cfg.ShowTrackInOsd;

            int modIdx = _cmbPassthroughModifier.Items.IndexOf(cfg.PassthroughModifier);
            _cmbPassthroughModifier.SelectedIndex = modIdx >= 0 ? modIdx : 0;
            UpdatePassthroughHint();

            _keyVolumeUp = KeyBindingHelper.NormalizeBinding(cfg.KeyVolumeUp, KeyBindingHelper.VkVolumeUp);
            _keyVolumeDown = KeyBindingHelper.NormalizeBinding(cfg.KeyVolumeDown, KeyBindingHelper.VkVolumeDown);
            _keyVolumeMute = KeyBindingHelper.NormalizeBinding(cfg.KeyVolumeMute, KeyBindingHelper.VkVolumeMute);
            RefreshBindingLabels();

            _txtTargetProcesses.Text = JoinLines(cfg.TargetProcesses);
            _chkMatchBrowser.Checked = cfg.MatchBrowserByWindowTitle;
            _txtBrowserProcesses.Text = JoinLines(cfg.BrowserProcesses);
            _txtBrowserKeywords.Text = JoinLines(cfg.BrowserWindowTitleKeywords);
            UpdateBrowserInputsEnabled();
        }

        private void UpdatePassthroughHint()
        {
            string selected = _cmbPassthroughModifier.SelectedItem as string;
            if (string.Equals(selected, "None", StringComparison.OrdinalIgnoreCase))
            {
                _lblPassthroughHint.Text = "Windows sesi geçiş tuşu kapalı.";
            }
            else
            {
                string label = string.IsNullOrWhiteSpace(selected) ? "Shift" : selected;
                _lblPassthroughHint.Text = label + " + Ses / Mute tuşu Windows sesini kontrol eder.";
            }
        }

        private void OnPassthroughModifierChanged(object sender, EventArgs e)
        {
            UpdatePassthroughHint();
        }

        private void OnMatchBrowserCheckedChanged(object sender, EventArgs e)
        {
            UpdateBrowserInputsEnabled();
        }

        private void UpdateBrowserInputsEnabled()
        {
            bool enabled = _chkMatchBrowser.Checked;
            _txtBrowserProcesses.Enabled = enabled;
            _txtBrowserKeywords.Enabled = enabled;
        }

        private void OnTabChanged(object sender, EventArgs e)
        {
            CancelCapture();
        }

        private void OnCaptureButtonClick(VolumeKeyAction action)
        {
            if (_capturingAction.HasValue && _capturingAction.Value == action)
            {
                CancelCapture();
                return;
            }

            StartCapture(action);
        }

        private void StartCapture(VolumeKeyAction action)
        {
            _capturingAction = action;
            SetCaptureMode(true);
            RefreshBindingLabels();
            _lblCaptureStatus.ForeColor = CaptureHighlight;
            _lblCaptureStatus.Text = "Yeni tuşa veya kombinasyona basın... (İptal etmek için Esc tuşuna basın)";
        }

        private void CancelCapture()
        {
            bool wasCapturing = _capturingAction.HasValue || _captureModeActive;
            _capturingAction = null;
            SetCaptureMode(false);
            if (wasCapturing && !IsDisposed)
            {
                RefreshBindingLabels();
                _lblCaptureStatus.ForeColor = TextSecondary;
                _lblCaptureStatus.Text = "Bir tuş atamak için 'Tuş Ata...' düğmesine tıklayın ve istediğiniz tuş veya kombinasyona basın (örn. VolumeUp, Ctrl+F10, Alt+Up). İptal için Esc.";
            }
        }

        private void SetCaptureMode(bool active)
        {
            if (_captureModeActive == active)
            {
                return;
            }

            _captureModeActive = active;
            if (_setCaptureMode != null)
            {
                _setCaptureMode(active);
            }
        }

        private void OnResetSingleBinding(VolumeKeyAction action)
        {
            CancelCapture();
            switch (action)
            {
                case VolumeKeyAction.VolumeUp:
                    _keyVolumeUp = "VolumeUp";
                    break;
                case VolumeKeyAction.VolumeDown:
                    _keyVolumeDown = "VolumeDown";
                    break;
                case VolumeKeyAction.VolumeMute:
                    _keyVolumeMute = "VolumeMute";
                    break;
            }
            RefreshBindingLabels();
        }

        private void RefreshBindingLabels()
        {
            UpdateBindingRowVisual(VolumeKeyAction.VolumeUp, _lblBindUp, _btnBindUp, _keyVolumeUp);
            UpdateBindingRowVisual(VolumeKeyAction.VolumeDown, _lblBindDown, _btnBindDown, _keyVolumeDown);
            UpdateBindingRowVisual(VolumeKeyAction.VolumeMute, _lblBindMute, _btnBindMute, _keyVolumeMute);
        }

        private void UpdateBindingRowVisual(VolumeKeyAction action, Label lbl, Button btn, string binding)
        {
            bool isCapturingThis = _capturingAction.HasValue && _capturingAction.Value == action;
            if (isCapturingThis)
            {
                lbl.Text = "Tuş bekleniyor...";
                lbl.ForeColor = CaptureHighlight;
                btn.Text = "İptal";
                btn.FlatAppearance.BorderColor = CaptureHighlight;
            }
            else
            {
                lbl.Text = binding;
                lbl.ForeColor = AccentGreen;
                btn.Text = "Tuş Ata...";
                btn.FlatAppearance.BorderColor = BorderDark;
            }
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (_capturingAction.HasValue)
            {
                HandleCapturedKey(keyData);
                return true;
            }

            return base.ProcessCmdKey(ref msg, keyData);
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (_capturingAction.HasValue)
            {
                HandleCapturedKey(e.KeyData);
                e.Handled = true;
                e.SuppressKeyPress = true;
                return;
            }

            base.OnKeyDown(e);
        }

        private void HandleCapturedKey(Keys keyData)
        {
            if (!_capturingAction.HasValue)
            {
                return;
            }

            Keys keyCode = keyData & Keys.KeyCode;
            int vk = (int)keyCode;

            if (keyCode == Keys.Escape)
            {
                CancelCapture();
                return;
            }

            if (vk <= 0 || vk > 0xFE || KeyBindingHelper.IsModifierVk(vk))
            {
                return;
            }

            int modMask = KeyBindingHelper.ModNone;
            if ((keyData & Keys.Control) == Keys.Control)
            {
                modMask |= KeyBindingHelper.ModCtrl;
            }
            if ((keyData & Keys.Alt) == Keys.Alt)
            {
                modMask |= KeyBindingHelper.ModAlt;
            }
            if ((keyData & Keys.Shift) == Keys.Shift)
            {
                modMask |= KeyBindingHelper.ModShift;
            }

            string formatted = KeyBindingHelper.FormatBinding(vk, modMask);
            VolumeKeyAction target = _capturingAction.Value;
            switch (target)
            {
                case VolumeKeyAction.VolumeUp:
                    _keyVolumeUp = formatted;
                    break;
                case VolumeKeyAction.VolumeDown:
                    _keyVolumeDown = formatted;
                    break;
                case VolumeKeyAction.VolumeMute:
                    _keyVolumeMute = formatted;
                    break;
            }

            CancelCapture();
        }

        private void OnResetAllDefaults(object sender, EventArgs e)
        {
            CancelCapture();
            LoadFromConfig(new AppConfig());
        }

        private void OnCancelClick(object sender, EventArgs e)
        {
            CancelCapture();
            DialogResult = DialogResult.Cancel;
            Close();
        }

        private void OnSaveClick(object sender, EventArgs e)
        {
            CancelCapture();

            AppConfig cfg = new AppConfig();
            cfg.StepPercent = (int)_numStepPercent.Value;
            cfg.InterceptMute = _chkInterceptMute.Checked;
            cfg.FallbackToSystemVolume = _chkFallbackSystem.Checked;
            cfg.ShowOsd = _chkShowOsd.Checked;
            cfg.ShowTrackInOsd = _chkShowTrackInOsd.Checked;
            cfg.PassthroughModifier = (_cmbPassthroughModifier.SelectedItem as string) ?? "Shift";
            cfg.KeyVolumeUp = _keyVolumeUp;
            cfg.KeyVolumeDown = _keyVolumeDown;
            cfg.KeyVolumeMute = _keyVolumeMute;
            cfg.TargetProcesses = SplitLines(_txtTargetProcesses.Text);
            cfg.MatchBrowserByWindowTitle = _chkMatchBrowser.Checked;
            cfg.BrowserProcesses = SplitLines(_txtBrowserProcesses.Text);
            cfg.BrowserWindowTitleKeywords = SplitLines(_txtBrowserKeywords.Text);
            cfg.Normalize();

            ResultConfig = cfg;
            DialogResult = DialogResult.OK;
            Close();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            CancelCapture();
            base.OnFormClosing(e);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            CancelCapture();
            base.OnFormClosed(e);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                CancelCapture();
                _fontRegular.Dispose();
                _fontBold.Dispose();
                _fontMono.Dispose();
                _fontHint.Dispose();
            }

            base.Dispose(disposing);
        }

        private static string JoinLines(string[] items)
        {
            if (items == null || items.Length == 0)
            {
                return string.Empty;
            }

            return string.Join(Environment.NewLine, items);
        }

        private static string[] SplitLines(string text)
        {
            if (string.IsNullOrWhiteSpace(text))
            {
                return new string[0];
            }

            string[] raw = text.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            List<string> list = new List<string>(raw.Length);
            for (int i = 0; i < raw.Length; i++)
            {
                string trimmed = raw[i].Trim();
                if (trimmed.Length > 0)
                {
                    list.Add(trimmed);
                }
            }

            return list.ToArray();
        }
    }
}
