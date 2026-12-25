using System;
using System.IO;
using System.Runtime.Serialization;
using System.Security.AccessControl;
using System.Security.Principal;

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
