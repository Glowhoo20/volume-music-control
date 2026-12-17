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

        private int _upVk;
        private int _upModMask;
        private int _downVk;
        private int _downModMask;
        private int _muteVk;
        private int _muteModMask;
        private int _passthroughModMask;
        private string _passthroughModifier;
        private volatile bool _isCapturePaused;

        public bool IsEnabled { get; set; }
        public bool InterceptMute { get; set; }

        public bool IsCapturePaused
        {
            get { return _isCapturePaused; }
            set { _isCapturePaused = value; }
        }

        public string PassthroughModifier
        {
            get { return _passthroughModifier; }
            set
            {
                _passthroughModifier = value;
                _passthroughModMask = KeyBindingHelper.ModifierNameToMask(value);
            }
        }

        public event Action<VolumeKeyAction> VolumeKeyPressed;

        public KeyboardHook()
        {
            IsEnabled = true;
            InterceptMute = true;
            _upVk = KeyBindingHelper.VkVolumeUp;
            _upModMask = KeyBindingHelper.ModNone;
            _downVk = KeyBindingHelper.VkVolumeDown;
            _downModMask = KeyBindingHelper.ModNone;
            _muteVk = KeyBindingHelper.VkVolumeMute;
            _muteModMask = KeyBindingHelper.ModNone;
            PassthroughModifier = "Shift";
            _proc = new LowLevelKeyboardProc(HookCallback);
            _hookHandle = IntPtr.Zero;
        }

        public void ApplyBindings(AppConfig config)
        {
            if (config == null)
            {
                return;
            }

            int upVk;
            int upMod;
            KeyBindingHelper.ParseBinding(config.KeyVolumeUp, KeyBindingHelper.VkVolumeUp, out upVk, out upMod);

            int downVk;
            int downMod;
            KeyBindingHelper.ParseBinding(config.KeyVolumeDown, KeyBindingHelper.VkVolumeDown, out downVk, out downMod);

            int muteVk;
            int muteMod;
            KeyBindingHelper.ParseBinding(config.KeyVolumeMute, KeyBindingHelper.VkVolumeMute, out muteVk, out muteMod);

            _upVk = upVk;
            _upModMask = upMod;
            _downVk = downVk;
            _downModMask = downMod;
            _muteVk = muteVk;
            _muteModMask = muteMod;
            InterceptMute = config.InterceptMute;
            PassthroughModifier = config.PassthroughModifier;

            _swallowedVolUp = false;
            _swallowedVolDown = false;
            _swallowedVolMute = false;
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
                    vk = (byte)KeyBindingHelper.VkVolumeUp;
                    break;
                case VolumeKeyAction.VolumeDown:
                    vk = (byte)KeyBindingHelper.VkVolumeDown;
                    break;
                case VolumeKeyAction.VolumeMute:
                    vk = (byte)KeyBindingHelper.VkVolumeMute;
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
                if (_isCapturePaused)
                {
                    return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                }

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

                    int vkCode = unchecked((int)hookStruct.vkCode);

                    if (isKeyUp)
                    {
                        if (vkCode == _upVk && _swallowedVolUp)
                        {
                            _swallowedVolUp = false;
                            return (IntPtr)1;
                        }
                        if (vkCode == _downVk && _swallowedVolDown)
                        {
                            _swallowedVolDown = false;
                            return (IntPtr)1;
                        }
                        if (vkCode == _muteVk && _swallowedVolMute)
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

                    int curMods = GetCurrentModifierMask();

                    bool matched = false;
                    VolumeKeyAction matchedAction = VolumeKeyAction.VolumeUp;
                    int matchedReqMods = -1;

                    if (vkCode == _upVk && (curMods & _upModMask) == _upModMask)
                    {
                        matched = true;
                        matchedAction = VolumeKeyAction.VolumeUp;
                        matchedReqMods = _upModMask;
                    }

                    if (vkCode == _downVk && (curMods & _downModMask) == _downModMask)
                    {
                        if (!matched || CountBits(_downModMask) > CountBits(matchedReqMods))
                        {
                            matched = true;
                            matchedAction = VolumeKeyAction.VolumeDown;
                            matchedReqMods = _downModMask;
                        }
                    }

                    if (InterceptMute && vkCode == _muteVk && (curMods & _muteModMask) == _muteModMask)
                    {
                        if (!matched || CountBits(_muteModMask) > CountBits(matchedReqMods))
                        {
                            matched = true;
                            matchedAction = VolumeKeyAction.VolumeMute;
                            matchedReqMods = _muteModMask;
                        }
                    }

                    if (matched)
                    {
                        int passthroughMask = _passthroughModMask;
                        if (passthroughMask != KeyBindingHelper.ModNone &&
                            (matchedReqMods & passthroughMask) == 0 &&
                            (curMods & passthroughMask) == passthroughMask)
                        {
                            return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
                        }

                        if (matchedAction == VolumeKeyAction.VolumeUp)
                        {
                            _swallowedVolUp = true;
                        }
                        else if (matchedAction == VolumeKeyAction.VolumeDown)
                        {
                            _swallowedVolDown = true;
                        }
                        else
                        {
                            _swallowedVolMute = true;
                        }

                        Action<VolumeKeyAction> handler = VolumeKeyPressed;
                        if (handler != null)
                        {
                            handler(matchedAction);
                        }

                        return (IntPtr)1;
                    }
                }
            }

            return CallNextHookEx(_hookHandle, nCode, wParam, lParam);
        }

        private static int GetCurrentModifierMask()
        {
            int mask = KeyBindingHelper.ModNone;
            if ((GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0)
            {
                mask |= KeyBindingHelper.ModCtrl;
            }
            if ((GetAsyncKeyState(VK_MENU) & 0x8000) != 0)
            {
                mask |= KeyBindingHelper.ModAlt;
            }
            if ((GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0)
            {
                mask |= KeyBindingHelper.ModShift;
            }
            return mask;
        }

        private static int CountBits(int mask)
        {
            int count = 0;
            if ((mask & KeyBindingHelper.ModCtrl) != 0)
            {
                count++;
            }
            if ((mask & KeyBindingHelper.ModAlt) != 0)
            {
                count++;
            }
            if ((mask & KeyBindingHelper.ModShift) != 0)
            {
                count++;
            }
            return count;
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
