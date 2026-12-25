using System;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Net.NetworkInformation;
using System.ServiceProcess;
using System.Threading;
using System.Threading.Tasks;

namespace Rawmote;

/// <summary>Carries out what the server asks for and keeps it informed about this computer.</summary>
sealed class Agent : IDisposable
{
    // After waking from the network Windows goes back to sleep within two minutes unless somebody
    // touches the computer. That is too short to unlock it from a phone.
    static readonly TimeSpan AwakeAfterWaking = TimeSpan.FromMinutes(10);

    readonly CancellationTokenSource stop = new();
    readonly Connection connection;
    readonly Unlocker unlocker = new();
    readonly Timer everyHalfMinute;
    Task running = Task.CompletedTask;
    DateTime awakeUntil;
    CancellationTokenSource? watching, countingDown;

    public Agent(Settings settings)
    {
        Connection.TrustOnly(settings.Fingerprint);
        connection = new Connection(settings, Hello, Handle);
        everyHalfMinute = new Timer(_ => Tick());
    }

    public void Start()
    {
        running = Task.Run(() => connection.Run(stop.Token));
        everyHalfMinute.Change(0, 30_000);
        NetworkChange.NetworkAddressChanged += (_, _) => { if (!connection.IsOpen) connection.Hurry(); };
    }

    public void Dispose()
    {
        everyHalfMinute.Dispose();
        stop.Cancel();
        watching?.Cancel();
        countingDown?.Cancel();
        running.Wait(3000);
    }

    public void Leave(string reason) => connection.Leave(reason);

    /// <summary>The computer is awake again, but not necessarily because somebody is there.</summary>
    public void Woke()
    {
        Log.Write("Awake");
        awakeUntil = DateTime.UtcNow + AwakeAfterWaking;
        Tick();
        connection.Hurry();
    }

    public void Report() => _ = connection.Tell(new News { Session = Sessions.State(), Battery = Machine.Battery() });

    void Tick()
    {
        if (watching != null || DateTime.UtcNow < awakeUntil) Machine.StayAwake(screen: false);
        // Also proves that the connection still works.
        Report();
    }

    News Hello() => new()
    {
        Type = "hello",
        Version = Assembly.GetExecutingAssembly().GetName().Version.ToString(3),
        Os = Machine.WindowsName(),
        Macs = Machine.WiredCards().Select(card => card.Mac).ToArray(),
        Session = Sessions.State(),
        Battery = Machine.Battery(),
        Power = Machine.Power(),
        Unlock = UnlockSettings.Exists,
    };

    async Task<Answer> Handle(Request request)
    {
        if (request.Do is not "look" and not "unlock_begin") Log.Write("Asked to " + request.Do.Replace('_', ' '));
        switch (request.Do)
        {
            case "sleep":
                var kind = Machine.SleepKind();
                if (kind == "none") throw new Refused("This computer cannot sleep. Shut it down instead.");
                return new Answer { Afterwards = () => Task.Run(() => Machine.Sleep(hibernate: kind == "hibernate")) };
            case "shutdown":
            case "restart":
                await Leave(restart: request.Do == "restart", request.Force);
                return new Answer();
            case "lock":
                if (Sessions.State() == "unlocked" && await Sessions.Help("lock", TimeSpan.FromSeconds(10), pipe => pipe.ReadByte()) != 1)
                    throw new Refused("Windows did not lock the computer.");
                return new Answer();
            case "look":
                return new Answer { Screens = await Look() };
            case "stay_awake":
                StayAwake(request.On);
                return new Answer();
            case "countdown":
                return new Answer { Cancelled = await Countdown(request.Text ?? "", request.Seconds) };
            case "countdown_over":
                countingDown?.Cancel();
                return new Answer();
            case "unlock_begin":
                return unlocker.Begin();
            case "unlock":
                return await unlocker.Finish(request);
            default:
                throw new Refused("This computer's version of Rawmote is too old for that. Install it again.");
        }
    }

