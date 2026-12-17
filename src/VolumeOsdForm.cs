using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace VolumeMusicControl
{
    public class VolumeOsdForm : Form
    {
        private const int PillWidth = 304;
        private const int PillHeight = 76;
        private const int CornerRadius = 14;
        private const int HideDelayMs = 1200;

        private const int WS_EX_TRANSPARENT = 0x00000020;
        private const int WS_EX_TOOLWINDOW = 0x00000080;
        private const int WS_EX_TOPMOST = 0x00000008;
        private const int WS_EX_LAYERED = 0x00080000;
        private const int WS_EX_NOACTIVATE = 0x08000000;

        private const int SW_SHOWNOACTIVATE = 4;
        private static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
        private const uint SWP_NOSIZE = 0x0001;
        private const uint SWP_NOMOVE = 0x0002;
        private const uint SWP_NOACTIVATE = 0x0010;
        private const uint SWP_SHOWWINDOW = 0x0040;

        private const byte AC_SRC_OVER = 0x00;
        private const byte AC_SRC_ALPHA = 0x01;
        private const int ULW_ALPHA = 0x02;

        private readonly Timer _hideTimer;
        private readonly Font _titleFont;
        private readonly Font _appFont;
        private readonly Font _trackFont;
        private readonly Font _percentFont;

        [StructLayout(LayoutKind.Sequential)]
        private struct POINT
        {
            public int x;
            public int y;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct SIZE
        {
            public int cx;
            public int cy;
        }

        [StructLayout(LayoutKind.Sequential, Pack = 1)]
        private struct BLENDFUNCTION
        {
            public byte BlendOp;
            public byte BlendFlags;
            public byte SourceConstantAlpha;
            public byte AlphaFormat;
        }

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool UpdateLayeredWindow(
            IntPtr hwnd,
            IntPtr hdcDst,
            ref POINT pptDst,
            ref SIZE psize,
            IntPtr hdcSrc,
            ref POINT pptSrc,
            int crKey,
            ref BLENDFUNCTION pblend,
            int dwFlags);

        [DllImport("user32.dll")]
        private static extern IntPtr GetDC(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

        [DllImport("gdi32.dll")]
        private static extern IntPtr CreateCompatibleDC(IntPtr hDC);

        [DllImport("gdi32.dll")]
        private static extern bool DeleteDC(IntPtr hdc);

        [DllImport("gdi32.dll")]
        private static extern IntPtr SelectObject(IntPtr hDC, IntPtr hObject);

        [DllImport("gdi32.dll")]
        private static extern bool DeleteObject(IntPtr hObject);

        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool SetWindowPos(
            IntPtr hWnd,
            IntPtr hWndInsertAfter,
            int X,
            int Y,
            int cx,
            int cy,
            uint uFlags);

        public VolumeOsdForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            TopMost = true;
            Size = new Size(PillWidth, PillHeight);

            _titleFont = new Font("Segoe UI", 9.5f, FontStyle.Regular, GraphicsUnit.Point);
            _appFont = new Font("Segoe UI", 8.0f, FontStyle.Regular, GraphicsUnit.Point);
            _trackFont = new Font("Segoe UI Semibold", 9.25f, FontStyle.Regular, GraphicsUnit.Point);
            _percentFont = new Font("Segoe UI", 9.5f, FontStyle.Bold, GraphicsUnit.Point);

            _hideTimer = new Timer();
            _hideTimer.Interval = HideDelayMs;
            _hideTimer.Tick += OnHideTimerTick;
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_TRANSPARENT;
                return cp;
            }
        }

        public void EnsureHandle()
        {
            if (!IsHandleCreated)
            {
                CreateHandle();
            }
        }

        public void ShowVolume(string title, int percent, bool isMuted)
        {
            ShowVolume(title, percent, isMuted, string.Empty);
        }

        public void ShowVolume(string title, int percent, bool isMuted, string track)
        {
            if (IsDisposed)
            {
                return;
            }

            EnsureHandle();

            if (percent < 0)
            {
                percent = 0;
            }
            else if (percent > 100)
            {
                percent = 100;
            }

            string displayTitle = string.IsNullOrWhiteSpace(title) ? "M\u00FCzik" : title.Trim();
            string displayTrack = string.IsNullOrWhiteSpace(track) ? string.Empty : track.Trim();

            Rectangle workArea = Screen.PrimaryScreen.WorkingArea;
            int x = workArea.Left + (workArea.Width - PillWidth) / 2;
            int y = workArea.Bottom - PillHeight - 28;
            Location = new Point(x, y);

            using (Bitmap bitmap = RenderPillBitmap(displayTitle, percent, isMuted, displayTrack))
            {
                ApplyLayeredBitmap(bitmap, x, y);
            }

            if (!Visible)
            {
                ShowWindow(Handle, SW_SHOWNOACTIVATE);
            }

            SetWindowPos(
                Handle,
                HWND_TOPMOST,
                x,
                y,
                PillWidth,
                PillHeight,
                SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOMOVE | SWP_NOSIZE);

            _hideTimer.Stop();
            _hideTimer.Start();
        }

        private void OnHideTimerTick(object sender, EventArgs e)
        {
            _hideTimer.Stop();
            Hide();
        }

        private Bitmap RenderPillBitmap(string title, int percent, bool isMuted, string track)
        {
            Bitmap bmp = new Bitmap(PillWidth, PillHeight, PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.Clear(Color.Transparent);

                RectangleF bgRect = new RectangleF(0.5f, 0.5f, PillWidth - 1.0f, PillHeight - 1.0f);
                using (GraphicsPath bgPath = CreateRoundedRectPath(bgRect, CornerRadius))
                using (SolidBrush bgBrush = new SolidBrush(Color.FromArgb(232, 22, 23, 28)))
                using (Pen borderPen = new Pen(Color.FromArgb(64, 255, 255, 255), 1.0f))
                {
                    g.FillPath(bgBrush, bgPath);
                    g.DrawPath(borderPen, bgPath);
                }

                // Speaker icon on the left (vertically centered in 76px pill)
                DrawSpeakerIcon(g, 14, 26, isMuted, percent == 0);

                // Title, optional active track, & percentage text
                string valueText = isMuted ? "Sessiz" : ("%" + percent.ToString());
                Color accentColor = isMuted
                    ? Color.FromArgb(255, 160, 165, 175)
                    : Color.FromArgb(255, 30, 215, 96);

                float textLeft = 46.0f;
                float textRight = PillWidth - 14.0f;
                SizeF valueSize = g.MeasureString(valueText, _percentFont);
                float valueWidth = valueSize.Width + 4.0f;
                float titleWidth = Math.Max(40.0f, textRight - textLeft - valueWidth - 4.0f);
                bool hasTrack = !string.IsNullOrEmpty(track);

                using (SolidBrush valueBrush = new SolidBrush(isMuted ? Color.FromArgb(255, 248, 113, 113) : Color.FromArgb(255, 255, 255, 255)))
                using (StringFormat leftEllipsisFormat = new StringFormat())
                using (StringFormat valueFormat = new StringFormat())
                {
                    leftEllipsisFormat.Trimming = StringTrimming.EllipsisCharacter;
                    leftEllipsisFormat.FormatFlags = StringFormatFlags.NoWrap;
                    leftEllipsisFormat.HotkeyPrefix = HotkeyPrefix.None;
                    leftEllipsisFormat.LineAlignment = StringAlignment.Center;

                    valueFormat.Alignment = StringAlignment.Far;
                    valueFormat.FormatFlags = StringFormatFlags.NoWrap;
                    valueFormat.HotkeyPrefix = HotkeyPrefix.None;
                    valueFormat.LineAlignment = StringAlignment.Center;

                    if (hasTrack)
                    {
                        // Row 1: subtle app name (left) + bold percentage (right)
                        using (SolidBrush appBrush = new SolidBrush(Color.FromArgb(220, 156, 163, 175)))
                        using (SolidBrush trackBrush = new SolidBrush(Color.FromArgb(255, 245, 247, 250)))
                        {
                            RectangleF appRect = new RectangleF(textLeft, 9.0f, titleWidth, 17.0f);
                            RectangleF valueRect = new RectangleF(textRight - valueWidth, 8.0f, valueWidth, 18.0f);
                            RectangleF trackRectText = new RectangleF(textLeft, 27.0f, PillWidth - textLeft - 16.0f, 20.0f);

                            g.DrawString(title, _appFont, appBrush, appRect, leftEllipsisFormat);
                            g.DrawString(valueText, _percentFont, valueBrush, valueRect, valueFormat);
                            g.DrawString(track, _trackFont, trackBrush, trackRectText, leftEllipsisFormat);
                        }
                    }
                    else
                    {
                        // Clean vertically balanced 2-row layout when no track is active
                        using (SolidBrush titleBrush = new SolidBrush(Color.FromArgb(245, 240, 242, 245)))
                        {
                            RectangleF titleRect = new RectangleF(textLeft, 18.0f, titleWidth, 20.0f);
                            RectangleF valueRect = new RectangleF(textRight - valueWidth, 18.0f, valueWidth, 20.0f);

                            g.DrawString(title, _titleFont, titleBrush, titleRect, leftEllipsisFormat);
                            g.DrawString(valueText, _percentFont, valueBrush, valueRect, valueFormat);
                        }
                    }
                }

                // Progress bar track + fill
                float barLeft = 46.0f;
                float barTop = hasTrack ? 56.0f : 48.0f;
                float barWidth = PillWidth - barLeft - 16.0f;
                float barHeight = 6.0f;

                RectangleF trackRect = new RectangleF(barLeft, barTop, barWidth, barHeight);
                using (GraphicsPath trackPath = CreateRoundedRectPath(trackRect, 3.0f))
                using (SolidBrush trackBrush = new SolidBrush(Color.FromArgb(55, 255, 255, 255)))
                {
                    g.FillPath(trackBrush, trackPath);
                }

                float fillWidth = (barWidth * percent) / 100.0f;
                if (fillWidth > 0.5f)
                {
                    if (fillWidth < barHeight)
                    {
                        fillWidth = barHeight;
                    }
                    if (fillWidth > barWidth)
                    {
                        fillWidth = barWidth;
                    }

                    RectangleF fillRect = new RectangleF(barLeft, barTop, fillWidth, barHeight);
                    using (GraphicsPath fillPath = CreateRoundedRectPath(fillRect, 3.0f))
                    using (SolidBrush fillBrush = new SolidBrush(accentColor))
                    {
                        g.FillPath(fillBrush, fillPath);
                    }
                }
            }

            return bmp;
        }

        private static void DrawSpeakerIcon(Graphics g, float x, float y, bool isMuted, bool isZero)
        {
            Color iconColor = isMuted
                ? Color.FromArgb(255, 248, 113, 113)
                : Color.FromArgb(255, 235, 240, 245);

            using (SolidBrush brush = new SolidBrush(iconColor))
            using (Pen pen = new Pen(iconColor, 1.7f))
            {
                pen.StartCap = LineCap.Round;
                pen.EndCap = LineCap.Round;

                PointF[] speakerPoly = new PointF[]
                {
                    new PointF(x + 1.0f, y + 8.0f),
                    new PointF(x + 5.0f, y + 8.0f),
                    new PointF(x + 10.5f, y + 3.0f),
                    new PointF(x + 10.5f, y + 21.0f),
                    new PointF(x + 5.0f, y + 16.0f),
                    new PointF(x + 1.0f, y + 16.0f)
                };
                g.FillPolygon(brush, speakerPoly);

                if (isMuted)
                {
                    g.DrawLine(pen, x + 13.5f, y + 8.5f, x + 19.0f, y + 15.5f);
                    g.DrawLine(pen, x + 19.0f, y + 8.5f, x + 13.5f, y + 15.5f);
                }
                else if (!isZero)
                {
                    g.DrawArc(pen, x + 10.0f, y + 7.5f, 5.5f, 9.0f, -55, 110);
                    g.DrawArc(pen, x + 11.0f, y + 4.5f, 9.0f, 15.0f, -55, 110);
                }
            }
        }

        private static GraphicsPath CreateRoundedRectPath(RectangleF bounds, float radius)
        {
            GraphicsPath path = new GraphicsPath();
            float diameter = radius * 2.0f;
            if (diameter > bounds.Width)
            {
                diameter = bounds.Width;
            }
            if (diameter > bounds.Height)
            {
                diameter = bounds.Height;
            }

            RectangleF arc = new RectangleF(bounds.Location, new SizeF(diameter, diameter));
            path.AddArc(arc, 180, 90);
            arc.X = bounds.Right - diameter;
            path.AddArc(arc, 270, 90);
            arc.Y = bounds.Bottom - diameter;
            path.AddArc(arc, 0, 90);
            arc.X = bounds.Left;
            path.AddArc(arc, 90, 90);
            path.CloseFigure();
            return path;
        }

        private void ApplyLayeredBitmap(Bitmap bitmap, int x, int y)
        {
            IntPtr screenDc = IntPtr.Zero;
            IntPtr memDc = IntPtr.Zero;
            IntPtr hBitmap = IntPtr.Zero;
            IntPtr oldBitmap = IntPtr.Zero;

            try
            {
                screenDc = GetDC(IntPtr.Zero);
                memDc = CreateCompatibleDC(screenDc);
                hBitmap = bitmap.GetHbitmap(Color.FromArgb(0));
                oldBitmap = SelectObject(memDc, hBitmap);

                SIZE size = new SIZE();
                size.cx = bitmap.Width;
                size.cy = bitmap.Height;

                POINT topPos = new POINT();
                topPos.x = x;
                topPos.y = y;

                POINT srcPos = new POINT();
                srcPos.x = 0;
                srcPos.y = 0;

                BLENDFUNCTION blend = new BLENDFUNCTION();
                blend.BlendOp = AC_SRC_OVER;
                blend.BlendFlags = 0;
                blend.SourceConstantAlpha = 255;
                blend.AlphaFormat = AC_SRC_ALPHA;

                UpdateLayeredWindow(
                    Handle,
                    screenDc,
                    ref topPos,
                    ref size,
                    memDc,
                    ref srcPos,
                    0,
                    ref blend,
                    ULW_ALPHA);
            }
            finally
            {
                if (oldBitmap != IntPtr.Zero)
                {
                    SelectObject(memDc, oldBitmap);
                }
                if (hBitmap != IntPtr.Zero)
                {
                    DeleteObject(hBitmap);
                }
                if (memDc != IntPtr.Zero)
                {
                    DeleteDC(memDc);
                }
                if (screenDc != IntPtr.Zero)
                {
                    ReleaseDC(IntPtr.Zero, screenDc);
                }
            }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                _hideTimer.Stop();
                _hideTimer.Dispose();
                _titleFont.Dispose();
                _appFont.Dispose();
                _trackFont.Dispose();
                _percentFont.Dispose();
            }

            base.Dispose(disposing);
        }
    }
}
