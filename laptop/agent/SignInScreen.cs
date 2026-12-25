using System.IO;
using Microsoft.Win32;

namespace Rawmote;

/// <summary>Adds RawmoteUnlock.dll to Windows' sign-in screen, or takes it out again.</summary>
static class SignInScreen
{
    public const string Id = "{C70AC265-FD46-45EA-8B87-5CAE8A438FB6}";

    const string Provider = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\Credential Providers\" + Id;
    const string Class = @"SOFTWARE\Classes\CLSID\" + Id;

    public static void Add()
    {
        var dll = Path.Combine(Path.GetDirectoryName(Sessions.Program_)!, "RawmoteUnlock.dll");
        if (!File.Exists(dll)) throw new FileNotFoundException("RawmoteUnlock.dll is missing. Install Rawmote again.");
        using (var type = Registry.LocalMachine.CreateSubKey(Class + @"\InprocServer32"))
        {
            type.SetValue("", dll);
            type.SetValue("ThreadingModel", "Apartment");
        }
        using (var type = Registry.LocalMachine.CreateSubKey(Class)) type.SetValue("", "Rawmote");
        using (var provider = Registry.LocalMachine.CreateSubKey(Provider)) provider.SetValue("", "Rawmote");
    }

    public static void Remove()
    {
        Registry.LocalMachine.DeleteSubKeyTree(Provider, throwOnMissingSubKey: false);
        Registry.LocalMachine.DeleteSubKeyTree(Class, throwOnMissingSubKey: false);
    }
}
