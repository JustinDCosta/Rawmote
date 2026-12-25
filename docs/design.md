# How Rawmote is built

## Goals

1. Turn a computer and a smart plug on and off from anywhere.
2. After turning the computer on from a distance, unlock it with the fingerprint reader of the phone. When somebody turns it on by hand, Windows behaves as if Rawmote were not there.
3. Notice when a long job is finished, then switch everything off.
4. No account with a new cloud service and no open port on the router.

Rawmote does not show or control the screen from a distance. Remote desktop programs do that well already.

## What already exists

| Project | What it does | Why Rawmote does not simply use it |
| --- | --- | --- |
| [UpSnap](https://github.com/seriousm4x/UpSnap) | Wake-on-LAN from a web page | No plugs in the right order, no unlocking, no watching |
| [PulseUnlock](https://github.com/MeisApps/pcbu-desktop) | Unlocks a computer with the phone | Works over Bluetooth or the local network; from further away it needs a paid cloud service |
| [TinyTuya](https://github.com/jasonacox/tinytuya) | Talks to Tuya plugs locally | Rawmote uses it |
| [Windows classic samples](https://github.com/microsoft/Windows-classic-samples) | Shows how to add to the Windows sign-in screen | Rawmote's unlock part follows it |

## The parts

```text
phone ── Tailscale ──── 127.0.0.1:8420 ┐
computer ── home network ─────── :8421 ├ server ── wake signal, plug, models
Google Home ── Funnel ─ 127.0.0.1:8422 ┘ (optional)
```

**The server** (`server/`) is one Python process with a SQLite database. It listens in two places, or in three if Google Home is linked:

- `127.0.0.1:8420` serves the app and its interface. Tailscale puts HTTPS in front of it. Browsers only allow passkeys and installable apps on such a secure address.
- `:8421` is for computers in the home network. It speaks TLS with a certificate the server made itself. The install command contains the fingerprint of the key, so the first contact is protected too.
- `127.0.0.1:8422` is a separate small web app for Google Home. It is the only part that is ever open to the internet, and it does not exist unless a public address is configured.

**The widget** (`widget/`) is an optional app for the home screen of an Android phone.

**The app** (`web/`) shows a snapshot of everything, which the server pushes over a WebSocket after each change. It holds no state of its own that could disagree with the server.

The laptop on the main screen is the status display, so nothing else has to repeat it. There is one accent, the colour of a lamp, and only things that have power get it: the screen of a computer that is on, the cable, the switch of the plug, the button that turns something on. The typeface is B612, which was made for the screens in a cockpit. Others can be chosen in the settings. All of them come from your own server, and a phone only fetches the one it uses.

**The agent** (`laptop/agent/`) is a Windows service. It opens the connection to the server, not the other way round, so the computer has no open port. Windows gives services no access to the screen. For screenshots, the countdown window and polite shutdowns, the service starts a short-lived copy of itself in the session of the signed-in user.

**The unlock part** (`laptop/unlock/`) is a small DLL that Windows loads into its sign-in screen, a *credential provider*. Windows has no other supported way to sign somebody in from outside.

## Turning on

1. Switch the plug on, if the computer hangs on one, and give the charger four seconds.
2. Send the wake signal every four seconds until the computer reports in.
3. Give up after 150 seconds and say so. If the computer turns up later after all, the message disappears by itself.

## Unlocking

```mermaid
sequenceDiagram
  participant P as Phone
  participant S as Server
  participant C as Agent on the computer
  participant W as Windows sign-in screen
  P->>S: unlock
  S->>C: unlock
  C-->>P: fresh random challenge
  Note over P: fingerprint
  P->>C: signature (passed on by the server)
  Note over C: checks signature, address,<br/>fingerprint flag and age
  C->>W: password, through a pipe only the system can open
  W-->>C: signed in
```

- The computer creates the challenge and checks the answer itself. A challenge works once and for 75 seconds.
- The list of accepted phones is stored on the computer, and it only changes when an administrator runs the setup there.
- The password is encrypted with the Windows data protection interface, bound to the computer, in a folder that only administrators and the system can read. That is as safe as Windows' own automatic sign-in and as weak: whoever is an administrator, or can read the disk outside of Windows, can get it. Disk encryption closes the second hole.
- Windows remembers the last sign-in method and offers it first the next time. The agent restores the one that was there before, so the usual PIN or fingerprint reader stays the default.
- The DLL shows no tile of its own and does nothing until the agent hands it a password.

## Turning off

The polite way has to be requested from inside the session of the user. When a service asks for it, Windows closes programs with unsaved work after a few seconds. Inside the session, a program can object, and Rawmote reports that.

The plug is switched off once the computer is really gone. The agent says goodbye when Windows shuts down or sleeps, and after that Rawmote waits 20 seconds, or 90 seconds for computers without a battery.

Some laptops have no classic sleep (S3) any more but only Modern Standby, from which the wake signal is not reliable. Rawmote uses hibernation there.

## Voice control

**Following the plug.** Smart Life plugs work in Google Home already. If a computer follows its plug, Rawmote reads the state of the plug every five seconds. When it changes and Rawmote did not change it, the computer is woken or shut down. This needs no account, no public address and no code that knows about Google, and it works with everything else that can switch the plug. The price is the order: the plug goes off first, so the computer needs a battery. Somebody who only wanted to stop charging sees a countdown of 30 seconds on the computer and can stop it.

**Google Home.** The second way is a cloud-to-cloud integration. Google sends commands to the server, which starts the same steps as the buttons in the app. Google expects an answer within seconds, but waking a computer takes longer. Rawmote therefore answers once the work has started and sends a notification if it fails later. Linking uses OAuth as Google requires it. The page that allows the link asks for a one-time code instead of a fingerprint, because passkeys belong to the address of the app and the page has another one.

## The widget

Browsers on Android cannot put a widget on the home screen, so this one is a small app of its own (`widget/`). It has no libraries, and the build needs four of Android's own tools instead of Gradle.

- **The server signs it.** Android installs nothing without a signature and only accepts updates with the same one. A key in the repository would be a key everybody has. So the build leaves the app unsigned, and each server signs it with a key that it made on its first start (`server/rawmote/apk.py`).
- **It is told what to show in finished words.** Nobody updates the widget along with the server. It therefore uses two routes of its own that stay the same when the app changes: one says what to show and when to look again, the other takes taps.
- **It has its own key**, which only opens these two routes. A new key replaces the old one when it is used for the first time, so connecting again and then changing one's mind breaks nothing.
- **It can be out of date.** Android lets a widget look every 15 minutes at most. That is why a tap says what should happen and never just "the other way round", and why the server and not the widget refuses to cut the power of a running computer without a battery.

## Watching a job

Every look is one screenshot of each monitor plus the question whether the goal is reached. The answer is one of four: working, finished, stuck, or not visible.

- **Finished needs two looks**, one minute apart. A wrong "finished" costs work, a late one costs a minute.
- Then a countdown of two minutes appears on the phone and on the computer. Either can stop it.
- **Stuck** sends a notification, for example when an installer waits for an answer.
- If the model does not answer, nothing is switched off.

The model comes from a list of services that are asked in order. All of them speak the chat-completions format, so a service is little more than an address, a key and a few names of models worth trying. These names change every few months. Rawmote therefore looks at the service's own list first and picks the best match from it.

Not every model takes pictures, not every gateway passes them on, and some do not say so. Rawmote finds out by sending a picture of a random number and asking for the number. If the answer is wrong, it reads the screen with Tesseract and sends the text instead.

Text on the screen could try to influence the model. All it can achieve is that the computer goes to sleep too early or stays on: the answer is reduced to one of the four words and a short sentence to display.

## Limits

- Wake signals need a cable, support in the BIOS, and power at the charger.
- Accounts that have no password at all cannot be unlocked from a distance.
- Reading text instead of pictures misses numbers inside progress bars that are drawn with characters.
- One household, one server. All registered phones may do everything.
