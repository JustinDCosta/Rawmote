// RawmoteUnlock.dll, the part of Rawmote that Windows loads into its sign-in screen.
//
// It shows nothing and does nothing until the Rawmote service hands it a password. The service
// does that only after it has verified a fingerprint from a phone the owner approved. The
// password is used for one sign-in and wiped.
//
// Follows Microsoft's credential provider sample (MIT licence, see THIRD_PARTY_NOTICES.md).

#define SECURITY_WIN32
#define WIN32_NO_STATUS
#include <windows.h>
#undef WIN32_NO_STATUS
#include <initguid.h>
#include <ntstatus.h>
#include <ntsecapi.h>
#include <security.h>
#include <credentialprovider.h>
#include <propkey.h>
#include <sddl.h>
#include <shlwapi.h>
#include <wincred.h>

// Missing from mingw's headers
#ifndef CRED_PACK_ID_PROVIDER_CREDENTIALS
#define CRED_PACK_PROTECTED_CREDENTIALS 0x1
#define CRED_PACK_ID_PROVIDER_CREDENTIALS 0x8
#endif

namespace {

// {C70AC265-FD46-45EA-8B87-5CAE8A438FB6}, the same as in SignInScreen.cs
const GUID Id = {0xC70AC265, 0xFD46, 0x45EA, {0x8B, 0x87, 0x5C, 0xAE, 0x8A, 0x43, 0x8F, 0xB6}};

const DWORD HandoverPatience = 5000, SignInPatience = 40000, OfferAgainAfter = 1500;

HMODULE module;
LONG objects;  // keeps Windows from unloading the DLL while something of it is in use

void *Allocate(SIZE_T size) { return HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, size); }
void Free(void *memory) { HeapFree(GetProcessHeap(), 0, memory); }

struct Object
{
    Object() { InterlockedIncrement(&objects); }
    virtual ~Object() { InterlockedDecrement(&objects); }
    void *operator new(size_t size) noexcept { return Allocate(size); }
    void operator delete(void *memory) { Free(memory); }
};

// Who may be signed in, and with what.
struct Approval
{
    wchar_t sid[190];
    wchar_t password[260];

    void Wipe() { SecureZeroMemory(this, sizeof *this); }
};

// ---------------------------------------------------------------------------------------------
// Mailbox: a pipe that only Windows itself can open. The service brings approvals to it.
// It belongs to its own thread as well, so it outlives the sign-in screen by a moment.

class Mailbox : public Object
{
public:
    static Mailbox *Open(ICredentialProviderEvents *events, UINT_PTR context)
    {
        auto *box = new Mailbox(events, context);
        if (!box) return nullptr;
        HMODULE pin;  // the thread's own hold on this DLL
        if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, reinterpret_cast<PCWSTR>(&Run), &pin))
        {
            box->AddRef();
            HANDLE thread = CreateThread(nullptr, 0, Run, box, 0, nullptr);
            if (thread)
            {
                CloseHandle(thread);
                return box;
            }
            box->Release();
            FreeLibrary(pin);
        }
        box->Close();
        return nullptr;
    }

    // Never waits for the thread: it might be calling into the sign-in screen, which is calling this.
    void Close()
    {
        AcquireSRWLockExclusive(&lock);
        auto *old = events;
        events = nullptr;
        ReleaseSRWLockExclusive(&lock);
        if (old) old->Release();
        SetEvent(stop);
        Release();
    }

    void AddRef() { InterlockedIncrement(&refs); }
    void Release()
    {
        if (InterlockedDecrement(&refs) == 0) delete this;
    }

    // Moves a waiting approval out. Each one can be taken once.
    bool Take(Approval &into)
    {
        AcquireSRWLockExclusive(&lock);
        const bool found = waiting;
        if (found)
        {
            into = approval;
            approval.Wipe();
            waiting = false;
        }
        ReleaseSRWLockExclusive(&lock);
        return found;
    }

    // Windows has the password now, so there is nothing left to offer.
    void Used() { InterlockedExchange(&used, TRUE); }

    // What Windows said about the sign-in. Goes back to the service.
    void Report(NTSTATUS result)
    {
        InterlockedExchange(&status, result);
        SetEvent(reported);
    }

