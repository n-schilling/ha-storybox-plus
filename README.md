# Storybox Plus

[![Marketplace: default](https://img.shields.io/badge/Marketplace-default-41BDF5.svg)](#installation)
![Tested with cloud backend v2026.11.27](https://img.shields.io/badge/cloud%20backend-v2026.11.27-informational.svg)

A Home Assistant integration for the Toniebox. Every box becomes a device with the few entities automations need: is it online, how full is the battery, what plays, which figure was placed. The library of figures, their chapters, the listening times and how long a charge lasts live on a page in the sidebar, for administrators. The integration talks to the manufacturer's cloud, because the boxes have no local interface.

What it is for, for example:

- a sleep timer of 45 minutes as soon as the bedtime figure is placed;
- bedtimes with an alarm that rings on the chosen days: Home Assistant sets it on the box every evening, which the app does only once;
- a wake-up light as in the app, also some minutes from now right from the player, and a sensor that says when the alarm rings;
- favourite chapters: a figure starts with the chapters everybody loves, or plays only those; whole Tonies and Tunes marked as favourites too;
- a figure suggested at random by genre, age and language, on the page, the dashboard card and for automations; the figure list filters by them too;
- lists of your own for the figures and Tunes, such as Christmas, summer or borrowed, ticked right from the player, exported as CSV, and usable by the dice and automations;
- bought Tunes among the figures, with their chapters, stars, lists and listening time; laid on or taken off a figure on the page, and a creative figure with a Tune on it plays and counts as the Tune;
- creative albums: files of the library grouped, with a picture, genre, age and language if wanted, laid on a creative figure as a whole, which then plays and counts as the album, and brought up to date there when the album changed;
- figures blocked, and listening limits per figure and per Toniebox 2 (per day or per 7 days): the box is paused once one is used up;
- chapters of a creative figure uploaded, rearranged and removed from Home Assistant, also from a video link;
- a library of your own audio files in Home Assistant that go onto any creative figure as chapters, filled from the page, a dashboard card for every user, or other devices of the home network;
- the settings of a box, such as its name, maximum volume, light ring and tapping, changed on the page;
- how much was listened to, per figure, per chapter and per day, and when: per weekday and hour;
- playing, pausing, skipping, the volume and the sleep timer of a Toniebox 2 right on its card, and its headphones shown;
- a Toniebox 2 kept awake from its player, always or only while it charges, so commands from Home Assistant still reach it.

Everything it does, topic by topic: [What it does](docs/features.md).

This project is not affiliated with or endorsed by tonies GmbH. "Toniebox" and "Tonie" are their trademarks and are used here only to name the devices.

## Screenshots

The boxes with their live state, made up for these pictures:

<img src="docs/screenshots/boxes.png" alt="The area Boxes with the areas as tabs in the header, the stamp, refresh and the integration button: a Toniebox 2 with its volume and battery in the head, headphones and the next alarm below, set on the box, with its tone, volume and sunrise light, playing chapter 3 of 8 of a figure with its favourite star and the tag of its lists, and buttons for chapters, the chapter list, repeat, keep awake (switched on, the cup coloured) and volume; beside it a Toniebox 1 as a small card with its settings in a line, last seen two hours ago" width="700">

The dashboard card of a Toniebox 2, here seen by a user without administrator rights:

<img src="docs/screenshots/card.png" alt="The dashboard card of a Toniebox 2: name, online dot, volume and battery in the head, headphones and the next alarm below, the figure that plays with its chapter and progress, and the buttons" width="450">

A bought figure opened as its own page, with its favourite chapters:

<img src="docs/screenshots/figures.png" alt="The page of a bought figure with its views as tabs, in its head the chips on Kids room and 4 favourites, the lock, the star for the whole Tonie and the tag of its lists, and eight chapters, four of them starred" width="700">

More pictures of the page are in [The page and the dashboard card](docs/page-and-card.md).

## Documentation

| Document | What it holds |
|---|---|
| [What it does](docs/features.md) | How the integration is built, and each topic in turn: boxes, figures and chapters, Tunes, favourites, lists, repeat, bedtimes, the alarm and the wake-up light, the night mode, listening times, sign-in and privacy. |
| [The page and the dashboard card](docs/page-and-card.md) | The page in the sidebar with its areas, the languages, and the dashboard card with its options and sizes. |
| [Automations and interface](docs/automations.md) | Example automations, and what automations, dashboards and scripts may build on: entities, actions, WebSocket commands, stores. |
| [Development](docs/development.md) | Setting up, the checks, the screenshots and how a release is made. |

## Known limitations

- The Toniebox 1 has no live data: no battery, no playback, no figure, not even whether it is online. It gets no device in Home Assistant; its settings are changed on the page. Whether it is online and its active time come only from a presence entity you choose, and are as exact as that entity.
- Everything goes through the manufacturer's cloud. Without internet, or when the cloud is down, the entities are unavailable; the boxes keep playing on their own.
- The box plays whatever figure stands on it; Home Assistant cannot choose a figure.
- The listening times count from the setup on; the cloud offers no history.
- Favourite chapters steer only a Toniebox 2 and only through the cloud; the start of a chapter that is left can be heard for a moment (about half a second on a box that is awake). A box that was asleep plays from where it was for about half a minute after it is woken, until it has reached the cloud; only then do its favourites begin.
- The alarm of a bedtime is set only while the box is online and Home Assistant runs; the box keeps one timer, so an alarm and a sleep timer exclude each other. The same holds for the wake-up light. The box takes an alarm only at least 5 minutes ahead.
- Uploads from the page go through Home Assistant's own file upload and take at most 100 MB per file; uploads from other devices into the library take up to 200 MB. Only the formats the cloud converts are taken, as my.tonies.com lists them: AAC, AIF, AIFF, FLAC, MP3, M4A, M4B, WAV, OGA, OGG, OPUS and WMA.
- The cloud's API is not documented for third parties. If the manufacturer changes it, this integration needs an update.

## Troubleshooting

- **"The cloud cannot be reached" during setup**: check the internet connection of Home Assistant; the sign-in server is `login.tonies.com`.
- **The entities are unavailable**: the cloud did not answer three polls in a row; the log names the error. The diagnostics show whether the push channel is connected (`push_connected`).
- **The media player shows nothing although the box plays**: the push channel may be reconnecting; the cloud drops it every few minutes. If it stays silent, download the diagnostics and open an issue.
- **A new sign-in is asked for**: the refresh token was refused, for example after a password change. Sign in again with the same account.
- **The link button is grey**: the Media Fetcher app is not installed or not started.
- **The alarm stays "set as soon as the box is online"**: the box is off or did not confirm; the log says when it did not. Switch the box on.
- **"An alarm (of a bedtime or the wake-up light) rings at …" from the sleep timer**: an alarm is due and the box keeps only one timer; switch that alarm off on the page first.
- **The page looks old after an update**: the script's address carries a hash of its content, so a restart of Home Assistant brings the new page; the companion app may need its frontend cache reset.
- **What happened with the cloud**: Setup → Log shows the integration's latest 500 lines, newest first, with buttons to copy them and to download every line kept. The log level (Debug, Info, Warning, Error; Info by default) is set there and kept across restarts, like the log level of an app. The lines are written to one file per day under `.storage/storybox_plus_log` and kept for 7 days by default (0 to 90; 0 writes nothing and the page shows the lines since the start only); older days are deleted, and removing the integration deletes them all. Info logs every change sent to the cloud (chapters, Tunes, settings) with its answer and time, and every Tune that came onto a figure or left it between two polls, also when the app did it; Debug adds every read, every push message and the token refreshes. A refused change is a warning. IDs are cut to their first six characters. The same lines go to Home Assistant's log; Home Assistant's own **Enable debug logging** on the integration's page still works and wins until it is turned off. To learn what the Tonieboxes 2 report, the live channel can be recorded there for 24 or 48 hours: every message of every box raw, the app's commands included, as lines of the source `live` (about one or two thousand per box and day). They stay out of Home Assistant's log, and the recording ends by itself, also across restarts.

## Installation

Storybox Plus is part of the official catalog of the [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/): you find it there by its name, with nothing to add first. There are three ways to install it, and each one is complete in itself. All need Home Assistant 2026.12 or later.

### Easy installation

Through the search in the Marketplace, the way for almost everyone.

1. Open **Settings → Marketplace** and search for **Storybox Plus**.
2. Install it and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Storybox Plus** and sign in with the e-mail address and password of the app's account.
4. Optionally, for chapters from links, install the **Media Fetcher** app. It comes from an app repository of its own, [n-schilling/ha-app-media-fetcher](https://github.com/n-schilling/ha-app-media-fetcher): add that under **Settings → Apps → Install app → ⋮ → Repositories**, then install and start the app.

### Alternative installation

By the link of the repository, if the search does not show Storybox Plus.

1. Open **Settings → Marketplace → Add from link** (top right), enter `https://github.com/n-schilling/ha-storybox-plus` as GitHub link and add it. This asks you to connect GitHub once.
2. Install **Storybox Plus** and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Storybox Plus** and sign in with the e-mail address and password of the app's account.
4. Optionally, for chapters from links, install the **Media Fetcher** app. It comes from an app repository of its own, [n-schilling/ha-app-media-fetcher](https://github.com/n-schilling/ha-app-media-fetcher): add that under **Settings → Apps → Install app → ⋮ → Repositories**, then install and start the app.

### Fully manual installation

Without the Marketplace, by copying the files yourself. Home Assistant then does not tell you about new versions: to update, repeat steps 1 to 4 with the newer release.

1. Open the [latest release](https://github.com/n-schilling/ha-storybox-plus/releases/latest) and download **Source code (zip)**.
2. Unpack it. Inside is the folder `custom_components/storybox_plus`.
3. Copy the folder `storybox_plus` into the `custom_components` folder of your configuration directory, the one that holds `configuration.yaml`, so that it ends up as `custom_components/storybox_plus`. Create `custom_components` if it does not exist yet.
4. Restart Home Assistant.
5. **Settings → Devices & services → Add integration → Storybox Plus** and sign in with the e-mail address and password of the app's account.
6. Optionally, for chapters from links, install the **Media Fetcher** app. It comes from an app repository of its own, [n-schilling/ha-app-media-fetcher](https://github.com/n-schilling/ha-app-media-fetcher): add that under **Settings → Apps → Install app → ⋮ → Repositories**, then install and start the app.

The integration has no options of its own; what can be chosen sits on the page, under Setup, the log level included.

### Removal

**Settings → Devices & services → Storybox Plus → ⋮ → Delete** removes the devices, the entities, the account's stores with its creative albums and their pictures (those another account's album names stay), the page and the dashboard cards' resource. The cloud account is not changed; the token Home Assistant held simply expires.

The library stays, so setting Storybox Plus up again finds it as it was: its audio files in the media folder `Storybox Plus`, together with who may upload from other devices and the Media Fetcher app's address. When the last account was removed and something of that is left, **Settings → Repairs** says so, with how many files and where, and offers **Keep the library and the settings** or **Delete the library and the settings**; deleting names once more what goes. It deletes only what Storybox Plus put there (the library's files, uploads waiting for the cloud), never other files in the folder, and the folder only if it is empty then. Nothing of the library is deleted without that choice. The pictures of the creative albums go with the last account at once, since no album is left to show them. Decide before the next step: the notice lasts until Home Assistant restarts, and everything stays after that. Files can still be deleted by hand later in the media browser (**Media → My media → Storybox Plus**).

Then remove the integration in the Marketplace and restart. After a fully manual installation, delete the folder `custom_components/storybox_plus` instead and restart.

## Development

See [Development](docs/development.md).

## License

Apache License 2.0, see [LICENSE](LICENSE).
