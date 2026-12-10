"""Constants for Storybox Plus."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "storybox_plus"
MANUFACTURER = "tonies"

# Config entry data: only the refresh token and the account's UUID, never the password
CONF_REFRESH_TOKEN = "refresh_token"
CONF_USER_ID = "user_id"

# The REST API is read every 5 minutes: it tells about new figures, chapters,
# names and the classic box; the live state of the Toniebox 2 comes by push.
UPDATE_INTERVAL = timedelta(minutes=5)
RETRY_INTERVAL = timedelta(minutes=1)
# A box missing from this many polls in a row (an hour) has left the account;
# one answer without it may be a hiccup of the cloud
STALE_AFTER_POLLS = 12
UNAVAILABLE_AFTER_FAILURES = 3
# A classic box tells the cloud nothing but when it was last there
CLASSIC_ONLINE_WINDOW = timedelta(minutes=30)

# The pictures of the boxes and the cloud's version are read this often
CLOUD_INFO_INTERVAL = timedelta(hours=1)
# The release of the cloud's backend this version was tested with. The cloud names
# its version as release and commit ("v2026.11.27/0499a8a21"); only the release is
# compared, and the settings tab says so when the cloud runs another one
TESTED_BACKEND_RELEASE = "v2026.11.27"

STORAGE_VERSION = 1
ANALYTICS_KEEP_DAYS = 730

# Event entity
EVENT_FIGURE_PLACED = "placed"
EVENT_FIGURE_REMOVED = "removed"
ATTR_TONIE_ID = "tonie_id"
ATTR_LISTS = "lists"
ATTR_FAVOURITE_TONIE = "favourite_tonie"
# The Tune that lies on the figure: its name and its key (TUNE_PREFIX and its ID)
ATTR_TUNE = "tune"
ATTR_TUNE_ID = "tune_id"
# What a Tune counts as where figures are meant: its stars and favourites are kept under it
TUNE_PREFIX = "tune:"
# The creative album that lies on the figure: its name and its key (ALBUM_PREFIX and its ID)
ATTR_ALBUM = "album"
ATTR_ALBUM_ID = "album_id"
# What a creative album counts as where figures are meant, as a Tune does
ALBUM_PREFIX = "album:"
# The keys of what plays like a bought figure of its own: a Tune, a creative album
OWN_KEYS = (TUNE_PREFIX, ALBUM_PREFIX)
ATTR_TONIE = "tonie"
EVENT_NOTICE = "notification"
ATTR_KIND = "kind"
ATTR_TEXT = "text"
ATTR_TIME = "time"
ATTR_REASON = "reason"
EVENT_CONVERTED = "converted"
EVENT_NEARLY_FULL = "nearly_full"
EVENT_CONVERSION_STUCK = "conversion_stuck"
ATTR_CHAPTERS = "chapters"
ATTR_MINUTES_LEFT = "minutes_left"
ATTR_CHAPTERS_LEFT = "chapters_left"
ATTR_FAILED = "failed"
ATTR_UPLOAD_AGAIN = "upload_again"
# A creative figure with less room than this is nearly full
NEARLY_FULL_SECONDS = 600

# Actions of the media player
SERVICE_SET_SLEEP_TIMER = "set_sleep_timer"
SERVICE_CLEAR_SLEEP_TIMER = "clear_sleep_timer"
ATTR_MINUTES = "minutes"
SERVICE_SET_FAVOURITE = "set_favourite"
SERVICE_PLAY_FAVOURITE = "play_favourite"
ATTR_CHAPTER = "chapter"
ATTR_FAVOURITE = "favourite"
SERVICE_SET_WAKE_UP_LIGHT = "set_wake_up_light"
SERVICE_CLEAR_WAKE_UP_LIGHT = "clear_wake_up_light"
ATTR_DATETIME = "datetime"
ATTR_TONE = "tone"
ATTR_VOLUME = "volume"
ATTR_MORNING_LIGHT = "morning_light"
SERVICE_SET_KEEP_AWAKE = "set_keep_awake"
ATTR_ENABLED = "enabled"

# The page
FRONTEND_URL_BASE = "/storybox_plus"
PANEL_FILENAME = "storybox-plus-panel.js"
PANEL_ELEMENT = "storybox-plus-panel"
PANEL_URL_PATH = "storybox-plus"
PANEL_TITLE = "Storybox Plus"
PANEL_ICON = "mdi:teddy-bear"
# Written by scripts/deploy.sh: the commit a test deployment comes from
BUILD_FILE = "BUILD"
# The largest audio file taken from a media source or an upload; the cloud takes 90 minutes at most
MEDIA_MAX_BYTES = 200 * 1024 * 1024

# The audio the cloud converts, as my.tonies.com lists it, with the content type of
# an upload by its file ending; the platform's own table differs between systems
# (.m4a alone has three spellings)
AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".m4b": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aif": "audio/x-aiff",
    ".aiff": "audio/x-aiff",
    ".wma": "audio/x-ms-wma",
}