private:
    Mailbox(ICredentialProviderEvents *to, UINT_PTR with) : events(to), context(with)
    {
        events->AddRef();
        stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        reported = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    }

    ~Mailbox()
    {
        approval.Wipe();
        CloseHandle(stop);
        CloseHandle(reported);
    }

    static DWORD WINAPI Run(void *me)
    {
        auto *box = static_cast<Mailbox *>(me);
        box->Serve();
        box->Release();
        FreeLibraryAndExitThread(module, 0);
    }

    void Serve()
    {
        DWORD session = 0;
        ProcessIdToSessionId(GetCurrentProcessId(), &session);
        wchar_t name[64];
        wsprintfW(name, L"\\\\.\\pipe\\RawmoteUnlock-%lu", session);
        PSECURITY_DESCRIPTOR onlyWindows = nullptr;
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(L"D:P(A;;GA;;;SY)", SDDL_REVISION_1, &onlyWindows, nullptr)) return;
        SECURITY_ATTRIBUTES access = {sizeof access, onlyWindows, FALSE};
        do
        {
            // FIRST_PIPE_INSTANCE: if anybody else already owns this name, stay away from it.
            HANDLE pipe = CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_REJECT_REMOTE_CLIENTS, 1, 1024, 2048, 0, &access);
            if (pipe == INVALID_HANDLE_VALUE) continue;
            Receive(pipe);
            CloseHandle(pipe);
        } while (WaitForSingleObject(stop, 500) == WAIT_TIMEOUT);
        LocalFree(onlyWindows);
    }

    void Receive(HANDLE pipe)
    {
        OVERLAPPED io = {};
        io.hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        if (!io.hEvent) return;
        DWORD bytes = 0;
        wchar_t message[400] = {};
        const bool arrived =
            (ConnectNamedPipe(pipe, &io) || GetLastError() == ERROR_PIPE_CONNECTED || Finish(pipe, io, INFINITE, bytes))
            && (ReadFile(pipe, message, sizeof message - 2 * sizeof(wchar_t), &bytes, &io) || Finish(pipe, io, HandoverPatience, bytes));
        if (arrived && Accept(message))
        {
            // Normally one offer is enough. But the sign-in screen can be busy with something else,
            // such as an error that somebody has to confirm, and it does not look again by itself.
            HANDLE either[] = {reported, stop};
            const ULONGLONG started = GetTickCount64();
            DWORD outcome = WAIT_TIMEOUT;
            while (outcome == WAIT_TIMEOUT && GetTickCount64() - started < SignInPatience)
            {
                if (!used) Announce();
                outcome = WaitForMultipleObjects(2, either, FALSE, OfferAgainAfter);
            }
            if (outcome == WAIT_OBJECT_0)
            {
                LONG answer = status;
                if (WriteFile(pipe, &answer, sizeof answer, &bytes, &io) || Finish(pipe, io, HandoverPatience, bytes)) FlushFileBuffers(pipe);
            }
            // Whatever happened, the offer is over and the tile goes away again.
            Approval unused;
            Take(unused);
            unused.Wipe();
            Announce();
        }
        SecureZeroMemory(message, sizeof message);
        CloseHandle(io.hEvent);
    }

    // The message is the person's SID and the password, each ending in a zero.
    bool Accept(const wchar_t *message)
    {
        const wchar_t *password = message + lstrlenW(message) + 1;
        if (!*message || !*password) return false;
        AcquireSRWLockExclusive(&lock);
        lstrcpynW(approval.sid, message, ARRAYSIZE(approval.sid));
        lstrcpynW(approval.password, password, ARRAYSIZE(approval.password));
        waiting = true;
        used = FALSE;
        ReleaseSRWLockExclusive(&lock);
        ResetEvent(reported);
        return true;
    }

    // Waits for a started pipe operation, unless the sign-in screen goes away first.
    bool Finish(HANDLE pipe, OVERLAPPED &io, DWORD patience, DWORD &bytes)
    {
        if (GetLastError() != ERROR_IO_PENDING) return false;
        HANDLE either[] = {io.hEvent, stop};
        const bool done = WaitForMultipleObjects(2, either, FALSE, patience) == WAIT_OBJECT_0;
        if (!done) CancelIoEx(pipe, &io);
        return GetOverlappedResult(pipe, &io, &bytes, TRUE) && done;
    }

    // Makes the sign-in screen ask again what there is to show.
    void Announce()
    {
        AcquireSRWLockShared(&lock);
        auto *to = events;
        if (to) to->AddRef();
        ReleaseSRWLockShared(&lock);
        if (!to) return;
        to->CredentialsChanged(context);
        to->Release();
    }

    LONG refs = 1;
    SRWLOCK lock = SRWLOCK_INIT;
    ICredentialProviderEvents *events;
    UINT_PTR context;
    HANDLE stop, reported;
    LONG status = 0;
    volatile LONG used = FALSE;
    bool waiting = false;
    Approval approval = {};
};

