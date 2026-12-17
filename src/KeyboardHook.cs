using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace VolumeMusicControl
{
    public enum VolumeKeyAction
    {
        VolumeUp,
        VolumeDown,
        VolumeMute
    }

    public class KeyboardHook : IDisposable
    {
        public const int ReInjectExtraInfoTag = 0x564D4301;

        private const int WH_KEYBOARD_LL = 13;

        private const int WM_KEYDOWN = 0x0100;
        private const int WM_KEYUP = 0x0101;
        private const int WM_SYSKEYDOWN = 0x0104;
        private const int WM_SYSKEYUP = 0x0105;

        private const int VK_SHIFT = 0x10;
        private const int VK_CONTROL = 0x11;
        private const int VK_MENU = 0x12;

        private const uint VK_VOLUME_MUTE = 0xAD;
        private const uint VK_VOLUME_DOWN = 0xAE;
        private const uint VK_VOLUME_UP = 0xAF;

        private const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
        private const uint KEYEVENTF_KEYUP = 0x0002;

        private delegate IntPtr LowLevelKeyboardProc(int nCode, IntPtr wParam, IntPtr lParam);

        [StructLayout(LayoutKind.Sequential)]
        private struct KBDLLHOOKSTRUCT
        {
            public uint vkCode;
            public uint scanCode;
            public uint flags;
            public uint time;
            public UIntPtr dwExtraInfo;
        }

        private readonly LowLevelKeyboardProc _proc;
        private IntPtr _hookHandle;
        private bool _swallowedVolUp;
        private bool _swallowedVolDown;
        private bool _swallowedVolMute;

        public bool IsEnabled { get; set; }
        public bool InterceptMute { get; set; }
        public string PassthroughModifier { get; set; }

        public event Action<VolumeKeyAction> VolumeKeyPressed;

        public KeyboardHook()
        {
            IsEnabled = true;
            InterceptMute = false;
            PassthroughModifier = "Shift";
            _proc = new LowLevelKeyboardProc(HookCallback);
            _hookHandle = IntPtr.Zero;
        }

        public void Install()
        {
            if (_hookHandle != IntPtr.Zero)
            {
                return;
            }

            IntPtr hMod = GetModuleHandle(null);
            if (hMod == IntPtr.Zero)
            {
                hMod = GetModuleHandle("user32.dll");
            }

            _hookHandle = SetWindowsHookEx(WH_KEYBOARD_LL, _proc, hMod, 0);
            if (_hookHandle == IntPtr.Zero)
            {
                int error = Marshal.GetLastWin32Error();
                throw new Win32Exception(error, "Failed to install low-level keyboard hook.");
            }
        }

        public void Uninstall()
        {
            if (_hookHandle != IntPtr.Zero)
            {
                UnhookWindowsHookEx(_hookHandle);
                _hookHandle = IntPtr.Zero;
            }

            _swallowedVolUp = false;
            _swallowedVolDown = false;
            _swallowedVolMute = false;
        }

        public void Dispose()
        {
            Uninstall();
            GC.SuppressFinalize(this);
        }

        public static void InjectSystemVolumeKey(VolumeKeyAction action)
        {
            byte vk;
            switch (action)
            {
                case VolumeKeyAction.VolumeUp:
                    vk = (byte)VK_VOLUME_UP;
                    break;
                case VolumeKeyAction.VolumeDown:
                    vk = (byte)VK_VOLUME_DOWN;
                    break;
                case VolumeKeyAction.VolumeMute:
                    vk = (byte)VK_VOLUME_MUTE;
                    break;
                default:
                    throw new ArgumentOutOfRangeException("action");
            }

            UIntPtr extraInfo = new UIntPtr(unchecked((uint)ReInjectExtraInfoTag));
            keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY, extraInfo);
            keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, extraInfo);
        }

        private IntPtr HookCallback(int nCode, IntPtr wParam, IntPtr lParam)
        {
            if (nCode >= 0)
            {
                int msg = wParam.ToInt32();
                bool isKeyDown = (msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN);
                bool isKeyUp = (msg == WM_KEYUP || msg == WM_SYSKEYUP);

                if (isKeyDown || isKeyUp)
                {
                    KBDLLHOOKSTRUCT hookStruct = (KBDLLHOOKSTRUCT)Marshal.PtrToStructure(lParam, typeof(KBDLLHOOKSTRUCT));

                    if (unchecked((long)hookStruct.dwExtraInfo.ToUInt64()) == ReInjectExtraInfoTag)
                    {
                        return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                    }

                    uint vkCode = hookStruct.vkCode;

                    if (isKeyUp)
                    {
                        if (vkCode == VK_VOLUME_UP && _swallowedVolUp)
                        {
                            _swallowedVolUp = false;
                            return (IntPtr)1;
                        }
                        if (vkCode == VK_VOLUME_DOWN && _swallowedVolDown)
                        {
                            _swallowedVolDown = false;
                            return (IntPtr)1;
                        }
                        if (vkCode == VK_VOLUME_MUTE && _swallowedVolMute)
                        {
                            _swallowedVolMute = false;
                            return (IntPtr)1;
                        }

                        return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                    }

                    if (!IsEnabled)
                    {
                        return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                    }

                    bool isVolumeUp = (vkCode == VK_VOLUME_UP);
                    bool isVolumeDown = (vkCode == VK_VOLUME_DOWN);
                    bool isVolumeMute = (vkCode == VK_VOLUME_MUTE && InterceptMute);

                    if (isVolumeUp || isVolumeDown || isVolumeMute)
                    {
                        if (IsPassthroughModifierPressed())
                        {
                            return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                        }

                        VolumeKeyAction action;
                        if (isVolumeUp)
                        {
                            _swallowedVolUp = true;
                            action = VolumeKeyAction.VolumeUp;
                        }
                        else if (isVolumeDown)
                        {
                            _swallowedVolDown = true;
                            action = VolumeKeyAction.VolumeDown;
                        }
                        else
                        {
                            _swallowedVolMute = true;
                            action = VolumeKeyAction.VolumeMute;
                        }

                        Action<VolumeKeyAction> handler = VolumeKeyPressed;
                        if (handler != null)
                        {
                            handler(action);
                        }

                        return (IntPtr)1;
                    }
                }
            }

            return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
        }

        private bool IsPassthroughModifierPressed()
        {
            string modifier = PassthroughModifier;
            if (string.IsNullOrEmpty(modifier))
            {
                return false;
            }

            int vk;
            if (string.Equals(modifier, "Shift", StringComparison.OrdinalIgnoreCase))
            {
                vk = VK_SHIFT;
            }
            else if (string.Equals(modifier, "Alt", StringComparison.OrdinalIgnoreCase))
            {
                vk = VK_MENU;
            }
            else if (string.Equals(modifier, "Ctrl", StringComparison.OrdinalIgnoreCase))
            {
                vk = VK_CONTROL;
            }
            else
            {
                return false;
            }

            return (GetAsyncKeyState(vk) & 0x8000) != 0;
        }

        [DllImport("user32.dll", CharSet = CharSet.Auto, SetLastError = true)]
        private static extern IntPtr SetWindowsHookEx(int idHook, LowLevelKeyboardProc lpfn, IntPtr hMod, uint dwThreadId);

        [DllImport("user32.dll", CharSet = CharSet.Auto, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool UnhookWindowsHookEx(IntPtr hhk);

        [DllImport("user32.dll", CharSet = CharSet.Auto, SetLastError = true)]
        private static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);

        [DllImport("kernel32.dll", CharSet = CharSet.Auto, SetLastError = true)]
        private static extern IntPtr GetModuleHandle(string lpModuleName);

        [DllImport("user32.dll")]
        private static extern short GetAsyncKeyState(int vKey);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    }
}
