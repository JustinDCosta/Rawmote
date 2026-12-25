using System;
using System.IO;
using System.IO.Pipes;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Rawmote;

/// <summary>
/// The person at the computer. A Windows service lives in a session of its own and cannot see
/// their desktop, so whatever needs it is done by a short-lived copy of this program there.
/// </summary>
static class Sessions
{
    const int UserName = 5, DomainName = 7, InfoEx = 25;

    public static readonly string Program_ = Assembly.GetExecutingAssembly().Location;

    /// <summary>"unlocked", "locked", or "signin" when nobody is signed in.</summary>
    public static string State()
    {
        var session = Native.WTSGetActiveConsoleSessionId();
        if (string.IsNullOrEmpty(Text(session, UserName))) return "signin";
        if (!Native.WTSQuerySessionInformationW(IntPtr.Zero, session, InfoEx, out var info, out _)) return "locked";
        try
        {
            // WTSINFOEX: level, padding, session id, connection state, then 0 for locked and 1 for unlocked.
            return Marshal.ReadInt32(info, 16) == 1 ? "unlocked" : "locked";
        }
        finally
        {
            Native.WTSFreeMemory(info);
        }
    }

    /// <summary>The account signed in at the computer, or null.</summary>
    public static NTAccount? Person()
    {
        var session = Native.WTSGetActiveConsoleSessionId();
        var name = Text(session, UserName);
        return string.IsNullOrEmpty(name) ? null : new NTAccount(Text(session, DomainName), name);
    }

    static string Text(uint session, int what)
    {
        if (!Native.WTSQuerySessionInformationW(IntPtr.Zero, session, what, out var buffer, out _)) return "";
        try { return Marshal.PtrToStringUni(buffer) ?? ""; }
        finally { Native.WTSFreeMemory(buffer); }
    }

    /// <summary>Runs one of the <see cref="Helper"/> jobs on the person's desktop and talks to it over a private pipe.</summary>
    public static async Task<T> Help<T>(string job, TimeSpan patience, Func<Stream, T> talk, CancellationToken stop = default)
    {
        var session = Native.WTSGetActiveConsoleSessionId();
        if (!Native.WTSQueryUserToken(session, out var token)) throw new Refused("Nobody is signed in on the computer.");
        try
        {
            using var person = new WindowsIdentity(token);
            var rules = new PipeSecurity();
            rules.AddAccessRule(new PipeAccessRule(person.User!, PipeAccessRights.ReadWrite, AccessControlType.Allow));
            rules.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null), PipeAccessRights.FullControl, AccessControlType.Allow));
            var name = "Rawmote-" + Guid.NewGuid().ToString("N");
            using var pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 1, PipeTransmissionMode.Byte, PipeOptions.Asynchronous, 65536, 65536, rules);

            using var limit = CancellationTokenSource.CreateLinkedTokenSource(stop);
            limit.CancelAfter(patience);
            Start(token, @"winsta0\default", $"{job} {name}");
            await pipe.WaitForConnectionAsync(limit.Token);
            // Closing the pipe is what ends a conversation that takes too long.
            using (limit.Token.Register(pipe.Dispose))
                return await Task.Run(() => talk(pipe));
        }
        catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException)
        {
            stop.ThrowIfCancellationRequested();
            Log.Write($"{job}: {error.Message}");
            throw new Refused("The computer's desktop did not answer.");
        }
        finally
        {
            Native.CloseHandle(token);
        }
    }

    /// <summary>Presses a key on the lock screen, as somebody sitting there would to get on.</summary>
    public static void KnockOnLockScreen()
    {
        const uint duplicate = 0x2, everything = 0xF01FF;
        const int sessionId = 12;
        if (!Native.OpenProcessToken(Native.GetCurrentProcess(), duplicate, out var mine)) throw Native.Failed("OpenProcessToken");
        try
        {
            if (!Native.DuplicateTokenEx(mine, everything, IntPtr.Zero, 2, 1, out var token)) throw Native.Failed("DuplicateTokenEx");
            try
            {
                var session = Native.WTSGetActiveConsoleSessionId();
                if (!Native.SetTokenInformation(token, sessionId, ref session, sizeof(uint))) throw Native.Failed("SetTokenInformation");
                Start(token, @"winsta0\winlogon", "knock");
            }
            finally
            {
                Native.CloseHandle(token);
            }
        }
        finally
        {
            Native.CloseHandle(mine);
        }
    }

    static void Start(IntPtr token, string desktop, string arguments)
    {
        const uint unicodeEnvironment = 0x400, noWindow = 0x08000000;
        if (!Native.CreateEnvironmentBlock(out var environment, token, false)) throw Native.Failed("CreateEnvironmentBlock");
        try
        {
            var startup = new Native.StartupInfo { Size = Marshal.SizeOf<Native.StartupInfo>(), Desktop = desktop };
            var command = new StringBuilder($"\"{Program_}\" {arguments}");
            if (!Native.CreateProcessAsUserW(token, Program_, command, IntPtr.Zero, IntPtr.Zero, false,
                    unicodeEnvironment | noWindow, environment, Path.GetDirectoryName(Program_), ref startup, out var process))
                throw Native.Failed("Could not start a helper");
            Native.CloseHandle(process.Thread);
            Native.CloseHandle(process.Process);
        }
        finally
        {
            Native.DestroyEnvironmentBlock(environment);
        }
    }
}