// ---------------------------------------------------------------------------------------------
// Packing a name and a password the way Windows' authentication expects it.

HRESULT LastError()
{
    const DWORD error = GetLastError();
    return error ? HRESULT_FROM_WIN32(error) : E_FAIL;
}

HRESULT NegotiatePackage(ULONG &package)
{
    HANDLE lsa;
    NTSTATUS result = LsaConnectUntrusted(&lsa);
    if (result < 0) return HRESULT_FROM_NT(result);
    char name[] = NEGOSSP_NAME_A;
    LSA_STRING wanted = {sizeof name - 1, sizeof name, name};
    result = LsaLookupAuthenticationPackage(lsa, &wanted, &package);
    LsaDeregisterLogonProcess(lsa);
    return result < 0 ? HRESULT_FROM_NT(result) : S_OK;
}

// The strings follow the structure, and their pointers become offsets into the buffer.
void Append(UNICODE_STRING &target, const wchar_t *text, BYTE *start, BYTE *&end)
{
    target.Length = target.MaximumLength = static_cast<USHORT>(lstrlenW(text) * sizeof(wchar_t));
    CopyMemory(end, text, target.Length);
    target.Buffer = reinterpret_cast<PWSTR>(end - start);
    end += target.Length;
}

// For accounts that live on this computer.
HRESULT PackLocal(PCWSTR sidText, PWSTR password, CREDENTIAL_PROVIDER_USAGE_SCENARIO scenario, BYTE *&buffer, ULONG &size)
{
    PSID sid;
    if (!ConvertStringSidToSidW(sidText, &sid)) return LastError();
    wchar_t name[257], domain[257];
    DWORD nameLength = ARRAYSIZE(name), domainLength = ARRAYSIZE(domain);
    SID_NAME_USE use;
    const BOOL known = LookupAccountSidW(nullptr, sid, name, &nameLength, domain, &domainLength, &use);
    LocalFree(sid);
    if (!known) return LastError();

    wchar_t hidden[1024];
    DWORD hiddenLength = ARRAYSIZE(hidden);
    if (!CredProtectW(FALSE, password, lstrlenW(password) + 1, hidden, &hiddenLength, nullptr)) return LastError();

    size = static_cast<ULONG>(sizeof(KERB_INTERACTIVE_UNLOCK_LOGON) + (lstrlenW(domain) + lstrlenW(name) + lstrlenW(hidden)) * sizeof(wchar_t));
    buffer = static_cast<BYTE *>(CoTaskMemAlloc(size));
    if (!buffer) return E_OUTOFMEMORY;
    ZeroMemory(buffer, size);
    auto &logon = reinterpret_cast<KERB_INTERACTIVE_UNLOCK_LOGON *>(buffer)->Logon;
    logon.MessageType = scenario == CPUS_UNLOCK_WORKSTATION ? KerbWorkstationUnlockLogon : KerbInteractiveLogon;
    BYTE *end = buffer + sizeof(KERB_INTERACTIVE_UNLOCK_LOGON);
    Append(logon.LogonDomainName, domain, buffer, end);
    Append(logon.UserName, name, buffer, end);
    Append(logon.Password, hidden, buffer, end);
    SecureZeroMemory(hidden, sizeof hidden);
    return S_OK;
}

