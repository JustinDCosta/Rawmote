using System;
using System.IO;

namespace Rawmote;

/// <summary>A small text log next to the settings. Never write tokens or passwords to it.</summary>
static class Log
{
    static readonly object Gate = new();
    static readonly string File_ = Path.Combine(Settings.Folder, "agent.log");

    public static void Write(string line)
    {
        lock (Gate)
        {
            try
            {
                if (new FileInfo(File_) is { Exists: true, Length: > 1_000_000 })
                {
                    File.Delete(File_ + ".old");
                    File.Move(File_, File_ + ".old");
                }
                File.AppendAllText(File_, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {line}{Environment.NewLine}");
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException)
            {
                // Logging must never be the reason something fails.
            }
        }
    }
}
