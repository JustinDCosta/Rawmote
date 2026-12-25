using System;
using System.Collections.Generic;
using System.Linq;
using Microsoft.Win32;

namespace Rawmote;

/// <summary>
/// Windows offers whatever sign-in method was used last. A remote unlock must not change that, so the
/// person at the keyboard still gets their usual PIN or fingerprint reader. This notes the last methods
/// before an unlock and puts them back afterwards.
/// </summary>
sealed class SignInHabits
{
    const string LogonUi = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI";
    const string LastMethod = "LastLoggedOnProvider";

    string? method;
    readonly Dictionary<string, string> perPerson = [];

    public static SignInHabits Remember()
    {
        var habits = new SignInHabits();
        using var last = Registry.LocalMachine.OpenSubKey(LogonUi);
        habits.method = last?.GetValue(LastMethod) as string;
        using var people = last?.OpenSubKey("UserTile");
        foreach (var sid in people?.GetValueNames() ?? [])
            if (people!.GetValue(sid) is string provider) habits.perPerson[sid] = provider;
        return habits;
    }

    public void Restore()
    {
        try
        {
            using var last = Registry.LocalMachine.OpenSubKey(LogonUi, writable: true);
            if (IsOurs(last?.GetValue(LastMethod)))
            {
                if (method != null && !IsOurs(method)) last!.SetValue(LastMethod, method);
                else last!.DeleteValue(LastMethod);
            }
            using var people = last?.OpenSubKey("UserTile", writable: true);
            foreach (var sid in people?.GetValueNames().Where(sid => IsOurs(people.GetValue(sid))).ToArray() ?? [])
            {
                if (perPerson.TryGetValue(sid, out var before) && !IsOurs(before)) people!.SetValue(sid, before);
                else people!.DeleteValue(sid);
            }
        }
        catch (Exception error) when (error is UnauthorizedAccessException or System.Security.SecurityException or System.IO.IOException)
        {
            Log.Write("Could not restore the usual sign-in method: " + error.Message);
        }
    }

    static bool IsOurs(object? provider) => string.Equals(provider as string, SignInScreen.Id, StringComparison.OrdinalIgnoreCase);
}