// For people who sign in with a Microsoft account.
HRESULT PackOnline(PWSTR name, PWSTR password, BYTE *&buffer, ULONG &size)
{
    const DWORD how = CRED_PACK_PROTECTED_CREDENTIALS | CRED_PACK_ID_PROVIDER_CREDENTIALS;
    size = 0;
    if (CredPackAuthenticationBufferW(how, name, password, nullptr, &size) || GetLastError() != ERROR_INSUFFICIENT_BUFFER) return LastError();
    buffer = static_cast<BYTE *>(CoTaskMemAlloc(size));
    if (!buffer) return E_OUTOFMEMORY;
    if (CredPackAuthenticationBufferW(how, name, password, buffer, &size)) return S_OK;
    const HRESULT result = LastError();
    CoTaskMemFree(buffer);
    buffer = nullptr;
    return result;
}

// ---------------------------------------------------------------------------------------------
// Credential: one approved sign-in. It exists for the moment it takes to use it.

class Credential final : public ICredentialProviderCredential2, public Object
{
public:
    // Takes over the approval, and onlineName, which is null for a local account.
    Credential(Mailbox *from, Approval &what, PWSTR onlineName, CREDENTIAL_PROVIDER_USAGE_SCENARIO when)
        : mailbox(from), online(onlineName), approval(what), scenario(when)
    {
        mailbox->AddRef();
        what.Wipe();
    }

    bool IsSpent() const { return spent; }

    IFACEMETHODIMP QueryInterface(REFIID type, void **result) override
    {
        static const QITAB table[] = {QITABENT(Credential, ICredentialProviderCredential), QITABENT(Credential, ICredentialProviderCredential2), {}};
        return QISearch(this, table, type, result);
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs); }
    IFACEMETHODIMP_(ULONG) Release() override
    {
        const LONG left = InterlockedDecrement(&refs);
        if (!left) delete this;
        return left;
    }

    IFACEMETHODIMP GetUserSid(PWSTR *sid) override { return SHStrDupW(approval.sid, sid); }

    IFACEMETHODIMP SetSelected(BOOL *signInNow) override
    {
        *signInNow = !spent;
        return S_OK;
    }

    IFACEMETHODIMP GetSerialization(CREDENTIAL_PROVIDER_GET_SERIALIZATION_RESPONSE *response,
        CREDENTIAL_PROVIDER_CREDENTIAL_SERIALIZATION *packed, PWSTR *text, CREDENTIAL_PROVIDER_STATUS_ICON *icon) override
    {
        *response = CPGSR_NO_CREDENTIAL_NOT_FINISHED;
        *text = nullptr;
        *icon = CPSI_NONE;
        ZeroMemory(packed, sizeof *packed);
        if (spent) return S_OK;
        spent = true;
        mailbox->Used();

        HRESULT result = online ? PackOnline(online, approval.password, packed->rgbSerialization, packed->cbSerialization)
                                : PackLocal(approval.sid, approval.password, scenario, packed->rgbSerialization, packed->cbSerialization);
        SecureZeroMemory(approval.password, sizeof approval.password);
        if (SUCCEEDED(result)) result = NegotiatePackage(packed->ulAuthenticationPackage);
        if (FAILED(result))
        {
            CoTaskMemFree(packed->rgbSerialization);
            ZeroMemory(packed, sizeof *packed);
            mailbox->Report(STATUS_UNSUCCESSFUL);
            return result;
        }
        packed->clsidCredentialProvider = Id;
        *response = CPGSR_RETURN_CREDENTIAL_FINISHED;
        return S_OK;
    }

    IFACEMETHODIMP ReportResult(NTSTATUS result, NTSTATUS, PWSTR *text, CREDENTIAL_PROVIDER_STATUS_ICON *icon) override
    {
        *text = nullptr;
        *icon = CPSI_NONE;
        mailbox->Report(result);
        return S_OK;
    }

    // The tile is a single line of text.
    IFACEMETHODIMP GetFieldState(DWORD field, CREDENTIAL_PROVIDER_FIELD_STATE *state, CREDENTIAL_PROVIDER_FIELD_INTERACTIVE_STATE *interactive) override
    {
        if (field) return E_INVALIDARG;
        *state = CPFS_DISPLAY_IN_SELECTED_TILE;
        *interactive = CPFIS_NONE;
        return S_OK;
    }
    IFACEMETHODIMP GetStringValue(DWORD field, PWSTR *text) override
    {
        return field ? E_INVALIDARG : SHStrDupW(L"Unlocking from your phone", text);
    }

    IFACEMETHODIMP Advise(ICredentialProviderCredentialEvents *) override { return S_OK; }
    IFACEMETHODIMP UnAdvise() override { return S_OK; }
    IFACEMETHODIMP SetDeselected() override { return S_OK; }
    IFACEMETHODIMP GetBitmapValue(DWORD, HBITMAP *) override { return E_NOTIMPL; }
    IFACEMETHODIMP GetCheckboxValue(DWORD, BOOL *, PWSTR *) override { return E_NOTIMPL; }
    IFACEMETHODIMP GetSubmitButtonValue(DWORD, DWORD *) override { return E_NOTIMPL; }
    IFACEMETHODIMP GetComboBoxValueCount(DWORD, DWORD *, DWORD *) override { return E_NOTIMPL; }
    IFACEMETHODIMP GetComboBoxValueAt(DWORD, DWORD, PWSTR *) override { return E_NOTIMPL; }
    IFACEMETHODIMP SetStringValue(DWORD, PCWSTR) override { return E_NOTIMPL; }
    IFACEMETHODIMP SetCheckboxValue(DWORD, BOOL) override { return E_NOTIMPL; }
    IFACEMETHODIMP SetComboBoxSelectedValue(DWORD, DWORD) override { return E_NOTIMPL; }
    IFACEMETHODIMP CommandLinkClicked(DWORD) override { return E_NOTIMPL; }

