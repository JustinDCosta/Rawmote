using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text;

namespace Rawmote;

/// <summary>What the install script and the owner run from a console.</summary>
static class Setup
{
    /// <summary>Joins this computer to a server. The code from the install command proves that the owner wants this.</summary>
    public static int Pair(string server, string fingerprint, string code)
    {
        Connection.TrustOnly(fingerprint);
        if (Settings.Load() is { } before && before.Server == server && before.Fingerprint == fingerprint && StillWelcome(before))
        {
            Console.WriteLine("This computer is already paired.");
            return 0;
        }
        var cards = Machine.WiredCards();
        if (cards.Count == 0) Console.WriteLine("No wired network card found. This computer cannot be turned on from a distance.");
        var paired = Json.Read<Paired>(Call(server + "/pair", null,
            Json.Write(new Pairing { Code = code, Name = Environment.MachineName, Macs = cards.Select(card => card.Mac).ToArray() })));
        new Settings { Server = server, Fingerprint = fingerprint, Token = paired.Token }.Save();
        // Phones and passwords from an earlier pairing do not belong to this one.
        ForgetUnlock();
        Console.WriteLine("Paired.");
        return 0;
    }

    static bool StillWelcome(Settings settings)
    {
        try
        {
            Call(settings.Server + "/phones", settings.Token);
            return true;
        }
        catch (Refused)
        {
            return false;
        }
    }

    /// <summary>Lets phones unlock this computer: asks which ones, and for the Windows password.</summary>
    public static int Unlock()
    {
        var settings = Settings.Load() ?? throw new Refused("Pair this computer first.");
        Connection.TrustOnly(settings.Fingerprint);
        var book = Json.Read<PhoneBook>(Call(settings.Server + "/phones", settings.Token));
        if (book.Phones.Length == 0) throw new Refused("No phone uses Rawmote yet. Open it on your phone first, then run this again.");
        var person = Sessions.Person() ?? throw new Refused("Nobody is signed in at this computer.");

        Console.WriteLine("These phones will be able to unlock this computer with a fingerprint:");
        foreach (var phone in book.Phones) Console.WriteLine("  - " + phone.Label);
        Console.Write("Are they all yours? [Y/n] ");
        if (Console.ReadLine()?.Trim().ToLowerInvariant() is not ("" or "y" or "yes"))
        {
            Console.WriteLine("Nothing changed. Remove the phones you do not know in Rawmote's settings.");
            return 1;
        }

        Console.WriteLine();
        Console.WriteLine($"Windows password of {person.Value}. The password, not the PIN.");
        Console.WriteLine("It is stored encrypted on this computer only, and never sent to the server.");
        for (var attempt = 1; ; attempt++)
        {
            Console.Write("Password: ");
            var password = ReadHidden();
            if (password.Length == 0) return 1;
            if (IsPassword(person, password))
            {
                new UnlockSettings { Sid = person.Translate(typeof(SecurityIdentifier)).Value, Password = password, Phones = book }.Save();
                break;
            }
            Console.WriteLine("Windows did not accept that.");
            if (attempt < 3) continue;
            Console.WriteLine("If you are sure, lock this computer, sign in once with the password instead of the PIN, and run this again.");
            return 1;
        }
        SignInScreen.Add();
        RestartService();
        Console.WriteLine("Fingerprint unlock is on.");
        return 0;
    }

    public static int ForgetUnlock()
    {
        SignInScreen.Remove();
        UnlockSettings.Forget();
        return 0;
    }

    static void RestartService()
    {
        using var service = new ServiceController("Rawmote");
        try
        {
            if (service.Status != ServiceControllerStatus.Running) return;
            service.Stop();
            service.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(15));
            service.Start();
        }
        catch (InvalidOperationException)
        {
            // Not installed yet: the install script starts it later.
        }
    }

    static bool IsPassword(NTAccount person, string password)
    {
        var parts = person.Value.Split('\\');
        var online = OnlineAccount(parts[1]);
        return SignsIn(parts[1], parts[0], password) || (online != null && SignsIn(online.Value.Name, online.Value.Provider, password));
    }

    static bool SignsIn(string user, string domain, string password)
    {
        const int interactive = 2;
        if (!Native.LogonUserW(user, domain, password, interactive, 0, out var token)) return false;
        Native.CloseHandle(token);
        return true;
    }

    /// <summary>For somebody who signs in with a Microsoft account: its address and provider.</summary>
    static (string Name, string Provider)? OnlineAccount(string user)
    {
        // USER_INFO_24: is online (int), flags (int), provider, name, sid
        if (Native.NetUserGetInfo(null, user, 24, out var info) != 0) return null;
        try
        {
            if (Marshal.ReadInt32(info) == 0) return null;
            return (Marshal.PtrToStringUni(Marshal.ReadIntPtr(info, 16)) ?? "", Marshal.PtrToStringUni(Marshal.ReadIntPtr(info, 8)) ?? "");
        }
        finally
        {
            Native.NetApiBufferFree(info);
        }
    }

    static string ReadHidden()
    {
        if (Console.IsInputRedirected) return Console.ReadLine() ?? "";
        var text = new StringBuilder();
        while (true)
        {
            var key = Console.ReadKey(intercept: true);
            if (key.Key == ConsoleKey.Enter) break;
            if (key.Key == ConsoleKey.Backspace && text.Length > 0)
            {
                text.Length--;
                Console.Write("\b \b");
            }
            else if (!char.IsControl(key.KeyChar))
            {
                text.Append(key.KeyChar);
                Console.Write('*');
            }
        }
        Console.WriteLine();
        return text.ToString();
    }

    /// <summary>One request to the server. With a body it is a POST.</summary>
    static byte[] Call(string address, string? token, byte[]? body = null)
    {
        using var client = new WebClient();
        if (token != null) client.Headers["Authorization"] = "Bearer " + token;
        client.Headers["Content-Type"] = "application/json";
        try
        {
            return body == null ? client.DownloadData(address) : client.UploadData(address, body);
        }
        catch (WebException error) when (error.Response is HttpWebResponse response)
        {
            using var memory = new MemoryStream();
            response.GetResponseStream()!.CopyTo(memory);
            throw new Refused(Explanation(memory.ToArray()) ?? $"The server answered {(int)response.StatusCode}.");
        }
    }

    static string? Explanation(byte[] answer)
    {
        try { return Json.Read<Problem>(answer).Detail; }
        catch (System.Runtime.Serialization.SerializationException) { return null; }
    }
}
