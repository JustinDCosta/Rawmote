using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace Rawmote;

/// <summary>The jobs that run on somebody's desktop. The service starts them, see <see cref="Sessions.Help"/>.</summary>
static class Helper
{
    static readonly IntPtr PerMonitorAware = new(-4);

    public static void Run(string job, string? pipeName)
    {
        // Without this Windows hands out scaled-down coordinates and the pictures get cut off.
        Native.SetProcessDpiAwarenessContext(PerMonitorAware);
        if (job == "knock")
        {
            Knock();
            return;
        }
        using var pipe = new NamedPipeClientStream(".", pipeName, PipeDirection.InOut, PipeOptions.Asynchronous);
        pipe.Connect(5000);
        switch (job)
        {
            case "look": Look(pipe); break;
            case "shutdown" or "restart": new BinaryWriter(pipe).Write(Machine.AskDown(restart: job == "restart")); break;
            case "lock": pipe.WriteByte(Native.LockWorkStation() ? (byte)1 : (byte)0); break;
            case "stay-awake": StayAwake(pipe); break;
            case "countdown": Countdown(pipe); break;
        }
    }

    /// <summary>Sends one JPEG per screen, or none if Windows does not let the desktop be read.</summary>
    static void Look(Stream pipe)
    {
        byte[][] pictures;
        try
        {
            pictures = Screen.AllScreens.OrderByDescending(screen => screen.Primary).Select(Picture).ToArray();
        }
        catch (Exception error) when (error is ExternalException or ArgumentException)
        {
            pictures = [];
        }
        using var writer = new BinaryWriter(pipe);
        writer.Write(pictures.Length);
        foreach (var picture in pictures)
        {
            writer.Write(picture.Length);
            writer.Write(picture);
        }
        writer.Flush();
    }

    static byte[] Picture(Screen screen)
    {
        using var bitmap = new Bitmap(screen.Bounds.Width, screen.Bounds.Height, PixelFormat.Format24bppRgb);
        using (var canvas = Graphics.FromImage(bitmap))
            canvas.CopyFromScreen(screen.Bounds.Location, Point.Empty, screen.Bounds.Size);
        var jpeg = ImageCodecInfo.GetImageEncoders().First(codec => codec.FormatID == ImageFormat.Jpeg.Guid);
        using var quality = new EncoderParameters(1) { Param = [new EncoderParameter(Encoder.Quality, 82L)] };
        using var file = new MemoryStream();
        bitmap.Save(file, jpeg, quality);
        return file.ToArray();
    }

    /// <summary>Keeps the screen on until the service hangs up.</summary>
    static void StayAwake(Stream pipe)
    {
        using var timer = new System.Threading.Timer(_ => Machine.StayAwake(screen: true), null, 0, 30_000);
        while (pipe.ReadByte() != -1) { }
    }

    static void Countdown(Stream pipe)
    {
        var reader = new BinaryReader(pipe);
        var text = reader.ReadString();
        var seconds = reader.ReadInt32();
        Application.EnableVisualStyles();
        using var window = new CountdownWindow(text, seconds);
        // The service hangs up when the countdown was called off from a phone.
        var listener = new Thread(() =>
        {
            try { pipe.ReadByte(); } catch (Exception error) when (error is IOException or ObjectDisposedException) { }
            window.CloseFromOutside();
        }) { IsBackground = true };
        window.Shown += (_, _) => listener.Start();
        Application.Run(window);
        try { pipe.WriteByte(window.KeepOn ? (byte)1 : (byte)0); } catch (IOException) { }
    }

    static void Knock()
    {
        const int keyboard = 1;
        const uint keyUp = 2;
        const ushort space = 0x20; // presses the button of an error page, and opens the lock picture
        var press = new[]
        {
            new Native.Input { Type = keyboard, Key = space },
            new Native.Input { Type = keyboard, Key = space, KeyFlags = keyUp },
        };
        Native.SendInput(2, press, Marshal.SizeOf<Native.Input>());
    }
}
