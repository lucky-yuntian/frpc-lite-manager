using System.Threading;
using System.Runtime.InteropServices;

namespace FrpcServiceConsole;

public partial class App : global::System.Windows.Application
{
    private const string SingleInstanceMutexName = @"Local\FRPC-Service-Console-Instance";
    private Mutex? _singleInstanceMutex;

    private void App_Startup(object sender, global::System.Windows.StartupEventArgs e)
    {
        bool createdNew;
        _singleInstanceMutex = new Mutex(initiallyOwned: true, SingleInstanceMutexName, out createdNew);
        if (!createdNew)
        {
            BringExistingWindowToFront();
            Shutdown();
            return;
        }

        var silent = e.Args.Any(arg => arg.Equals("--silent", StringComparison.OrdinalIgnoreCase));
        var window = new MainWindow(silent);
        MainWindow = window;
        window.Show();
    }

    protected override void OnExit(global::System.Windows.ExitEventArgs e)
    {
        try
        {
            _singleInstanceMutex?.ReleaseMutex();
            _singleInstanceMutex?.Dispose();
        }
        catch
        {
        }
        finally
        {
            _singleInstanceMutex = null;
        }

        base.OnExit(e);
    }

    private static void BringExistingWindowToFront()
    {
        const int SW_RESTORE = 9;
        const int SW_SHOW = 5;

        var hwnd = FindWindow(null, "FRP 服务控制台");
        if (hwnd == IntPtr.Zero)
            return;

        ShowWindow(hwnd, SW_RESTORE);
        ShowWindow(hwnd, SW_SHOW);
        SetForegroundWindow(hwnd);
    }

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string? lpClassName, string lpWindowName);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetForegroundWindow(IntPtr hWnd);
}
