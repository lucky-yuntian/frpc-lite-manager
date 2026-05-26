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
    private const double AdvancedCardExpandedHeight = 264;
    private const double AdvancedCardGap = 14;
    private readonly NotifyIcon _trayIcon;
    private readonly DispatcherTimer _refreshTimer;
    private readonly HttpClient _http = new();
    private readonly string _rootDir;
    private readonly string _pythonExe;
    private readonly string _appPy;
    private readonly string _statePath;
    private readonly string _servicePidPath;
    private readonly string _managerPidPath;
    private readonly string _managerLogPath;
    private readonly string _managerStdoutLogPath;
    private readonly string _managerStderrLogPath;
    private readonly string _frpcPidPath;
    private readonly string _frpcProcessLogPath;
    private int _servicePort = 5198;
    private readonly string _serviceHost = "127.0.0.1";
    private readonly bool _startHidden;
    private readonly string _autostartKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private Process? _serviceProcess;
    private int? _servicePid;
    private bool _closeToTray = true;
    private bool _silentStart;
    private bool _supplyingUiState;
    private bool _isActionInProgress;
    private bool _advancedVisible;

    public MainWindow(bool startHidden = false)
    {
        InitializeComponent();
        _startHidden = startHidden;
        _rootDir = FindProjectRoot();
        _pythonExe = Path.Combine(_rootDir, ".venv", "Scripts", "python.exe");
        _appPy = Path.Combine(_rootDir, "app.py");
        _statePath = Path.Combine(_rootDir, ".local", "console-state.json");
        _servicePidPath = Path.Combine(_rootDir, ".local", "console-service.pid");
        _managerPidPath = Path.Combine(_rootDir, ".local", "manager.pid");
        _managerLogPath = Path.Combine(_rootDir, ".local", "manager.log");
        _managerStdoutLogPath = Path.Combine(_rootDir, ".local", "manager.stdout.log");
        _managerStderrLogPath = Path.Combine(_rootDir, ".local", "manager.stderr.log");
        _frpcPidPath = Path.Combine(_rootDir, ".local", "frpc.pid");
        _frpcProcessLogPath = Path.Combine(_rootDir, ".local", "frpc-process.log");
        _trayIcon = CreateTrayIcon();
        _refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _refreshTimer.Tick += async (_, _) => await RefreshStateAsync();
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
    private void ToggleAdvanced_Click(object sender, RoutedEventArgs e) => SetAdvancedVisible(!_advancedVisible);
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

    private void CopyHostButton_Click(object sender, RoutedEventArgs e) => System.Windows.Clipboard.SetText(_serviceHost);

    private void CopyPortButton_Click(object sender, RoutedEventArgs e) => System.Windows.Clipboard.SetText(_servicePort.ToString());

    private async Task RefreshStateAsync()
    {
        if (_isActionInProgress)
            return;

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

    private async Task<ManagedServiceResponse?> PostConsoleActionAsync(string action)
    {
        var response = await _http.PostAsync($"http://{_serviceHost}:{_servicePort}/api/console/frpc/{action}", null);
        var json = await response.Content.ReadAsStringAsync();
        var result = JsonSerializer.Deserialize<ManagedServiceResponse>(json);
        if (!response.IsSuccessStatusCode || result?.ok != true)
            throw new InvalidOperationException(result?.message ?? $"{action} FRPC 失败");
        return result;
    }

    private void UpdateUi(ConsoleStatus? console)
    {
        Dispatcher.Invoke(() =>
        {
            var running = console?.ok == true;
            var frpcRunning = console?.frpc?.active == true;
            ServiceStateText.Text = running && frpcRunning ? "服务运行中" : running ? "管理服务运行中" : "服务已停止";
            ServiceHintText.Text = running && frpcRunning ? "FRP 管理服务已正常运行" : running ? "Web 已运行，FRPC 未运行" : "FRP 管理服务当前未运行";
            FooterStatusText.Text = running && frpcRunning ? "服务运行正常，一切顺利" : running ? "Web 已运行，等待启动 FRPC" : "服务已停止，等待启动";
            StatusDot.Fill = running && frpcRunning
                ? System.Windows.Media.Brushes.LimeGreen
                : System.Windows.Media.Brushes.Orange;
            RuntimeText.Text = console?.uptime ?? "-";
            HostText.Text = _serviceHost;
            PortText.Text = _servicePort.ToString();
            RequestsText.Text = (console?.requests ?? 0).ToString();
            TrafficText.Text = FormatTraffic(console?.bytesIn ?? 0, console?.bytesOut ?? 0);
            ProgressPercentText.Text = running && frpcRunning ? "100%" : running ? "60%" : "0%";
            ProgressHintText.Text = running && frpcRunning ? "服务运行良好" : running ? "FRPC 等待启动" : "服务未运行";
            ServiceProgressBar.Value = running && frpcRunning ? 100 : running ? 60 : 0;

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
            ServiceHintText.Text = "Web 管理服务未运行";
            FooterStatusText.Text = "服务已停止，等待启动";
            StatusDot.Fill = System.Windows.Media.Brushes.Orange;
            RuntimeText.Text = "-";
            HostText.Text = _serviceHost;
            PortText.Text = _servicePort.ToString();
            RequestsText.Text = "0";
            TrafficText.Text = "- / -";
            ServiceProgressBar.Value = 0;
            ProgressPercentText.Text = "0%";
            ProgressHintText.Text = "服务未运行";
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
        await RunServiceActionAsync(async () =>
        {
            ShowProgress("正在启动", "正在启动 Web 管理服务...", 15);
            await EnsureManagerRunningAsync();

            ShowProgress("正在启动", "正在启动 FRPC 服务...", 72);
            await StartFrpcAsync();

            ShowProgress("启动完成", "Web 与 FRPC 服务已启动", 100);
            await Task.Delay(650);
        });
    }

    private async Task StartManagerProcessAsync()
    {
        WriteServicePid(null);
        Directory.CreateDirectory(Path.Combine(_rootDir, ".local"));
        var pythonPath = File.Exists(_pythonExe) ? _pythonExe : "python";
        var psi = new ProcessStartInfo(pythonPath, $"\"{_appPy}\"")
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
        psi.Environment["FRPC_MANAGER_PID_PATH"] = _managerPidPath;
        psi.Environment["FRPC_CONSOLE_SERVICE_PID_PATH"] = _servicePidPath;
        psi.Environment["FRPC_MANAGER_LOG_PATH"] = _managerLogPath;
        psi.Environment["FRPC_MANAGER_STDOUT_LOG_PATH"] = _managerStdoutLogPath;
        psi.Environment["FRPC_MANAGER_STDERR_LOG_PATH"] = _managerStderrLogPath;
        psi.Environment["FRPC_WINDOWS_SERVICE_NAME"] = "frpc";
        psi.Environment["FRPC_BIN_PATH"] = Path.Combine(_rootDir, ".local", "frpc.exe");
        psi.Environment["FRPC_PROCESS_PID_PATH"] = _frpcPidPath;
        psi.Environment["FRPC_PROCESS_LOG_PATH"] = _frpcProcessLogPath;
        _serviceProcess = Process.Start(psi);
        if (_serviceProcess is not null)
        {
            _servicePid = _serviceProcess.Id;
            WriteServicePid(_servicePid);
            AttachProcessLogWriters(_serviceProcess);
            AppendConsoleLog($"管理服务已启动，PID {_servicePid}");
        }
    }

    private async Task StopServiceAsync()
    {
        await RunServiceActionAsync(async () =>
        {
            ShowProgress("正在关闭", "正在停止 FRPC 服务...", 32);
            await StopFrpcAsync();

            ShowProgress("正在关闭", "正在关闭 Web 管理服务...", 78);
            await StopManagerProcessAsync();

            ShowProgress("关闭完成", "Web 与 FRPC 服务已停止", 100);
            await Task.Delay(520);
        });
    }

    private async Task RestartServiceAsync()
    {
        await RunServiceActionAsync(async () =>
        {
            ShowProgress("正在重启", "正在停止 FRPC 服务...", 24);
            await StopFrpcAsync();

            ShowProgress("正在重启", "正在关闭 Web 管理服务...", 48);
            await StopManagerProcessAsync();

            ShowProgress("正在重启", "正在启动 Web 管理服务...", 68);
            await EnsureManagerRunningAsync();

            ShowProgress("正在重启", "正在启动 FRPC 服务...", 88);
            await StartFrpcAsync();

            ShowProgress("重启完成", "Web 与 FRPC 服务已恢复运行", 100);
            await Task.Delay(650);
        });
    }

    private async Task RunServiceActionAsync(Func<Task> action)
    {
        if (_isActionInProgress)
            return;

        _isActionInProgress = true;
        SetActionButtonsEnabled(false);
        try
        {
            await action();
        }
        catch (Exception e)
        {
            AppendConsoleLog($"服务操作失败：{e.Message}");
            ShowProgress("操作失败", e.Message, Math.Max(8, ServiceProgressBar.Value));
            await Task.Delay(1000);
        }
        finally
        {
            HideProgress();
            SetActionButtonsEnabled(true);
            _isActionInProgress = false;
            await RefreshStateAsync();
        }
    }

    private async Task<ConsoleStatus> EnsureManagerRunningAsync()
    {
        var current = await TryGetConsoleStatusAsync();
        if (current?.ok == true)
            return current;

        if (IsPortBusy(_servicePort))
            throw new InvalidOperationException($"端口 {_servicePort} 已被占用，无法启动 Web 管理服务");

        await StartManagerProcessAsync();
        return await WaitForConsoleReadyAsync();
    }

    private async Task<ConsoleStatus?> TryGetConsoleStatusAsync()
    {
        try
        {
            return await GetConsoleStatusAsync();
        }
        catch
        {
            return null;
        }
    }

    private async Task<ConsoleStatus> WaitForConsoleReadyAsync(int timeoutMs = 16000)
    {
        var deadline = DateTime.UtcNow.AddMilliseconds(timeoutMs);
        while (DateTime.UtcNow < deadline)
        {
            var status = await TryGetConsoleStatusAsync();
            if (status?.ok == true)
                return status;
            await Task.Delay(350);
        }

        throw new TimeoutException("Web 管理服务启动超时");
    }

    private async Task StartFrpcAsync()
    {
        await WaitForConsoleReadyAsync();
        var result = await PostConsoleActionAsync("start");
        AppendConsoleLog(result?.message ?? "FRPC 服务已启动");
    }

    private async Task StopFrpcAsync()
    {
        var status = await TryGetConsoleStatusAsync();
        if (status?.ok == true)
        {
            try
            {
                var result = await PostConsoleActionAsync("stop");
                AppendConsoleLog(result?.message ?? "FRPC 服务已停止");
                await TryStopLocalFrpcProcessAsync();
                return;
            }
            catch (Exception e)
            {
                AppendConsoleLog($"通过管理接口停止 FRPC 失败：{e.Message}");
            }
        }

        if (await TryStopWindowsFrpcServiceAsync())
            return;

        if (await TryStopLocalFrpcProcessAsync())
            return;

        AppendConsoleLog("未检测到需要停止的 FRPC 服务或本地进程");
    }

    private async Task StopManagerProcessAsync()
    {
        var processes = new List<Process>();
        if (_serviceProcess is { HasExited: false })
            processes.Add(_serviceProcess);

        foreach (var process in GetServiceProcesses())
        {
            if (processes.All(item => item.Id != process.Id))
                processes.Add(process);
        }

        foreach (var process in processes)
        {
            try
            {
                AppendConsoleLog($"正在停止管理服务，PID {process.Id}");
                process.Kill(true);
                await process.WaitForExitAsync();
            }
            catch (Exception e)
            {
                AppendConsoleLog($"停止管理服务 PID {process.Id} 失败：{e.Message}");
            }
        }

        _serviceProcess = null;
        _servicePid = null;
        WriteServicePid(null);
        WritePidFile(_managerPidPath, null);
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
        var pids = new[] { ReadServicePid(), ReadPidFile(_managerPidPath) }
            .Where(pid => pid.HasValue)
            .Select(pid => pid!.Value)
            .Distinct();
        var processes = new List<Process>();

        foreach (var pid in pids)
        {
            try
            {
                var process = Process.GetProcessById(pid);
                if (!process.HasExited)
                    processes.Add(process);
            }
            catch { }
        }

        return processes;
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
        AdvancedToggleButton.IsEnabled = enabled;
        AutoStartBox.IsEnabled = enabled;
        SilentStartBox.IsEnabled = enabled;
        PortBox.IsEnabled = enabled;
    }

    private void SetAdvancedVisible(bool visible)
    {
        if (_advancedVisible == visible)
            return;

        _advancedVisible = visible;
        ServiceActionRow.BeginAnimation(RowDefinition.HeightProperty, null);
        AdvancedGapRow.BeginAnimation(RowDefinition.HeightProperty, null);
        AdvancedRow.BeginAnimation(RowDefinition.HeightProperty, null);
        AdvancedCard.BeginAnimation(OpacityProperty, null);
        AdvancedCardTransform.BeginAnimation(TranslateTransform.YProperty, null);

        if (visible)
        {
            AdvancedCard.Opacity = 0;
            AdvancedCard.IsHitTestVisible = true;
            AdvancedCard.MaxHeight = double.PositiveInfinity;
            AdvancedCardTransform.Y = 14;
            AnimateGridLength(ServiceActionRow, ServiceActionRow.Height, new GridLength(1, GridUnitType.Star));
            AnimateGridLength(AdvancedGapRow, AdvancedGapRow.Height, new GridLength(AdvancedCardGap));
            AnimateGridLength(AdvancedRow, AdvancedRow.Height, new GridLength(AdvancedCardExpandedHeight));
            AnimateDouble(AdvancedCard, OpacityProperty, 1, 220);
            AnimateDouble(AdvancedCardTransform, TranslateTransform.YProperty, 0, 240);
            FooterStatusText.Text = "高级设置已展开";
            return;
        }

        AnimateGridLength(ServiceActionRow, ServiceActionRow.Height, new GridLength(1, GridUnitType.Star));
        AnimateGridLength(AdvancedGapRow, AdvancedGapRow.Height, new GridLength(0));
        AnimateGridLength(AdvancedRow, AdvancedRow.Height, new GridLength(0));
        AnimateDouble(AdvancedCard, OpacityProperty, 0, 160);
        AdvancedCard.IsHitTestVisible = false;
        AnimateDouble(AdvancedCardTransform, TranslateTransform.YProperty, 14, 180);
        FooterStatusText.Text = "高级设置已收起";
    }

    private static void AnimateGridLength(RowDefinition row, GridLength from, GridLength to, int milliseconds = 240)
    {
        row.BeginAnimation(RowDefinition.HeightProperty, null);
        var animation = new GridLengthAnimation
        {
            From = from,
            To = to,
            Duration = new Duration(TimeSpan.FromMilliseconds(milliseconds)),
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        row.BeginAnimation(RowDefinition.HeightProperty, animation);
    }

    private static void AnimateDouble(DependencyObject target, DependencyProperty property, double to, int milliseconds, Action? completed = null)
    {
        var animation = new DoubleAnimation(to, new Duration(TimeSpan.FromMilliseconds(milliseconds)))
        {
            FillBehavior = FillBehavior.Stop,
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        animation.Completed += (_, _) =>
        {
            target.SetValue(property, to);
            completed?.Invoke();
        };

        switch (target)
        {
            case UIElement element:
                element.BeginAnimation(property, animation);
                break;
            case Animatable animatable:
                animatable.BeginAnimation(property, animation);
                break;
            default:
                target.SetValue(property, to);
                completed?.Invoke();
                break;
        }
    }

    private void ShowProgress(string title, string text, double value)
    {
        var percent = Math.Clamp(value, 0, 100);
        StartupProgressPanel.Visibility = Visibility.Visible;
        StartupProgressPanel.Opacity = 1;
        RuntimePanel.Margin = new Thickness(0, 16, 0, 0);
        ProgressHintText.Text = text;
        ProgressPercentText.Text = $"{Math.Round(percent)}%";
        ServiceProgressBar.Value = percent;
        FooterStatusText.Text = text;
        AppendConsoleLog($"{title}：{text}");
    }

    private void HideProgress()
    {
        FadeElement(StartupProgressPanel, 0, 160, () =>
        {
            StartupProgressPanel.Visibility = Visibility.Collapsed;
            StartupProgressPanel.Opacity = 1;
            RuntimePanel.Margin = new Thickness(0);
        });
    }

    private async Task<bool> TryStopWindowsFrpcServiceAsync()
    {
        if (!OperatingSystem.IsWindows())
            return false;

        var status = await RunHiddenProcessAsync("sc.exe", "queryex frpc");
        if (status.ExitCode != 0)
            return false;

        if (!status.Output.Contains("RUNNING", StringComparison.OrdinalIgnoreCase))
        {
            AppendConsoleLog("Windows frpc 服务未运行");
            return false;
        }

        var stop = await RunHiddenProcessAsync("sc.exe", "stop frpc");
        if (stop.ExitCode != 0 && !stop.Output.Contains("1062", StringComparison.OrdinalIgnoreCase))
        {
            AppendConsoleLog($"停止 Windows frpc 服务失败：{stop.Output}");
            return false;
        }

        var deadline = DateTime.UtcNow.AddSeconds(15);
        while (DateTime.UtcNow < deadline)
        {
            var check = await RunHiddenProcessAsync("sc.exe", "queryex frpc");
            if (!check.Output.Contains("RUNNING", StringComparison.OrdinalIgnoreCase))
            {
                AppendConsoleLog("Windows frpc 服务已停止");
                return true;
            }
            await Task.Delay(500);
        }

        AppendConsoleLog("停止 Windows frpc 服务超时");
        return false;
    }

    private async Task<bool> TryStopLocalFrpcProcessAsync()
    {
        var pid = ReadPidFile(_frpcPidPath);
        if (!pid.HasValue)
            return false;

        try
        {
            var process = Process.GetProcessById(pid.Value);
            if (process.HasExited)
            {
                WritePidFile(_frpcPidPath, null);
                return true;
            }

            AppendConsoleLog($"正在停止本地 FRPC 进程，PID {pid.Value}");
            process.Kill(true);
            await process.WaitForExitAsync();
            WritePidFile(_frpcPidPath, null);
            AppendConsoleLog($"本地 FRPC 进程已停止，PID {pid.Value}");
            return true;
        }
        catch (ArgumentException)
        {
            WritePidFile(_frpcPidPath, null);
            return true;
        }
        catch (Exception e)
        {
            AppendConsoleLog($"停止本地 FRPC 进程失败：{e.Message}");
            return false;
        }
    }

    private static async Task<ProcessRunResult> RunHiddenProcessAsync(string fileName, string arguments)
    {
        var psi = new ProcessStartInfo(fileName, arguments)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        using var process = Process.Start(psi);
        if (process is null)
            return new ProcessRunResult(-1, "");

        var outputTask = process.StandardOutput.ReadToEndAsync();
        var errorTask = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync();
        var output = $"{await outputTask}{await errorTask}".Trim();
        return new ProcessRunResult(process.ExitCode, output);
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
        return ReadPidFile(_servicePidPath);
    }

    private void WriteServicePid(int? pid)
    {
        WritePidFile(_servicePidPath, pid);
    }

    private static int? ReadPidFile(string path)
    {
        try
        {
            if (File.Exists(path) && int.TryParse(File.ReadAllText(path).Trim(), out var pid))
                return pid;
        }
        catch { }
        return null;
    }

    private static void WritePidFile(string path, int? pid)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            if (pid.HasValue) File.WriteAllText(path, pid.Value.ToString());
            else if (File.Exists(path)) File.Delete(path);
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
        public FrpcStatus? frpc { get; set; }
    }

    private sealed record ManagedServiceResponse
    {
        public bool ok { get; set; }
        public string? message { get; set; }
        public string? service_mode { get; set; }
        public FrpcStatus? status { get; set; }
    }

    private sealed record FrpcStatus
    {
        public bool active { get; set; }
        public bool enabled { get; set; }
        public string? service_mode { get; set; }
        public string? serviceName { get; set; }
        public string? summary { get; set; }
        public string? pid { get; set; }
        public string? message { get; set; }
    }

    private sealed record ConsoleLocalState
    {
        public bool SilentStart { get; set; }
        public int ServicePort { get; set; } = 5198;
    }

    private sealed record ProcessRunResult(int ExitCode, string Output);
}

public sealed class GridLengthAnimation : AnimationTimeline
{
    public static readonly DependencyProperty FromProperty =
        DependencyProperty.Register(nameof(From), typeof(GridLength), typeof(GridLengthAnimation));

    public static readonly DependencyProperty ToProperty =
        DependencyProperty.Register(nameof(To), typeof(GridLength), typeof(GridLengthAnimation));

    public static readonly DependencyProperty EasingFunctionProperty =
        DependencyProperty.Register(nameof(EasingFunction), typeof(IEasingFunction), typeof(GridLengthAnimation));

    public GridLength From
    {
        get => (GridLength)GetValue(FromProperty);
        set => SetValue(FromProperty, value);
    }

    public GridLength To
    {
        get => (GridLength)GetValue(ToProperty);
        set => SetValue(ToProperty, value);
    }

    public IEasingFunction? EasingFunction
    {
        get => (IEasingFunction?)GetValue(EasingFunctionProperty);
        set => SetValue(EasingFunctionProperty, value);
    }

    public override Type TargetPropertyType => typeof(GridLength);

    protected override Freezable CreateInstanceCore() => new GridLengthAnimation();

    public override object GetCurrentValue(object defaultOriginValue, object defaultDestinationValue, AnimationClock animationClock)
    {
        var from = From.Value;
        var to = To.Value;
        var progress = animationClock.CurrentProgress ?? 0;
        if (EasingFunction is not null)
            progress = EasingFunction.Ease(progress);
        var value = from + ((to - from) * progress);
        if (To.IsStar)
            return new GridLength(Math.Max(0.01, value), GridUnitType.Star);
        return new GridLength(Math.Max(0, value));
    }
}
