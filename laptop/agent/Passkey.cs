using System;
using System.Linq;
using System.Runtime.Serialization;
using System.Security.Cryptography;

namespace Rawmote;

/// <summary>
/// Checks a phone's signed answer to a challenge (a WebAuthn assertion).
/// This happens here and not on the server, so that taking over the server is not enough
/// to unlock this computer.
/// </summary>
static class Passkey
{
    const byte Present = 0x01, Verified = 0x04;

    [DataContract]
    sealed class ClientData
    {
        [DataMember(Name = "type")] public string? Type { get; set; }
        [DataMember(Name = "challenge")] public string? Challenge { get; set; }
        [DataMember(Name = "origin")] public string? Origin { get; set; }
    }

    /// <summary>Throws <see cref="Refused"/> unless the owner of the phone approved this very challenge.</summary>
    public static void Check(Phone phone, string origin, string rpId, byte[] challenge,
        byte[] clientData, byte[] authenticatorData, byte[] signature)
    {
        if (!IsGenuine(phone, origin, rpId, challenge, clientData, authenticatorData, signature))
            throw new Refused("The fingerprint could not be verified.");
    }

    static bool IsGenuine(Phone phone, string origin, string rpId, byte[] challenge,
        byte[] clientData, byte[] authenticatorData, byte[] signature)
    {
        using var sha = SHA256.Create();
        try
        {
            var said = Json.Read<ClientData>(clientData);
            if (said.Type != "webauthn.get" || said.Origin != origin) return false;
            if (!Json.FromBase64Url(said.Challenge).SequenceEqual(challenge)) return false;

            if (authenticatorData.Length < 37) return false;
            if (!authenticatorData.Take(32).SequenceEqual(sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(rpId)))) return false;
            const byte needed = Present | Verified;
            if ((authenticatorData[32] & needed) != needed) return false;

            var signed = authenticatorData.Concat(sha.ComputeHash(clientData)).ToArray();
            using var key = ECDsa.Create(new ECParameters
            {
                Curve = ECCurve.NamedCurves.nistP256,
                Q = new ECPoint { X = Json.FromBase64Url(phone.X), Y = Json.FromBase64Url(phone.Y) },
            });
            return key.VerifyData(signed, FromDer(signature), HashAlgorithmName.SHA256);
        }
        catch (Exception error) when (error is SerializationException or FormatException or CryptographicException or ArgumentException)
        {
            return false;
        }
    }

    /// <summary>Phones sign as DER (two numbers with lengths); .NET wants the two numbers side by side.</summary>
    static byte[] FromDer(byte[] der)
    {
        if (der.Length < 8 || der[0] != 0x30 || der[1] != der.Length - 2) throw new FormatException("not a DER signature");
        var result = new byte[64];
        var at = 2;
        for (var half = 0; half < 2; half++)
        {
            if (at + 2 > der.Length || der[at] != 0x02) throw new FormatException("not a DER signature");
            var length = der[at + 1];
            at += 2;
            if (length == 0 || at + length > der.Length) throw new FormatException("not a DER signature");
            var number = der.Skip(at).Take(length).SkipWhile(b => b == 0).ToArray();
            if (number.Length > 32) throw new FormatException("number too large");
            number.CopyTo(result, half * 32 + 32 - number.Length);
            at += length;
        }
        if (at != der.Length) throw new FormatException("data after the signature");
        return result;
    }
}
