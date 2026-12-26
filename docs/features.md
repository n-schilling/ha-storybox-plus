# Storybox Plus: what it does

How the integration is built, and each topic in turn. Back to the [README](../README.md).

## Overview

```mermaid
flowchart LR
    admin(["Administrator"]) -->|"page, admin only"| ws["WebSocket commands"]
    subgraph cloud["Manufacturer's cloud"]
        rest["REST and GraphQL<br/>every 5 minutes"]
        push["Push channel<br/>MQTT over WebSocket"]
    end
    fetcher["Media Fetcher app<br/>(optional)"]
    subgraph sp["Storybox Plus"]
        coordinator["Coordinator<br/>boxes, figures, live state"]
        stores[("Stores<br/>listening, battery,<br/>chapters, favourites,<br/>lists, night modes, limits")]
        library[("Library<br/>media folder<br/>Storybox Plus")]
        ws --> coordinator
        coordinator <--> stores
        ws --> library
        library -->|"files as chapters"| coordinator
    end
    devices(["Users and devices<br/>of the home network"]) -->|"upload card, upload page,<br/>/api/storybox_plus/upload"| library
    rest --> coordinator
    push --> coordinator
    coordinator -->|"favourites, sleep timer,<br/>alarm, player commands"| push
    coordinator -->|"chapters, box settings,<br/>night mode, bedtimes"| rest
    fetcher -->|"audio of a link"| coordinator
    coordinator --> entities["Entities per box<br/>connectivity, battery,<br/>media player, figure event"]
    entities --> automations["Your automations"]
```

The REST API is read every 5 minutes: households, boxes, figures and chapters, and when the Toniebox 1 was last seen. A Toniebox 2 reports live through the push channel: online state, battery, playback, volume, headphones, the sleep timer with its alarm, and when the alarm rings. Everything to the right of the entities is up to your automations.

## Boxes

