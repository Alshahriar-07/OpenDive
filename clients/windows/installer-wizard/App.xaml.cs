using System;
using System.Linq;
using System.Windows;

namespace OpendiveInstaller;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        // Silent mode (scripts and tests):
        //   OpendiveInstaller.exe /S  or  --silent  [--mode install|modify|repair|uninstall]
        //       [--dir PATH] [--all-users] [--startup 0|1] [--shortcut 0|1] [--run 0|1]
        bool silent = e.Args.Any(a =>
            string.Equals(a, "--silent", StringComparison.OrdinalIgnoreCase)
            || string.Equals(a, "/S", StringComparison.OrdinalIgnoreCase)
            || string.Equals(a, "/silent", StringComparison.OrdinalIgnoreCase));
        if (silent)
        {
            Shutdown(InstallerCore.RunSilent(e.Args));
            return;
        }
        new MainWindow().Show();
    }
}
