using System;
using System.Collections.Generic;
using System.Linq;
using System.Management;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace Rawmote;

/// <summary>Power, battery and network card of this computer.</summary>
static class Machine
{
    // Going down ----------------------------------------------------------------

    /// <summary>
    /// How this computer sleeps. Newer laptops have no classic standby, only a light one that the network
    /// card may not wake them from and that needs the charger. Hibernating is the dependable choice there.
    /// </summary>
    public static string SleepKind()
    {
        // SYSTEM_POWER_CAPABILITIES: SystemS1..S5 are bytes 3 to 7, HiberFilePresent is byte 8.
        var can = new byte[76];
        if (!Native.GetPwrCapabilities(can)) return "none";
        if (can[3] != 0 || can[4] != 0 || can[5] != 0) return "standby";
        return can[6] != 0 && can[8] != 0 ? "hibernate" : "none";
    }

    /// <summary>Returns when the computer is awake again.</summary>
    public static void Sleep(bool hibernate)
    {
        AllowShutdown();
        // The last argument would switch off wake-ups, including the one from the network.
        if (!Native.SetSuspendState(hibernate, force: false, noWakeEvents: false))
            Log.Write(Native.Failed("Could not sleep").Message);
    }

    // Always a full shutdown. Fast Startup only applies to the Start menu.
    const uint Planned = 0x80000000;

    /// <summary>Shuts down for certain. Open programs are closed, saved or not.</summary>
    public static void ForceDown(bool restart)
    {
        AllowShutdown();
        if (!Native.InitiateSystemShutdownExW(null, null, 0, force: true, restart, Planned))
            throw Native.Failed("Could not shut down");
    }

    /// <summary>
    /// Shuts down like the Start menu: a program with unsaved work can hold it up. Only the programs of the caller's own
    /// session are asked, so this has to run on the desktop in question. Asked by a service, Windows closes everything.
    /// </summary>
    /// <returns>A Windows error code, or 0.</returns>
    public static int AskDown(bool restart)
    {
        const uint thenRestart = 0x4, thenPowerOff = 0x8;
        AllowShutdown();
        return Native.InitiateShutdownW(null, null, 0, restart ? thenRestart : thenPowerOff, Planned);
    }

    static void AllowShutdown()
    {
        const uint adjustAndQuery = 0x28;
        if (!Native.OpenProcessToken(Native.GetCurrentProcess(), adjustAndQuery, out var token)) throw Native.Failed("OpenProcessToken");
        try
        {
            var privilege = new Native.Privilege { Count = 1, Attributes = 2 };
            if (!Native.LookupPrivilegeValueW(null, "SeShutdownPrivilege", out privilege.Luid)
                || !Native.AdjustTokenPrivileges(token, false, ref privilege, 0, IntPtr.Zero, IntPtr.Zero))
                throw Native.Failed("SeShutdownPrivilege");
        }
        finally
        {
            Native.CloseHandle(token);
        }
    }

    // Staying up ------------------------------------------------------------------

    /// <summary>
    /// Restarts Windows' countdowns to sleep and, if wanted, to switching the screen off.
    /// Repeating this keeps the computer up, and simply stopping lets it sleep again.
    /// </summary>
    public static void StayAwake(bool screen)
    {
        const uint system = 0x1, display = 0x2;
        Native.SetThreadExecutionState(system | (screen ? display : 0));
    }

    // What it is ---------------------------------------------------------------------

    public static Battery? Battery()
    {
        const byte none = 128, unknown = 255;
        if (!Native.GetSystemPowerStatus(out var status) || status.Percent == unknown || (status.Flags & none) != 0) return null;
        return new Battery { Percent = status.Percent, Charging = status.OnMains == 1 };
    }

    public static string WindowsName()
    {
        using var key = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion");
        var name = key?.GetValue("ProductName") as string ?? "Windows";
        // Windows 11 still calls itself Windows 10 here.
        return int.TryParse(key?.GetValue("CurrentBuild") as string, out var build) && build >= 22000 ? name.Replace("Windows 10", "Windows 11") : name;
    }

    public static PowerAbilities Power()
    {
        using var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Session Manager\Power");
        return new PowerAbilities
        {
            Sleep = SleepKind(),
            Wake = WiredCards().Any(card => card.MayWake),
            FastStartup = SleepKind() != "none" && key?.GetValue("HiberbootEnabled") is 1 && HibernationIsOn(),
        };
    }

    static bool HibernationIsOn()
    {
        var can = new byte[76];
        return Native.GetPwrCapabilities(can) && can[8] != 0;
    }

    /// <summary>Real wired network cards. A magic packet does not reach Wi-Fi, and virtual cards are not hardware.</summary>
    public static List<(string Name, string Mac, bool MayWake)> WiredCards()
    {
        var armed = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);
        try
        {
            using var rows = new ManagementObjectSearcher(@"root\wmi", "SELECT InstanceName, Enable FROM MSPower_DeviceWakeEnable").Get();
            foreach (var row in rows) armed[(string)row["InstanceName"]] = (bool)row["Enable"];
        }
        catch (Exception error) when (error is ManagementException or COMException or UnauthorizedAccessException)
        {
            // Not every driver offers this. Then the card counts as not allowed to wake the computer.
        }

        var wired = new HashSet<string>(
            NetworkInterface.GetAllNetworkInterfaces().Where(card => card.NetworkInterfaceType == NetworkInterfaceType.Ethernet).Select(card => card.Id),
            StringComparer.OrdinalIgnoreCase);
        var cards = new List<(string, string, bool)>();
        using var adapters = new ManagementObjectSearcher("SELECT Name, GUID, MACAddress, PNPDeviceID FROM Win32_NetworkAdapter WHERE PhysicalAdapter = TRUE").Get();
        foreach (var adapter in adapters)
        {
            var device = adapter["PNPDeviceID"] as string ?? "";
            if (adapter["MACAddress"] is not string mac || !wired.Contains(adapter["GUID"] as string ?? "")) continue;
            if (!device.StartsWith(@"PCI\") && !device.StartsWith(@"USB\")) continue;
            cards.Add((adapter["Name"] as string ?? "Network card", mac, armed.TryGetValue(device + "_0", out var on) && on));
        }
        return cards;
    }
}