| Device | What Home Assistant gets |
|---|---|
| Toniebox 2 | online state, battery, charging, headphones, media player, figure event, sleep timer, next alarm and whether it rings, night mode, the picture of the box; on the page also listening times, battery cycles, favourite chapters, repeat, bedtimes and the wake-up light |
| Toniebox 1 | no entities: the Toniebox 1 reports nothing live to the cloud, not even whether it is online; nothing is simulated or guessed. Its settings are on the page. With a presence entity of your own (see [Settings of a box](#settings-of-a-box)) the page shows whether it is online. |

A Toniebox 2 falls asleep 5 minutes after its last use (paused, figure taken off, story ended) and stays asleep, the whole night as well, until a child uses it at the box again: a figure put on, an ear pressed. Asleep, it cannot be reached through the cloud. The page and the dashboard card hide its buttons then, and the media player refuses its actions with that reason instead of sending a command that gets lost; switching off a box that is asleep does nothing.

Both generations can be mixed in one account. Figures (bought figures, creative figures, discs) belong to the household, not to a box; the page shows them that way.

Members of one household may each add their own account. Every account then gets its own device and entities of the shared boxes; the page shows a shared box or figure once, through the account added first, and only that account counts its listening time.

A single failed poll keeps the last values; after three failed polls in a row the entities become unavailable and recover with the next successful poll. The push channel is reconnected whenever the cloud drops it; a message it cannot read is logged and skipped. A box that is missing from the account for an hour of polls loses its device and entities; a box that comes back gets them anew.

## Figures and chapters

The cloud names the chapters of bought figures but not their lengths; the lengths are learned from a Toniebox 2 the first time the figure plays on it, and kept. A box that knows nothing yet is asked again an hour later or when the figure is placed anew. Some figures get new chapters over time, an advent calendar one a day: when the box names another version of the content, or plays a chapter that is not known or lasts differently, the chapters are read again. Until they fit, the player shows the figure's name instead of a wrong title. The log (Setup → Log) names each such difference with the content version before and now. Creative figures are always shown as the cloud describes them.

The chapters of a creative figure are changed on the page: audio files are uploaded as new chapters, and in the edit mode chapters are moved and removed. All changes go to the cloud together when saved, because every change makes the cloud convert the figure anew and a box download it again. While the cloud converts, the page reads the figure again every 15 seconds; chapters the cloud dropped (unsupported format, more than 90 minutes in total) are named.

Now and then the cloud takes a file, answers as usual and never converts it: the chapter stays at 0:00, marked as converting, without an error, and nothing in the cloud ends that. A chapter still converting after 30 minutes is marked **conversion stuck** on the figure and on a creative album's page, with a note above the chapters, and the page stops reading the figure again for it; the event entity fires `conversion_stuck` once for it, so an automation can tell somebody. Only uploading the file again helps, and **Upload again** does that, each chapter in its place and with its title; a creative album stays on its figure. The file comes from the library for chapters of an album or added from the library. Every other upload (a file from the page or an action, a link, a spoken text) is kept in a hidden folder of the library (`.converting`) until the cloud has converted its chapter, and deleted then; a backup of the media folder taken meanwhile holds it. Only for a chapter whose file is nowhere (added in the app, or before version 2.15.0) the note says to remove the chapter and upload the file again. The store `storybox_plus.<entry>.conversions` keeps when a chapter began converting, whether it was told and where its file is, so a restart neither starts the 30 minutes again nor tells twice.

For automations, an event entity of the account (`event.<account>_creative_figure`) fires `converted` once the cloud has converted a creative figure, after a change from the page, an action or the app, `conversion_stuck` once a chapter has converted for 30 minutes (see above), and `nearly_full` once a creative figure has less than 10 minutes left; it fires that again only after the figure had more room. Both are seen with the next poll, so up to 5 minutes late. What happens while Home Assistant is down fires nothing afterwards: the figures as they are at the start count as the starting point.

A chapter can also come from a video link: the page takes the link, the Media Fetcher app fetches the audio, and the integration uploads it as a chapter named after the video while the page shows the progress.

```mermaid
sequenceDiagram
    participant Page
    participant SP as Storybox Plus
    participant App as Media Fetcher app
    participant Cloud
    Page->>SP: chapters/add_link (figure, link)
    SP->>SP: http or https with a host?
    SP->>App: info
    App-->>SP: title, length
    SP->>SP: fits the figure's free time?
    SP->>App: job (audio, M4A, at most the free time)
    loop every second
        SP->>App: job state
        SP-->>Page: download / convert, with progress
    end
    SP->>App: file (at most the size set, 200 MB by default)
    SP->>Cloud: upload, add chapter
    SP->>App: forget the job
    SP-->>Page: done, the figure as the cloud has it
```

A link that is no web address, or a video longer than the figure's free time, is refused before anything is fetched; a file the app delivers that is larger than **Largest file from a link** (Setup → Preferences, 10 to 2000 MB, 200 MB by default) is refused while it arrives; playlists are not taken, one video at a time. Closing the page gives up a running fetch; reloading the integration ends it and tells the page.

Each chapter is renamed in the edit mode too (the pencil on its row); a new name converts nothing. Creative figures are renamed in the same edit mode, where also the app's **live mode** lives: the newest chapter plays first when the figure is placed, made for greetings such as a good-night message from a grandparent. Neither makes the cloud convert anything, so they go first and the chapters only when they changed. Sorting by title and shuffling rearrange the list in the edit mode, saved like moving by hand. **Remove all chapters** asks twice before it empties the list: whether all of them should go, and whether the audio files are kept somewhere else, because the cloud keeps no copy once the change is saved. Until saved, cancelling brings them back. Bought figures and discs keep the names they came with.

### Shuffle on swap

A creative figure with several chapters can be shuffled whenever another figure replaces it on a Toniebox 2: its setting on the figure's page. Only a replacement counts: taken off and put back, the figure keeps where it was. The box reports an empty spot between two figures; the integration keeps the last figure per box across it, also in its store, so a restart in between loses nothing. A figure that stands on another box by then, or that a Tune lies on, is left alone. Every shuffle makes the cloud convert the figure anew, as rearranging by hand does.

## Tunes

Tunes are audio plays bought in the app that can be laid on fitting figures: the bought figures the cloud names as compatible, and every creative figure when the Tune fits them all. They stand in the list of figures as a kind of their own (Tunes), with their genre, the age they are meant from and their language, so the search, the filters, lists, favourites and the CSV export take them like Tonies; Refresh from Tonies below the list reads everything from the cloud at once (figures, discs and Tunes), so something just bought shows without waiting for the next poll. A Tune opens as a page of its own: **Chapters**, each with its star, **Settings** (its volume, how its favourites play, blocking and its listening limit, as a Tonie has them; no lock, since it is no figure), **Listening**, and **Lay on**, where it lies (with a button to take it off) and the figures it fits, to lay it on one; from the figure's side, a creative figure lays one on in its view **Add** (where a Tune on it comes first, since it is what plays), a bought figure in its view **Tune**. How often a Tune may still be laid on, the cloud decides; the page shows it. Vouchers are redeemed in the app; ready-made content from a code goes onto a creative figure in its view **Add**.

A creative figure with a Tune on it counts as the Tune, like a bought figure: the player shows its name with the Tune's ("Rucksack · The Tune"), the Tune's chapters, and the star of the chapter that plays; its picture and name open the Tune, and its picture is split, the left half of the figure's and the right half of the Tune's, on the page and on the dashboard card alike; its tag opens the Tune's lists, which the media player and the figure event name too. The figure's own page says in its view **Chapters** that the Tune plays, with the way to it; the media player's chapters and its attribute `tune` follow. The stars, the whole Tune as a favourite and how the favourites play (first, random, only, at bedtime) belong to the Tune, wherever it lies, and steer it as they steer a bought figure. Its listening time is the Tune's as well, wherever it lies, and counts in the totals like a bought figure's; the creative figure counts only while it plays its own chapters. So do the settings: while the Tune lies on the figure, the Tune's volume, block and listening limit count, and the figure's own count again once it plays its own chapters; the figure's settings say so while a Tune lies on it. The figure keeps its own chapters meanwhile; taken off, they play again. The dice suggests Tunes as well, laid on or not; one that lies on no figure says it has to be laid on one first.

## Library

The library keeps your own audio files in Home Assistant, ready to go onto creative figures: **Figures → Library** on the page. Its files lie in the local media in the folder `Storybox Plus`, each under an ID of its own and its ending (`01jd….mp3`), and a backup that includes the media keeps them. What each file is, its title, the name it came with, when it came and from whom, is kept in the store `storybox_plus.collection`. A title is free text of up to 120 characters: it starts as the title given with the upload or the file's name without the ending, renaming changes only the store, and two entries may have the same title; the list tells them apart by the name they came with. A file put into the folder by other means (the media browser, a network share) is taken in the next time the library is listed: it gets an ID of its own and is titled after its name. An entry whose file is gone from the folder is dropped then. Deleting asks first; chapters already made from a file stay on their figures. Each file can be downloaded from its row, named after its title: as it lies in the folder (**Original**), or converted to MP3, M4A (AAC), Opus, FLAC or WAV. Home Assistant converts it with its own ffmpeg (that of the ffmpeg integration, if it names one); only the first audio stream is kept, with the title of the entry, and pictures are left out. Converting to MP3, M4A or Opus costs a little quality, FLAC and WAV only make a file larger. The converted file stays in the system's temporary files for 10 minutes under a signed address and is deleted then; it never lands in the media folder or a backup.

In the view **Add** of a creative figure, **From the library** picks one or more files, which become chapters named after their titles in the order picked. Each goes to the cloud under the name it came with, as an upload from the computer does, while the file stays in the library for the next figure. The action `add_chapter` reaches the same files through the media selector, by their IDs (`media-source://media_source/local/Storybox Plus/<id>.<ending>`; each entry's `media_id`).

### Creative albums

A creative album is a group of library files that always go onto a creative figure together, in its order: made, filled and ordered under **Creative albums** on the page **Library**, each a page of its own as a Tune is. It has a name (up to 60 characters) and, if wanted, a genre, the age it is meant from and a language. All three are optional, and what can be chosen comes from the account's own Tonies and Tunes, never from a list in the integration. It can also have a picture of its own (PNG, JPEG or WebP, at most 5 MB), kept in the library's folder under `.albums`; removing an account deletes the pictures of its albums, except those an album of another account names; with the last account every album picture goes (see the README's [Removal](../README.md#removal)). An account keeps up to 100 albums of up to 250 files each. An album refers to the library's files rather than copying them: a file deleted from the library is marked missing in it, and the album cannot be laid on until it leaves. A file can be in several albums, but usually goes into one: the library shows a file that is in an album dimmed, with the album's name, and the lists to pick files from (an album's **Edit** and a figure's **From the library**) put the files in no album first and name the album of the others.

An album is laid on a creative figure only as a whole: from the album's view **Lay on**, or from the figure's view **Add**. A figure with chapters of its own asks first, since the album replaces them; its files then go to the cloud as chapters named after their titles. A figure with an album on it counts as the album, as it does with a Tune ([Tunes](#tunes)). The player shows the album's name and chapters. Its picture is the album's, split with the figure's as with a Tune, or the figure's own when the album has none. Stars, the whole album as a favourite, how its favourites play, its lists and its listening time belong to the album, wherever it lies. The dice suggests albums as it does Tunes, laid on or not. The figure's view **Chapters** says that the album plays, with the way to it and a button to take it off; taken off, the figure is empty.

There is no automatic sync. An album changed after it was laid on leaves the figure as it was: the figure's page, the player and the media player's `album_outdated` say so, and **Update to the latest version of the creative album** on the figure brings it up to date. Only what changed goes to the cloud: chapters already there are kept or reordered, new files are uploaded, removed ones deleted. A figure whose chapters were changed elsewhere (in the app, on my.tonies.com, or here by hand) is a plain creative figure again. Its page offers to restore the album or to forget it.

A box fetches a figure's new chapters when the figure is placed, and plays the old ones until then. The cloud names only the new ones, so the integration compares the length of the chapter that plays with the one the cloud names: where they differ, the player shows no chapter title and says that the box still plays the old version (`box_behind` of the media player). It cannot tell while the cloud is still converting, or where old and new chapter last the same to within two seconds. Chapters written while the cloud converts them are saved once more, unchanged, when it is done: without that a box was seen to keep the old ones however often the figure was placed anew.

### Uploading from other devices

Other devices can put files into the library, never onto a figure: what comes in this way waits in the library until somebody adds it on the page. Who may is one setting for the integration under **Setup → Preferences**, off until changed; **Figures → Library** shows at the top how other devices get there, with the link to open or copy:

- **Nobody**: only the page itself, for administrators.
- **Every user of Home Assistant**: signed in as anywhere else. Users without administrator rights upload through the dashboard card **Storybox Plus · Library upload** (`custom:storybox-plus-upload-card`, option `title`); scripts and devices post to `/api/storybox_plus/upload` with a long-lived access token. The address has no page then: in a browser it answers „not found“.
- **Also without signing in, from the home network**: additionally anybody whose address is private or link-local and who does not come through Home Assistant Cloud. The same address then opens a small upload page in the browser, for phones, tablets and computers without a Home Assistant account. A request without signing in must carry the header `X-Storybox-Upload`, which a form on a foreign web page cannot send, and name Home Assistant by an IP address, `homeassistant.local` or the host of its internal URL (Settings → System → Network), so a foreign name pointed at it (DNS rebinding) does not count. The machine Home Assistant runs on and the Supervisor's network of the apps (`172.30.32.0/23`) never count as the home network: a reverse proxy or tunnel there, such as an NGINX or Cloudflare app, would pass on requests from the internet. Behind a reverse proxy, Home Assistant must know the proxy (`trusted_proxies`), which then names the real sender; without it, uploads without signing in through the proxy are refused.

A post is `multipart/form-data` with the field `file` and, before it, an optional `title`; one file per request, at most 200 MB, in a format the cloud takes (AAC, AIF, AIFF, FLAC, MP3, M4A, M4B, WAV, OGA, OGG, OPUS, WMA). Up to three uploads run at once, a fourth is told `busy`; a sender that sends nothing for a minute, or takes longer than 15 minutes in all, is cut off. A file that would leave less than 1 GB free on the disk is refused; what an upload cut off by a restart left behind is removed at the next start. The answer is the new entry as JSON (status 201), or a `code`: `off`, `not_allowed`, `not_audio`, `too_large`, `empty_file`, `no_file`, `no_space`, `stalled`, `busy` or `write_failed` (the folder cannot be written). Every file taken fires the event `storybox_plus_collection_added` with `id`, `title` and `by` (the user's name or the address), for example to announce it:

```bash
curl -H "Authorization: Bearer <token>" -F "title=Gute Nacht" -F "file=@lied.mp3" \
  http://homeassistant.local:8123/api/storybox_plus/upload
```

## Volume per figure

Every figure can carry a volume level of its own (1 to 12, the box's steps), set on its page entry. When it is placed on a Toniebox 2, the integration remembers the level the box had and sets the figure's; taken off or replaced, the box gets the remembered level back exactly, whatever was turned at the box in between. A figure placed right after another one with a level starts from the level before that one, so a chain of figures never drifts. A level changed while the figure stands on a box applies at once.

The 12 levels are relative to the box's **maximum volume** (a setting of the box): level 12 is that maximum, not the loudest the box can play, and every level below is a share of it. A figure therefore never plays louder than the maximum allows; to make a quiet figure louder than that, raise the maximum of the box.

The remembered levels live in the store, so a restart in between still restores them. As long as the box has not reported its level (right after the push channel came up), a figure's level is not set, because it could not be undone. Like everything live, it goes through the cloud: the first second of the figure plays at the old level.

## Blocking figures and listening limits

A figure can be **blocked** on its page entry (Settings → Blocking and listening limit): as soon as a Toniebox 2 plays it, Home Assistant pauses the box, and again each time it is started. Other figures play as usual.

A figure and a Toniebox 2 can each carry a **listening limit**: at most so many minutes per **1 day** or per **7 days**. A day runs from midnight in Home Assistant's time zone; 7 days are today and the 6 days before it, so the oldest day drops out at midnight. The limit of a figure counts its listening on every Toniebox 2 of the account; the limit of a box counts everything it played, whichever figure. Once the time in the span reaches the limit, the box is paused the same way: right when the time runs out while it plays, and again whenever the figure (or the box) is started, until the span has moved on or the limit is raised. A box started again right after a pause, before the next pause may be sent (2 seconds), is paused as soon as that time is over, so pressing play again and again never lets it play on. The integration itself starts nothing that may not play: its play, chapter and seek buttons on the page and the dashboard card are greyed out, and the media player's play, next and previous chapter, seeking, a chapter from the media browser, `storybox_plus.play_favourite` and the page's commands are refused with the reason (`limited_blocked`, `limited_figure`, `limited_box`); pausing and the volume stay. That is the first guard; the box's ears and the app still start it, and then the pause follows. The page shows how much of the span is used and a chip on the figure once its limit is reached. While the figure on a Toniebox 2 may not play, a band on the box's card says so, on the page and on the dashboard card alike, in words for the child: the figure may not be played, the listening time for this figure is over, or the listening time is over altogether, with the day it is free again: tomorrow, a weekday within the week, or in a week; always from midnight, when a day drops out of the span (a blocked figure has none). The media player carries the same as the attributes `limit_reason` and `limit_free_at`.

A limit counts with the [listening times](#listening-times-and-battery), so it needs them switched on under Setup → Preferences; blocking works without them. Only a Toniebox 2 reports playback and takes commands: a Toniebox 1 plays a blocked figure, and its listening counts toward no limit. The pause goes through the cloud like every live command, so the first seconds of a blocked figure can be heard; without the internet or Home Assistant the box plays as it always does. Of two accounts that see the same box, the one that counts its listening enforces the limits.

## Suggesting a figure

The cloud names a **genre** (a key such as `audio-play` or `music`, with its title in the account's language) and a **minimum age** for every bought figure and Tune, beside its language. The page's figure list filters by them, and a dice suggests a figure at random: on the page above the figures, on the [dashboard card](page-and-card.md#dashboard-card) among the buttons, for every user, and for automations as the action [`storybox_plus.suggest_figure`](automations.md#actions). What can be chosen is built from the account's own figures, never from a list in the integration: the genres, ages and languages that occur, each with how many figures carry it.

An age means "for a child of this age": it takes every figure meant for that age or younger. The user's [lists](#lists) narrow it down as well: chosen lists take the figures in any of them. In the dialog each filter takes several values at once, or none for any; the page's dropdowns take one. Every fitting figure has the same chance. Suggested are bought figures and Tunes only, since only they carry a genre and an age, and only those to fetch from the shelf: not on a box right now, not blocked, their listening limit not used up. A Tune is suggested whether it lies on a figure or not; one that lies on none says it has to be laid on one first. Creative albums are suggested as Tunes are; a filter by genre, age or language leaves out an album that does not carry it. Creative figures and discs are never suggested.

## Lists

Lists are the user's own: a figure or a Tune goes into as many as fit, for a season, for Christmas or carnival, for birthdays, for figures borrowed from others, or simply to keep a large collection in order. They are made, renamed, given an icon if wanted (a small field before the name opens a choice of icons for seasons, feasts and occasions) and deleted on the page **Lists** (Figures → Lists); a list's name has at most 24 characters, and no two lists share one (case does not count). An account keeps up to 50 lists.

A figure gets its lists in a dialog: from the tag beside the figure that plays on a Toniebox 2 (filled while it is in a list, empty while in none) and from the tag in the head of its own page. There every list is ticked or not; New list opens the same small overlay as on the page Lists, the list is made with the figure in it at once, and the figure's lists come back. A figure's row in the list of figures shows its lists as chips, two of them and how many more (one on a phone); the figures filter by a list, and a list's row on the page Lists shows its figures. Each list exports as a CSV file, and so do the figures the list of figures shows with its search and filters (name, series, kind, genre, age, language, chapters, length, household, lists; semicolons and UTF-8, so a spreadsheet opens it with its umlauts).

Lists hold the IDs of their figures and belong to the account, on every box. A figure the cloud does not know as one of the account's, such as one borrowed from another household, gets no lists, as it gets no favourites: its tag does not show. A figure that leaves the account is not taken out; it shows no more and is back in its lists should it return. Deleting a list leaves its figures as they are. The dice takes lists as well ([Suggesting a figure](#suggesting-a-figure)); the media player of a Toniebox 2 and its figure event name the lists of the figure on the box ([Entities](automations.md#entities)). The dashboard card shows nothing of the lists and changes none: they are kept on the page, for administrators.

## Notifications of the cloud

The cloud keeps notifications for the account that only the app shows: a chapter of a creative figure that could not be converted, an invitation to a household, news. Storybox Plus reads them with every poll and fires each unread one once on an event entity of the account (`event.<account>_cloud_notification`); an automation decides where it goes. The cloud's broadcasts to all users count the same. Which ones were passed on is kept in the store, so a restart repeats none. Under Setup → Preferences, **Mark notifications as read in the cloud once passed on** (off by default) also tidies the app: a passed-on notification is marked as read there, a broadcast is dismissed. Switched off, nothing changes in the cloud.

## Version of the cloud

The cloud's API is not documented for third parties and may change. Storybox Plus reads the version of the cloud's backend once an hour (it is public, no sign-in) and names it under Setup → Preferences. The cloud names its version as release and commit (`v2026.11.27/0499a8a21`); only the release counts. This version was tested with release **v2026.11.27**; when the cloud runs another release, the page says so, and the diagnostics carry it. Another release is no error: the cloud is updated often, mostly without changes to what the integration uses.

Whether it still fits is checked: when the cloud reports a release this version was not tested with, the integration reads once everything it reads from the cloud and compares the answers with the fields it relies on (`cloud/contract.py` lists them per request): every request it reads with, also those it sends only now and then, such as reading one box again after its settings changed, one creative figure again after a chapter was added, one bought figure's chapters, and the older query the library falls back to. A test makes sure every read of the cloud client is part of the check. Setup → Preferences says the outcome in one line: the cloud fits this version, it was updated and is not tested yet, or it answers differently than expected. While it was updated or differs, the button **Test the cloud interface** runs the check again, and **Report on GitHub** opens an issue with the requests that answer differently. The versions and the time of the last test are behind the (i). The check only reads; its result names requests by their shape, fields, kinds and versions, nothing of the account. What a box sends live is compared too, as far as messages came by since Home Assistant started.

## Favourite chapters

Every chapter of a figure can get a star: on the figure's page, in the list of chapters of a box (on the page and on the dashboard card), on the page **Favourites**, in the listening summary, and beside the chapter that plays, on the page and on the dashboard card. The star of the chapter that plays is also the action `storybox_plus.set_favourite`, which every user may call.

How the favourites play on a Toniebox 2 is a mode. It is set for the account (Setup → Preferences) and, where a figure should differ, in that figure's settings:

| Mode | What the box does |
|---|---|
| Favourites first (the default) | Placed on the box, the figure starts with its favourites, one after the other, and plays the other chapters after them; no chapter plays twice. |
| Random favourite first | The same, with another favourite at the front each time the figure is placed. |
| Only the favourites | Every other chapter is skipped; after the last favourite the box pauses. |
| Only the favourites at bedtime | Favourites first by day; from the sleep time to the wake-up of an enabled bedtime of the box, only the favourites. |
| As the box plays | The stars are kept, the box is left alone. |

```mermaid
stateDiagram-v2
    [*] --> Order: figure placed,<br/>the order begins
    Order --> Order: the chapter the order wants begins
    Order --> Jump: another chapter begins
    Jump --> Order: to the next chapter of the order,<br/>after a step back to the one before
    Order --> Paused: the order is over<br/>and another chapter begins
    Paused --> Free: play pressed at the box
    Order --> Free: "Everything today" on the page
    Free --> Free: every chapter plays
    Free --> Order: "Everything today" switched off
    Free --> [*]: figure taken off
```

The box itself knows no selection; the integration follows what it reports and sends it on through the cloud. So the start of a chapter that is left can be heard for a moment, and without the cloud or Home Assistant the box plays everything in its own order. Measured on a Toniebox 2 that was awake, about half a second lay between the report of the chapter to leave and the report of the chapter it was sent to. A box that was asleep is different: woken by a figure, it plays at once from where it was, and only once it has reached the cloud, about half a minute later, can it be sent to the first favourite. What follows from that:

- The order begins when the figure is placed. A figure Home Assistant finds playing on a box it knows nothing of yet (the first use) plays on where it is. The same figure taken off for less than two minutes (knocked over, lifted) plays on where it was. If its order was already over, it begins anew. An end of the figure that Home Assistant did not hear happen (after a restart) starts nothing. A box that was switched off for two minutes or more and wakes with a figure on it counts as placed too, because a sleeping box wakes when a figure is placed.
- The buttons of the box and of Home Assistant (next, previous) move along the order. A chapter picked from a list (the page, the media browser, the app) plays, whatever the order says, and the order goes on from it.
- Pressing play at the box after the pause behind the end of the order means the child wants to go on: every chapter plays until the figure is taken off. The button **Everything today** on the box's card does the same at any time, and ends it again.
- A star set or taken off while the figure plays changes the order from the chapter that plays; nothing jumps.
- A command that did not reach the box is sent again with its next report, three times in a row at most; then the chapter plays, and the chapter after it gets one more try.
- While a Tune lies on a figure, the box plays the Tune, and the Tune's stars and mode steer it ([Tunes](#tunes)). A Tune laid on or taken off while the figure stands on the box steers anew from the chapter that plays; nothing jumps.
- Where several accounts of one household are set up, the first one keeps the stars and steers the box.
- The stars of a figure that left the account are kept for a month, in case it comes back.
- What each box plays of its figure is kept in the store with the stars, so a restart of Home Assistant changes nothing for a figure that plays.

A whole Tonie or Tune can be a favourite as well. The player of a Toniebox 2 on the page has one star for both: filled while the chapter that plays or the whole Tonie (or the Tune on it) is a favourite, it opens a small choice of the two (Chapter n, Whole Tonie or Whole Tune), each with its own star; the head of a figure's or Tune's own page has a star for the whole of it. It steers nothing and stands beside the stars of its chapters: the page **Favourites** lists the favourite Tonies and Tunes first, then the chapters with a star. The list of figures filters by favourites (Tonies, chapters or both), a favourite Tonie carries a chip, the dice can suggest favourite Tonies only, and the media player and the figure event carry `favourite_tonie`. A figure not of the account gets no mark.

The stars of a bought figure are kept by position, those of a creative figure by chapter: arranged anew or shuffled, a star stays with its chapter, and a removed chapter loses it. `storybox_plus.play_favourite` plays the next favourite of the figure on a box, for a button on the wall.

## Repeat

A Toniebox 2 repeats the figure on it as a whole, or one chapter of it: by the button on the box's card on the page (off, the whole figure, this chapter) or by the media player's own action `media_player.repeat_set` (`all`, `one`, `off`). The box itself knows no repeat; the integration sends it back through the cloud. With `all` the first chapter starts again once the figure has ended; while favourites steer the figure, their order is played to its end and then begins again. With `one` a chapter that ran out starts again as soon as the next one begins, so the beginning of the next chapter can be heard for a moment; a chapter skipped to by hand is left alone and is the one that repeats from then on. Without the cloud or Home Assistant the box plays on as it would.

The repeat belongs to the figure on the box and ends when it is taken off. It is kept in the integration's store, so it goes on after a restart of Home Assistant while that figure is still on the box. An end of the figure that Home Assistant did not see happen is not caught up: the box would start to play long after it fell silent.

## Locking figures to the household

A bought figure or disc that is locked cannot be claimed into another household, for example when it is lent to a friend. Every one has the setting on its page. Under Setup → Preferences, **Lock new figures and discs to the household** (on by default) locks a figure once, the first time it shows up in the account; unlocked on the page or in the app, it stays unlocked, because a figure is looked at only once. The figures already in the account at the first start stay as they are. Switched off, new figures are only noted, so switching it on later touches only those that come after. A lock the cloud refused is tried again with the next poll.

## Settings of a box

The page shows the settings each box has, as the cloud names them, and changes them in a form; only what changed is sent. Which ones a box has depends on its generation and its feature flags:

| Setting | Toniebox 2 | Toniebox 1 |
|---|---|---|
| name, maximum volume and maximum headphone volume | yes, in percent (whether a box takes every percent written is not checked on a real Toniebox 2; one reported 74 and 60) | yes, 25, 50, 75 or 100 % |
| light ring brightness; at bedtime: light ring, maximum volume and maximum headphone volume (percent) | yes | |
| skipping chapters by tapping, the ear that skips forward, winding by tilting | yes | |
| tilt and tap, tap direction, LED (on, dimmed, off) | | yes |
| age mode, language | with the box's feature flag | with the box's feature flag |
| [keep awake](#keep-awake): off, always while on, only while charging (kept in Home Assistant) | yes | |

A new name reaches the box's device in Home Assistant at once, also one given in the app; a name given to the device in Home Assistant stays. The card shows the box in its colour, with the picture the app uses.

The box takes new settings the next time it is online; until then the page says it waits for the box. A Toniebox 2 reports through the push channel the moment it has taken them, and the note goes at once; for a Toniebox 1 it goes with the next poll, within 5 minutes. Offline mode is shown, not changed: the cloud does not take it. Resetting a box to its factory settings is left to the app.

A Toniebox 1 also takes a presence entity there: a device tracker of the box (from your router's integration, for example) or a binary sensor for connectivity, such as a ping. The cloud knows nothing live of a Toniebox 1; with the entity its card shows a dot for online or offline, unknown while the entity is unavailable. The entity is kept in Home Assistant only and creates no entity of its own. Without one, the box shows no state.

## Keep awake

A Toniebox 2 falls asleep 300 seconds after its last use, to the second, and stays asleep until it is used at the box again; asleep it hears no command, and the cloud cannot wake it. In the view **Settings** of a box (the cog on its card), **Keep awake** gives the box's player a button, on the page and on the dashboard card, while the box is online: **Always while on** holds the box awake as long as the button is on; **Only while charging** does so only while the box also charges, so a box on its battery still falls asleep and does not run down. **Off** leaves the button out.

While the button holds the box awake, the integration writes the brightness of the light ring back unchanged every four minutes, the only command found that the box counts as use without a sound (tested on 30 November 2026: jumping within the chapter, pausing it again and the sleep timer do not count; ending the alarm's preview counts, but makes a sound). It skips a turn while the box plays, which holds it awake anyway, and stops once the box sleeps, the button goes off, or the box stops charging for **Only while charging**. The button's icon is coloured while the box is held awake now. Whether the button is on is kept, so it goes on after a restart. Every user may press it; the action `storybox_plus.set_keep_awake` (see [automations](automations.md#actions)) switches it too, and the media player tells `mode`, `on` and `active` in its attribute `keep_awake`.

## Night mode of the light ring

A Toniebox 2 gets a night mode for its light ring: a span (from, until; across midnight when "until" comes first, in the box's time zone), a brightness for the span and one for the rest of the day. The integration sets the light ring when the span begins and when it ends; switched off during the span, the ring gets its normal brightness back at once.

It acts on the change only, not on every poll: a brightness set in the app in between stays until the next change. Which phase was set last is kept in the integration's store, so a change missed while Home Assistant was not running is made up at the next start, and one the cloud refused is sent again with the next poll. The box takes the new brightness the next time it is online.

## Bedtimes and the alarm

A Toniebox 2 knows bedtimes, as the app keeps them in the cloud: a name, the days, the time to sleep and the time to wake up, and whether an alarm rings then, with its tone, volume and the sunrise light. The page lists them in a box's tab **Bedtimes** with a switch each; they are added, changed and deleted there. How the cloud keeps them is learned from the community project and not checked against a real account: whether the list comes wrapped, and the shape of a bedtime the cloud creates (the debug log names the shape of the first one).

The box keeps one timer, and the alarm rings when that timer ends; the app sets it only once, so a bedtime alone makes no box ring again. Storybox Plus sets it itself:

```mermaid
flowchart LR
    poll["every poll, the box coming online,<br/>a changed bedtime or wake-up light"] --> next{"next wake-up of the<br/>active bedtimes with alarm<br/>and the wake-up light<br/>within 18 hours?"}
    next -->|no| stale{"an alarm of ours<br/>nobody wants any more?"}
    stale -->|yes| clear["clear it"]
    next -->|yes| armed{"box reports this<br/>alarm already?"}
    armed -->|no| send["half a minute after the box came online:<br/>alarm preview, then timer with alarm"]
    send --> confirm["the box reports its timer"]
    confirm --> armed
```

- The days of a bedtime are the days of the wake-up; the times are the box's own time zone.
- The timer counts at most 18 hours (an unsigned 16-bit number of seconds), so the alarm is set from the afternoon before, as soon as the box is online. A box that stays off until the morning gets no alarm that night.
- What counts as set is what the box reports back, never what was sent. A box that does not confirm is asked three times, then again when it comes online anew; the log says so once.
- An alarm set by the integration for a wake-up no bedtime wants any more, because a bedtime was switched off, changed or deleted, is cleared. An alarm set in the app is left alone until an alarm of the integration (a bedtime's or the wake-up light) is due.
- While an alarm is due, the sleep timer actions and switching the box off are refused with the time of the alarm: each would replace the alarm.
- The box takes an alarm only at least 5 minutes ahead and drops a closer one, as the app says too. A box that comes online less than 5 minutes before the wake-up gets none.
- The box says the moment its alarm starts and stops ringing, also when it is stopped with an ear: the binary sensor `alarm_ringing` follows it, and the box's card on the page shows it as a band in the colours of a sunrise. The sunrise light begins two to three minutes before the tone; the box reports nothing for it.
- After an alarm the box may stay at the alarm's volume and play the story on that loud. If the first volume it reports after the alarm stopped is louder than the level before the alarm, Storybox Plus sets the level from before back; what is turned at the box after that stays.
- A box's card shows the next alarm with its tone, volume and sunrise light, and whether the box carries it already.
- The tone is one of the app's five: Morgenglanz, Vogelgezwitscher-Rhythmus, Klanghüpfer, Aufwach-Ruf and Guten-Morgen-Beat (as the German app names them).

### Wake-up light

The app's wake-up light ("Lichtwecker") is one alarm at a time of its own, not a bedtime; the app sends it to the box once and keeps nothing in the cloud. Storybox Plus keeps one per Toniebox 2 in its store, with its tone, volume and sunrise light, and arms it the same way as the alarm of a bedtime: within the timer's 18 hours, once the box is online, confirmed by what the box reports. Of the wake-up light and the bedtimes, the alarm that rings first is armed; the other one follows after it rang, if the box is online then. Once its time has passed, the wake-up light is forgotten: it rings once.

It is set on the page, in a box's tab **Wake-up light**, where its row also says whether the box carries it already, or by the action `storybox_plus.set_wake_up_light` (see [automations](automations.md#actions)); a new one replaces the former. It needs a time at least 5 minutes ahead. The buttons **In 15 min** and **In 30 min** set it that far ahead, ringing with the tone, volume and sunrise light of the box's last wake-up light. The player of a box, on the page and on the dashboard card, has a button for it too, while the box is online: its icon shows whether a wake-up light is set, and it opens a small dialog with the one set and a button to clear it, **In 10, 15, 20 or 30 min** and a field for any other number of minutes, ringing as the last one did. While it is the next alarm, an (x) behind that line on the box's card cancels it at once. Cleared, it goes from the store and, if the box carries its alarm already, from the box too, also when Home Assistant was restarted in between. A wake-up light set in the app is the app's: Storybox Plus leaves it alone until an alarm of its own is due.

## Listening times and battery

Home Assistant counts the listening time itself, from what a Toniebox 2 reports live: daily sums per figure and box, per chapter of a figure, per hour of the day per box, and how often each figure was placed; never single plays. The page ranks the most played figures and chapters and the figures placed most often, compares the period with the one of the same length before (once that one was counted in full), and shows when is listened to as a grid of weekdays and hours, for all boxes or one of them. They start with the setup; the Toniebox 1 and anything played while Home Assistant did not run are missing, and the page says so behind the (i) of the total. Counting is switched under Setup → Preferences, on by default; switching it off deletes the sums and sets the account up anew. How long the sums are kept is chosen there too: 1, 2 (default) or 5 years, or always; a shorter time deletes the older days at once.

Every figure has a tab **Listening** of its own beside its chapters and settings: its listening time today, over 7, 30 and 365 days and since the counting began; when it first and last played (to the minute from version 2.3 on; for the time before, the first and last day with listening time) or that it plays right now; how often it was placed over 7 and 30 days and in all; its place among the figures over 30 days; a chart of the last 30 days; the boxes it played on; and its chapters by listening time. The times first and last played are kept also beyond the days the sums are kept. The tab, the listening pages and the listening limits read the same sums; what plays right now is booked before any of them answers, so they show the same numbers at any moment.

A Toniebox 1 with a presence entity gets its active time instead, as a section of its own in the summary: how long it was in the network. It is an indication, not listening time, and enters none of the sums above: the box stays awake for some minutes after the last sound, the entity notices its leaving late, and a box in offline mode is not seen at all. For the first two, a lag is taken off the end of every stretch in the network: 20 minutes by default, measured with a router's device tracker as the time a box switched on without a figure stays in the network, and set per box (0 to 120 minutes) beside the entity. A stretch no longer than the lag counts nothing, and time is booked only once it is older than the lag. A restart of Home Assistant ends a stretch, so one that spans it loses the lag twice.

How long a charge lasts from now shows on the card, by the past charges: the level times the average full charge.

How long a charge lasts: every discharge from leaving the charger to the next charge, with the hours the box was switched on (only while the push channel tells so), the percent used and the projection for a full charge. Discharges shorter than 10 minutes or 5 percent are left out; the last 60 are kept.

## Sign-in and privacy

- The password is used once for the sign-in; only the refresh token is stored, and the cloud rotates it with every refresh. A refused token asks for a new sign-in of the same account.
- No e-mail address, WLAN name or MAC address appears in a state or attribute. Diagnostics contain no tokens, names, addresses or listening data; the log never contains tokens, the password or a request's body, and IDs in it are cut short.
- Changes to the account (chapters, settings, how favourites play) are offered on the page and as actions for administrators only; the WebSocket commands refuse everybody else. Every user may operate a Toniebox 2 through its media player: play, volume, the sleep timer, the wake-up light, keeping it awake and the star of a chapter of the figure on it. A file uploaded straight onto a figure (from the page, an action, a link or a spoken text) stays in a hidden folder of the library until the cloud has converted its chapter, and is deleted then (see [Figures and chapters](#figures-and-chapters)); files of the library stay until they are deleted there.
- A link is fetched by the Media Fetcher app inside your Home Assistant, which the integration finds through the Supervisor's list of apps and reaches in the app network without a token; without the Supervisor it reaches the app at the address and with the token set under Setup → Preferences (plain HTTP: within your own network only; the token never goes back to the page). Only audio is taken from it, and the file is deleted from the app once it is in the cloud. Whether a video may be copied onto a figure is between you, its owner and the platform's terms; the integration does not check that.

## Chapters from text

A creative figure takes a chapter from text: the page takes a title (or the first words) and the text, a voice of Home Assistant speaks it, and the recording is uploaded as a chapter. Without a choice that is Piper, the local voice (the Wyoming integration with Piper): the text never leaves the house then. Under Setup → Preferences any other text-to-speech entity of Home Assistant can be chosen, with one of its voices (its default voice until one is chosen); a voice of a cloud service gets the text to speak it, and a long text may exceed what it takes at once. A chosen entity that is unavailable is not replaced by another. Like links, this is optional: without a voice the button stays grey and says what is missing.

## The Media Fetcher app

Home Assistant's own container has no JavaScript runtime, which yt-dlp needs for most videos. So the fetching lives in the **Media Fetcher** app, a Home Assistant app of its own with yt-dlp, a runtime and ffmpeg. It comes from an app repository of its own, [n-schilling/ha-app-media-fetcher](https://github.com/n-schilling/ha-app-media-fetcher): add that under **Settings → Apps → Install app → ⋮ → Repositories**, install the app and start it, and the page's link button comes alive; without it the button stays grey and says why. Without the Supervisor (Home Assistant in a container) the app has no app network and is not found by itself. Run its image as a container of its own next to Home Assistant, set a `token` in its options and turn `trust_home_assistant` off, then enter its address (such as `http://media-fetcher:8099`) and the token under **Setup → Preferences → Media Fetcher app**; the section shows only without the Supervisor. The app counts as there while it answers its health check. With the Supervisor the setting is not offered, and the integration finds the app by itself.
