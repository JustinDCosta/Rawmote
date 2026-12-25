# Rawmote

**Your devices. Your command. Anywhere.**

Rawmote is a remote control for your own computer and the plug it hangs on. It runs on a server at home and installs on your phone like an app. From anywhere in the world you can turn the computer on, unlock it with the fingerprint reader of your phone, and turn everything off again. If a download or a long job is still running, Rawmote watches the screen and switches the computer off once it is finished.

![Four screens of the app: the computer is asleep, waits to be unlocked, is on while Rawmote watches a download, and is finished, with a countdown until it goes to sleep](docs/screens.png)

## What it does

- **Turns the computer on.** Rawmote switches the plug on, waits until it has power, and sends the wake signal from inside your home.
- **Unlocks it with your phone.** Once the computer is up, the phone asks for your fingerprint and Windows signs you in. If you turn the computer on by hand, nothing changes: your PIN, password or fingerprint reader works as always.
- **Turns it off.** Sleep, shut down, restart or lock. The plug goes off as well once the computer is really down, if you want that.
- **Watches a job for you.** Describe what has to be finished, in your own words. Rawmote takes a screenshot every 15 minutes (or 5, 30 or 60), and a model that can see decides whether the job is done. Free ones from Google, Groq and OpenRouter work, and so do your own OmniBridge or Ollama. Then the computer goes to sleep or shuts down, and the plug follows. You get a notification and two minutes to say "Keep it on".
- **Listens to Google Home.** "Turn on Laptop" turns on the plug and the computer, "Turn off Laptop" shuts it down. Phrases of your own work too, such as "Let's get to work".
- **Sits on your home screen.** A widget for Android shows how the computer is and turns it on and off, together with the plug.
- **Switches any plug that works in the Smart Life app**, directly over your home network and not through the cloud.
- **Looks the way you like.** Light, dark or like the rest of the phone, in eight colours and eight fonts. Each phone has its own look.

![Four pages of the settings: the look of the app, the services that read the screen, voice control, and the widget](docs/settings.png)

## How it works

```mermaid
flowchart LR
  phone["Phone"] -- "Tailscale, HTTPS" --> server["Rawmote on your server"]
  server -- "wake signal" --> computer["Computer"]
  computer -- "TLS, home network" --> server
  server -- "home network" --> plug["Smart plug"]
  server -- "screenshots, while it waits for a job" --> model["Model that can see"]
```