    static async Task Leave(bool restart, bool force)
    {
        if (force || Sessions.State() == "signin")
        {
            Machine.ForceDown(restart);
            return;
        }
        const int someoneElse = 1191, locked = 1271;
        var error = await Sessions.Help(restart ? "restart" : "shutdown", TimeSpan.FromSeconds(15), pipe => new BinaryReader(pipe).ReadInt32());
        if (error == someoneElse) throw new Refused("Somebody else is signed in on this computer as well.");
        if (error == locked) throw new Refused("It is locked, so open programs cannot speak up about unsaved work.");
        if (error != 0) throw new Refused("Windows refused: " + new Win32Exception(error).Message);
    }

    static async Task<string[]> Look()
    {
        switch (Sessions.State())
        {
            case "signin": throw new Refused("Nobody is signed in, so there is nothing to see.");
            case "locked": throw new Refused("The screen is locked, so there is nothing to see.");
        }
        var pictures = await Sessions.Help("look", TimeSpan.FromSeconds(30), pipe =>
        {
            var reader = new BinaryReader(pipe);
            return Enumerable.Range(0, reader.ReadInt32()).Select(_ => reader.ReadBytes(reader.ReadInt32())).ToArray();
        });
        if (pictures.Length == 0) throw new Refused("Windows is showing a protected screen, so there is nothing to see.");
        return pictures.Select(Convert.ToBase64String).ToArray();
    }

    /// <summary>While it is being watched, the computer stays up and its screen stays on.</summary>
    void StayAwake(bool on)
    {
        watching?.Cancel();
        watching = null;
        if (!on) return;
        var mine = watching = CancellationTokenSource.CreateLinkedTokenSource(stop.Token);
        Tick();
        Task.Run(async () =>
        {
            while (!mine.IsCancellationRequested)
            {
                try
                {
                    // Ends when watching stops or when the person signs out. Then it needs a new helper.
                    await Sessions.Help("stay-awake", TimeSpan.FromDays(20), pipe => pipe.ReadByte(), mine.Token);
                }
                catch (Exception error) when (error is Refused or OperationCanceledException or InvalidOperationException) { }
                await Task.Delay(TimeSpan.FromSeconds(30), mine.Token).ContinueWith(_ => { });
            }
        });
    }

    async Task<bool> Countdown(string text, int seconds)
    {
        countingDown?.Cancel();
        using var mine = countingDown = CancellationTokenSource.CreateLinkedTokenSource(stop.Token);
        try
        {
            return await Sessions.Help("countdown", TimeSpan.FromSeconds(seconds + 10), pipe =>
            {
                var writer = new BinaryWriter(pipe);
                writer.Write(text);
                writer.Write(seconds);
                writer.Flush();
                return pipe.ReadByte() == 1;
            }, mine.Token);
        }
        catch (OperationCanceledException)
        {
            return false;
        }
        finally
        {
            if (countingDown == mine) countingDown = null;
        }
    }
}

/// <summary>Runs the agent as a Windows service and passes on what Windows announces.</summary>
sealed class Service : ServiceBase
{
    Agent? agent;

    public Service()
    {
        ServiceName = "Rawmote";
        AutoLog = false;
        CanHandlePowerEvent = CanHandleSessionChangeEvent = CanShutdown = true;
    }

    protected override void OnStart(string[] args)
    {
        AppDomain.CurrentDomain.UnhandledException += (_, crash) => Log.Write("Crashed: " + crash.ExceptionObject);
        var settings = Settings.Load() ?? throw new InvalidOperationException("This computer is not paired with a Rawmote server.");
        Log.Write("Started");
        agent = new Agent(settings);
        agent.Start();
    }

    protected override void OnStop()
    {
        agent?.Dispose();
        Log.Write("Stopped");
    }

    protected override void OnShutdown() => agent?.Leave("shutdown");

    protected override bool OnPowerEvent(PowerBroadcastStatus status)
    {
        switch (status)
        {
            case PowerBroadcastStatus.Suspend: agent?.Leave(Machine.SleepKind() == "hibernate" ? "hibernate" : "sleep"); break;
            case PowerBroadcastStatus.ResumeAutomatic: agent?.Woke(); break;
            case PowerBroadcastStatus.PowerStatusChange: agent?.Report(); break;
        }
        return true;
    }

    protected override void OnSessionChange(SessionChangeDescription change) => agent?.Report();
}
