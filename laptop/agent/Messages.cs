using System;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;

namespace Rawmote;

/// <summary>Something the server asks this computer to do.</summary>
[DataContract]
sealed class Request
{
    [DataMember(Name = "id")] public string Id { get; set; } = "";
    [DataMember(Name = "do")] public string Do { get; set; } = "";
    [DataMember(Name = "force")] public bool Force { get; set; }
    [DataMember(Name = "on")] public bool On { get; set; }
    [DataMember(Name = "text")] public string? Text { get; set; }
    [DataMember(Name = "seconds")] public int Seconds { get; set; }
    [DataMember(Name = "key")] public string? Key { get; set; }
    [DataMember(Name = "clientData")] public string? ClientData { get; set; }
    [DataMember(Name = "authenticatorData")] public string? AuthenticatorData { get; set; }
    [DataMember(Name = "signature")] public string? Signature { get; set; }
}

[DataContract]
sealed class Answer
{
    [DataMember(Name = "type")] public string Type { get; set; } = "answer";
    [DataMember(Name = "id")] public string Id { get; set; } = "";
    [DataMember(Name = "ok")] public bool Ok { get; set; } = true;
    [DataMember(Name = "error", EmitDefaultValue = false)] public string? Error { get; set; }
    [DataMember(Name = "screens", EmitDefaultValue = false)] public string[]? Screens { get; set; }
    [DataMember(Name = "cancelled", EmitDefaultValue = false)] public bool Cancelled { get; set; }
    [DataMember(Name = "challenge", EmitDefaultValue = false)] public string? Challenge { get; set; }
    [DataMember(Name = "keys", EmitDefaultValue = false)] public string[]? Keys { get; set; }

    /// <summary>Runs once the answer is on its way, for things that end the connection.</summary>
    public Action? Afterwards { get; set; }
}

/// <summary>What this computer tells the server by itself: hello, a new state, or that it is leaving.</summary>
[DataContract]
sealed class News
{
    [DataMember(Name = "type")] public string Type { get; set; } = "state";
    [DataMember(Name = "session", EmitDefaultValue = false)] public string? Session { get; set; }
    [DataMember(Name = "battery", EmitDefaultValue = false)] public Battery? Battery { get; set; }
    [DataMember(Name = "reason", EmitDefaultValue = false)] public string? Reason { get; set; }
    [DataMember(Name = "version", EmitDefaultValue = false)] public string? Version { get; set; }
    [DataMember(Name = "os", EmitDefaultValue = false)] public string? Os { get; set; }
    [DataMember(Name = "macs", EmitDefaultValue = false)] public string[]? Macs { get; set; }
    [DataMember(Name = "power", EmitDefaultValue = false)] public PowerAbilities? Power { get; set; }
    [DataMember(Name = "unlock", EmitDefaultValue = false)] public bool Unlock { get; set; }
}

[DataContract]
sealed class Battery
{
    [DataMember(Name = "percent")] public int Percent { get; set; }
    [DataMember(Name = "charging")] public bool Charging { get; set; }
}

[DataContract]
sealed class PowerAbilities
{
    /// <summary>"standby", "hibernate" or "none".</summary>
    [DataMember(Name = "sleep")] public string Sleep { get; set; } = "none";
    /// <summary>Whether Windows lets a wired network card wake this computer.</summary>
    [DataMember(Name = "wake")] public bool Wake { get; set; }
    /// <summary>With Fast Startup on, a normal shutdown leaves the network card deaf.</summary>
    [DataMember(Name = "fastStartup")] public bool FastStartup { get; set; }
}

[DataContract]
sealed class Phone
{
    [DataMember(Name = "id")] public string Id { get; set; } = "";
    [DataMember(Name = "label")] public string Label { get; set; } = "";
    [DataMember(Name = "x")] public string X { get; set; } = "";
    [DataMember(Name = "y")] public string Y { get; set; } = "";
}

[DataContract]
sealed class PhoneBook
{
    [DataMember(Name = "origin")] public string Origin { get; set; } = "";
    [DataMember(Name = "rpId")] public string RpId { get; set; } = "";
    [DataMember(Name = "phones")] public Phone[] Phones { get; set; } = [];
}

[DataContract]
sealed class Pairing
{
    [DataMember(Name = "code")] public string Code { get; set; } = "";
    [DataMember(Name = "name")] public string Name { get; set; } = "";
    [DataMember(Name = "macs")] public string[] Macs { get; set; } = [];
}

[DataContract]
sealed class Paired
{
    [DataMember(Name = "id")] public string Id { get; set; } = "";
    [DataMember(Name = "token")] public string Token { get; set; } = "";
}

[DataContract]
sealed class Problem
{
    [DataMember(Name = "detail")] public string? Detail { get; set; }
}

static class Json
{
    public static byte[] Write<T>(T value)
    {
        using var memory = new MemoryStream();
        new DataContractJsonSerializer(typeof(T)).WriteObject(memory, value);
        return memory.ToArray();
    }

    public static T Read<T>(byte[] json) where T : class
    {
        using var memory = new MemoryStream(json);
        return new DataContractJsonSerializer(typeof(T)).ReadObject(memory) as T
            ?? throw new SerializationException("empty message");
    }

    public static string Base64Url(byte[] data) =>
        Convert.ToBase64String(data).TrimEnd('=').Replace('+', '-').Replace('/', '_');

    public static byte[] FromBase64Url(string? text)
    {
        var plain = (text ?? "").Replace('-', '+').Replace('_', '/');
        return Convert.FromBase64String(plain.PadRight((plain.Length + 3) / 4 * 4, '='));
    }

    public static string Text(byte[] json) => Encoding.UTF8.GetString(json);
}

/// <summary>A reason for saying no that the owner can read on the phone.</summary>
sealed class Refused(string reason) : Exception(reason);
