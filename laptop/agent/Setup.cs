using System;
using System.IO;
using System.Linq;
using System.Net;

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
