using System.Text;
using Xunit;

namespace Rawmote.Tests;

public sealed class MessageTests
{
    static string Written<T>(T value) => Json.Text(Json.Write(value));

    [Fact]
    public void AnswersCarryOnlyWhatTheyHave()
    {
        Assert.Equal("""{"id":"a1","ok":true,"type":"answer"}""", Written(new Answer { Id = "a1" }));
        Assert.Equal("""{"error":"No.","id":"a1","ok":false,"type":"answer"}""", Written(new Answer { Id = "a1", Ok = false, Error = "No." }));
    }

    [Fact]
    public void NewsCarriesTheBattery() => Assert.Equal(
        """{"battery":{"charging":true,"percent":82},"session":"locked","type":"state"}""",
        Written(new News { Session = "locked", Battery = new Battery { Percent = 82, Charging = true } }));

    [Fact]
    public void RequestsAreReadInAnyOrderAndUnknownPartsAreSkipped()
    {
        var request = Json.Read<Request>(Encoding.UTF8.GetBytes("""{"force":true,"new":{"x":[1]},"do":"shutdown","id":"7"}"""));
        Assert.Equal(("7", "shutdown", true), (request.Id, request.Do, request.Force));
    }

    [Theory]
    [InlineData(new byte[] { 0xFB, 0xFF }, "-_8")]
    [InlineData(new byte[] { 1 }, "AQ")]
    [InlineData(new byte[] { }, "")]
    public void Base64UrlGoesBothWays(byte[] data, string text)
    {
        Assert.Equal(text, Json.Base64Url(data));
        Assert.Equal(data, Json.FromBase64Url(text));
    }
}