private:
    ~Credential()
    {
        approval.Wipe();
        CoTaskMemFree(online);
        mailbox->Release();
    }

    LONG refs = 1;
    Mailbox *mailbox;
    PWSTR online;
    Approval approval;
    CREDENTIAL_PROVIDER_USAGE_SCENARIO scenario;
    bool spent = false;
};

// ---------------------------------------------------------------------------------------------
// Provider: what the sign-in screen talks to.

class Provider final : public ICredentialProvider, public ICredentialProviderSetUserArray, public Object
{
public:
    IFACEMETHODIMP QueryInterface(REFIID type, void **result) override
    {
        static const QITAB table[] = {QITABENT(Provider, ICredentialProvider), QITABENT(Provider, ICredentialProviderSetUserArray), {}};
        return QISearch(this, table, type, result);
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs); }
    IFACEMETHODIMP_(ULONG) Release() override
    {
        const LONG left = InterlockedDecrement(&refs);
        if (!left) delete this;
        return left;
    }

    IFACEMETHODIMP SetUsageScenario(CREDENTIAL_PROVIDER_USAGE_SCENARIO when, DWORD) override
    {
        // Not for administrator prompts and not for changing passwords.
        if (when != CPUS_LOGON && when != CPUS_UNLOCK_WORKSTATION) return E_NOTIMPL;
        scenario = when;
        return S_OK;
    }

    IFACEMETHODIMP Advise(ICredentialProviderEvents *events, UINT_PTR context) override
    {
        UnAdvise();
        mailbox = Mailbox::Open(events, context);
        return mailbox ? S_OK : E_FAIL;
    }
    IFACEMETHODIMP UnAdvise() override
    {
        Drop(current);
        if (mailbox) mailbox->Close();
        mailbox = nullptr;
        return S_OK;
    }

    IFACEMETHODIMP SetUserArray(ICredentialProviderUserArray *array) override
    {
        if (array) array->AddRef();
        Drop(people);
        people = array;
        return S_OK;
    }

    // No approval, no tile: the sign-in screen looks and works as if this were not installed.
    IFACEMETHODIMP GetCredentialCount(DWORD *count, DWORD *preferred, BOOL *signInNow) override
    {
        if (current && current->IsSpent()) Drop(current);
        Approval approval;
        if (mailbox && mailbox->Take(approval))
        {
            Drop(current);
            PWSTR online = OnlineName(approval.sid);
            current = new Credential(mailbox, approval, online, scenario);
        }
        *count = current ? 1 : 0;
        *preferred = current ? 0 : CREDENTIAL_PROVIDER_NO_DEFAULT;
        *signInNow = current != nullptr;
        return S_OK;
    }
    IFACEMETHODIMP GetCredentialAt(DWORD index, ICredentialProviderCredential **credential) override
    {
        *credential = nullptr;
        if (index || !current) return E_INVALIDARG;
        current->AddRef();
        *credential = current;
        return S_OK;
    }

    IFACEMETHODIMP GetFieldDescriptorCount(DWORD *count) override
    {
        *count = 1;
        return S_OK;
    }
    IFACEMETHODIMP GetFieldDescriptorAt(DWORD index, CREDENTIAL_PROVIDER_FIELD_DESCRIPTOR **field) override
    {
        *field = nullptr;
        if (index) return E_INVALIDARG;
        auto *copy = static_cast<CREDENTIAL_PROVIDER_FIELD_DESCRIPTOR *>(CoTaskMemAlloc(sizeof(CREDENTIAL_PROVIDER_FIELD_DESCRIPTOR)));
        if (!copy) return E_OUTOFMEMORY;
        ZeroMemory(copy, sizeof *copy);
        copy->cpft = CPFT_LARGE_TEXT;
        const HRESULT result = SHStrDupW(L"Rawmote", &copy->pszLabel);
        if (FAILED(result))
        {
            CoTaskMemFree(copy);
            return result;
        }
        *field = copy;
        return S_OK;
    }

    IFACEMETHODIMP SetSerialization(const CREDENTIAL_PROVIDER_CREDENTIAL_SERIALIZATION *) override { return E_NOTIMPL; }

