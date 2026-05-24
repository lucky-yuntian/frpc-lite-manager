using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.NetworkInformation;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Forms;
using Microsoft.Win32;
using System.Windows.Threading;

namespace FrpcServiceConsole;

public partial class MainWindow : Window
{
    private readonly NotifyIcon _trayIcon;
    private readonly DispatcherTimer _refreshTimer;
    private readonly HttpClient _http = new();
    private readonly string _rootDir;
    private readonly string _pythonExe;
    private readonly string _appPy;
    private readonly string _statePath;
    private readonly string _servicePidPath;
    private readonly string _managerLogPath;
    private readonly string _managerStdoutLogPath;
    private readonly string _managerStderrLogPath;
    private readonly string _frpcProcessLogPath;
    private int _servicePort = 5198;
    private readonly string _serviceHost = "127.0.0.1";
    private readonly bool _startHidden;
    private readonly string _autostartKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private readonly ObservableCollection<StatusItem> _statusItems = new();
    private Process? _serviceProcess;
    private int? _servicePid;
    private bool _closeToTray = true;
    private bool _silentStart;
    private bool _supplyingUiState;

    public MainWindow(bool startHidden = false)
    {
        InitializeComponent();
        _startHidden = startHidden;
        _rootDir = FindProjectRoot();
        _pythonExe = Path.Combine(_rootDir, ".venv", "Scripts", "python.exe");
        _appPy = Path.Combine(_rootDir, "app.py");
        _statePath = Path.Combine(_rootDir, ".local", "console-state.json");
        _servicePidPath = Path.Combine(_rootDir, ".local", "console-service.pid");
        _managerLogPath = Path.Combine(_rootDir, ".local", "manager.log");
        _managerStdoutLogPath = Path.Combine(_rootDir, ".local", "manager.stdout.log");
        _managerStderrLogPath = Path.Combine(_rootDir, ".local", "manager.stderr.log");
        _frpcProcessLogPath = Path.Combine(_rootDir, ".local", "frpc-process.log");
        _trayIcon = CreateTrayIcon();
        _refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _refreshTimer.Tick += async (_, _) => await RefreshStateAsync();
        StatusList.ItemsSource = _statusItems;
        Loaded += async (_, _) => await InitializeAsync();
    }

