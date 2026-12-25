using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.WebSockets;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;

namespace Rawmote;

/// <summary>Keeps a connection to the server open for as long as this computer is awake.</summary>
sealed class Connection(Settings settings, Func<News> hello, Func<Request, Task<Answer>> handle)
{
    static readonly TimeSpan LongestWait = TimeSpan.FromSeconds(60);
    // After saying goodbye. Shorter than the server waits before it cuts the plug, so if the
    // computer stays on after all, the server hears from it in time.
    static readonly TimeSpan Goodbye = TimeSpan.FromSeconds(8);

    readonly SemaphoreSlim sending = new(1, 1);
    readonly SemaphoreSlim nudge = new(0, 1);
    volatile ClientWebSocket? current;
    DateTime quietUntil;

    /// <summary>Accept exactly one certificate: the one this computer was paired with.</summary>
    public static void TrustOnly(string fingerprint)
    {
        ServicePointManager.DefaultConnectionLimit = 8;
        WebRequest.DefaultWebProxy = null;
        ServicePointManager.ServerCertificateValidationCallback = (_, certificate, _, _) =>
        {
            if (certificate == null) return false;
            using var sha = SHA256.Create();
            var actual = BitConverter.ToString(sha.ComputeHash(certificate.GetRawCertData())).Replace("-", "");
            return string.Equals(actual, fingerprint, StringComparison.OrdinalIgnoreCase);
        };
    }

    public async Task Run(CancellationToken stop)
    {
        var wait = TimeSpan.FromSeconds(1);
        var lastProblem = "";
        while (!stop.IsCancellationRequested)
        {
            try
            {
                using var socket = new ClientWebSocket();
                socket.Options.SetRequestHeader("Authorization", "Bearer " + settings.Token);
                socket.Options.KeepAliveInterval = TimeSpan.FromSeconds(15);
                using (var patience = CancellationTokenSource.CreateLinkedTokenSource(stop))
                {
                    patience.CancelAfter(TimeSpan.FromSeconds(10));
                    await socket.ConnectAsync(new Uri(settings.Server.Replace("https://", "wss://") + "/link"), patience.Token);
                }
                await Send(socket, hello());
                current = socket;
                wait = TimeSpan.FromSeconds(1);
                lastProblem = "";
                Log.Write("Connected");
                await Listen(socket, stop);
                Log.Write("The connection was closed");
            }
            catch (Exception error) when (!stop.IsCancellationRequested)
            {
                var problem = error.GetBaseException().Message;
                if (problem != lastProblem) Log.Write("Not connected: " + problem);
                lastProblem = problem;
            }
            catch (OperationCanceledException)
            {
                return;
            }
            finally
            {
                current = null;
            }

            var quiet = quietUntil - DateTime.UtcNow;
            var hurried = false;
            try { hurried = await nudge.WaitAsync(quiet > wait ? quiet : wait, stop); }
            catch (OperationCanceledException) { return; }
            wait = hurried ? TimeSpan.FromSeconds(1) : TimeSpan.FromTicks(Math.Min(wait.Ticks * 2, LongestWait.Ticks));
        }
    }

    public bool IsOpen => current is { State: WebSocketState.Open };

    /// <summary>Connect right now instead of waiting for the next try.</summary>
    public void Hurry()
    {
        quietUntil = default;
        current?.Abort();
        try { nudge.Release(); } catch (SemaphoreFullException) { }
    }

    public async Task Tell(News news)
    {
        if (current is not { State: WebSocketState.Open } socket) return;
        try
        {
            await Send(socket, news);
        }
        catch (Exception error) when (error is WebSocketException or OperationCanceledException or ObjectDisposedException or InvalidOperationException)
        {
            socket.Abort();
        }
    }

    /// <summary>
    /// Say why the connection ends, so the server can tell sleep from a broken cable.
    /// Windows only gives about two seconds for this.
    /// </summary>
    public void Leave(string reason)
    {
        quietUntil = DateTime.UtcNow + Goodbye;
        if (current is not { } socket) return;
        try
        {
            Tell(new News { Type = "down", Reason = reason }).Wait(1000);
            socket.CloseOutputAsync(WebSocketCloseStatus.EndpointUnavailable, reason, CancellationToken.None).Wait(500);
        }
        catch (AggregateException) { }
        socket.Abort();
    }

    async Task Send<T>(ClientWebSocket socket, T message)
    {
        var data = new ArraySegment<byte>(Json.Write(message));
        using var patience = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        await sending.WaitAsync(patience.Token);
        try
        {
            await socket.SendAsync(data, WebSocketMessageType.Text, true, patience.Token);
        }
        finally
        {
            sending.Release();
        }
    }

    async Task Listen(ClientWebSocket socket, CancellationToken stop)
    {
        var buffer = new ArraySegment<byte>(new byte[16 * 1024]);
        while (true)
        {
            using var message = new MemoryStream();
            WebSocketReceiveResult part;
            do
            {
                part = await socket.ReceiveAsync(buffer, stop);
                if (part.MessageType == WebSocketMessageType.Close) return;
                message.Write(buffer.Array!, 0, part.Count);
            }
            while (!part.EndOfMessage);
            _ = Respond(socket, Json.Read<Request>(message.ToArray()));
        }
    }

    async Task Respond(ClientWebSocket socket, Request request)
    {
        Answer answer;
        try
        {
            answer = await handle(request);
        }
        catch (Refused no)
        {
            answer = new Answer { Ok = false, Error = no.Message };
        }
        catch (Exception error)
        {
            Log.Write($"{request.Do} failed: {error}");
            answer = new Answer { Ok = false, Error = "Something went wrong on the computer. Its log says more." };
        }
        answer.Id = request.Id;
        try
        {
            await Send(socket, answer);
        }
        catch (Exception error)
        {
            Log.Write($"Could not answer {request.Do}: {error.GetBaseException().Message}");
            socket.Abort();
        }
        answer.Afterwards?.Invoke();
    }
}