private:
    ~Provider()
    {
        UnAdvise();
        Drop(people);
    }

    template <class T> static void Drop(T *&reference)
    {
        if (reference) reference->Release();
        reference = nullptr;
    }

    // "MicrosoftAccount\somebody@example.com" for an online account, null for a local one.
    PWSTR OnlineName(PCWSTR sid)
    {
        DWORD count = 0;
        if (!people || FAILED(people->GetCount(&count))) return nullptr;
        PWSTR name = nullptr;
        for (DWORD i = 0; i < count && !name; i++)
        {
            ICredentialProviderUser *person;
            if (FAILED(people->GetAt(i, &person))) continue;
            PWSTR theirs = nullptr;
            GUID kind = Identity_LocalUserProvider;
            if (SUCCEEDED(person->GetSid(&theirs)) && !lstrcmpiW(theirs, sid) && SUCCEEDED(person->GetProviderID(&kind))
                && !IsEqualGUID(kind, Identity_LocalUserProvider))
                person->GetStringValue(PKEY_Identity_QualifiedUserName, &name);
            CoTaskMemFree(theirs);
            person->Release();
        }
        return name;
    }

    LONG refs = 1;
    CREDENTIAL_PROVIDER_USAGE_SCENARIO scenario = CPUS_INVALID;
    Mailbox *mailbox = nullptr;
    ICredentialProviderUserArray *people = nullptr;
    Credential *current = nullptr;
};

class Factory final : public IClassFactory, public Object
{
public:
    IFACEMETHODIMP QueryInterface(REFIID type, void **result) override
    {
        static const QITAB table[] = {QITABENT(Factory, IClassFactory), {}};
        return QISearch(this, table, type, result);
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs); }
    IFACEMETHODIMP_(ULONG) Release() override
    {
        const LONG left = InterlockedDecrement(&refs);
        if (!left) delete this;
        return left;
    }
    IFACEMETHODIMP CreateInstance(IUnknown *outer, REFIID type, void **result) override
    {
        *result = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto *provider = new Provider();
        if (!provider) return E_OUTOFMEMORY;
        const HRESULT found = provider->QueryInterface(type, result);
        provider->Release();
        return found;
    }
    IFACEMETHODIMP LockServer(BOOL lock) override
    {
        lock ? InterlockedIncrement(&objects) : InterlockedDecrement(&objects);
        return S_OK;
    }

private:
    LONG refs = 1;
};

}  // namespace

STDAPI DllGetClassObject(REFCLSID wanted, REFIID type, void **result)
{
    *result = nullptr;
    if (!IsEqualGUID(wanted, Id)) return CLASS_E_CLASSNOTAVAILABLE;
    auto *factory = new Factory();
    if (!factory) return E_OUTOFMEMORY;
    const HRESULT found = factory->QueryInterface(type, result);
    factory->Release();
    return found;
}

STDAPI DllCanUnloadNow() { return objects ? S_FALSE : S_OK; }

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, void *)
{
    if (reason == DLL_PROCESS_ATTACH)
    {
        module = instance;
        DisableThreadLibraryCalls(instance);
    }
    return TRUE;
}
