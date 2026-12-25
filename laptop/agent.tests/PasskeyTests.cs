using System;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using Xunit;

namespace Rawmote.Tests;

public sealed class PasskeyTests : IDisposable
{
    const string Origin = "https://home.example.ts.net:8420", RpId = "home.example.ts.net";

    readonly ECDsa key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
    readonly byte[] challenge = RandomNumberGenerator.GetBytes(32);

    public void Dispose() => key.Dispose();

    static Phone PhoneOf(ECDsa key)
    {
        var point = key.ExportParameters(false).Q;
        return new Phone { Id = "phone", X = Json.Base64Url(point.X!), Y = Json.Base64Url(point.Y!) };
    }

    /// <summary>What a phone answers. Every argument can be bent to make a wrong answer.</summary>
    (byte[] Client, byte[] Authenticator, byte[] Signature) Sign(string type = "webauthn.get", byte[]? over = null,
        string origin = Origin, string rpId = RpId, byte flags = 0x05, ECDsa? with = null)
    {
        var client = Encoding.UTF8.GetBytes(
            $$"""{"type":"{{type}}","challenge":"{{Json.Base64Url(over ?? challenge)}}","origin":"{{origin}}","other":{"a":[1]},"crossOrigin":false}""");
        byte[] authenticator = [.. SHA256.HashData(Encoding.UTF8.GetBytes(rpId)), flags, 0, 0, 0, 0];
        var signature = (with ?? key).SignData([.. authenticator, .. SHA256.HashData(client)], HashAlgorithmName.SHA256, DSASignatureFormat.Rfc3279DerSequence);
        return (client, authenticator, signature);
    }

    void Check((byte[] Client, byte[] Authenticator, byte[] Signature) answer) =>
        Passkey.Check(PhoneOf(key), Origin, RpId, challenge, answer.Client, answer.Authenticator, answer.Signature);

    void Refuses((byte[] Client, byte[] Authenticator, byte[] Signature) answer) => Assert.Throws<Refused>(() => Check(answer));

    [Fact] public void AcceptsTheOwnersFingerprint() => Check(Sign());

    /// <summary>One signature in 128 or so contains a short number, and those must work too.</summary>
    [Fact]
    public void AcceptsEveryShapeOfSignature()
    {
        for (var i = 0; i < 3000; i++) Check(Sign());
    }

    [Fact] public void RefusesAnAnswerToAnotherChallenge() => Refuses(Sign(over: RandomNumberGenerator.GetBytes(32)));

    [Fact] public void RefusesAnotherWebsite() => Refuses(Sign(origin: "https://home.example.ts.net:9999"));

    [Fact] public void RefusesAnotherServer() => Refuses(Sign(rpId: "evil.example"));

    [Fact] public void RefusesARegistrationPosingAsASignIn() => Refuses(Sign(type: "webauthn.create"));

    [Theory]
    [InlineData(0x00)]
    [InlineData(0x01)] // touched, but no fingerprint
    [InlineData(0x04)]
    public void RefusesWithoutAFingerprint(byte flags) => Refuses(Sign(flags: flags));

    [Fact]
    public void RefusesAnotherPhone()
    {
        using var stranger = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        Refuses(Sign(with: stranger));
    }

    [Fact]
    public void RefusesAnythingChangedOnTheWay()
    {
        var good = Sign();
        for (var i = 0; i < good.Signature.Length; i++)
        {
            var bent = (byte[])good.Signature.Clone();
            bent[i] ^= 0x40;
            Refuses((good.Client, good.Authenticator, bent));
        }
        var counted = (byte[])good.Authenticator.Clone();
        counted[36] = 1;
        Refuses((good.Client, counted, good.Signature));
    }

    [Fact]
    public void RefusesGarbage()
    {
        var good = Sign();
        Refuses(([], [], []));
        Refuses((good.Client, good.Authenticator, []));
        Refuses((good.Client, good.Authenticator, [.. good.Signature, 0]));
        Refuses((good.Client, good.Authenticator, good.Signature.Take(20).ToArray()));
        Refuses((good.Client, good.Authenticator.Take(30).ToArray(), good.Signature));
        Refuses((Encoding.UTF8.GetBytes("null"), good.Authenticator, good.Signature));
        Refuses((Encoding.UTF8.GetBytes("{\"type\":\"webauthn.get\""), good.Authenticator, good.Signature));
        Refuses((good.Client, good.Authenticator, [0x30, 0x06, 0x02, 0x01, 0x00, 0x02, 0x01, 0x00])); // the two zeros some libraries once accepted
    }
}
