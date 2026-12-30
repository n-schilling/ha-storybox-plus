# Storybox Plus: automations and interface

Example automations, and what automations, dashboards and scripts may build on. Back to the [README](../README.md).

## Examples

Pause the box in the children's room with the bedtime scene:

```yaml
triggers:
  # A scene's state is the time it was last activated
  - trigger: state
    entity_id: scene.bedtime
    not_to: unavailable
actions:
  - action: media_player.media_pause
    target:
      entity_id: media_player.kids_room
```

A message to the phone when a creative figure is nearly full, cleared once it has room again (events raised while Home Assistant is off are missed):

```yaml
triggers:
  - trigger: state
    entity_id: event.family_creative_figure
    # Only a new event, not the entity coming back after a restart
    not_from: unavailable
    not_to: unavailable
actions:
  - choose:
      - conditions: "{{ trigger.to_state.attributes.event_type == 'nearly_full' }}"
        sequence:
          - action: notify.mobile_app_phone
            data:
              message: "{{ trigger.to_state.attributes.tonie }} has {{ trigger.to_state.attributes.minutes_left }} minutes left."
              data:
                tag: "nearly-full-{{ trigger.to_state.attributes.tonie_id }}"
      - conditions: "{{ trigger.to_state.attributes.event_type == 'converted' and trigger.to_state.attributes.minutes_left | int(0) >= 10 }}"
        sequence:
          - action: notify.mobile_app_phone
            data:
              message: clear_notification
              data:
                tag: "nearly-full-{{ trigger.to_state.attributes.tonie_id }}"
```

A notification when the cloud does not finish converting a chapter, cleared once the figure is converted:

```yaml
mode: queued
triggers:
  - trigger: state
    entity_id: event.family_creative_figure
    not_from: unavailable
    not_to: unavailable
actions:
  - choose:
      - conditions: "{{ trigger.to_state.attributes.event_type == 'conversion_stuck' }}"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: "conversion_stuck_{{ trigger.to_state.attributes.tonie_id }}"
              title: Storybox Plus
              message: >-
                The Tonie cloud does not finish converting
                {{ trigger.to_state.attributes.chapters | join(', ') }} on
                {{ trigger.to_state.attributes.tonie }}.
                {{ 'Use Upload again on the figure page.' if trigger.to_state.attributes.upload_again
                   else 'Remove the chapter and upload the file again.' }}
      - conditions: "{{ trigger.to_state.attributes.event_type == 'converted' }}"
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: "conversion_stuck_{{ trigger.to_state.attributes.tonie_id }}"
```

A 45-minute sleep timer when the bedtime figure is placed, cancelled when a figure is taken off:

```yaml
triggers:
  - trigger: state
    entity_id: event.kids_room_figure
actions:
  - choose:
      - conditions:
          - "{{ trigger.to_state.attributes.event_type == 'placed' and trigger.to_state.attributes.tonie_id == 'ID OF THE FIGURE' }}"
        sequence:
          - action: storybox_plus.set_sleep_timer
            target:
              entity_id: media_player.kids_room
            data:
              minutes: 45
      - conditions:
          - "{{ trigger.to_state.attributes.event_type == 'removed' }}"
        sequence:
          - action: storybox_plus.clear_sleep_timer
            target:
              entity_id: media_player.kids_room
```

