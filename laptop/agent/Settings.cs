using System;
using System.IO;
using System.Runtime.Serialization;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;

namespace Rawmote;

/// <summary>Which server this computer belongs to. Written when it is paired.</summary>
[DataContract]
sealed class Settings
{
    public static readonly string Folder =
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Rawmote");

    static readonly string File_ = Path.Combine(Folder, "agent.json");

    [DataMember(Name = "server")] public string Server = "";
    /// <summary>SHA-256 of the server's certificate. It is the only certificate this computer accepts.</summary>
    [DataMember(Name = "fingerprint")] public string Fingerprint = "";
    [DataMember(Name = "token")] public string Token = "";

    public static Settings? Load() => File.Exists(File_) ? Json.Read<Settings>(File.ReadAllBytes(File_)) : null;

    public void Save()
    {
        ProtectFolder();
        File.WriteAllBytes(File_, Json.Write(this));
    }

    /// <summary>Only Windows itself and administrators may look inside.</summary>
    public static void ProtectFolder()
    {
        var rules = new DirectorySecurity();
        rules.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        foreach (var who in new[] { WellKnownSidType.LocalSystemSid, WellKnownSidType.BuiltinAdministratorsSid })
            rules.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(who, null), FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        rules.SetOwner(new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null));
        var folder = new DirectoryInfo(Folder);
        if (folder.Exists) folder.SetAccessControl(rules);
        else folder.Create(rules);
    }
}

/// <summary>What is needed to unlock this computer. It exists only if the owner set that up, and never leaves this computer.</summary>
[DataContract]
sealed class UnlockSettings
{
    static readonly string File_ = Path.Combine(Settings.Folder, "unlock.json");
    static readonly byte[] Purpose = Encoding.UTF8.GetBytes("Rawmote unlock");

    [DataMember(Name = "sid")] public string Sid = "";
    [DataMember(Name = "password")] string sealedPassword = "";
    /// <summary>The phones that may unlock this computer, copied when it was set up. The server cannot add one.</summary>
    [DataMember(Name = "phones")] public PhoneBook Phones = new();

    public string Password
    {
        get => Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(sealedPassword), Purpose, DataProtectionScope.LocalMachine));
        set => sealedPassword = Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(value), Purpose, DataProtectionScope.LocalMachine));
    }

    public static bool Exists => File.Exists(File_);

    public static UnlockSettings? Load() => Exists ? Json.Read<UnlockSettings>(File.ReadAllBytes(File_)) : null;

    public void Save()
    {
        Settings.ProtectFolder();
        File.WriteAllBytes(File_, Json.Write(this));
    }

    public static void Forget() => File.Delete(File_);
}
