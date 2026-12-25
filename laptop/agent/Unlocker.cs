using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Rawmote;

/// <summary>Unlocks this computer for a phone that was approved when unlocking was set up.</summary>
sealed class Unlocker
{
    static readonly TimeSpan ChallengeLasts = TimeSpan.FromSeconds(75), SignInPatience = TimeSpan.FromSeconds(35);

    sealed class Challenge(byte[] bytes)
    {
        public readonly byte[] Bytes = bytes;
        public readonly Stopwatch Age = Stopwatch.StartNew();
    }

    Challenge? open;

    public Answer Begin()
    {
        var setup = UnlockSettings.Load() ?? throw new Refused("Fingerprint unlock is not set up on this computer.");
        if (Sessions.State() == "unlocked") throw new Refused("It is already unlocked.");
        var bytes = new byte[32];
        using (var random = RandomNumberGenerator.Create()) random.GetBytes(bytes);
        open = new Challenge(bytes);
        return new Answer { Challenge = Json.Base64Url(bytes), Keys = setup.Phones.Phones.Select(phone => phone.Id).ToArray() };
    }

    public async Task<Answer> Finish(Request request)
    {
        // Taken away at once: one challenge is good for one try.
        var challenge = Interlocked.Exchange(ref open, null);
        if (challenge == null || challenge.Age.Elapsed > ChallengeLasts) throw new Refused("That took too long. Try again.");
        var setup = UnlockSettings.Load() ?? throw new Refused("Fingerprint unlock is not set up on this computer.");
        var phone = setup.Phones.Phones.FirstOrDefault(phone => phone.Id == request.Key)
            ?? throw new Refused("This phone is not allowed to unlock the computer. Set up fingerprint unlock again on the computer.");
        Passkey.Check(phone, setup.Phones.Origin, setup.Phones.RpId, challenge.Bytes,
            Json.FromBase64Url(request.ClientData), Json.FromBase64Url(request.AuthenticatorData), Json.FromBase64Url(request.Signature));

        Log.Write($"Unlocking for {phone.Label}");
        var habits = SignInHabits.Remember();
        await Task.Run(() => SignIn(setup));
        _ = Task.Delay(3000).ContinueWith(_ => habits.Restore());
        return new Answer();
    }

    /// <summary>
    /// Hands the password to RawmoteUnlock.dll, which Windows loads into its sign-in screen.
    /// That screen can be busy, for example with an error somebody has to confirm. A key press helps then.
    /// </summary>
    static void SignIn(UnlockSettings setup)
    {
        var clock = Stopwatch.StartNew();
        using var pipe = Reach(clock);
        var message = Encoding.Unicode.GetBytes($"{setup.Sid}\0{setup.Password}\0");
        pipe.Write(message, 0, message.Length);
        Array.Clear(message, 0, message.Length);

        // The DLL reports the status Windows gave it. Success shows up sooner as an unlocked session.
        var status = new byte[4];
        var reply = pipe.ReadAsync(status, 0, 4);
        var lastKnock = clock.Elapsed;
        while (clock.Elapsed < SignInPatience)
        {
            if (Sessions.State() == "unlocked") return;
            if (reply.Status == TaskStatus.RanToCompletion && reply.Result == 4 && BitConverter.ToInt32(status, 0) is < 0 and var code)
            {
                Log.Write($"Windows refused the sign-in: 0x{code:X8}");
                Sessions.KnockOnLockScreen(); // confirms the error, so it is not in the way later
                throw new Refused("Windows did not accept the saved password. Set up fingerprint unlock again on the computer.");
            }
            if (!reply.IsCompleted && clock.Elapsed - lastKnock > TimeSpan.FromSeconds(4))
            {
                Sessions.KnockOnLockScreen();
                lastKnock = clock.Elapsed;
            }
            Thread.Sleep(100);
        }
        throw new Refused("Windows did not unlock in time.");
    }

    static NamedPipeClientStream Reach(Stopwatch clock)
    {
        var name = $"RawmoteUnlock-{Native.WTSGetActiveConsoleSessionId()}";
        while (true)
        {
            var pipe = new NamedPipeClientStream(".", name, PipeDirection.InOut, PipeOptions.Asynchronous, TokenImpersonationLevel.Anonymous);
            try
            {
                pipe.Connect(1500);
                RequireWindowsItself(pipe);
                return pipe;
            }
            catch (Exception error) when (error is TimeoutException or IOException)
            {
                pipe.Dispose();
                if (clock.Elapsed > TimeSpan.FromSeconds(20)) throw new Refused("Windows' sign-in screen did not answer.");
                Sessions.KnockOnLockScreen();
            }
        }
    }

    /// <summary>Any program could offer a pipe with this name. The sign-in screen runs as Windows itself.</summary>
    static void RequireWindowsItself(NamedPipeClientStream pipe)
    {
        const uint queryLimited = 0x1000, query = 0x8;
        if (!Native.GetNamedPipeServerProcessId(pipe.SafePipeHandle, out var id)) throw Native.Failed("GetNamedPipeServerProcessId");
        var process = Native.OpenProcess(queryLimited, false, id);
        if (process == IntPtr.Zero) throw Native.Failed("OpenProcess");
        try
        {
            if (!Native.OpenProcessToken(process, query, out var token)) throw Native.Failed("OpenProcessToken");
            try
            {
                using var identity = new WindowsIdentity(token);
                if (!identity.IsSystem) throw new InvalidOperationException($"{identity.Name} is posing as the sign-in screen");
            }
            finally
            {
                Native.CloseHandle(token);
            }
        }
        finally
        {
            Native.CloseHandle(process);
        }
    }
}