The Christmas tree lights up when a figure of the list "Christmas" is placed ([Lists](features.md#lists)):

```yaml
triggers:
  - trigger: state
    entity_id: event.kids_room_figure
conditions:
  - "{{ trigger.to_state.attributes.event_type == 'placed' and 'Christmas' in (trigger.to_state.attributes.lists or []) }}"
actions:
  - action: light.turn_on
    target:
      entity_id: light.christmas_tree
```

A notification when the battery runs low and the box is not on the charger, cleared once it charges or is charged:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.kids_room_battery
    below: 15
  - trigger: numeric_state
    entity_id: sensor.kids_room_battery
    above: 15
  - trigger: state
    entity_id: binary_sensor.kids_room_charging
    to:
      - "on"
      - "off"
  - trigger: homeassistant
    event: start
actions:
  - choose:
      - conditions:
          - condition: or
            conditions:
              - condition: state
                entity_id: binary_sensor.kids_room_charging
                state: "on"
              - condition: numeric_state
                entity_id: sensor.kids_room_battery
                above: 15
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: kids_room_battery
      - conditions:
          - condition: numeric_state
            entity_id: sensor.kids_room_battery
            below: 15
          - condition: state
            entity_id: binary_sensor.kids_room_charging
            state: "off"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: kids_room_battery
              title: Storybox Plus
              message: The box in the kids' room needs charging.
```

A greeting spoken onto a creative figure every evening, replacing yesterday's; with the figure's live mode on (on the page), it plays first when the figure is placed:

```yaml
triggers:
  - trigger: time
    at: "18:30:00"
actions:
  - action: storybox_plus.add_chapter
    data:
      figure: Grandma's greetings
      text: "Good night, sleep well. Tomorrow we go to the zoo!"
      title: Good night
      replace: true
```

A lower maximum volume while guests sleep over, back to normal afterwards:

```yaml
triggers:
  - trigger: state
    entity_id: input_boolean.guests
actions:
  - action: storybox_plus.set_box_settings
    target:
      entity_id: media_player.kids_room
    data:
      max_volume: "{{ 40 if trigger.to_state.state == 'on' else 75 }}"
```

## Interface

What automations and dashboards can build on. `tests/test_contract.py` pins it: the entities with their IDs and keys, the attributes, the events with their data, the actions, the names of the commands and the stores.

### Entities

IDs as created in English, for a box named "Kids room". Every unique ID starts with the config entry (`<entry>`), and a box's device is `(storybox_plus, <entry>_<box>)` with the box's ID from the cloud: members of one household who each add their own account get a device of the shared box per account instead of a collision.

| Entity | Unique ID | Boxes | State |
|---|---|---|---|
| `binary_sensor.kids_room_connectivity` | `<entry>_<box>_connectivity` | Toniebox 2 | connected to the cloud; unknown while nothing tells |
| `sensor.kids_room_battery` | `<entry>_<box>_battery` | Toniebox 2 | battery in percent; unavailable while the box is switched off |
| `binary_sensor.kids_room_charging` | `<entry>_<box>_charging` | Toniebox 2 | charging |
| `binary_sensor.kids_room_headphones` | `<entry>_<box>_headphones` | Toniebox 2 | headphones are connected, with the attributes `kind` (as the box names it, `bluetooth` for example) and `battery` (percent, of wireless ones); unknown until the box says, unavailable while the box is switched off |
| `binary_sensor.kids_room_alarm_ringing` | `<entry>_<box>_alarm_ringing` | Toniebox 2 that rings alarms | the box's alarm rings right now, as the box reports it the moment it starts and stops (also when it is stopped on the box, and while the app plays a tone as a preview); the attribute `tone` names the tone (`morning_glow` … `good_morning_beat`). Off while the box is offline |
| `binary_sensor.kids_room_night_mode` | `<entry>_<box>_night_mode` | Toniebox 2 | the [night mode of the light ring](features.md#night-mode-of-the-light-ring) is at work: switched on and within its span |
| `sensor.kids_room_sleep_timer` | `<entry>_<box>_sleep_timer` | Toniebox 2 | when the running sleep timer ends (a timestamp); unknown while none runs. A timer that ends in an alarm is not one |
| `sensor.kids_room_next_alarm` | `<entry>_<box>_next_alarm` | Toniebox 2 that rings alarms | when the next alarm of the [bedtimes](features.md#bedtimes-and-the-alarm) or the [wake-up light](features.md#wake-up-light) rings (a timestamp); unknown without one. The attribute `due` is true while the alarm is close enough for the box's timer to carry it: a sleep timer is refused then. `armed` is true once the box reported it carries this alarm. `tone`, `volume` and `morning_light` say how it rings. `wake_up_light` is true when it is the wake-up light |
| `sensor.<account>_tonieboxes_2` | `<entry>_boxes` | the account's device | how many Tonieboxes 2 the account has; the attribute `boxes` lists them for dashboards, each with `name` (as in Home Assistant), `entity_id` (its media player). The attribute is not recorded |
| `binary_sensor.<account>_live_channel` | `<entry>_live_channel` | the account's device, with a Toniebox 2 | the push channel is connected; live state and commands of every Toniebox 2 go through it |
| `media_player.kids_room` | `<entry>_<box>` | Toniebox 2 | `playing`, `paused`, `idle` (no figure), `off` (switched off or asleep; asleep it refuses actions with `box_asleep`, see [Boxes](features.md#boxes)) with figure, chapter, picture, position and length, and the attributes `chapters` (how many the figure has), `favourite` (whether the chapter that plays is a favourite), `tonie_id` and `chapter_list` (the figure on the box and its chapters by name, length and star, those of the Tune while one lies on it; not recorded), `tune` (the name of the Tune that lies on the figure; null without one), `tune_image` (its picture, a web address of the cloud; null without one), `album` (the name of the [creative album](features.md#creative-albums) that lies on the figure; null without one), `album_image` (its own picture, an address of Home Assistant; null without one or without a picture of its own), `album_outdated` (true while the album changed since it was laid on and the figure still plays it as it was; null without one), `box_behind` (true while the box still plays a creative figure as it was before its chapters changed; the title is then the figure's or album's name), `lists` (the names of the user's [lists](features.md#lists) the figure is in, those of the Tune while one lies on it; null without a figure of the account), `favourite_tonie` (whether the figure is a favourite as a whole, the Tune while one lies on it; null without a figure of the account), `limit_reason` (why the figure on the box is paused whenever it plays: `blocked`, `figure` or `box`, see [listening limits](features.md#blocking-figures-and-listening-limits); null while it may play) and `limit_free_at` (from when it may play again, a timestamp; null while blocked or free) and `keep_awake` (`mode`: `always` or `charging`, `on`: the button is on, `active`: the box is held awake now; null while its settings give the player no such button) |
| `image.kids_room_picture` | `<entry>_<box>_picture` | Toniebox 2 | the picture of the box in its colour, as the app shows it; Home Assistant fetches it once and serves it itself, for a picture card or a picture elements card. Its state is when the picture last changed; unavailable while the cloud names none |
| `event.kids_room_figure` | `<entry>_<box>_figure` | Toniebox 2 | event types `placed`, `removed` with `tonie_id`, `tonie` (name), `lists` (the names of the user's lists the figure is in, the Tune's while one lies on it), `favourite_tonie` (whether it is a favourite as a whole, the Tune while one lies on it), `tune` and `tune_id` (the Tune that lies on the figure by name and by its key `tune:<id>`, as the page and `storybox_plus.suggest_figure` name it; null without one), `album` and `album_id` (the creative album likewise, its key `album:<id>`); all but `tonie_id` null for a figure not of the account |
| `event.<account>_cloud_notification` | `<entry>_notification` | the account's device | event type `notification` with `kind` (the cloud's type, `system` for a broadcast), `text`, `time`, `tonie_id`, `tonie`, `reason` (why a conversion failed) |
| `event.<account>_creative_figure` | `<entry>_creative_figure` | the account's device | event types `converted` (the cloud has converted a creative figure: `tonie_id`, `tonie`, `chapters` (how many it has now), `minutes_left` (whole minutes), `failed` (why chapters were dropped, as the cloud names it: `wrongFormat`, `tooLong`, `unknownError`; empty when none was)) `nearly_full` (less than 10 minutes left: `tonie_id`, `tonie`, `minutes_left`, `chapters_left`) and `conversion_stuck` (once per chapter the cloud has not finished converting after 30 minutes, also after a restart: `tonie_id`, `tonie`, `chapters` (their titles), `upload_again` (whether **Upload again** on the page can send their files anew)); see [Figures and chapters](features.md#figures-and-chapters) |

The media player takes play, pause, volume (levels 0 to 12), next and previous chapter, repeat (the whole figure or one chapter, see [Repeat](features.md#repeat)), seeking within the chapter, playing a chapter of the figure on the box picked from the media browser (`media_player.play_media` with `chapter:<figure>:<index from 0>`; a chapter of another figure is refused), and turning off, which puts the box to sleep as the app's sleep button does; the cloud cannot wake it again.

### Actions

| Action | Fields | Description |
|---|---|---|
| `storybox_plus.set_sleep_timer` | `minutes` (1 to 1092) | the box falls asleep on its own after that time; a running timer is replaced |
| `storybox_plus.clear_sleep_timer` | none | cancels the running timer |
| `storybox_plus.set_favourite` | optional `chapter` (counted from 1; none: the one that plays), optional `favourite` (none: the star changes sides) | marks a chapter of the figure on the box as a favourite, or takes its star off; while a Tune lies on the figure, a chapter of the Tune |
| `storybox_plus.play_favourite` | none | plays the next favourite of the figure on the box; after the last one, the first |
| `storybox_plus.set_wake_up_light` | one of `time` (a time of day: the next one, today or tomorrow), `datetime` (a date with a time), both in the box's time zone, or `minutes` (5 to 1092 from now, rounded up to a whole minute); optional `tone` (`morning_glow`, `birdsong`, `sound_hopper`, `wake_up_call`, `good_morning_beat`), `volume` (0 to 100) and `morning_light` (the sunrise light); what is left out rings as the box's last wake-up light did (Morning Glow, 100 %, sunrise light before the first) | sets the [wake-up light](features.md#wake-up-light): one alarm at that time; a former one is replaced. A time less than 5 minutes ahead is refused, since the box drops a closer alarm |
| `storybox_plus.clear_wake_up_light` | none | clears the wake-up light, and its alarm on the box if armed |
| `storybox_plus.set_keep_awake` | `enabled` (true or false) | switches the box's button [keep awake](features.md#keep-awake) on or off; refused while the box's settings have it off |

All target the media player of a Toniebox 2 and may be called by every user. While an alarm is due (a bedtime's or the wake-up light), the two of the sleep timer and turning the media player off are refused, because each would replace the alarm.

The suggestion of a figure is for every user too, and has no target:

| Action | Fields | Description |
|---|---|---|
| `storybox_plus.suggest_figure` | optional `genre` (one or more genre keys), `age` (the child's age: every figure meant for it or younger fits), `language` (one or more language codes), `list` (one or more of the user's lists by name or ID: a figure in any of them fits), `favourite` (true: favourite Tonies and Tunes only); left out: any | answers (response only) with `figure` (`id`, `name`, `series`, `genre`, `genre_title`, `min_age`, `language`, `image_url`, `tune` (true for a Tune, its `id` then `tune:<id>`), `album` (true for a creative album, its `id` then `album:<id>`) and `laid_on` (the names of the figures a Tune or album lies on; empty: to be laid on one first); null when none fits), `matches` (how many fit) and `choices`: the `genres` (`key`, `title`, `count`), `ages` (`age`, `count`) and `languages` (`language`, `count`) the bought figures and Tunes of the accounts carry, the `lists` with them in (`name`, `icon`, `count`) and how many are `favourites` as a whole. Bought figures, Tunes and creative albums only; one at random among the fitting ones, each with the same chance; figures on a box, blocked ones and those whose listening limit is used up are left out |

For example, an announcement on a speaker in the afternoon:

```yaml
actions:
  - action: storybox_plus.suggest_figure
    data:
      age: 3
      language: de-DE
    response_variable: idea
  - if: "{{ idea.figure is not none }}"
    then:
      - action: tts.speak
        target:
          entity_id: tts.piper
        data:
          media_player_entity_id: media_player.kids_room
          message: "How about {{ idea.figure.name }}?"
```

#### Actions for automations

> [!NOTE]
> These four actions are meant for **automations and scripts** only: for what should happen on its own, at a time or on an event. To change chapters or settings by hand, the **Storybox Plus page** in the sidebar is the easy way: it shows the figure, says what will happen, asks before anything is lost and gathers several changes into one. Everything the actions do, the page does too.

They are for administrators; automations and scripts may call them. Figures have no entities, so the three chapter actions name a creative figure by its **name** as the page shows it (any case) or by its **ID**; a name two creative figures share is refused, use the ID then. Each answers, when asked for a response, with the figure: `figure` (its name), `id`, `chapters` (the titles in their order) and `minutes_free`. Every change of chapters makes the cloud convert the figure anew, as on the page; a box downloads it again the next time the figure is placed.

| Action | Fields | Description |
|---|---|---|
| `storybox_plus.add_chapter` | `figure`; exactly one source: `media` (from the media selector: a file of a media folder, a text spoken by a speech entity, or another media source that gives a web address; up to 200 MB), `text` (up to 5000 characters, spoken by the voice chosen on the page) or `url` (a video link, fetched by the Media Fetcher app); optional `title` (else the file name, the first words of the text or the video's title), optional `replace` (default off) | appends a chapter to a creative figure. With `replace`, the chapters with the same title are removed afterwards, so a daily greeting does not pile up; for a moment the figure needs room for both. A link waits until the video is fetched, which can take minutes |
| `storybox_plus.remove_chapters` | `figure`; either `title` (every chapter with this title, any case) or `keep_last` (keeps that many chapters at the end of the list, 0 removes all) | removes chapters of a creative figure. The audio is gone: the cloud keeps no copy. Nothing to remove asks the cloud nothing |
| `storybox_plus.shuffle_chapters` | `figure` | puts the chapters of a creative figure (at least two) into a new random order |
| `storybox_plus.set_box_settings` | target: the media player of one or more Tonieboxes 2; any of `max_volume`, `max_headphone_volume`, `bedtime_max_volume`, `bedtime_max_headphone_volume` (1 to 100), `lightring_brightness`, `bedtime_lightring_brightness` (0 to 100), `skipping_enabled`, `skipping_direction` (`left`, `right`), `scrubbing_enabled` | changes the settings given, as the save button on the page does; the others stay. The box takes them when it is online; the page's note that the box waits ends as soon as it reports them taken |

The page offers these as ready-made snippets: a figure and a Toniebox 2 have a view **Automations** with automations that already carry the figure's ID and the boxes' entities (a figure placed starts a sleep timer, repeats, pauses late in the evening or writes a note; for a creative figure also a greeting every evening, shuffling every morning and tidying up every week; for a box quieter evenings, a sleep timer every evening, the next figure suggested once one is taken off, and a note when the battery runs low). The dialog that suggests a figure copies its choice of genre, age and language as an automation too: a suggestion every afternoon. Each is copied with one button; **New automation** opens Home Assistant's editor, where it is pasted with **Edit in YAML**. Home Assistant gives an integration no way to open its editor with content, so the snippet goes through the clipboard, and nothing runs before the automation is saved.

A refused call says why: an unknown or ambiguous figure, a figure that is no creative one, a Tune or a creative album lying on it, a text without a voice, a link without the Media Fetcher app, media that cannot be read, a setting the box does not have.

### WebSocket commands

For administrators only; the page uses them. Their answers serve the page and are not part of this interface. The dashboard card uses none of them: it reads entities.

| Command | Parameters |
|---|---|
| `storybox_plus/overview` | none; boxes with their live state, the version, and per account the Piper entity that speaks while none is chosen (`speech_auto`) and the user's `lists` (`id`, `name`, `icon`, `tonies`: the IDs of the account's figures in it) |
| `storybox_plus/lists/create` | `name` (at most 24 characters), optional `icon` (`mdi:…`), `tonie_id` (a figure or `tune:<id>`, put into it at once; the list goes to that figure's account) or `entry_id` (else the only account loaded); answers with `list_id` and the account's `lists` |
| `storybox_plus/lists/update` | `list_id`, `name`, optional `icon` (none or null: no icon); answers with the account's `lists` |
| `storybox_plus/lists/delete` | `list_id`; the figures stay as they are; answers with the account's `lists` |
| `storybox_plus/lists/assign` | `list_id`, `tonie_id` (a figure or `tune:<id>` of the list's account), `member` (true: into the list, false: out of it); answers with the account's `lists` |
| `storybox_plus/library` | none; households and figures with chapters and favourites, for bought ones `genre` (`key`, `title`) and `min_age`; among them the bought Tunes as figures of the kind `tune` (ID `tune:<id>`, what their stars, lists and listening are kept under, with `tune_id`, `remaining`, `assigned` (the figures it lies on) and `suitable` (those it fits)); `choices` (the genres, ages and languages the bought figures and Tunes carry, with how many each, as `storybox_plus.suggest_figure` answers them), `tunes` (the bought Tunes: `id`, `title`, `series`, `seconds`, `remaining`, `assigned`, `suitable`, `key`), the library (`collection`: `id`, `title`, `original` (the name it came with), `size`, `added`, `by` (who uploaded it from another device), `media_id`), the creative albums (`albums`: `id`, `entry_id`, `key` (`album:<id>`, under which they also stand among the figures, of the kind `album`), `name`, `image_url`, `items` (library IDs in order), `missing` (those the library no longer has), `genre` (`key`, `title`), `min_age`, `language`, `placed` (per figure: `current`, `outdated` or `changed`)), whether links can be fetched and whether a voice can speak |
| `storybox_plus/analytics` | `days` (or none for all), `limit` |
| `storybox_plus/chapters/arrange` | `tonie_id`, `chapters` (IDs in the new order; the rest is removed), optional `titles` (chapter ID → new name) |
| `storybox_plus/chapters/add_text` | `tonie_id`, `text` (up to 5000 characters), optional `title` (else the first words); the account's voice speaks it |
| `storybox_plus/chapters/add` | `tonie_id`, `file_id` (from `/api/file_upload`), optional `title` |
| `storybox_plus/chapters/add_link` | `tonie_id`, `url`; a subscription that reports the stages |
| `storybox_plus/chapters/add_from_collection` | `tonie_id`, `item_id` (an entry of the library's `collection`); appends it as a chapter named after its title, the file stays and is remembered for **Upload again** |
| `storybox_plus/chapters/upload_again` | `tonie_id`; uploads the chapters the cloud has not finished converting for 30 minutes again from the library, each in its place (chapters of a creative album and those added from the library); refused with `nothing_stuck` when there are none. In the figures of `storybox_plus/library`, such a chapter carries `stuck` (true: it can be uploaded again), an album `stuck_on` (the creative figures holding it with such chapters) |
| `storybox_plus/collection/add` | `file_id` (from `/api/file_upload`), optional `title` (else the file name); answers with the library |
| `storybox_plus/collection/rename` | `item_id`, `title`; changes the title only, answers with the library |
| `storybox_plus/collection/remove` | `item_id`; deletes the entry and its file, answers with the library |
| `storybox_plus/collection/export` | `item_id`, `format` (`mp3`, `m4a`, `opus`, `flac`, `wav`); converts the file with Home Assistant's ffmpeg and answers with `url` (a signed address, valid for 10 minutes) and `name`; refused with `unknown_item`, `no_ffmpeg`, `no_space` or `convert_failed` |
| `storybox_plus/upload/allowed` | none; for every signed-in user: `allowed`, whether uploading from other devices is open at all. The upload card asks it and says it is switched off while it is not |
| `storybox_plus/collection/access` | `access` (`off`, `users` or `local`); who may upload from other devices, see [Uploading from other devices](features.md#uploading-from-other-devices) |
| `storybox_plus/fetcher/set` | `url` (`http://<host>[:<port>]`, or none to forget it and the token), `token` (left out: the set one stays; empty: it goes); where the Media Fetcher app answers without the Supervisor, refused with it. The overview names it as `fetcher_setting` (`url`, `token` set or not; none with the Supervisor) |
| `storybox_plus/favourites/set` | `tonie_id` (a figure or `tune:<id>`), optional `chapters` (positions from 0; without them the stars stay and only the mode changes), `mode` (`first`, `random`, `only`, `bedtime`, `off`, or null for the account's mode) |
| `storybox_plus/refresh` | none; reads every account from the cloud now, not at the next poll: figures, discs and Tunes; the page then reads the library and the overview anew |
| `storybox_plus/favourites/figure` | `tonie_id` (a figure or `tune:<id>`), `favourite` (true: the whole figure is a favourite); answers with `favourite_figure` |
| `storybox_plus/favourites/star` | `tonie_id` (a figure or `tune:<id>`; a figure with a Tune on it stars the Tune), `chapter` (position from 0), optional `favourite` (none: the star changes sides); answers with `content_id` (what was starred) and its `favourites` |
| `storybox_plus/box/favourites` | `box_id` (a Toniebox 2 with a figure on it), `suspended` (true: every chapter plays until the figure is taken off); answers with the box |
| `storybox_plus/figure/refresh` | `tonie_id` |
| `storybox_plus/figure/update` | `tonie_id` (a creative figure) and `name` and/or `live` |
| `storybox_plus/figure/shuffle_on_swap` | `tonie_id` (a creative figure), `enabled` |
| `storybox_plus/household/rename` | `household_id`, `name`; answers with the entry's title |
| `storybox_plus/album/create` | `entry_id`, `name` (at most 60 characters); answers with `album` as the library lists it |
| `storybox_plus/album/update` | `album_id` and any of `name`, `items` (library IDs in order), `genre` (`key`, optional `title`, or null), `min_age` (0 to 18, or null), `language` (or null); answers with `album`. Figures it lies on are left as they are |
| `storybox_plus/album/image` | `album_id`, `file_id` (an uploaded picture, PNG, JPEG or WebP up to 5 MB, or null to remove it); answers with `album` |
| `storybox_plus/album/remove` | `album_id`; figures it lies on keep their chapters as a plain creative figure |
| `storybox_plus/figure/album` | `tonie_id` (a creative figure), `album_id` (lay on or bring up to date; null: take it off and empty the figure), optional `forget` (true with null: only drop the album from a figure whose chapters were changed elsewhere, its chapters stay); a subscription telling its progress (`stage`), ending with `done` and the figure, or `error` with `code` and `message` |
| `storybox_plus/figure/tune` | `tonie_id`, `tune_id` (from the library's `tunes`, or null to take the Tune off); answers with the Tunes and the figure |
| `storybox_plus/box/command` | `box_id` (a Toniebox 2), `command` (`play`, `pause`, `next`, `previous`, `chapter` with `value` as its index from 0 and optionally `tonie_id`, the figure it is meant for, `volume` with `value` 0 to 12, `sleep` with `value` in minutes, `sleep_clear`) |
| `storybox_plus/box/keep_awake` | `box_id` (a Toniebox 2), `on`; switches the player's button [keep awake](features.md#keep-awake) |
| `storybox_plus/box/repeat` | `box_id` (a Toniebox 2 with a figure on it), `mode` (`all`, `one` or null for off); answers with the box |
| `storybox_plus/figure/redeem_token` | `tonie_id` (a creative figure), `token`; answers with the figure |
| `storybox_plus/figure/lock` | `tonie_id` (a bought figure or disc), `locked` |
| `storybox_plus/cloud/check` | `entry_id`; reads everything the integration reads and answers with what differs from the fields it relies on (per request `ok`, `changed`, `failed`, `empty`, `unseen`) |
| `storybox_plus/preferences/set` | `entry_id` and any of `analytics`, `auto_lock`, `mark_read`, `analytics_days` (365, 730, 1825 or 0 for always), `speech_engine` (a `tts` entity; null: Piper), `voice` with `voice_language` (null: the engine's default), `fetch_max_mb` (10–2000), `favourites_mode` (`first`, `random`, `only`, `bedtime`, `off`); switching `analytics` sets the account up anew |
| `storybox_plus/log` | optional `limit`; the log level, the days kept, until when the live channel is recorded (`capture_until`, null while it is not) and the latest lines, newest first (without a limit, all lines kept) |
| `storybox_plus/log/set` | any of `level` (`debug`, `info`, `warning`, `error`), `days` (0–90), `capture_hours` (records the live channel for that many hours from now, at most 168; 0 ends it) |
| `storybox_plus/figure/volume` | `tonie_id` (a figure or `tune:<id>`), `level` (1 to 12, or null for the box's own volume) |
| `storybox_plus/figure/listening` | `tonie_id` (a figure or `tune:<id>`); answers with `enabled`, `since`, `totals` (`today`, `7`, `30`, `365`, `all` in seconds), `placed` (`7`, `30`, `all`), `days` (the last 30 with their seconds), `boxes`, `chapters`, `first` and `last` (a time, or a day where no time was noted; `exact` says which), `playing`, `rank_30` and `ranked_30` |
| `storybox_plus/figure/limits` | `tonie_id` (a figure or `tune:<id>`) and any of `blocked`, `limit_minutes` (1 up to the whole span, or null for no limit) with `limit_period` (`day`, `week`: 7 days); answers with `blocked` and `limit` (`minutes`, `period`, `listened` in seconds) |
| `storybox_plus/bedtime/save` | `box_id`, optional `schedule_id` (none: a new bedtime, which needs `sleep_time`, `wakeup_time`, `days`), `name`, `sleep_time` and `wakeup_time` (`HH:MM`), `days` (`monday` … `sunday`), `enabled`, `alarm_enabled`, `alarm_tone` (`alarmLoop1.opus` … `alarmLoop5.opus`), `alarm_volume` (0 to 100), `alarm_morning_light`; answers with the box |
| `storybox_plus/bedtime/delete` | `box_id`, `schedule_id`; answers with the box |
| `storybox_plus/alarm/set` | `box_id`, either `at` (`YYYY-MM-DD HH:MM`, the box's own time) or `in_minutes` (5 to 1092, counted from now, rounded up to a whole minute), optional `tone` (`alarmLoop1.opus` … `alarmLoop5.opus`), `volume` (0 to 100) and `morning_light` (left out: as the box's last wake-up light); sets the wake-up light, a time less than 5 minutes ahead is refused (`alarm_too_soon`); answers with the box |
| `storybox_plus/alarm/clear` | `box_id`; clears the wake-up light; answers with the box |
| `storybox_plus/night/set` | `box_id`, `enabled`, `start` and `end` (`HH:MM`, not the same), `night` and `day` (0 to 100); a Toniebox 2 only; answers with the box |
| `storybox_plus/box/settings` | `box_id` and any of `name`, `max_volume`, `max_headphone_volume` (1 to 100; a Toniebox 1 only 25, 50, 75, 100), `lightring_brightness`, `bedtime_lightring_brightness` (0 to 100), `bedtime_max_volume`, `bedtime_max_headphone_volume` (1 to 100), `skipping_enabled`, `skipping_direction` and `tap_direction` (`left`, `right`), `scrubbing_enabled`, `accelerometer_enabled`, `led_level` (`on`, `dimmed`, `off`), `age_mode`, `language`; a setting the box does not have is refused; answers with the box; for a Toniebox 1 also `presence_entity` (a `device_tracker` or `binary_sensor` entity, or null) and `presence_lag` (minutes, 0 to 120), both kept in Home Assistant only; for a Toniebox 2 also `limit_minutes` (or null) with `limit_period` (`day`, `week`), its [listening limit](features.md#blocking-figures-and-listening-limits), kept in Home Assistant only |

### Events

`storybox_plus_collection_added`: a file came into the library from another device (the upload card, the upload page or `/api/storybox_plus/upload`), with `id`, `title` and `by`.

### Stores

`.storage/storybox_plus.collection` (the entries of the library: ID, ending, title, the name each came with, size, when and from whom). `.storage/storybox_plus.upload` (who may upload into the library from other devices; one for the integration). `.storage/storybox_plus.fetcher` (the address and token of the Media Fetcher app without the Supervisor; one for the integration). `.storage/storybox_plus.<entry>.analytics` (daily sums per figure and box, per chapter, per hour), `.battery` (charges), `.chapters` (chapters learned from the boxes), `.favourites` (the stars and own mode per figure and Tune, the favourite Tonies and Tunes, and what each box plays of its figure), `.night` (night modes with the phase set last), `.volumes` (levels per figure and the levels to restore per box), `.notices` (the cloud's notifications passed on), `.settings` (the preferences, the figures looked at for locking, and per box the wake-up light and how the last one rang), `.lists` (the user's lists: ID, name, icon and the IDs of their figures and Tunes), `.limits` (the blocked figures and the listening limits per figure and per Toniebox 2), `.conversions` (when each chapter began converting, whether it was told as stuck, and where its file can be had again), `.albums` (the creative albums with their files, details and picture, and per figure which album lies on it with the chapters it put there) and `.shuffle` (the figures shuffled on swap and the last figure per box), version 1 each. Deleting the entry deletes them. The library's, the upload's and the fetcher's store stay when the last account goes, until **Delete the library and the settings** in the repair that follows. For all accounts together, `.storage/storybox_plus.log` keeps the log's level, its retention and until when the live channel is recorded; the lines lie in `.storage/storybox_plus_log/`, one file per day. Both go with the last account.