    private async Task InitializeAsync()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(_statePath)!);
        LoadLocalSettings();
        ApplyAutostartUi();
        await RefreshStateAsync();
        _refreshTimer.Start();

        if (_silentStart || _startHidden)
        {
            Hide();
            ShowInTaskbar = false;
        }
    }

    private static string FindProjectRoot()
    {
        var dir = AppContext.BaseDirectory;
        for (var i = 0; i < 6 && dir is not null; i++)
        {
            var candidate = Path.GetFullPath(Path.Combine(dir, ".."));
            if (File.Exists(Path.Combine(candidate, "app.py")))
                return candidate;
            dir = candidate;
        }
        return AppContext.BaseDirectory;
    }

    private NotifyIcon CreateTrayIcon()
    {
        var iconPath = Path.Combine(AppContext.BaseDirectory, "Assets", "frp.ico");
        var icon = File.Exists(iconPath) ? new System.Drawing.Icon(iconPath) : System.Drawing.SystemIcons.Application;
        var notify = new NotifyIcon
        {
            Icon = icon,
            Text = "FRP 服务控制台",
            Visible = true,
            ContextMenuStrip = new ContextMenuStrip()
        };
        notify.ContextMenuStrip.Items.Add("打开", null, (_, _) => Dispatcher.Invoke(ShowFromTray));
        notify.ContextMenuStrip.Items.Add("退出", null, (_, _) => Dispatcher.Invoke(ExitApplication));
        notify.DoubleClick += (_, _) => Dispatcher.Invoke(ShowFromTray);
        return notify;
    }

    private void ShowFromTray()
    {
        Show();
        ShowInTaskbar = true;
        WindowState = WindowState.Normal;
        Activate();
    }

    private void ExitApplication()
    {
        _refreshTimer.Stop();
        _trayIcon.Visible = false;
        _trayIcon.Dispose();
        _http.Dispose();
        CloseToTray = false;
        Close();
    }

    private bool CloseToTray
    {
        get => _closeToTray;
        set => _closeToTray = value;
    }

    private void Window_Loaded(object sender, RoutedEventArgs e)
    {
        var hwnd = new System.Windows.Interop.WindowInteropHelper(this).Handle;
        if (hwnd != IntPtr.Zero)
        {
            var source = System.Windows.Interop.HwndSource.FromHwnd(hwnd);
            source?.AddHook(WndProc);
        }
    }

    private IntPtr WndProc(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam, ref bool handled)
    {
        const int WM_SYSCOMMAND = 0x0112;
        const int SC_MINIMIZE = 0xF020;
        if (msg == WM_SYSCOMMAND && wParam.ToInt32() == SC_MINIMIZE)
        {
            HideToTray();
            handled = true;
        }
        return IntPtr.Zero;
    }

    private void Window_StateChanged(object? sender, EventArgs e)
    {
        if (WindowState == WindowState.Minimized)
            HideToTray();
    }

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        if (CloseToTray)
        {
            e.Cancel = true;
            HideToTray();
        }
    }

    private void HideToTray()
    {
        Hide();
        ShowInTaskbar = false;
        _trayIcon.ShowBalloonTip(1500, "FRP 服务控制台", "已最小化到托盘", ToolTipIcon.Info);
    }

    private void CloseButton_Click(object sender, RoutedEventArgs e)
    {
        HideToTray();
    }

    private void TitleBar_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ButtonState == MouseButtonState.Pressed)
            DragMove();
    }

    private async void StartButton_Click(object sender, RoutedEventArgs e) => await StartServiceAsync();
    private async void StopButton_Click(object sender, RoutedEventArgs e) => await StopServiceAsync();
    private async void RestartButton_Click(object sender, RoutedEventArgs e) => await RestartServiceAsync();
    private void ToggleAdvanced_Click(object sender, RoutedEventArgs e) => AdvancedExpander.IsExpanded = !AdvancedExpander.IsExpanded;
    private async void ViewLogsButton_Click(object sender, RoutedEventArgs e) => await ShowLogsAsync();
    private async void RefreshLogsButton_Click(object sender, RoutedEventArgs e) => await LoadLogsIntoViewAsync();
    private void CloseLogsButton_Click(object sender, RoutedEventArgs e) => HideLogsOverlay();
    private void CopyLogsButton_Click(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrWhiteSpace(LogsTextBox.Text))
        {
            System.Windows.Clipboard.SetText(LogsTextBox.Text);
            FooterStatusText.Text = "日志已复制到剪贴板";
        }
    }

    private void AutoStartBox_Changed(object sender, RoutedEventArgs e)
    {
        if (_supplyingUiState) return;
        SetAutostart(AutoStartBox.IsChecked == true);
    }

    private void SilentStartBox_Changed(object sender, RoutedEventArgs e)
    {
        if (_supplyingUiState) return;
        _silentStart = SilentStartBox.IsChecked == true;
        SaveLocalSettings();
    }

    private void PortBox_LostFocus(object sender, RoutedEventArgs e) => ApplyPortFromInput();

    private void PortBox_KeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key != Key.Enter) return;
        ApplyPortFromInput();
        Keyboard.ClearFocus();
        e.Handled = true;
    }

    private void ApplyPortFromInput()
    {
        if (_supplyingUiState) return;
        var text = PortBox.Text.Trim();
        if (!int.TryParse(text, out var port) || port < 1 || port > 65535)
        {
            FooterStatusText.Text = "端口必须是 1-65535 之间的数字";
            _supplyingUiState = true;
            PortBox.Text = _servicePort.ToString();
            _supplyingUiState = false;
            return;
        }

        if (port == _servicePort) return;

        var oldPort = _servicePort;
        _servicePort = port;
        SaveLocalSettings();
        AppendConsoleLog($"管理服务端口已从 {oldPort} 修改为 {port}");
        FooterStatusText.Text = IsServiceRunning()
            ? $"端口已保存为 {port}，重启服务后生效"
            : $"端口已保存为 {port}";
        _ = RefreshStateAsync();
    }

    private void CopyValue_Click(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is string text && !string.IsNullOrWhiteSpace(text))
        {
            System.Windows.Clipboard.SetText(text);
        }
    }

    private async Task RefreshStateAsync()
    {
        try
        {
            var status = await GetConsoleStatusAsync();
            UpdateUi(status);
        }
        catch
        {
            UpdateUiFallback();
        }
    }

    private async Task<ConsoleStatus?> GetConsoleStatusAsync()
    {
        var response = await _http.GetStringAsync($"http://{_serviceHost}:{_servicePort}/api/console/status");
        return JsonSerializer.Deserialize<ConsoleStatus>(response);
    }

    private void UpdateUi(ConsoleStatus? console)
    {
        Dispatcher.Invoke(() =>
        {
            var running = console?.ok == true;
            ServiceStateText.Text = running ? "服务运行中" : "服务已停止";
            ServiceHintText.Text = running ? "FRP 管理服务已正常运行" : "FRP 管理服务当前未运行";
            FooterStatusText.Text = running ? "服务运行正常，一切顺利" : "服务已停止，等待启动";

            _statusItems.Clear();
            _statusItems.Add(new StatusItem("", "运行时间", console?.uptime ?? "-", "当前服务运行时长", global::System.Windows.Media.Brushes.DodgerBlue, "", false));
            _statusItems.Add(new StatusItem("", "绑定地址", _serviceHost, "管理页监听地址", global::System.Windows.Media.Brushes.Black, _serviceHost, true));
            _statusItems.Add(new StatusItem("", "监听端口", _servicePort.ToString(), "管理页监听端口", global::System.Windows.Media.Brushes.Black, _servicePort.ToString(), true));
            _statusItems.Add(new StatusItem("", "当前连接", (console?.requests ?? 0).ToString(), "管理接口请求数", global::System.Windows.Media.Brushes.DodgerBlue, "", false));
            _statusItems.Add(new StatusItem("", "流量（今日）", FormatTraffic(console?.bytesIn ?? 0, console?.bytesOut ?? 0), "管理页上下行流量", global::System.Windows.Media.Brushes.DodgerBlue, "", false));
            _statusItems.Add(new StatusItem("", "版本信息", console?.version ?? "v1.0.0", "控制台版本", global::System.Windows.Media.Brushes.Black, console?.version ?? "", false));

            AutoStartBox.IsChecked = IsAutostartEnabled();
            SilentStartBox.IsChecked = _silentStart;
            if (!PortBox.IsKeyboardFocusWithin)
                PortBox.Text = _servicePort.ToString();
        });
    }

    private void UpdateUiFallback()
    {
        Dispatcher.Invoke(() =>
        {
            ServiceStateText.Text = "服务状态未知";
            ServiceHintText.Text = "无法连接管理接口";
            FooterStatusText.Text = "请先启动 Web 管理页";
            _statusItems.Clear();
            _statusItems.Add(new StatusItem("", "运行时间", "-", "当前服务运行时长", global::System.Windows.Media.Brushes.Gray, "", false));
            _statusItems.Add(new StatusItem("", "绑定地址", "-", "监听地址", global::System.Windows.Media.Brushes.Gray, "", false));
            _statusItems.Add(new StatusItem("", "监听端口", "-", "FRP 端口", global::System.Windows.Media.Brushes.Gray, "", false));
            _statusItems.Add(new StatusItem("", "当前连接", "-", "活跃连接数", global::System.Windows.Media.Brushes.Gray, "", false));
            _statusItems.Add(new StatusItem("", "流量（今日）", "-", "上下行流量", global::System.Windows.Media.Brushes.Gray, "", false));
            _statusItems.Add(new StatusItem("", "版本信息", "-", "客户端版本", global::System.Windows.Media.Brushes.Gray, "", false));
            if (!PortBox.IsKeyboardFocusWithin)
                PortBox.Text = _servicePort.ToString();
        });
    }

    private static string FormatTraffic(long bytesIn, long bytesOut)
    {
        static string ToHuman(long bytes)
        {
            var value = (double)Math.Max(0, bytes);
            var units = new[] { "B", "KB", "MB", "GB", "TB" };
            var index = 0;
            while (value >= 1024 && index < units.Length - 1)
            {
                value /= 1024;
                index++;
            }
            return index == 0 ? $"{value:0} {units[index]}" : $"{value:0.##} {units[index]}";
        }
        return $"{ToHuman(bytesIn)} / {ToHuman(bytesOut)}";
    }

    private async Task StartServiceAsync()
    {
        if (IsServiceRunning())
        {
            await RefreshStateAsync();
            return;
        }
        if (IsPortBusy(_servicePort))
        {
            FooterStatusText.Text = $"端口 {_servicePort} 已被占用，请关闭占用进程后重试";
            return;
        }
        WriteServicePid(null);
        Directory.CreateDirectory(Path.Combine(_rootDir, ".local"));
        var psi = new ProcessStartInfo(_pythonExe, $"\"{_appPy}\"")
        {
            WorkingDirectory = _rootDir,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        psi.Environment["FRPC_MANAGER_HOST"] = _serviceHost;
        psi.Environment["FRPC_MANAGER_PORT"] = _servicePort.ToString();
        psi.Environment["FRPC_CONFIG_PATH"] = Path.Combine(_rootDir, ".local", "frpc.toml");
        psi.Environment["FRPC_MANAGER_STATE_PATH"] = Path.Combine(_rootDir, ".local", "state.json");
        psi.Environment["FRPC_MANAGER_PID_PATH"] = Path.Combine(_rootDir, ".local", "manager.pid");
        psi.Environment["FRPC_CONSOLE_SERVICE_PID_PATH"] = _servicePidPath;
        psi.Environment["FRPC_MANAGER_LOG_PATH"] = _managerLogPath;
        psi.Environment["FRPC_MANAGER_STDOUT_LOG_PATH"] = _managerStdoutLogPath;
        psi.Environment["FRPC_MANAGER_STDERR_LOG_PATH"] = _managerStderrLogPath;
        psi.Environment["FRPC_WINDOWS_SERVICE_NAME"] = "frpc";
        psi.Environment["FRPC_BIN_PATH"] = Path.Combine(_rootDir, ".local", "frpc.exe");
        psi.Environment["FRPC_PROCESS_PID_PATH"] = Path.Combine(_rootDir, ".local", "frpc.pid");
        psi.Environment["FRPC_PROCESS_LOG_PATH"] = _frpcProcessLogPath;
        _serviceProcess = Process.Start(psi);
        if (_serviceProcess is not null)
        {
            _servicePid = _serviceProcess.Id;
            WriteServicePid(_servicePid);
            AttachProcessLogWriters(_serviceProcess);
            AppendConsoleLog($"管理服务已启动，PID {_servicePid}");
        }
        await Task.Delay(1000);
        await RefreshStateAsync();
    }

    private async Task StopServiceAsync()
    {
        try
        {
            if (_serviceProcess is { HasExited: false })
            {
                AppendConsoleLog($"正在停止管理服务，PID {_serviceProcess.Id}");
                _serviceProcess.Kill(true);
                await _serviceProcess.WaitForExitAsync();
                _servicePid = null;
                WriteServicePid(null);
            }
            else
            {
                foreach (var process in GetServiceProcesses())
                {
                    try
                    {
                        AppendConsoleLog($"正在停止管理服务，PID {process.Id}");
                        process.Kill(true);
                    }
                    catch { }
                }
                _servicePid = null;
                WriteServicePid(null);
            }
        }
        catch { }
        await RefreshStateAsync();
    }

    private async Task RestartServiceAsync()
    {
        ShowRestartOverlay("正在重启", "正在关闭管理服务...");
        SetActionButtonsEnabled(false);
        try
        {
            await StopServiceAsync();
            UpdateRestartOverlay("正在重启", "正在重新启动管理服务...");
            await Task.Delay(600);
            await StartServiceAsync();
            UpdateRestartOverlay("已重启完成", "管理服务已恢复运行。");
            PlayRestartCompleteAnimation();
            await Task.Delay(950);
        }
        finally
        {
            SetActionButtonsEnabled(true);
            HideRestartOverlay();
            await RefreshStateAsync();
        }
    }

    private bool IsServiceRunning()
    {
        if (_serviceProcess is { HasExited: false }) return true;
        return GetServiceProcesses().Any();
    }

    private static bool IsPortBusy(int port)
    {
        try
        {
            return IPGlobalProperties.GetIPGlobalProperties()
                .GetActiveTcpListeners()
                .Any(endpoint => endpoint.Port == port);
        }
        catch
        {
            return false;
        }
    }

    private IEnumerable<Process> GetServiceProcesses()
    {
        var pid = ReadServicePid();
        if (pid.HasValue)
        {
            try
            {
                var process = Process.GetProcessById(pid.Value);
                if (!process.HasExited)
                    return new[] { process };
            }
            catch { }
        }
        return Array.Empty<Process>();
    }

    private void AttachProcessLogWriters(Process process)
    {
        process.OutputDataReceived += (_, e) =>
        {
            if (e.Data is not null) AppendTextLine(_managerStdoutLogPath, e.Data);
        };
        process.ErrorDataReceived += (_, e) =>
        {
            if (e.Data is not null) AppendTextLine(_managerStderrLogPath, e.Data);
        };
        try
        {
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
        }
        catch { }
    }

    private void AppendConsoleLog(string message)
    {
        AppendTextLine(_managerLogPath, $"[{DateTime.Now:yyyy-MM-dd HH:mm:ss}] {message}");
    }

    private static void AppendTextLine(string path, string text)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.AppendAllText(path, text + Environment.NewLine);
        }
        catch { }
    }

    private async Task ShowLogsAsync()
    {
        LogsOverlay.Visibility = Visibility.Visible;
        FadeElement(LogsOverlay, 1, 180);
        await LoadLogsIntoViewAsync();
    }

    private void HideLogsOverlay()
    {
        FadeElement(LogsOverlay, 0, 140, () => LogsOverlay.Visibility = Visibility.Collapsed);
    }

    private async Task LoadLogsIntoViewAsync()
    {
        LogsTextBox.Text = "正在读取日志...";
        var logs = await Task.Run(BuildLogsText);
        LogsTextBox.Text = logs;
        LogsTextBox.CaretIndex = LogsTextBox.Text.Length;
        LogsSubtitleText.Text = $"最近刷新：{DateTime.Now:HH:mm:ss}";
    }

    private string BuildLogsText()
    {
        var sections = new List<string>();
        AddLogSection(sections, "管理日志", _managerLogPath);
        AddLogSection(sections, "管理标准输出", _managerStdoutLogPath);
        AddLogSection(sections, "管理标准错误", _managerStderrLogPath);
        AddLogSection(sections, "FRPC 进程日志", _frpcProcessLogPath);

        if (sections.Count > 0)
            return string.Join(Environment.NewLine + Environment.NewLine, sections);

        return string.Join(Environment.NewLine, new[]
        {
            "暂无日志输出。",
            $"项目目录：{_rootDir}",
            $"管理服务端口：{_serviceHost}:{_servicePort}"
        });
    }

    private static void AddLogSection(List<string> sections, string title, string path)
    {
        var text = ReadTail(path, 260);
        if (!string.IsNullOrWhiteSpace(text))
            sections.Add($"===== {title} ({path}) ====={Environment.NewLine}{text}");
    }

    private static string ReadTail(string path, int maxLines)
    {
        try
        {
            if (!File.Exists(path)) return "";
            var lines = File.ReadLines(path).ToList();
            if (lines.Count > maxLines)
                lines = lines.Skip(lines.Count - maxLines).ToList();
            return string.Join(Environment.NewLine, lines);
        }
        catch
        {
            return "";
        }
    }

    private void SetActionButtonsEnabled(bool enabled)
    {
        StartButton.IsEnabled = enabled;
        StopButton.IsEnabled = enabled;
        RestartButton.IsEnabled = enabled;
        AutoStartBox.IsEnabled = enabled;
        SilentStartBox.IsEnabled = enabled;
        PortBox.IsEnabled = enabled;
    }

    private void ShowRestartOverlay(string title, string text)
    {
        RestartOverlayTitle.Text = title;
        RestartOverlayText.Text = text;
        RestartCirclePath.StrokeDashOffset = 276;
        RestartCheckPath.StrokeDashOffset = 78;
        RestartOverlay.Visibility = Visibility.Visible;
        FadeElement(RestartOverlay, 1, 180);
        StartRestartProgressAnimation();
    }

    private void UpdateRestartOverlay(string title, string text)
    {
        RestartOverlayTitle.Text = title;
        RestartOverlayText.Text = text;
    }

    private void HideRestartOverlay()
    {
        FadeElement(RestartOverlay, 0, 160, () => RestartOverlay.Visibility = Visibility.Collapsed);
    }

    private void StartRestartProgressAnimation()
    {
        var rotate = new RotateTransform(0, 56, 56);
        RestartCirclePath.RenderTransform = rotate;
        var storyboard = new Storyboard();
        var spin = new DoubleAnimation(0, 360, new Duration(TimeSpan.FromSeconds(1.0)))
        {
            RepeatBehavior = RepeatBehavior.Forever
        };
        Storyboard.SetTarget(spin, RestartCirclePath);
        Storyboard.SetTargetProperty(spin, new PropertyPath("(UIElement.RenderTransform).(RotateTransform.Angle)"));
        storyboard.Children.Add(spin);
        storyboard.Begin(this, true);
    }

    private void PlayRestartCompleteAnimation()
    {
        var storyboard = new Storyboard();
        var circle = new DoubleAnimation(276, 0, new Duration(TimeSpan.FromMilliseconds(520)))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        var check = new DoubleAnimation(78, 0, new Duration(TimeSpan.FromMilliseconds(360)))
        {
            BeginTime = TimeSpan.FromMilliseconds(320),
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        Storyboard.SetTarget(circle, RestartCirclePath);
        Storyboard.SetTargetProperty(circle, new PropertyPath(global::System.Windows.Shapes.Shape.StrokeDashOffsetProperty));
        Storyboard.SetTarget(check, RestartCheckPath);
        Storyboard.SetTargetProperty(check, new PropertyPath(global::System.Windows.Shapes.Shape.StrokeDashOffsetProperty));
        storyboard.Children.Add(circle);
        storyboard.Children.Add(check);
        RestartCirclePath.RenderTransform = null;
        RestartCirclePath.StrokeDashOffset = 276;
        RestartCheckPath.StrokeDashOffset = 78;
        storyboard.Begin();
    }

    private static void FadeElement(UIElement element, double to, int milliseconds, Action? completed = null)
    {
        var animation = new DoubleAnimation(to, new Duration(TimeSpan.FromMilliseconds(milliseconds)))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        if (completed is not null)
            animation.Completed += (_, _) => completed();
        element.BeginAnimation(OpacityProperty, animation);
    }

    private int? ReadServicePid()
    {
        try
        {
            if (File.Exists(_servicePidPath) && int.TryParse(File.ReadAllText(_servicePidPath).Trim(), out var pid))
                return pid;
        }
        catch { }
        return null;
    }

    private void WriteServicePid(int? pid)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_servicePidPath)!);
            if (pid.HasValue) File.WriteAllText(_servicePidPath, pid.Value.ToString());
            else if (File.Exists(_servicePidPath)) File.Delete(_servicePidPath);
        }
        catch { }
    }

    private void SetAutostart(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(_autostartKey, true);
        if (key is null) return;
        if (enabled)
        {
            key.SetValue("FRPCServiceConsole", $"\"{Environment.ProcessPath}\" --silent");
        }
        else
        {
            key.DeleteValue("FRPCServiceConsole", false);
        }
        SaveLocalSettings();
    }

    private bool IsAutostartEnabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(_autostartKey);
        var value = key?.GetValue("FRPCServiceConsole") as string;
        return !string.IsNullOrWhiteSpace(value);
    }

    private void ApplyAutostartUi()
    {
        _supplyingUiState = true;
        AutoStartBox.IsChecked = IsAutostartEnabled();
        SilentStartBox.IsChecked = _silentStart;
        PortBox.Text = _servicePort.ToString();
        _supplyingUiState = false;
    }

    private void LoadLocalSettings()
    {
        if (!File.Exists(_statePath)) return;
        try
        {
            var json = File.ReadAllText(_statePath);
            var state = JsonSerializer.Deserialize<ConsoleLocalState>(json);
            _silentStart = state?.SilentStart ?? false;
            if (state?.ServicePort is >= 1 and <= 65535)
                _servicePort = state.ServicePort;
        }
        catch { }
    }

    private void SaveLocalSettings()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_statePath)!);
            var state = new ConsoleLocalState { SilentStart = _silentStart, ServicePort = _servicePort };
            File.WriteAllText(_statePath, JsonSerializer.Serialize(state, new JsonSerializerOptions { WriteIndented = true }));
        }
        catch { }
    }

    private sealed record ConsoleStatus
    {
        public bool ok { get; set; }
        public string? uptime { get; set; }
        public int requests { get; set; }
        public long bytesIn { get; set; }
        public long bytesOut { get; set; }
        public string? serviceName { get; set; }
        public string? version { get; set; }
        public string? host { get; set; }
        public int port { get; set; }
    }

    private sealed record ConsoleLocalState
    {
        public bool SilentStart { get; set; }
        public int ServicePort { get; set; } = 5198;
    }

    private sealed class StatusItem
    {
        public StatusItem(string icon, string label, string value, string hint, global::System.Windows.Media.Brush brush, string copyValue, bool canCopy)
        {
            Icon = icon;
            Label = label;
            Value = value;
            Hint = hint;
            ValueBrush = brush;
            CopyValue = copyValue;
            CopyText = canCopy ? "复制" : "";
            CopyVisibility = canCopy ? Visibility.Visible : Visibility.Collapsed;
        }

        public string Icon { get; }
        public string Label { get; }
        public string Value { get; }
        public string Hint { get; }
        public global::System.Windows.Media.Brush ValueBrush { get; }
        public string CopyValue { get; }
        public string CopyText { get; }
        public Visibility CopyVisibility { get; }
    }
}
