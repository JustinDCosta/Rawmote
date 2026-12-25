using System;
using System.Linq;
using System.Reflection;
using System.ServiceProcess;

namespace Rawmote;

static class Program
{
    [STAThread]
    static int Main(string[] arguments)
    {
        try
        {
            switch (arguments.FirstOrDefault())
            {
                case null when !Environment.UserInteractive:
                    ServiceBase.Run(new Service());
                    return 0;
                case "pair" when arguments.Length == 4:
                    return Setup.Pair(arguments[1], arguments[2], arguments[3]);
                case "unlock":
                    return arguments.ElementAtOrDefault(1) == "off" ? Setup.ForgetUnlock() : Setup.Unlock();
                case "look" or "lock" or "stay-awake" or "countdown" or "knock" or "shutdown" or "restart":
                    Helper.Run(arguments[0], arguments.ElementAtOrDefault(1));
                    return 0;
            }
        }
        catch (Refused no)
        {
            Console.Error.WriteLine(no.Message);
            return 1;
        }
        catch (UnauthorizedAccessException)
        {
            Console.Error.WriteLine("Run this as administrator.");
            return 1;
        }
        Console.WriteLine($"""
            Rawmote {Assembly.GetExecutingAssembly().GetName().Version.ToString(3)}. It runs in the background as a Windows service.

              RawmoteAgent unlock        let your phone's fingerprint unlock this computer
              RawmoteAgent unlock off    stop that and delete the stored password
            """);
        return 2;
    }
}