A computer that is off cannot be reached over the internet. The server is always on and sits in the same network, so it sends the wake signal for you. The phone reaches the server through [Tailscale](https://tailscale.com), which means that no port has to be opened to the internet.

[docs/design.md](docs/design.md) explains the parts and why they are built this way.

## What you need

- A server at home that is always on, with Docker and Tailscale
- A phone with a fingerprint reader and Tailscale
- A computer with Windows 10 or 11, connected **by cable**. Wake signals do not work over Wi-Fi.
- Optional: a smart plug that works in the Smart Life app (Tuya), for example LSC Smart Connect
- Optional, for watching jobs: a free key from Google AI Studio, Groq or OpenRouter, or a model of your own

## Setting it up

### 1. The server

```bash
git clone https://github.com/JustinDCosta/Rawmote.git
cd Rawmote
cp .env.example .env
```

Put the address the phone will use into `.env`. `tailscale status` shows the name of your server. Then start Rawmote and let Tailscale put HTTPS in front of it:

```bash
docker compose up -d --build
sudo tailscale serve --bg --https=8420 http://127.0.0.1:8420
```

Port 8421 has to be reachable from your computer in the home network. Do not forward any port on your router.

### 2. The phone

```bash
docker compose exec rawmote python -m rawmote add-phone
```

This prints a link that works once. Open it on the phone, register your fingerprint, and install Rawmote from the browser menu ("Add to home screen"). Then switch on the notifications in the settings.

### 3. The computer

In Rawmote, open the settings and tap **Add a computer**. You get one command to paste into PowerShell. It installs a small Windows service, allows the network card to wake the computer, and offers to set up the fingerprint unlock.

One thing has to be done by hand: enable **Wake on LAN** in the BIOS of the computer. It is often under Power or Advanced.

### 4. The plug

Add the plug in the **Smart Life** app first. Then tap **Add a plug** in Rawmote's settings, enter the user code from Smart Life and scan the QR code that appears. Rawmote fetches the key of the plug once and talks to the plug directly from then on.

### 5. Watching jobs

Open **Screen reading** in the settings and add at least one service. If you add several, you choose which one is asked first, and the others step in when it does not answer.

| Service | What is free (December 2026) | Good to know |
| --- | --- | --- |
| [Google AI Studio](https://aistudio.google.com/apikey) | The Flash models, about ten questions a minute | The best choice for most. In the EEA, Switzerland and the UK, Google does not use what it is shown to improve its products |
| [Groq](https://console.groq.com/keys) | One model that sees, about 100 questions a day | Very fast. Three pictures at a time |
| [OpenRouter](https://openrouter.ai/settings/keys) | Several models that see, 50 questions a day | Some makers keep what they are shown |
| OmniBridge | Depends on what is behind it | Your own gateway to different models |
| Other address | Everything, if the model runs at home | [Ollama](https://ollama.com), or anything else with a chat-completions API |

Rawmote picks a suitable model and tests with a picture whether the model really sees. If it does not, Rawmote reads the text on the screen itself and sends that. This is enough for most downloads and installers, but it misses everything that is not text, and small numbers inside progress bars.

### 6. Voice control

There are two ways. The first one takes three minutes and is enough for turning things on and off.

#### With the plug

1. In the Google Home app, link your **Smart Life** account and rename the plug to what you want to say, for example "Laptop".
2. In Rawmote's settings, under **Voice control**, switch on **Follow the plug**.

"Turn on Laptop" now switches the plug on. Rawmote notices this within a few seconds and wakes the computer. "Turn off Laptop" switches the plug off, and Rawmote shuts the computer down. An automation in the Google Home app does the same with words of your own.

This way is only offered for computers with a battery. Without one, the power would be gone before Windows could shut down.

#### More commands with Google Home

Rawmote can also be a service of its own in Google Home. Then you can let the computer sleep, restart or lock by voice and ask whether it is on, and it is shut down before the plug goes off. For this, Google's servers have to reach yours. Put a public address into `.env`:

```bash
RAWMOTE_PUBLIC_URL=https://server.your-tailnet.ts.net:8443/rawmote
```

Restart Rawmote and let [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) open this address to the internet:

```bash
docker compose up -d
sudo tailscale funnel --bg --https=8443 --set-path=/rawmote http://127.0.0.1:8422
```

The app shows the remaining steps under **Voice control**, **Google Home**. You need a free project in Google's console, which only you can use.

### 7. The widget

The widget needs Android 12 or later. Open **Widget** in Rawmote's settings on your phone:

1. Tap **Download** and open the file. Android asks whether your browser may install apps, because the widget comes from your own server and not from a store.
2. Tap **Connect**, then **Add to Home Screen**. If nothing happens, your phone does not let apps do that. Hold an empty spot on the home screen instead, open the widgets and look for Rawmote.

The widget looks every 15 minutes, which is as often as Android allows, and shows when that was. After a tap it follows what happens until it is done.

Xiaomi, Redmi and POCO phones [stop apps in the background](https://dontkillmyapp.com/xiaomi). If the widget stops reacting on one of them, allow **Background autostart** for Rawmote Widget in the settings of the phone.

Google wants all developers of Android apps to register with them. Android will therefore ask for [more steps](https://developer.android.com/developer-verification) before it installs an app like this one, in some countries already and everywhere in 2027. Installing it with a cable and `adb install rawmote-widget.apk` stays possible.

## Security

- **Signing in** works with passkeys only. There is no password that could be guessed.
- **Unlocking** needs a fresh fingerprint every time. The computer itself checks the signature of the phone, and only accepts phones you approved on that computer. The server just passes the messages on and cannot unlock anything on its own.
- **Your Windows password** is needed for this, because Windows offers no other way to sign in from a distance. It is stored encrypted on the computer and nowhere else. An administrator of that computer can get at it, and so can somebody who takes the disk out, unless the disk is encrypted with BitLocker or device encryption. If that worries you, leave the fingerprint unlock off. Everything else works without it.
- **The connection** between computer and server uses TLS with a pinned certificate. The install command contains the fingerprint of that certificate.
- **Google Home**, if you link it, can turn computers on and off, lock them and see whether they are on. It cannot unlock them. Only three addresses are open to the internet for this: a page that asks for a code from the app, and two that Google's servers use with a token. The app itself stays inside your Tailscale network. Without `RAWMOTE_PUBLIC_URL` nothing is open at all.
- **The widget** has a key of its own. With it, it can see whether the computers are on, turn them on and off, lock them and switch their plugs. It cannot unlock anything, see screenshots or change settings. When you sign out on the phone or remove it, the key goes too. Your server signs the widget itself, with a key that never leaves it, so nobody else can pass off an update as yours.
- **Screenshots** are only taken while you let Rawmote watch something. They go to the model service you chose. The server keeps the last four and deletes them when the watch is over.

If the sign-in screen ever misbehaves, start Windows in Safe Mode, where the unlock part is not loaded, and uninstall Rawmote. Your PIN and password keep working in every case.

## Good to know

- **The plug is switched off late on purpose**: 20 seconds after a laptop has gone down, 90 seconds for computers without a battery, because Windows may still be finishing updates.
- **Unsaved work is safe.** A normal shutdown stops when a program objects, and the app shows it. Shutting down a locked computer closes everything, so Rawmote asks first. After a voice command it asks with a notification, unless you allow it under **Voice control**.
- **A plug that cuts the power does not wake a laptop.** The laptop has a battery and needs the wake signal. The plug has to be on first, because most laptops ignore the signal when they run on battery. Rawmote does this in the right order.
- **Smart App Control** has to be off in Windows 11, because Rawmote is not signed with a paid certificate.
- The key of the plug comes from Tuya's servers through the QR sign-in that Tuya made for Home Assistant, with the public client ID of Home Assistant. Set `RAWMOTE_TUYA_CLIENT_ID` to use another one.

## Commands

| Command | What it does |
| --- | --- |
| `docker compose exec rawmote python -m rawmote add-phone` | Link for a new phone, also when you have lost the old one |
| `docker compose exec rawmote python -m rawmote add-computer` | Install command for a computer |
| `& "$env:ProgramFiles\Rawmote\RawmoteAgent.exe" unlock` | On the computer, as administrator: set up the fingerprint unlock, or let a new phone use it |
| `& "$env:ProgramFiles\Rawmote\RawmoteAgent.exe" unlock off` | Switch it off and delete the stored password |

Both `add-` commands accept `--hours` if one hour is too short. To remove Rawmote from the computer, uninstall it in the Windows settings like any other program.

## Development

| Folder | What is in it |
| --- | --- |
| `server/` | Python, FastAPI. Tests: `pytest` |
| `web/` | The app: TypeScript, React, Vite. Tests: `npm test` |
| `widget/` | The widget for Android: Java, with nothing but Android's own tools |
| `laptop/agent/` | The Windows service: C#, .NET Framework 4.8. Tests: `dotnet test ../agent.tests` |
| `laptop/unlock/` | The part of the Windows sign-in screen: C++ |

Everything, including the Windows programs and the widget, is built on Linux by the `Dockerfile`.

## Credits

Rawmote stands on [TinyTuya](https://github.com/jasonacox/tinytuya) for the plugs and follows Microsoft's [credential provider sample](https://github.com/microsoft/Windows-classic-samples) for the sign-in screen. [UpSnap](https://github.com/seriousm4x/UpSnap) and [PulseUnlock](https://github.com/MeisApps/pcbu-desktop) solve parts of the same problem and are worth a look. All licences are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MIT licence, © 2026 Justin D'COSTA
