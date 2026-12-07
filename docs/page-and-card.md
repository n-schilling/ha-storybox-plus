# Storybox Plus: the page and the dashboard card

The page in the sidebar, for administrators, and the dashboard card, for everyone. Back to the [README](../README.md).

## Page

**Storybox Plus** in the sidebar, for administrators, built from Home Assistant's own elements in the frame of its settings pages, in four areas; each area's pages are tabs below the header, and a box or a figure opens as a page of its own with a back arrow:

- **Boxes** (`/storybox-plus/boxes/overview`): every box with its live state; a Toniebox 2 with its volume and battery in the head, headphones, a running sleep timer, the next alarm (when, whether the box carries it already, and its tone, volume and sunrise light; the wake-up light with an (x) behind it that cancels it, which a bedtime's alarm has not, since it comes back every day; while it rings, a band in the colours of a sunrise with a shaking alarm clock instead, still for whoever asks the system for less motion), why it is paused when its figure is blocked or a listening limit is used up, what plays, with the name of a Tune that lies on the figure, one star (filled while the chapter that plays or the whole Tonie or Tune is a favourite; it opens a small choice of the two) and the tag of its [lists](features.md#lists) (the figure's picture and name open the figure), buttons to play, pause, skip chapters, open the list of chapters (a chapter chosen there plays from its start, its star marks it), repeat the figure or a chapter, let it play everything today while favourites steer it, keep it awake (where its settings give it that button), change the volume, set or cancel a sleep timer (a button that opens a small dialog with 15, 30, 45 or 60 minutes and a field for any other duration; left out while an alarm is due) and set the wake-up light some minutes from now (a button whose icon shows whether one is set; its dialog shows the one set with a button to clear it, offers 10, 15, 20 or 30 minutes and a field for any other number, and the light rings as the last one did), and online or offline as a dot. A Toniebox 1 gets a small card: its settings in one line and when it was last seen. The cog of a box, or its battery's level, opens the box (`?key=<box>`) with its views **Settings** (with the firmware and, for a Toniebox 2, its listening limit and whether its player gets the button to keep it awake), **Night mode**, **Wake-up light**, **Bedtimes**, **Battery** (with the charge history) and **Automations** (`&view=settings|night|wakeup|bedtimes|battery|automations`).
- **Figures**: **Figures** (`/figures/list`), the library of figures and bought Tunes ([Tunes](features.md#tunes)) with search over names and chapters, a filter by kind (Tonies, Creative-Tonies, Discs, Tunes, Creative albums) and, for bought figures, by genre, age (for a child of that age: every figure meant for it or younger) and language, each with the values the account's figures carry, by one of the user's lists and by favourites (Tonies, chapters or both), the figures shown exported as a CSV file and **Refresh from Tonies** (everything read from the cloud now) below the list, and the dice that suggests a figure ([Suggesting a figure](features.md#suggesting-a-figure)); a figure opens (`?key=<figure>`) with what it is in its head (kind, genre, the age it is meant from and its language, as far as the cloud names them, for a creative figure the Tune on it, the star for the whole figure and the tag of its lists) and its views, in the same order on every kind: what it plays, how that changes, its settings, its listening, the snippets. **Chapters** (favourite stars, the edit mode for creative figures; with a Tune on it, the Tune's chapters); for a Tune **Lay on** (where it lies, and the figures it fits); for a bought figure a Tune fits **Tune** (lay one on or take it off); for a creative figure **Add** (the Tune or creative album on it first, then files, YouTube, the library, text, content from a code, and a creative album and a Tune to lay on last); **Settings** (name, live mode, volume, lock, how its favourites play, shuffling on swap, blocking and its listening limit; a Tune's without name, live mode, lock and shuffling); **Listening** (its listening time, first and last played, how often placed, its place, the last 30 days, its boxes and chapters); and **Automations** (ready-made snippets, see [Actions for automations](automations.md#actions-for-automations); not for a Tune). **Favourites** (`/figures/favourites`): the favourite Tonies and Tunes first, then every chapter with a star, figure by figure; a chapter of a figure that stands on a Toniebox 2 plays with a tap. **Lists** (`/figures/lists`): the user's lists of figures and Tunes, made and changed in a small overlay with a name and an optional icon, deleted and exported as CSV; a list's row shows its figures ([Lists](features.md#lists)). **Library** (`/figures/collection`): how other devices upload into it, with the link to open or copy, your own audio files, to upload, download, rename and delete, and the creative albums made of them, each a page of its own (`?key=album:<id>`) with **Chapters**, **Lay on** (where it lies and the creative figures to lay it on), **Edit** (name, genre, age, language, picture and its files in order), **Settings** and **Listening** ([Library](features.md#library), [Creative albums](features.md#creative-albums)).
- **Listening**: **Summary** (the total with the comparison, the most played figures and chapters, the figures placed most often, the favourites: their share of the listening time, the chapters heard most that have no star yet, the stars hardly heard, each with its star to set or take off; the sums per box) and **Times** (a chart per day, per week over long spans, and when is listened to by weekday and hour), for 7, 30 or 365 days or since the setup.
- **Setup**: **Overview** (the steps with their state: account loaded, household named, preferences chosen, and the optional Media Fetcher app and Piper voice; Continue leads to the first open one; the version of the integration at the bottom), **Household** (its name and its members, shown only as the cloud shows them, managed in the app), **Preferences** (counting the listening time and how long it is kept, locking new figures, how favourites play, marking notifications as read, the speech entity and voice for text chapters, the largest file taken from a link, the cloud's version, and who may upload into the library from other devices) and **Log** (the log level, how many days the lines are kept, recording the live channel for 24 or 48 hours, where each command says whether Storybox Plus or the app sent it, the latest lines and a download). A new household name also becomes the entry's title and the account device's name, as long as the title was still the household's name.

Settings are rows with their explanation behind an (i); one save button appears while something differs from what is saved. Errors read one line by their kind, Home Assistant's message behind the (i). Numbers follow the number format of the user's profile, and number fields take a point or a comma. Addresses of before (`#figures`, `#preferences`, …) lead to the page that took their place; opened without an address while no account is loaded, the page starts at the setup.

At the end of the header: when the open page's data came ("As of 14:53:23", left out on a phone), a refresh button that asks the integration again without reloading the page and spins while it waits, and the button to the integration's page in Home Assistant; outside Home Assistant, where the page's host gives it a sign-out address in its panel configuration (`logout_url`), a sign-out button takes its place. With `standalone` in that configuration the page also leaves out the views of ready-made automations and a Toniebox 1's presence entity, which only Home Assistant has. The boxes ask again every 10 seconds by themselves, and the stamp follows. On a phone the areas move to a bar at the bottom.

### Pictures of the page

Made up for these pictures:

The settings of a Toniebox 2 being changed, each with its (i), saved with the one button; a Toniebox 1 shows its own:

<img src="screenshots/settings.png" alt="The view Settings of a Toniebox 2 as rows grouped by topic, the save button at the bottom: name, maximum volumes, light ring brightness, the limits at bedtime, skipping by tapping with its ear and winding by tilting, the button to keep it awake in the player set to always while on, and the listening limit with its minutes and span" width="400">

A figure on the box that may not play, with the band that says so (the dashboard card shows it too):

<img src="screenshots/limit-band.png" alt="A Toniebox 2's card with a red band below its name: a lock and This figure may not be played" width="400">

The page Lists: every list with its figures, CSV export, edit and delete; a new one is made in a small overlay with its name and icon:

<img src="screenshots/lists.png" alt="The page Lists: the lists Christmas and Borrowed from Anna, each with one figure and the buttons export, edit and delete, at the bottom 2 of 50 lists and the button New list" width="600">

The tag beside the figure that plays opens its lists, to tick; New list there makes one with the figure in it:

<img src="screenshots/lists-dialog.png" alt="The dialog Lists of this figure over the Kids room's card: Christmas and Borrowed from Anna ticked, below a line the button New list" width="600">

The figures filtered by genre, age, language and favourites, beside the dice:

<img src="screenshots/figure-filters.png" alt="Four dropdowns above the figures, genre, for a child of, language and favourites, each on Any, and the button Suggest a figure" width="700">

A figure suggested at random, narrowed down by genre, age and language; here a Tune that lies on no figure yet:

<img src="screenshots/suggest.png" alt="The dialog A figure for now above the figures: the Tune Counting Stars from Night Sky, with the hint Not laid on a figure yet: lay it on a Creative-Tonie first, 6 figures fit, the button Another one, and chips for the genres, the ages 0, 3, 4 and 5 years and the languages German and English" width="700">

The star of the player opens the choice between the chapter that plays and the whole Tonie (or the Tune on it):

<img src="screenshots/favourite-choice.png" alt="A small dialog Favourite over the boxes, for The Clever Fox: Chapter 3, The Frozen River, starred, and Whole Tonie, not starred" width="600">

A bought Tune as a page of its own, in its view Lay on: where it lies, with the button to take it off, and the figures it fits:

<img src="screenshots/tune-place.png" alt="The page of the Tune Songs of the Ocean with the views Chapters, Lay on, Settings and Listening: in its head Sea Tales, Tune, 0:48, 3 chapters, the chips on Creative figure and 1 favourite, its star and tag; below Lies on Creative figure with Take the Tune off, and Fits, Can still be laid on: 1, Grandma's Stories with the button Lay on" width="600">

A figure's own listening time, in its tab Listening:

<img src="screenshots/figure-listening.png" alt="The tab Listening of a figure: its listening time today, over 7, 30 and 365 days and since the counting began; first and last played, placed 6 in 7 days, 24 in 30 days and 56 in all, its place 2 of 5 figures; a chart of the last 30 days; the box it played on and its chapters by listening time with bars" width="600">

A figure blocked and limited to 45 minutes a day, with how much of the day is used (see [Blocking figures and listening limits](features.md#blocking-figures-and-listening-limits)):

<img src="screenshots/limits.png" alt="The section Blocking and listening limit of a figure's settings: Blocked switched on, most minutes 45, span 1 day, listened in the span 0:00 of 0:45 h" width="700">

The library: at the top how other devices upload into it, here the page of the home network with its link, below the files with their titles, sizes, dates and, where it differs, the name a file came with:

<img src="screenshots/library.png" alt="The page Library: the card Uploading from other devices with the address of the upload page and the buttons Open page, Copy link and Preferences; below it the card Library with two files, Grandma sings (from grandma.mp3) and Lullaby, each with a pencil and a bin, and the button Choose files" width="700">

The night mode of the light ring, a view of the box:

<img src="screenshots/night.png" alt="The night mode as rows: active, from 19:00 until 07:00, light ring at night 10 percent, otherwise 60 percent" width="400">

The preferences of an account in the area Setup:

<img src="screenshots/preferences.png" alt="The page Preferences: count listening time and how long it is kept, lock new figures and discs, mark notifications as read in the cloud, and for new chapters the speech entity and voice for texts and the largest file from a link" width="700">

The next alarm on a box's card, set on the box, and the same box while its alarm rings:

<img src="screenshots/alarm-next.png" alt="A Toniebox 2's card with the next alarm under the headphones: a green alarm clock with a tick, Sun 06:30 AM, set on the box, and below it Morning Glow, 40 percent, sunrise light" width="400"> <img src="screenshots/alarm-ringing.png" alt="The same card while the alarm rings: in place of the alarm's line an orange band with an alarm clock in a circle, Alarm ringing, Sound Hopper" width="400">

The wake-up light of a Toniebox 2 in its own tab, set on the box:

<img src="screenshots/wake-up-light.png" alt="The tab Wake-up light of a Toniebox 2: one row with the date and time, an alarm mark, and below it Morning Glow, 60 percent, sunrise light, set on the box; a pencil to change it, and the buttons In 15 min and In 30 min" width="400">

The wake-up light from the player's button, with one set:

<img src="screenshots/wake-up-light-dialog.png" alt="A small dialog Wake-up light above the boxes: Rings at the time set, Morning Glow, 60 percent, sunrise light, with a button to cancel it; below the buttons In 10, 15, 20 and 30 min, a field for other minutes with a button Set, and the hint that it rings as the last wake-up light did" width="700">

A new bedtime with its days, times and alarm:

<img src="screenshots/bedtime.png" alt="The bedtimes of a Toniebox 2 with the form for a new one: name, days of the wake-up, bedtime and wake-up time, switches for active and alarm, the alarm tone, the alarm volume and the sunrise light" width="400">

The chapters of a creative figure being rearranged, sorted by title or shuffled; the changes go to the cloud together when saved:

<img src="screenshots/creative.png" alt="A creative figure in edit mode with buttons to sort by title and shuffle, and buttons to move and remove chapters" width="700">

The listening times of the last 30 days, counted by Home Assistant:

<img src="screenshots/listening.png" alt="The page Summary of the area Listening: the period, the total with its comparison, the most played figures, the figures placed most often, the most played chapters, the listening time of the Toniebox 2 and the active time of the Toniebox 1" width="700">

The boxes at phone width in dark mode:

<img src="screenshots/boxes-phone-dark.png" alt="The boxes at phone width in dark mode, with the areas at the bottom" width="300">

## Languages

The page, the dashboard card and everything Home Assistant shows of the integration (setup, entities, actions, messages) speak the languages tonies offers figures in: English, German, French, Spanish, Italian, Dutch, Polish and Brazilian Portuguese. They follow the language of the user's profile; any other language gets English. The page fetches the texts of a language other than English and German the first time it needs them, so for a moment it may show English. English and German are written by hand, the other languages are translated; corrections are welcome.

## Dashboard card

The integration brings two dashboard cards: this one, **Storybox Plus · Toniebox** in the card picker (`custom:storybox-plus-card`), and the [upload card](#upload-card). It is for every user, not only administrators: it shows what plays on the Tonieboxes 2, whether a box is on, its battery, the volume, headphones, a running sleep timer and the next alarm, and it has the buttons of a media player, the sleep timer's and the wake-up light's. It is written for whoever lives with the box, not for whoever set it up. It leaves out what only administrators see: the settings, the bedtimes, the wake-up light's tab and the charge history. It loads with the integration and is kept in the dashboard resources; there is nothing to add by hand.

```yaml
type: custom:storybox-plus-card
```

Without any configuration it shows every Toniebox 2, one below the other. `entity` (the media player of a box) shows that one box.

<img src="screenshots/card-sizes.png" alt="The dashboard card in a sections view: in one row the name with what plays and the battery; in three rows the head and the figure with its chapter and progress; in six rows also the volume in the head, headphones, the next alarm and the buttons; below, the card without rows and, half as wide, in one row" width="500">

The card is as high as what it shows. Given fewer rows in a sections view, it shows what fits, the most important first:

1. the name of the box and whether it is online,
2. what plays: the figure, its chapter and the state,
3. the battery and the picture of the box,
4. the progress within the chapter,
5. the volume beside the battery, headphones, a running sleep timer, the next alarm, the night mode,
6. the buttons.

That makes three forms: **large** has everything, **medium** ends after the progress (4), **small** is one row with the name and one line of what plays (1 to 3; where that line is too long, the figure alone). The card takes the largest that fits; `size` sets one instead: `small`, `medium` or `large`. A tap on a small row opens Home Assistant's dialog of the box.

The large form lays itself out by its width: from 600 px what plays stands beside the facts and buttons, so it fits a wide, low tile such as half of a wall display (748 × 262 px); narrower it stacks, tighter, and still fits 370 × 262 px; under 300 px it is compact.

<img src="screenshots/card-wide.png" alt="The dashboard card at 748 by 262 pixels: name, online dot, volume and battery in the head; on the left the figure that plays with its progress, on the right headphones, the next alarm and the buttons" width="600">

<img src="screenshots/card-chapters.png" alt="The list of chapters opened from the dashboard card, in a dialog above the dashboard: eight chapters with their lengths, the one that plays marked, a star beside each" width="600">

<img src="screenshots/card-sleep.png" alt="The sleep timer opened from the dashboard card, in a small dialog above the dashboard: buttons for 15, 30, 45 and 60 minutes, a field for any other duration in minutes and a start button" width="600">

Every part can be switched on or off, in the card's editor or in YAML. All of them show unless turned off, but the night mode: it is for whoever set it up and shows once switched on.

| Option | |
|---|---|
| `entity` | the media player of one Toniebox 2; none: every Toniebox 2 |
| `title` | a name in place of the box's; with several boxes a heading above them |
| `size` | `small`, `medium` or `large`; none: by the space the card gets |
| `show_playback` | the figure that plays, its chapter and progress |
| `show_battery` | the battery's level |
| `show_picture` | the picture of the box |
| `show_volume` | the volume |
| `show_headphones` | the headphones while connected |
| `show_sleep_timer` | a running sleep timer |
| `show_next_alarm` | the next alarm (a bedtime's or the wake-up light), with a tick once the box carries it and its tone, volume and sunrise light as a tooltip; while it rings, the ringing band |
| `show_night_mode` | the chip of the light ring's night mode at work; off unless set to `true` |
| `show_controls` | the buttons |
| `show_suggest` | among the buttons, the dice that suggests a figure to fetch from the shelf ([Suggesting a figure](features.md#suggesting-a-figure)) |

The card reads entities and nothing else: the list of the boxes from the attribute of `sensor.<account>_tonieboxes_2`, the media player of each box and, by the integration's own keys, the sensors and the picture of the same device, so a renamed entity changes nothing and a disabled one leaves its part out. States and times read as Home Assistant writes them for the user's profile.

Its buttons are the one exception to reading, for what every user may operate on the media player anyway. They call `media_player.media_play`, `media_pause`, `media_next_track`, `media_previous_track`, `volume_up`, `volume_down`, `storybox_plus.set_sleep_timer` (from the sleep timer's dialog: 15, 30, 45 or 60 minutes or any other duration typed in), `clear_sleep_timer`, `set_wake_up_light` (from the wake-up light's dialog: 10, 15, 20 or 30 minutes or any other number typed in, ringing as the last one did), `clear_wake_up_light` and `set_keep_awake` (the button [keep awake](features.md#keep-awake), where the box's settings give it one); the star beside the chapter that plays calls `storybox_plus.set_favourite`; and the button for the list of chapters opens the chapters of the figure in a dialog above the dashboard, where a chapter chosen plays from its start (`media_player.play_media`) and a star marks it. Each is called on the box's media player; a refused press reads one line. While an alarm is due (a bedtime's or the wake-up light), the sleep timer's button is left out. The card knows a wake-up light from the sensor of the next alarm, so its button shows one as set while it is the next alarm.

## Upload card

**Storybox Plus · Library upload** (`custom:storybox-plus-upload-card`) puts audio files into the library, for every user of Home Assistant: choose files, give one of them a title if you like, upload. It works while uploading from other devices is allowed (Setup → Preferences on the page); while it is switched off, the card says so and names where an administrator allows it, with nothing to choose. Its file picker offers only the formats the cloud takes: AAC, AIF, AIFF, FLAC, MP3, M4A, M4B, WAV, OGA, OGG, OPUS and WMA. The only option is `title`, a heading in place of „Into the library“.

```yaml
type: custom:storybox-plus-upload-card
```
