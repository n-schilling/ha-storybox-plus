// Storybox Plus panel: the page in the sidebar where administrators see their
// boxes with the live state, the figures of the household with their chapters,
// the listening statistics and the setup. Four areas (Boxes, Figures,
// Listening, Setup), each with its pages as tabs below the header, in Home
// Assistant's own frame for pages with tabs (hass-tabs-subpage): the areas in
// the header, at the bottom on a phone. A box or a figure opens as a subpage
// with a back arrow and its views as tabs. Explanations sit behind an (i) with
// Home Assistant's tooltip; errors read one line by their kind; numbers follow
// the number format of the user's profile. Everything comes from the
// integration over the WebSocket API; the version shows at the bottom of the
// setup overview.
// The boxes are asked again this often while their area is open (ms)
const REFRESH = 10000;
// A chart with more days than this groups them by week
const WEEKS_FROM = 120;

// What the page shares with the dashboard card; the version of this script keeps both in step
const {
  MDI, esc, icon, iconButton, fill, playName, time, safeUrl, pad, hm, mmss, hours, cap, dayKey, parseDay, WEEKDAYS, clock, STYLE, BoxView,
  fieldNumber, numOrNull, timeOptions, TONES, VOLUME_LEVELS, AUDIO_TYPES,
} = await import(new URL(`./storybox-plus-common.js${new URL(import.meta.url).search}`, import.meta.url).href);

if (!customElements.get("storybox-plus-panel")) {
  const PANEL_PATH = "/storybox-plus";
  // Home Assistant's own page of the integration, behind the cog in the header
  const INTEGRATION_PATH = "/config/integrations/integration/storybox_plus";
  // How often a creative figure is read again while the cloud converts its chapters (ms)
  const CONVERT_REFRESH = 15000;

  // The four areas and their pages: area, icon, text, pages (page, text)
  const AREAS = [
    ["boxes", "boxes", "tabBoxes", [["overview", "pgBoxes"]]],
    ["figures", "figuresArea", "tabFigures", [["list", "pgFigures"], ["favourites", "pgFavourites"], ["lists", "pgLists"], ["collection", "pgCollection"]]],
    ["listening", "listening", "tabListening", [["summary", "pgSummary"], ["times", "pgTimes"]]],
    ["setup", "setup", "tabSetup", [["overview", "pgSetup"], ["household", "pgHousehold"], ["preferences", "pgPreferences"], ["log", "pgLog"]]],
  ];
  // The addresses of before the areas (#tab), as bookmarks still have them
  const OLD_HASH = { boxes: "boxes/overview", figures: "figures/list", listening: "listening/summary", preferences: "setup/preferences" };
  // The views of a box and of a figure: view, text
  const BOX_VIEWS = [["settings", "vSettings"], ["night", "vNight"], ["wakeup", "wakeUpLight"], ["bedtimes", "vBedtimes"], ["battery", "vBattery"], ["automations", "vAutomations"]];
  // Only a box times the chapters of a bought figure or a disc, the library names them only:
  // until the figure has stood on one, no chapter has a length. A few missing say nothing
  const untimed = (f) => f.kind !== "creative" && f.chapters.length > 0 &&
    !f.chapters.some((c) => c.seconds > 0);
  // The total length of a figure: the library knows it for most bought figures even while
  // their chapters are untimed; without it such a figure says no length rather than 0:00
  const total = (f) => (f.seconds > 0 || !untimed(f) ? hm(f.seconds) : "");
  // In this order on every kind: what it plays, how that changes, its settings, its listening, the snippets
  const FIG_VIEWS = [["chapters", "vChapters"], ["place", "vPlace"], ["album", "vAlbum"], ["tune", "vTune"], ["add", "vAdd"], ["settings", "vSettings"], ["listening", "tabListening"], ["automations", "vAutomations"]];
  const KINDS = ["all", "content", "creative", "disc", "tune", "album"];
  // The pictures a creative album takes
  const IMAGE_TYPES = "image/png,image/jpeg,image/webp";
  // The key of the library's uploads among those of the figures
  const COLLECTION = "@collection";
  // What Home Assistant converts a file of the library into (export.FORMATS of the integration)
  const EXPORT_FORMATS = [
    { value: "mp3", label: "MP3" },
    { value: "m4a", label: "M4A (AAC)" },
    { value: "opus", label: "Opus" },
    { value: "flac", label: "FLAC", lossless: true },
    { value: "wav", label: "WAV", lossless: true },
  ];
  // Home Assistant's editor for a new automation; a snippet is pasted there in YAML
  const AUTOMATION_NEW_PATH = "/config/automation/edit/new";
  // Period, days asked from the backend (null: since the setup)
  const RANGES = [["7", 7], ["30", 30], ["365", 365], ["all", null]];
  // The settings of a box by topic: group, settings
  const BOX_GROUPS = [
    ["grpGeneral", ["name", "max_volume", "max_headphone_volume", "language", "age_mode"]],
    ["grpLight", ["lightring_brightness", "led_level"]],
    ["grpBedtime", ["bedtime_lightring_brightness", "bedtime_max_volume", "bedtime_max_headphone_volume"]],
    ["grpControls", ["skipping_enabled", "skipping_direction", "scrubbing_enabled", "accelerometer_enabled", "tap_direction"]],
  ];
  // The settings of an account on the page Preferences
  const PREF_KEYS = ["analytics", "auto_lock", "mark_read"];
  // The most minutes a listening limit takes per span
  const LIMIT_MAX = { day: 24 * 60, week: 7 * 24 * 60 };
  // Where what the check of the cloud's interface found is reported
  const ISSUES_URL = "https://github.com/n-schilling/ha-storybox-plus/issues";
  // How the favourites of a figure play on a Toniebox 2
  const FAV_MODES = ["first", "random", "only", "bedtime", "off"];
  // How long listening sums are kept (days, 0: all) and the bounds of the file size from the app (MB)
  // The shortcuts of the wake-up light: minutes from now
  const QUICK_LIGHT = [15, 30];
  const ANALYTICS_DAYS = ["365", "730", "1825", "0"];
  const FETCH_MB = [10, 2000];
  // The choice of the engine's own default voice; a select shows an empty value as none
  const DEFAULT_VOICE = "default";
  // The integration's log levels, and how many of its latest lines the page shows
  const LOG_LEVELS = ["debug", "info", "warning", "error"];
  const LOG_LINES = 500;
  const LOG_MAX_DAYS = 90;
  // The longest name of a list, the most lists of an account (as the integration keeps them),
  // and how many list chips a figure's row shows before "+n" (one on a phone)
  const LIST_NAME_MAX = 24;
  const LISTS_MAX = 50;
  const LIST_CHIPS = 2;
  // The icons a list can get: seasons, feasts, occasions and topics of a children's collection
  const LIST_ICONS = ["mdi:pine-tree", "mdi:snowflake", "mdi:white-balance-sunny", "mdi:flower", "mdi:leaf", "mdi:umbrella",
    "mdi:egg-easter", "mdi:drama-masks", "mdi:pumpkin", "mdi:cake-variant", "mdi:gift", "mdi:party-popper",
    "mdi:heart", "mdi:star", "mdi:weather-night", "mdi:bed", "mdi:book-open-variant", "mdi:music",
    "mdi:school", "mdi:beach", "mdi:car", "mdi:airplane", "mdi:home", "mdi:account-multiple",
    "mdi:hand-heart", "mdi:paw", "mdi:castle", "mdi:rocket-launch", "mdi:soccer"];

  // In-app navigation like Home Assistant's own links, no page reload
  const navigate = (path, replace = false) => {
    if (replace) window.history.replaceState(null, "", path);
    else window.history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
  };

  const PAGE_STYLE = `
    hass-tabs-subpage { height: 100%; }
    .actions { display: flex; align-items: center; }
    .stamp { color: var(--secondary-text-color); font-size: var(--ha-font-size-m, 14px); white-space: nowrap;
      margin-inline-end: 4px; font-variant-numeric: tabular-nums; }
    @media (max-width: 600px) { .stamp { display: none; } }
    #refresh.spin { animation: spin 1s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }
    .subname { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .snippet { font-family: var(--ha-font-family-code, ui-monospace, monospace); font-size: 12px; line-height: 1.5;
      margin: 8px 0 0; padding: 8px 12px; overflow: auto; white-space: pre; border-radius: var(--ha-border-radius-md, 8px);
      background: var(--secondary-background-color); color: var(--primary-text-color); }
    .log { font-family: var(--ha-font-family-code, ui-monospace, monospace); font-size: 12px; line-height: 1.5;
      max-height: 70vh; overflow: auto; }
    .log-line { display: flex; gap: 8px; padding: 2px 0; border-bottom: 1px solid var(--divider-color); }
    .log-time, .log-level, .log-source { flex: none; color: var(--secondary-text-color); white-space: nowrap; }
    .log-level { width: 5.5em; }
    .log-msg { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .log-line.warning .log-level { color: var(--warning-color); }
    .log-line.error .log-level, .log-line.critical .log-level { color: var(--error-color); }
    @media (max-width: 600px) { .log-line { flex-wrap: wrap; } .log-msg { flex-basis: 100%; } }
    .page { display: flex; flex-direction: column; min-height: 100%; }
    .subtabs { flex: none; padding: 0 16px; }
    .sheet { width: 100%; max-width: 1040px; margin: 0 auto; padding: 16px 16px 88px; display: flex; flex-direction: column; gap: 16px; }
    .narrow .sheet { padding: 8px 8px 88px; gap: 8px; }
    .sheet > ha-card, .sheet > ha-alert, .grid > ha-card { margin: 0; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 16px; align-items: start; }
    .narrow .grid { grid-template-columns: 1fr; gap: 8px; }
    /* The title of a card as Home Assistant draws it, with room for the (i) at its end */
    .card-header { display: flex; align-items: center; gap: 4px; margin: 0; padding: 12px 8px 12px 16px; min-height: 48px;
      color: var(--ha-card-header-color, var(--primary-text-color)); font-size: var(--ha-card-header-font-size, var(--ha-font-size-2xl, 24px));
      font-weight: var(--ha-font-weight-normal, 400); line-height: var(--ha-line-height-condensed, 1.2); }
    .card-header ha-icon-button.help { margin-inline-start: auto; }
    .card-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; padding: 8px 16px 12px; border-top: 1px solid var(--divider-color); }
    ha-icon-button.help { --mdc-icon-button-size: 32px; --mdc-icon-size: 18px; --ha-icon-button-size: 32px; color: var(--secondary-text-color); flex: none; }
    ha-tooltip { --max-width: min(360px, 90vw); }
    .alertact { display: flex; align-items: center; gap: 4px; }
    .about { text-align: center; color: var(--secondary-text-color); font-size: var(--ha-font-size-s, 12px); padding: 8px 0 24px; }
    .loading { display: flex; justify-content: center; padding: 24px; }
    /* Settings rows as on Home Assistant's own settings pages */
    ha-settings-row { --settings-row-content-width: 100%; padding: 0 16px; }
    ha-settings-row + ha-settings-row:not([narrow]) { border-top: 1px solid var(--divider-color); }
    ha-settings-row .heading { display: inline-flex; align-items: center; gap: 2px; }
    ha-settings-row .haform { width: 240px; max-width: 100%; }
    ha-settings-row.num .haform { width: 160px; }
    ha-settings-row.bool .haform { width: auto; }
    ha-settings-row[narrow] .haform { width: 100%; }
    ha-settings-row .value { color: var(--secondary-text-color); margin-left: auto; text-align: right; }
    ha-card.rows .card-content { padding: 0 0 8px; }
    /* Rows of a list; a row that opens something reacts to the mouse and the keyboard */
    ha-card.list .card-content { padding: 0 0 8px; }
    .item { display: flex; align-items: center; gap: 12px; padding: 8px 16px; min-height: 56px; }
    .item + .item { border-top: 1px solid var(--divider-color); }
    .item[role=button] { cursor: pointer; outline: none; }
    .item[role=button]:hover, .item[role=button]:focus-visible { background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
    .item > ha-svg-icon.go { color: var(--secondary-text-color); }
    .item .text { display: flex; flex: 1; flex-direction: column; min-width: 0; }
    .item .main { flex: 1; min-width: 0; display: flex; align-items: center; gap: 12px; cursor: pointer; outline: none; border-radius: 8px; }
    .item .main:focus-visible { background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
    .badges { display: inline-flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 4px; flex: none; }
    .narrow .badges { max-width: 40%; }
    .lock { display: inline-flex; color: var(--secondary-text-color); }
    .lock ha-svg-icon { --mdc-icon-size: 18px; }
    .filters { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; }
    .filters .haform { flex: 1 1 260px; min-width: 0; }
    .filters.more { margin-top: 8px; }
    .filters.more .haform { flex: 1 1 180px; }
    .count { margin: 0 0 0 4px; }
    .bar-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 8px; }
    .form-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
    .form-row .haform { flex: 1 1 260px; min-width: 0; }
    .card-content .haform + .bar-row, .card-content ha-alert { margin-top: 8px; }
    .card-content ha-alert { display: block; }
    .card-content ha-alert.untimed { margin: 0 0 8px; }
    .chapters { list-style: none; margin: 0; padding: 0; }
    .chapters li { display: flex; align-items: center; gap: 10px; padding: 2px 0; min-height: 40px; line-height: 20px; }
    .chapters li + li { border-top: 1px solid var(--divider-color); }
    .chapters .no { flex: none; min-width: 24px; text-align: right; }
    .ch-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .ch-tools { display: inline-flex; flex: none; margin-right: -8px; }
    .chapters li.playable { cursor: pointer; }
    .chapters li.playable:hover, .chapters li.playable:focus-visible { background: var(--secondary-background-color); outline: none; }
    .fav-fig { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; }
    .tracks .tick { flex: none; color: var(--secondary-text-color); }
    .tracks .tick.on { color: var(--primary-color); }
    .lists-dlg { display: flex; flex-direction: column; gap: 16px; padding: 4px 0 8px; }
    .lists-dlg .tracks { margin: 0; padding: 0; }
    .lists-dlg .tracks li { min-height: 48px; padding: 6px 12px; }
    .lists-dlg .tracks li + li { border-top: 1px solid var(--divider-color); border-radius: 0; }
    .lists-dlg .tracks li:hover, .lists-dlg .tracks li:focus-visible { border-radius: 12px; }
    .lists-dlg .dlg-actions { border-top: 1px solid var(--divider-color); padding-top: 12px; }
    .list-new-dlg { display: flex; flex-direction: column; gap: 8px; padding: 4px 0 8px; }
    .list-new-dlg .name-row { display: flex; align-items: flex-start; gap: 12px; }
    .list-new-dlg .name { flex: 1 1 auto; min-width: 0; }
    .list-new-dlg .name ha-form, .list-new-dlg .account ha-form { display: block; }
    .list-new-dlg .icon-panel:not([hidden]) { display: grid; grid-template-columns: repeat(auto-fill, minmax(44px, 1fr)); gap: 4px;
      padding: 8px; border-radius: 12px; background: var(--secondary-background-color); }
    .list-new-dlg .icon-panel [role=button] { height: 44px; display: inline-flex; align-items: center; justify-content: center; padding: 0; cursor: pointer;
      border: none; border-radius: 8px; background: none; color: var(--primary-text-color); --mdc-icon-size: 24px; }
    .list-new-dlg .icon-panel [role=button]:hover, .list-new-dlg .icon-panel [role=button]:focus-visible { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); outline: none; }
    .list-new-dlg .icon-panel [role=button][aria-pressed=true] { background: color-mix(in srgb, var(--primary-color) 18%, transparent); color: var(--primary-color); }
    .list-new-dlg .account:empty { display: none; }
    .icon-pick { flex: none; box-sizing: border-box; width: 56px; height: 56px; display: inline-flex; align-items: center; justify-content: center; padding: 0;
      border: none; border-bottom: 1px solid var(--secondary-text-color); border-radius: 4px 4px 0 0; cursor: pointer;
      background: var(--mdc-text-field-fill-color, var(--secondary-background-color)); color: var(--secondary-text-color); --mdc-icon-size: 26px; }
    .icon-pick.set { color: var(--primary-color); }
    .icon-pick[aria-expanded=true] { border-bottom: 2px solid var(--primary-color); }
    .icon-pick:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .list-new-dlg .err:empty { display: none; }
    .card-actions .list-used { margin-inline-end: auto; align-self: center; }
    .list-new-dlg .btns { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
    ha-icon-button.lists-open, ha-icon-button.fig-fav { flex: none; color: var(--secondary-text-color); }
    ha-icon-button.fig-fav.on { color: var(--state-active-color, var(--amber-color, #ffc107)); }
    .fav-choices { display: flex; flex-direction: column; gap: 8px; padding: 4px 0 8px; }
    .fav-choice { display: flex; align-items: center; gap: 16px; min-height: 56px; padding: 8px 16px; border-radius: 12px; cursor: pointer; outline: none;
      border: 1px solid var(--divider-color); --mdc-icon-size: 28px; }
    .fav-choice:hover, .fav-choice:focus-visible { background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
    .fav-choice ha-svg-icon { flex: none; color: var(--secondary-text-color); }
    .fav-choice.on { border-color: color-mix(in srgb, #ffc107 60%, transparent); background: color-mix(in srgb, #ffc107 10%, transparent); }
    .fav-choice.on ha-svg-icon { color: #ffc107; }
    .fav-choice[disabled] { opacity: 0.5; pointer-events: none; }
    .fav-choice .text { display: flex; flex-direction: column; min-width: 0; }
    .list-export { display: flex; justify-content: flex-end; }
    .tune-left { padding: 0 16px 4px; }
    ha-icon-button.lists-open.on { color: var(--primary-color); }
    .top.fav-share { margin-top: 12px; }
    .top ha-icon-button { flex: none; margin: -4px -8px -4px 0; }
    ha-icon-button.danger:hover { color: var(--error-color); }
    /* The address other devices upload to: its own line, breakable on a phone */
    .upload-link { display: block; margin-top: 8px; overflow-wrap: anywhere; color: var(--primary-color); font-family: var(--ha-font-family-code, monospace); font-size: var(--ha-font-size-s, 13px); }
    .head-fig { display: flex; align-items: center; gap: 16px; }
    .head-fig .pic { width: 72px; height: 72px; }
    .head-fig .facts-line { color: var(--secondary-text-color); }
    .member-avatar { flex: none; width: 32px; height: 32px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
      font-weight: var(--ha-font-weight-medium, 500); background: color-mix(in srgb, var(--primary-color) 16%, transparent); color: var(--primary-color); }
    .step { flex: none; width: 32px; height: 32px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
      background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); color: var(--secondary-text-color); }
    .step.done { background: color-mix(in srgb, var(--success-color) 18%, transparent); color: var(--success-color); }
    .alarm-mark { display: inline-flex; vertical-align: middle; color: var(--secondary-text-color); }
    .alarm-mark ha-svg-icon { --mdc-icon-size: 16px; }
    .sched-form { padding: 8px 16px 12px; }
    .sched-form .haform { display: block; margin-bottom: 8px; }
    .batt-big { display: flex; align-items: center; gap: 8px; font-size: var(--ha-font-size-2xl, 24px); margin: 0 0 6px; }
    .batt-big .batt { transform: scale(1.4); margin: 0 4px; }
    table { border-collapse: collapse; width: 100%; }
    table.cycles th, table.cycles td { padding: 4px 10px 4px 0; text-align: left; white-space: nowrap; font-variant-numeric: tabular-nums; }
    table.cycles th { font-weight: var(--ha-font-weight-normal, 400); font-size: var(--ha-font-size-xs, 12px); color: var(--secondary-text-color); }
    table.cycles th:last-child, table.cycles td:last-child { width: 100%; padding-right: 0; }
    table.cycles tbody tr + tr td { border-top: 1px solid var(--divider-color); }
    .scroll { overflow-x: auto; }
    .pf { display: flex; align-items: center; gap: 8px; }
    .pf .bar { flex: 1 1 32px; height: 5px; }
    .pf span { min-width: 44px; text-align: right; color: var(--secondary-text-color); }
    ha-control-select.range { max-width: 520px; --control-select-thickness: 40px; }
    .total { display: flex; align-items: baseline; gap: 6px; }
    .total .big { font-size: 44px; line-height: 52px; font-weight: 300; font-variant-numeric: tabular-nums; }
    .total .unit { font-size: var(--ha-font-size-l, 18px); color: var(--secondary-text-color); }
    .compare { margin-top: 8px; }
    .top { list-style: none; margin: 0; padding: 0; }
    .top li { display: flex; align-items: center; gap: 12px; padding: 6px 0; }
    .top li + li { border-top: 1px solid var(--divider-color); }
    .rank { flex: none; width: 20px; text-align: right; }
    .top .bar { margin-top: 6px; height: 5px; }
    .top .len { min-width: 44px; text-align: right; }
    table.kv th { text-align: left; font-weight: var(--ha-font-weight-normal, 400); padding: 8px 16px 8px 0; }
    table.kv td { padding: 8px 0; text-align: right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
    table.kv tr + tr th, table.kv tr + tr td { border-top: 1px solid var(--divider-color); }
    .fl-bar { display: inline-block; width: 80px; height: 6px; margin-right: 12px; vertical-align: middle; border-radius: 3px;
      background: color-mix(in srgb, var(--primary-color) 14%, transparent); overflow: hidden; }
    .fl-bar > span { display: block; height: 100%; background: var(--primary-color); }
    .chart { width: 100%; height: auto; display: block; }
    .chart .grid { stroke: var(--divider-color); stroke-width: 1; vector-effect: non-scaling-stroke; }
    .chart text { fill: var(--secondary-text-color); font-size: 12px; }
    .chart .fill { fill: var(--primary-color); pointer-events: none; }
    .chart .hit { fill: transparent; }
    .chart .hit:hover { fill: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
    .heat-boxes { margin-bottom: 12px; }
    .heatmap { display: grid; grid-template-columns: auto repeat(24, minmax(0, 1fr)); gap: 2px; align-items: center; }
    .hm-day { font-size: var(--ha-font-size-xs, 12px); color: var(--secondary-text-color); padding-right: 6px; }
    .hm-cell { aspect-ratio: 1; border-radius: 2px; min-height: 8px;
      background: color-mix(in srgb, var(--primary-color) calc(var(--a) * 100%), color-mix(in srgb, var(--primary-text-color) 6%, transparent)); }
    .hm-hour { font-size: var(--ha-font-size-xs, 11px); color: var(--secondary-text-color); }
    .len, .no, .rank { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  `;

  class StoryboxPlusPanel extends BoxView(HTMLElement) {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._area = "boxes";
      this._page = "overview";
      // The box or figure open as a subpage, and its view
      this._key = null;
      this._view = null;
      this._overview = null;
      this._library = null;
      // Creative albums: changes typed but not saved, by album ({ name, items, genre, age,
      // language }); files picked to add, by album; the album picked per creative figure; a
      // question asked before laying on, taking off or deleting ({ kind, tonie, album }); the
      // name of a new album while its form is open; the album whose picture is uploaded
      this._albumDraft = {};
      this._albumAdd = {};
      this._albumPick = {};
      this._albumAsk = null;
      this._albumNew = null;
      this._albumBusy = false;
      this._imageTarget = null;
      this._stats = {};
      // Errors of the data the page shows, by the key of _fetch: { text, detail }
      this._errors = {};
      // When each kind of data last came from the integration, for the stamp in the header
      this._stamps = {};
      this._loading = new Set();
      this._query = "";
      this._kind = "all";
      // The list's filters by what the cloud names per bought figure; empty: any
      this._fGenres = [];
      this._fAge = null;
      this._fLanguages = [];
      // The list the figures are filtered by (its ID); null: any
      this._fList = null;
      // The favourites the figures are filtered by: "tonies", "chapters", "both"; null: any
      this._fFav = null;
      // The figure whose lists are open in the dialog; a list being made, changed or deleted
      // on the page Lists: { edit (ID, "new"), name, icon, entry, del, busy }
      this._listsFor = null;
      // The overlay of a list being made or changed: { id (null: new), name, icon, entry, tonie
      // (made from a figure's lists: it goes in at once) }; null while closed. A list to delete
      this._listEdit = null;
      this._listDel = null;
      this._listBusy = false;
      this._listError = null;
      this._range = "30";
      this._heatBox = "";
      this._frameKey = null;
      this._sheetHtml = null;
      // Settings typed but not saved: scope ("box:<id>", "night:<id>", "fig:<id>",
      // "home:<id>", "pref:<entry>") -> { setting: value }; one save button for them
      this._drafts = {};
      this._saving = false;
      // An error of the last action, shown above the page: { text, detail }
      this._note = null;
      // A line that says what an action did: { kind, text }
      this._done = null;
      // The chapters of one creative figure being rearranged: { id, chapters, saving, renaming, clearStep }
      this._edit = null;
      // Uploads per creative figure: { total, done, name, error, link, stage, pct }
      this._uploads = {};
      // The forms to add from a link and from a text, per figure
      this._link = {};
      this._speak = {};
      // Content from a code: { tonie, token, busy }
      this._code = { tonie: null, token: "", busy: false };
      this._tunePick = {};
      // The library: a file being renamed or deleted { renaming, title, del, busy }; files picked per figure
      this._coll = {};
      this._collPick = {};
      // The bedtime being edited: { box, id (null: new), data, saving, confirm }
      this._sched = null;
      // The wake-up light being set: { box, data, saving, existing }
      this._light = null;
      this._uploadTarget = null;
      // The forms on the sheet: id -> { schema, data, onChange, aria }, drawn as ha-form
      this._forms = {};
      // The (i) of the page drawn: a fresh id each
      this._hid = 0;
      this._bindOnce();
      this._upgrade(["hass", "narrow", "route", "panel"]);
    }

    set hass(hass) {
      const first = !this._hass;
      const lang = this._hass?.language;
      this._hass = hass;
      if (first) {
        this._ensure(true);
        this._syncTimers();
      }
      if (first || hass.language !== lang) this._render();
      // The frame and the forms need the new hass
      for (const el of this.shadowRoot.querySelectorAll("hass-tabs-subpage, ha-form")) el.hass = hass;
    }

    set narrow(narrow) {
      if (this._narrow === narrow) return;
      this._narrow = narrow;
      this._render();
    }

    // The address: /<area>/<page>, a box or figure ?key=…, its view &view=…; an old
    // address (#tab) goes to its new place, an area alone to its first page, nothing
    // to the boxes (to the setup while no account is loaded)
    set route(route) {
      const parts = (route?.path || "").split("/").filter(Boolean);
      const { pathname, search, hash } = window.location;
      const old = OLD_HASH[(hash || "").slice(1)];
      if (!parts.length && old) {
        navigate(`${PANEL_PATH}/${old}`, true);
        return;
      }
      const area = AREAS.find((a) => a[0] === parts[0]);
      if (!area) {
        this._defaulted = true;
        navigate(`${PANEL_PATH}/boxes/overview`, true);
        return;
      }
      if (!area[3].some(([p]) => p === parts[1])) {
        navigate(`${PANEL_PATH}/${area[0]}/${area[3][0][0]}${search}`, true);
        return;
      }
      // The same address again (Home Assistant after the query was read): nothing to do
      if (pathname + search === this._href && this._area === area[0] && this._page === parts[1]) return;
      this._href = pathname + search;
      this._route = { prefix: PANEL_PATH, path: `/${area[0]}/${parts[1]}` };
      const query = new URLSearchParams(search);
      this._setPage(area[0], parts[1], query.get("key"), query.get("view"));
    }

    set panel(panel) {
      this._panelInfo = panel;
      // Outside Home Assistant (Storybox Plus standalone) the page's host signs out at this
      // address; the header then offers that in place of the integration's page
      const logout = panel?.config?.logout_url;
      const url = typeof logout === "string" && logout.startsWith("/") && !logout.startsWith("//") ? logout : null;
      // Outside Home Assistant there are no automations and no entities of other integrations:
      // the views of ready-made automations and a Toniebox 1's presence entity are left out
      const standalone = panel?.config?.standalone === true;
      if (url === this._logoutUrl && standalone === !!this._standalone) return;
      this._logoutUrl = url;
      this._standalone = standalone;
      // The header is drawn already once hass came first
      if (this._hass) this._render();
    }

    connectedCallback() {
      // Home Assistant passes a new route only when the path changes: an address that
      // changes only its query (another box, &view=night) is read here
      this._onLocation = () => {
        const { pathname, search } = window.location;
        if (!pathname.startsWith(`${PANEL_PATH}/`) || pathname + search === this._href) return;
        this.route = { prefix: PANEL_PATH, path: pathname.slice(PANEL_PATH.length) };
      };
      this._onVisible = () => {
        this._syncTimers();
        if (document.visibilityState === "visible") this._ensure(true);
      };
      window.addEventListener("location-changed", this._onLocation);
      window.addEventListener("popstate", this._onLocation);
      document.addEventListener("visibilitychange", this._onVisible);
      this._syncTimers();
      if (this._hass) this._ensure();
    }

    disconnectedCallback() {
      window.removeEventListener("location-changed", this._onLocation);
      window.removeEventListener("popstate", this._onLocation);
      document.removeEventListener("visibilitychange", this._onVisible);
      this._syncTimers();
    }

    // Changing the page: from a tab, a row, the address
    _setPage(area, page, key, view) {
      const fresh = area !== this._area;
      const changed = fresh || page !== this._page || (key || null) !== this._key;
      this._area = area;
      this._page = page;
      this._key = key || null;
      this._view = view || null;
      if (changed) {
        this._note = null;
        this._done = null;
        this._drafts = {};
        this._sched = null;
        this._light = null;
        this._edit = null;
      }
      this._ensure(fresh);
      this._syncTimers();
      this._render();
    }

    _go(path) {
      navigate(path.startsWith("/") ? path : `${PANEL_PATH}/${path}`);
    }

    // A box or a figure opened from a list: a subpage
    get _sub() {
      if (!this._key) return null;
      if (this._area === "boxes") return "box";
      if (this._area === "figures" && this._page === "list") return "fig";
      return null;
    }

    // ---- Data ----

    // Loads what the open page shows; every page needs the overview once, for the
    // accounts, the version and, on the figures, the boxes' names
    _ensure(fresh = false) {
      if (!this._hass || document.visibilityState === "hidden") return;
      const area = this._area;
      if (fresh || !this._overview || area === "boxes" || area === "setup") this._loadOverview();
      const lib = area === "figures" || (area === "setup" && this._page === "overview");
      if (lib && (fresh || !this._library)) this._loadLibrary();
      if (area === "listening" && (fresh || !this._stats[this._range])) this._loadStats(this._range);
      if (area === "setup" && this._page === "log") this._loadLog();
      if (area === "figures" && this._sub === "fig" && this._figView === "listening" && this._key &&
        (fresh || !this._figStats?.[this._key])) this._loadFigureStats(this._key);
    }

    _loadFigureStats(id) {
      return this._fetch(`figlisten:${id}`, { type: "storybox_plus/figure/listening", tonie_id: id }, (d) => { (this._figStats ||= {})[id] = d; });
    }

    // The boxes are polled and their progress ticks only while their area shows; the
    // figures are watched for a conversion only while theirs does
    _syncTimers() {
      const visible = this.isConnected && document.visibilityState === "visible";
      const live = visible && this._area === "boxes";
      if (live && !this._poll) {
        // While a bedtime or a setting is being changed, the page stays as it is
        this._poll = window.setInterval(() => {
          if (!this._sched && !this._light && !this._dirty && !this._typing()) this._loadOverview();
        }, REFRESH);
        this._ticker = window.setInterval(() => this._tick(), 1000);
      } else if (!live && this._poll) {
        window.clearInterval(this._poll);
        window.clearInterval(this._ticker);
        this._poll = this._ticker = null;
      }
      const figures = visible && this._area === "figures";
      if (figures && !this._convPoll) {
        this._convPoll = window.setInterval(() => this._refreshConverting(), CONVERT_REFRESH);
      } else if (!figures && this._convPoll) {
        window.clearInterval(this._convPoll);
        this._convPoll = null;
      }
    }

    async _fetch(key, msg, keep) {
      if (!this._hass || this._loading.has(key)) return;
      this._loading.add(key);
      this._update();
      try {
        keep(await this._hass.callWS(msg));
        this._stamps[key] = new Date();
        delete this._errors[key];
      } catch (err) {
        this._errors[key] = this._error(err);
      }
      this._loading.delete(key);
      this._render();
    }

    _loadOverview() {
      return this._fetch("overview", { type: "storybox_plus/overview" }, (d) => {
        this._overview = d;
        this._keepVolume();
        // Opened without an address while no account is loaded: the setup is where to start
        if (this._defaulted) {
          this._defaulted = false;
          if (!d.entries.some((e) => e.loaded) && this._area === "boxes" && !this._key) navigate(`${PANEL_PATH}/setup/overview`, true);
        }
      });
    }

    _loadLibrary() {
      return this._fetch("library", { type: "storybox_plus/library" }, (d) => { this._library = d; });
    }

    _loadLog() {
      return this._fetch("log", { type: "storybox_plus/log", limit: LOG_LINES }, (d) => { this._log = d; });
    }

    _loadStats(range) {
      const days = RANGES.find(([k]) => k === range)?.[1] ?? null;
      return this._fetch(`stats:${range}`, { type: "storybox_plus/analytics", days, limit: 10 }, (d) => { this._stats[range] = d; });
    }

    // The data the open page shows, by the key of _fetch: the stamp and the spinning
    // refresh button in the header are about these
    get _dataKey() {
      if (this._area === "figures" && this._sub === "fig" && this._figView === "listening") return `figlisten:${this._key}`;
      if (this._area === "figures") return "library";
      if (this._area === "listening") return `stats:${this._range}`;
      if (this._area === "setup" && this._page === "log") return "log";
      return "overview";
    }

    _boxById(id) {
      return this._overview?.boxes.find((b) => b.id === id) || null;
    }

    _figure(id) {
      return this._library?.tonies.find((x) => x.id === id) || null;
    }

    _loadedEntries() {
      return (this._overview?.entries || []).filter((e) => e.loaded && e.preferences);
    }

    // The households of the accounts; one shared by two accounts shows once
    _households() {
      const seen = new Map();
      for (const e of this._loadedEntries()) for (const h of e.households || []) if (!seen.has(h.id)) seen.set(h.id, { ...h, entry: e });
      return [...seen.values()];
    }

    // A box as the integration answered it replaces the one in the overview
    _replaceBox(box) {
      const boxes = this._overview?.boxes || [];
      const i = boxes.findIndex((x) => x.id === box?.id);
      if (i >= 0) boxes[i] = box;
    }

    // A figure as the cloud answered it replaces the one in the library
    _replaceTonie(tonie) {
      if (!tonie?.id || !this._library) return;
      const i = this._library.tonies.findIndex((x) => x.id === tonie.id);
      if (i >= 0) this._library.tonies[i] = tonie;
      else this._library.tonies.push(tonie);
    }

    // ---- Settings typed but not saved ----

    // The values saved for a scope; null when its thing is gone
    _saved(scope) {
      const [kind, id] = scope.split(/:(.*)/s);
      if (kind === "box") {
        const b = this._boxById(id);
        if (!b?.settings) return null;
        const values = { name: b.name || "", ...b.settings.values };
        // A Toniebox 1 knows four steps, chosen from a list of words
        if (b.generation !== "toniebox_2") {
          for (const k of ["max_volume", "max_headphone_volume"]) if (k in values) values[k] = String(values[k]);
          // Kept in Home Assistant, not in the cloud: the entity that tells whether the box is in the network
          values.presence_entity = b.presence_entity || null;
          values.presence_lag = b.presence_lag ?? 20;
        }
        // Kept in Home Assistant, not in the cloud: what the player's button "keep awake" does
        if (b.generation === "toniebox_2") values.keep_awake_mode = b.keep_awake?.mode || "off";
        // Kept in Home Assistant, not in the cloud: the listening limit of a Toniebox 2
        if (b.limit) {
          values.limit_minutes = b.limit.minutes ?? null;
          values.limit_period = b.limit.period || "day";
        }
        return values;
      }
      if (kind === "night") {
        const b = this._boxById(id);
        if (!b?.night) return null;
        const m = b.night.mode;
        const ring = b.settings?.values?.lightring_brightness;
        return m
          ? { enabled: !!m.enabled, start: m.start, end: m.end, night: m.night, day: m.day }
          : { enabled: false, start: "19:00", end: "07:00", night: 10, day: Number.isFinite(ring) ? ring : 60 };
      }
      if (kind === "fig") {
        const f = this._figure(id);
        if (!f) return null;
        // "account": the figure plays its favourites as the account says
        const values = { volume: f.volume ? String(f.volume) : "box", favourites_mode: f.favourites?.mode || "account" };
        if (f.kind === "creative") {
          values.name = f.name;
          values.live = !!f.live;
          if (f.chapters.length > 1) values.shuffle_on_swap = !!f.shuffle_on_swap;
        } else if (f.kind !== "tune") values.locked = !!f.locked;
        values.blocked = !!f.blocked;
        values.limit_minutes = f.limit?.minutes ?? null;
        values.limit_period = f.limit?.period || "day";
        return values;
      }
      if (kind === "home") {
        const h = this._households().find((x) => x.id === id);
        return h ? { name: h.name || "" } : null;
      }
      if (kind === "pref") {
        const p = this._loadedEntries().find((e) => e.entry_id === id)?.preferences;
        if (!p) return null;
        return {
          ...Object.fromEntries(PREF_KEYS.map((k) => [k, !!p[k]])),
          analytics_days: String(p.analytics_days ?? 730),
          speech_engine: p.speech_engine || null,
          voice: p.voice ? `${p.voice_language}|${p.voice}` : DEFAULT_VOICE,
          fetch_max_mb: p.fetch_max_mb ?? 200,
          favourites_mode: p.favourites_mode || "first",
        };
      }
      // One for the integration, not per account: who may upload into the library
      if (kind === "upload") return this._overview?.upload_access ? { access: this._overview.upload_access } : null;
      // Also one for the integration: where the Media Fetcher app answers without the Supervisor.
      // The token is never shown; the field stays empty and keeps the one that is set
      if (kind === "fetcher") {
        const f = this._overview?.fetcher_setting;
        return f ? { url: f.url || "", token: "" } : null;
      }
      if (kind === "log") return this._log ? { level: this._log.level, days: this._log.days, capture: this._log.capture_until ? "on" : "off" } : null;
      return null;
    }

    _value(scope, name) {
      const d = this._drafts[scope];
      return d && name in d ? d[name] : this._saved(scope)?.[name];
    }

    _same(a, b) {
      if (typeof a === "number" || typeof b === "number") return a != null && b != null && Number(a) === Number(b);
      if (typeof a === "string" && typeof b === "string") return a.trim() === b.trim();
      return (a ?? null) === (b ?? null);
    }

    // What differs from the saved values
    _changed(scope) {
      const d = this._drafts[scope];
      const s = this._saved(scope);
      if (!d || !s) return {};
      return Object.fromEntries(Object.entries(d).filter(([k, v]) => k in s && !this._same(v, s[k])));
    }

    // The settings shown on the page open
    get _pageScopes() {
      const sub = this._sub;
      if (sub === "box") return this._boxView === "night" ? [`night:${this._key}`] : this._boxView === "settings" ? [`box:${this._key}`] : [];
      if (sub === "fig") return this._figView === "settings" ? [`fig:${this._key}`] : [];
      if (this._area === "setup" && this._page === "household") return this._households().map((h) => `home:${h.id}`);
      if (this._area === "setup" && this._page === "preferences") {
        return [...this._loadedEntries().map((e) => `pref:${e.entry_id}`), "upload:all", ...(this._overview?.fetcher_setting ? ["fetcher:all"] : [])];
      }
      if (this._area === "setup" && this._page === "log") return this._log ? ["log:all"] : [];
      return [];
    }

    get _dirty() {
      return this._pageScopes.some((s) => Object.keys(this._changed(s)).length > 0);
    }

    _setDraft(scope, name, value) {
      (this._drafts[scope] ||= {})[name] = value;
      // Another engine has other voices: it starts with its default one
      if (name === "speech_engine") this._drafts[scope].voice = DEFAULT_VOICE;
      this._update();
    }

    // The save button: every changed setting of the page, each scope in one call or a few
    async _save() {
      if (this._saving || !this._hass) return;
      const scopes = this._pageScopes.filter((s) => Object.keys(this._changed(s)).length);
      if (!scopes.length) return;
      this._saving = true;
      this._note = null;
      this._update();
      try {
        for (const scope of scopes) {
          await this._saveScope(scope, this._changed(scope));
          delete this._drafts[scope];
        }
      } catch (err) {
        this._note = this._error(err);
      }
      this._saving = false;
      this._render();
    }

    async _saveScope(scope, ch) {
      const [kind, id] = scope.split(/:(.*)/s);
      const invalid = () => {
        throw { code: "invalid_format", message: "" };
      };
      const num = (v) => (Number.isFinite(Number(v)) && v !== null && v !== "" ? Math.round(Number(v)) : invalid());
      const ws = (msg) => this._hass.callWS(msg);
      if (kind === "box") {
        const saved = this._saved(scope);
        const msg = { type: "storybox_plus/box/settings", box_id: id };
        if ("limit_minutes" in ch || "limit_period" in ch) Object.assign(msg, this._limitMsg(scope));
        for (const [k, v] of Object.entries(ch)) {
          if (k === "limit_minutes" || k === "limit_period") continue;
          if (k === "name") msg.name = String(v || "").trim() || invalid();
          else if (k === "presence_entity") msg[k] = v || null;
          else if (k === "presence_lag") {
            msg[k] = num(v);
            if (msg[k] < 0 || msg[k] > 120) invalid();
          }
          else if (typeof saved[k] === "number" || k === "max_volume" || k === "max_headphone_volume") msg[k] = num(v);
          else msg[k] = v;
        }
        this._replaceBox(await ws(msg));
        // A limit changed: the box's band follows at once, not with the next poll
        if ("limit_minutes" in msg) this._loadOverview();
      } else if (kind === "night") {
        const d = { ...this._saved(scope), ...this._drafts[scope] };
        const start = clock(d.start) || invalid();
        const end = clock(d.end) || invalid();
        this._replaceBox(await ws({ type: "storybox_plus/night/set", box_id: id, enabled: !!d.enabled, start, end, night: num(d.night), day: num(d.day) }));
      } else if (kind === "fig") {
        const f = this._figure(id);
        if ("name" in ch || "live" in ch) {
          const msg = { type: "storybox_plus/figure/update", tonie_id: id };
          if ("name" in ch) msg.name = String(ch.name || "").trim() || invalid();
          if ("live" in ch) msg.live = !!ch.live;
          this._replaceTonie(await ws(msg));
        }
        const fig = () => this._figure(id) || f;
        if ("volume" in ch) {
          fig().volume = (await ws({ type: "storybox_plus/figure/volume", tonie_id: id, level: ch.volume === "box" ? null : Number(ch.volume) })).volume;
        }
        if ("locked" in ch) fig().locked = (await ws({ type: "storybox_plus/figure/lock", tonie_id: id, locked: !!ch.locked })).locked;
        if ("blocked" in ch || "limit_minutes" in ch || "limit_period" in ch) {
          const msg = { type: "storybox_plus/figure/limits", tonie_id: id };
          if ("blocked" in ch) msg.blocked = !!ch.blocked;
          if ("limit_minutes" in ch || "limit_period" in ch) Object.assign(msg, this._limitMsg(scope));
          const answer = await ws(msg);
          fig().blocked = answer.blocked;
          fig().limit = answer.limit;
          // The bands of the boxes it stands on follow at once
          this._loadOverview();
        }
        if ("shuffle_on_swap" in ch) {
          fig().shuffle_on_swap = (await ws({ type: "storybox_plus/figure/shuffle_on_swap", tonie_id: id, enabled: !!ch.shuffle_on_swap })).shuffle_on_swap;
        }
        if ("favourites_mode" in ch) {
          // The mode alone: the stars stay as the integration has them, whoever set them meanwhile
          fig().favourites = (await ws({ type: "storybox_plus/favourites/set", tonie_id: id,
            mode: ch.favourites_mode === "account" ? null : ch.favourites_mode })).favourites;
        }
      } else if (kind === "home") {
        const name = String(ch.name || "").trim() || invalid();
        const answer = await ws({ type: "storybox_plus/household/rename", household_id: id, name });
        for (const e of this._loadedEntries()) {
          for (const h of e.households || []) {
            if (h.id !== id) continue;
            h.name = name;
            e.title = answer.entry_title;
          }
        }
      } else if (kind === "upload") {
        const access = (await ws({ type: "storybox_plus/collection/access", access: ch.access })).upload_access;
        this._overview.upload_access = access;
        if (this._library) this._library.upload_access = access;
      } else if (kind === "fetcher") {
        const msg = { type: "storybox_plus/fetcher/set", url: String(this._value(scope, "url") || "").trim() || null };
        if (String(ch.token || "").trim()) msg.token = String(ch.token).trim();
        this._overview.fetcher_setting = (await ws(msg)).fetcher_setting;
        // Links are offered once the app answers there
        this._library = null;
      } else if (kind === "log") {
        const msg = { type: "storybox_plus/log/set" };
        if ("level" in ch) msg.level = ch.level;
        if ("days" in ch) {
          msg.days = num(ch.days);
          if (msg.days < 0 || msg.days > LOG_MAX_DAYS) invalid();
        }
        if ("capture" in ch && ch.capture !== "on") msg.capture_hours = ch.capture === "off" ? 0 : Number(ch.capture);
        const answer = await ws(msg);
        this._log = { ...this._log, level: answer.level, days: answer.days, effective: answer.effective, capture_until: answer.capture_until };
        this._loadLog();
      } else if (kind === "pref") {
        const entry = this._loadedEntries().find((e) => e.entry_id === id);
        const msg = { type: "storybox_plus/preferences/set", entry_id: id };
        for (const k of PREF_KEYS) if (k in ch) msg[k] = ch[k];
        if ("analytics_days" in ch) msg.analytics_days = Number(ch.analytics_days);
        if ("fetch_max_mb" in ch) {
          msg.fetch_max_mb = num(ch.fetch_max_mb);
          if (msg.fetch_max_mb < FETCH_MB[0] || msg.fetch_max_mb > FETCH_MB[1]) invalid();
        }
        if ("favourites_mode" in ch) msg.favourites_mode = ch.favourites_mode;
        if ("speech_engine" in ch) msg.speech_engine = ch.speech_engine || null;
        if ("voice" in ch) {
          const [language, voice] = ch.voice === DEFAULT_VOICE ? [] : String(ch.voice || "").split("|");
          msg.voice = voice || null;
          msg.voice_language = voice ? language : null;
        }
        entry.preferences = await ws(msg);
        if ("analytics" in ch) {
          // The integration sets the account up anew; the counted sums change with it
          this._stats = {};
          window.setTimeout(() => this._loadOverview(), 4000);
        }
      }
    }

    // ---- Events ----

    // One listener each on the shadow root: the content under it is redrawn
    _bindOnce() {
      const root = this.shadowRoot;
      root.addEventListener("click", (e) => {
        const target = e.target.closest?.("[data-act]");
        // A switch tells its new state with "change"
        if (!target || target.tagName === "HA-SWITCH" || target.hasAttribute("disabled")) return;
        this._act(target.dataset.act, target);
      });
      // Rows that open something are buttons: Enter and Space open them;
      // Enter in the link field adds the link, as the button does
      root.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && e.target.closest?.(".haform[data-enter]")) {
          e.preventDefault();
          const slot = e.target.closest(".haform[data-enter]");
          this._act(slot.dataset.enter, slot);
          return;
        }
        const row = e.target.closest?.("[role=button][data-act], [role=checkbox][data-act]");
        if (!row || e.target !== row || (e.key !== "Enter" && e.key !== " ")) return;
        e.preventDefault();
        row.click();
      });
      root.addEventListener("change", (e) => {
        const sw = e.target.closest?.("ha-switch[data-act]");
        if (sw) this._act(sw.dataset.act, sw);
        // The hidden file field of the frame serves every creative figure in turn
        if (e.target.id === "upload") {
          const files = [...e.target.files];
          e.target.value = "";
          if (this._uploadTarget && files.length) this._uploadFiles(this._uploadTarget, files);
        }
        // The picture of a creative album
        if (e.target.id === "albumimage") {
          const file = e.target.files[0];
          e.target.value = "";
          if (this._imageTarget && file) this._uploadAlbumImage(this._imageTarget, file);
        }
      });
      // The period and the box of the heatmap: Home Assistant's segmented control
      root.addEventListener("value-changed", (e) => {
        const el = e.target;
        if (el.tagName !== "HA-CONTROL-SELECT") return;
        const value = e.detail?.value ?? "";
        if (el.id === "range" && value && value !== this._range) {
          this._range = value;
          this._loadStats(value);
          this._render();
        }
        if (el.id === "heatbox") {
          this._heatBox = value === "*" ? "" : value;
          this._render();
        }
      });
      // Home Assistant's tabs: the pages of an area, the views of a box or a figure
      root.addEventListener("wa-tab-show", (e) => {
        const name = e.detail?.name;
        if (!name) return;
        if (e.target?.id === "subtabs" && name !== this._page) this._go(`${this._area}/${name}`);
        if (e.target?.id === "views" && name !== this._shownView) {
          this._go(`${this._area}/${this._page}?key=${encodeURIComponent(this._key)}&view=${name}`);
        }
      });
      // A picture that does not load leaves the placeholder behind it visible
      root.addEventListener("error", (e) => {
        if (e.target?.tagName === "IMG") e.target.classList.add("broken");
      }, true);
    }

    // An action of Home Assistant, for what the page shares with the dashboard card
    _callAction(action, data, target, response = false) {
      return this._hass.callService(...action.split("."), data, target, !response, response);
    }

    // Buttons, rows and switches: "verb" or "verb:argument"
    _act(act, el) {
      const [verb, arg = ""] = act.split(/:(.*)/s);
      const key = el?.dataset?.key;
      switch (verb) {
        case "sgg":
          // The dice above the figures opens the suggestion with the list's filters
          if (arg === "open") {
            const list = this._fList ? this._listById(this._fList)?.name : null;
            this._suggestOpen({ genres: this._fGenres, age: this._fAge, languages: this._fLanguages, lists: list ? [list] : [],
              favourite: this._fFav === "tonies" });
          }
          else if (arg.startsWith("fig:")) {
            // The figure suggested opens on its own page; the dialog closes
            this._sgg = null;
            this._renderSuggest();
            this._go(`figures/list?key=${encodeURIComponent(arg.slice(4))}`);
          } else if (arg === "copy" && this._sgg) {
            // Copied, the dialog gives way to the page's confirmation
            const yaml = this._suggestYaml(this._sgg);
            this._sgg = null;
            this._renderSuggest();
            this._copyText(yaml);
          }
          else this._suggestAct(arg);
          return;
        case "refresh":
          this._ensure(true);
          return;
        case "signout":
          window.location.assign(this._logoutUrl);
          break;
        case "integration":
          this._go(INTEGRATION_PATH);
          return;
        case "save":
          this._save();
          return;
        case "logcopy":
          this._copyLog();
          return;
        case "autocopy":
          this._copySnippet(Number(arg));
          return;
        case "autonew":
          this._go(AUTOMATION_NEW_PATH);
          return;
        case "logsave":
          this._downloadLog();
          return;
        case "go":
          this._go(key);
          return;
        case "boxset":
          this._go(`boxes/overview?key=${encodeURIComponent(arg)}&view=settings`);
          return;
        case "battset":
          this._go(`boxes/overview?key=${encodeURIComponent(arg)}&view=battery`);
          return;
        case "openfig":
          this._go(`figures/list?key=${encodeURIComponent(key)}`);
          return;
        case "kind":
          this._kind = key;
          this._refreshList();
          return;
        case "listsfor":
          this._listsFor = arg;
          this._listError = null;
          this._update();
          return;
        case "listtoggle":
          this._listToggle(arg, el.getAttribute("aria-checked") !== "true");
          return;
        case "listnewopen": {
          // From a figure's lists the new one takes the figure; on the page Lists, the account
          const entries = this._loadedEntries();
          const tonie = arg === "fig" ? this._listsFor : null;
          this._listEdit = { id: null, name: "", icon: "", entry: entries[0]?.entry_id || "", tonie };
          // Two dialogs on top of each other close together in Home Assistant: the lists give way
          // to the overlay and come back once it closes
          if (tonie) this._listsFor = null;
          this._listError = null;
          this._update();
          return;
        }
        case "listedit": {
          const l = this._listById(arg);
          if (l) this._listEdit = { id: l.id, name: l.name, icon: l.icon || "", entry: l.entry_id, tonie: null };
          this._listError = null;
          this._update();
          return;
        }
        case "listformclose":
          this._listEdit = null;
          this._listError = null;
          this._update();
          return;
        case "listshow":
          this._fList = arg;
          this._go("figures/list");
          return;
        case "listsave":
          this._listSave();
          return;
        case "listdel":
          this._listDel = arg;
          this._render();
          return;
        case "listkeep":
          this._listDel = null;
          this._render();
          return;
        case "listdelyes":
          this._listDelete(arg);
          return;
        case "listcsv":
          this._listCsv(arg);
          return;
        case "figcsv":
          this._figuresCsv();
          return;
        case "refreshall":
          this._refreshAll();
          return;
        case "figfav":
          this._setFavouriteFigure(arg, el.getAttribute("aria-pressed") !== "true");
          return;
        case "ctl": {
          const [boxId, command, value] = arg.split(":");
          // A time chosen in the sleep timer's dialog closes it
          if (command === "sleep" && this._sleepFor) {
            this._sleepFor = null;
            this._update();
          }
          // So does one in the wake-up light's dialog
          if (command.startsWith("light") && this._lightFor) {
            this._lightFor = null;
            this._update();
          }
          this._command(boxId, command, value);
          return;
        }
        case "sleepset":
          this._sleepFor = arg;
          this._update();
          return;
        case "sleepown": {
          // The minutes typed into the dialog's field
          const minutes = this._sleepOwn(this.shadowRoot.getElementById("sleep"));
          if (minutes === null) return;
          this._sleepFor = null;
          this._update();
          this._command(arg, "sleep", minutes);
          return;
        }
        case "lightset":
          this._lightFor = arg;
          this._update();
          return;
        case "lightown": {
          const minutes = this._lightOwn(this.shadowRoot.getElementById("light"));
          if (minutes === null) return;
          this._lightFor = null;
          this._update();
          this._command(arg, "light", minutes);
          return;
        }
        case "repeat": {
          const [boxId, mode] = arg.split(":");
          this._setRepeat(boxId, mode === "off" ? null : mode);
          return;
        }
        case "tracks":
          this._tracks = arg;
          this._update();
          return;
        case "jump": {
          // The list closes; what the box says to the jump shows on its card
          const [boxId, index] = arg.split(":");
          this._tracks = null;
          this._update();
          this._command(boxId, "chapter", index);
          return;
        }
        case "star":
          // The star beside what plays on a box: a small choice of the chapter or the whole Tonie,
          // for the chapter it was drawn for, so a chapter that changed meanwhile is not hit
          this._favFor = { box: arg, chapter: el.dataset.i !== undefined ? Number(el.dataset.i) : null };
          this._update();
          return;
        case "favch": {
          const p = this._boxById(this._favFor?.box)?.playback;
          const c = this._favFor?.chapter;
          if (p?.tonie_id && c != null) this._star(p.tonie_id, c, !p.chapter_list?.[c]?.favourite);
          return;
        }
        case "favfig":
          this._setFavouriteFigure(arg, el.getAttribute("aria-pressed") !== "true");
          return;
        case "starch": {
          // The star of one chapter: of a figure in a list, or of what is on a box (starch:<box>:<index>)
          const wanted = el.getAttribute("aria-pressed") !== "true";
          if (key) return void this._star(key, Number(el.dataset.i), wanted);
          const [boxId, index] = arg.split(":");
          this._star(this._boxById(boxId)?.playback?.tonie_id, Number(index), wanted);
          return;
        }
        case "keepawake": {
          const [boxId, on] = arg.split(":");
          this._setKeepAwake(boxId, on === "on");
          return;
        }
        case "favall": {
          const [boxId, on] = arg.split(":");
          this._setEverything(boxId, on === "1");
          return;
        }
        case "favplay":
          this._playChapter(key, Number(el.dataset.i), el.dataset.fig);
          return;
        case "cloudcheck":
          this._checkCloud(arg);
          return;
        case "cloudissue":
          this._reportCloud(arg);
          return;
        case "codeadd":
          this._redeemCode(arg);
          return;
        case "tuneon": {
          const pick = this._tunePick[arg] || this._tunesFor(arg)[0]?.id;
          if (pick) this._setTune(arg, pick);
          return;
        }
        case "tuneplace":
          this._setTune(arg, el.dataset.tune);
          return;
        case "tuneoff":
          this._setTune(arg, null);
          return;
        case "album":
          this._albumAction(arg, el);
          return;
        case "upopen":
          window.open(this._uploadUrl(), "_blank", "noopener");
          return;
        case "upcopy":
          this._copyText(this._uploadUrl(), this._t.upCopied);
          return;
        case "upsettings":
          this._go("setup/preferences");
          return;
        case "collren":
          this._coll = { renaming: arg, title: this._collItem(arg)?.title || "" };
          this._render();
          return;
        case "collrenok":
          this._changeCollection("rename", { item_id: this._coll.renaming, title: String(this._coll.title || "").trim() });
          return;
        case "colldel":
          this._coll = { del: arg };
          this._render();
          return;
        case "colldelyes":
          this._changeCollection("remove", { item_id: this._coll.del });
          return;
        case "collno":
          if (!this._coll.busy) this._coll = {};
          this._render();
          return;
        case "colladd":
          this._addFromCollection(arg);
          return;
        case "colldl":
          if (!this._export?.busy) this._export = { id: arg };
          this._render();
          return;
        case "colldlfmt":
          this._exportItem(arg);
          return;
        case "dismiss":
          if (arg === "done") this._done = null;
          else delete this._uploads[arg];
          this._render();
          return;
        default:
          break;
      }
      if (/^s(add|edit|save|cancel|del|delok|delno|on)$/.test(verb)) this._scheduleAction(verb, arg);
      else if (/^l(edit|save|cancel|del|quick)$/.test(verb)) this._lightAction(verb, arg);
      else this._chapterAction(verb, arg);
    }

    // ---- Building blocks, as Home Assistant draws them ----

    // The (i): Home Assistant's icon button with its tooltip; a tap or Enter shows it, as hovering does
    _help(text) {
      if (!text) return "";
      const id = `help${++this._hid}`;
      return `<ha-icon-button class="help" id="${id}" path="${MDI.info}" label="${esc(this._t.info)}"></ha-icon-button>` +
        `<ha-tooltip for="${id}" placement="top" trigger="hover click">${esc(text)}</ha-tooltip>`;
    }

    // A card of Home Assistant; its title with an (i) when the card has something to explain
    _section(title, body, { help = "", cls = "", actions = "" } = {}) {
      const head = title ? `<h1 class="card-header">${esc(title)}${this._help(help)}</h1>` : "";
      return `<ha-card class="${cls}">${head}<div class="card-content${title ? "" : " bare"}">${body}</div>` +
        `${actions ? `<div class="card-actions">${actions}</div>` : ""}</ha-card>`;
    }

    // One line of state, the why behind its (i), maybe an action
    _alertHelp(kind, text, help = "", action = "") {
      const end = action || help ? `<span slot="action" class="alertact">${action}${this._help(help)}</span>` : "";
      return `<ha-alert alert-type="${kind}">${esc(text)}${end}</ha-alert>`;
    }

    // An error: one line by its kind, what Home Assistant said behind the (i)
    _errHtml(e) {
      return this._alertHelp("error", e.text, e.detail ? `${this._t.errDetail}: ${e.detail}` : "");
    }

    // kind: "plain" (the default), "filled" (the main action of a group), "danger"
    _btn(act, label, ic, { look = "plain", disabled = false, data = "" } = {}) {
      const kind = look === "filled" ? "" : look === "danger" ? ' appearance="plain" variant="danger"' : ' appearance="plain"';
      return `<ha-button${kind} data-act="${esc(act)}"${data}${disabled ? " disabled" : ""}>` +
        `${ic ? `<ha-svg-icon slot="start" path="${MDI[ic]}"></ha-svg-icon>` : ""}${esc(label)}</ha-button>`;
    }

    _loadingHtml() {
      return `<div class="loading"><ha-spinner aria-label="${esc(this._t.loading)}"></ha-spinner></div>`;
    }

    // A row of a list that opens something: a button for the mouse and the keyboard
    _item(act, key, lead, title, sub = "", end = "") {
      return `<div class="item" role="button" tabindex="0" data-act="${esc(act)}" data-key="${esc(key)}">${lead}` +
        `<div class="text"><span class="headline">${esc(title)}</span>${sub ? `<span class="supporting">${sub}</span>` : ""}</div>` +
        `${end}${icon("chevronRight").replace("<ha-svg-icon", '<ha-svg-icon class="go"')}</div>`;
    }

    // An ha-form with Home Assistant's selectors; drawn after the sheet's HTML.
    // The data is part of the placeholder, so a change from outside redraws it.
    // aria: the name of a field whose label stands beside it (a settings row);
    // enter: the action Enter in the field starts
    _formSlot(id, schema, data, onChange, { aria = "", enter = "" } = {}) {
      const clean = Object.fromEntries(Object.entries(data).filter(([, v]) => v !== null && v !== undefined));
      this._forms[id] = { schema, data: clean, onChange, aria };
      return `<div class="haform" data-form="${esc(id)}"${enter ? ` data-enter="${esc(enter)}"` : ""} data-v="${esc(JSON.stringify(clean))}"></div>`;
    }

    // A setting: its name with its (i), the field at the end
    _row(scope, name, label, help, selector, num = false) {
      // A choice always holds one of its options: no × that empties it
      const field = { name, label: "", selector, num, required: !!selector.select };
      const time = !!selector.time;
      const slot = this._formSlot(`${scope}:${name}`, [field], { [name]: this._value(scope, name) },
        (v) => this._setDraft(scope, name, time ? clock(v[name]) : v[name] ?? null), { aria: label });
      const kind = selector.boolean ? "bool" : num ? "num" : "other";
      return `<ha-settings-row class="${kind}"${this._narrow ? " narrow" : ""} wrap-heading>` +
        `<span slot="heading" class="heading">${esc(label)}${this._help(help)}</span>${slot}</ha-settings-row>`;
    }

    // A row of facts in the shape of a setting, for what is shown only
    _infoRow(label, help, value) {
      return `<ha-settings-row${this._narrow ? " narrow" : ""} wrap-heading>` +
        `<span slot="heading" class="heading">${esc(label)}${this._help(help)}</span><span class="value">${esc(value)}</span></ha-settings-row>`;
    }

    // The input deep in Home Assistant's field gets the name the row shows beside it
    async _ariaName(form, name, tries = 10) {
      await form.updateComplete;
      const find = (root) => {
        for (const el of root.querySelectorAll("*")) {
          if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.getAttribute("role") === "switch" || el.getAttribute("role") === "combobox") return el;
          const deep = el.shadowRoot && find(el.shadowRoot);
          if (deep) return deep;
        }
        return null;
      };
      const input = form.shadowRoot && find(form.shadowRoot);
      if (input) input.setAttribute("aria-label", name);
      else if (tries > 0) setTimeout(() => this._ariaName(form, name, tries - 1), 100);
    }

    _hydrate(root) {
      for (const slot of root.querySelectorAll("[data-form]")) {
        const spec = this._forms[slot.dataset.form];
        if (!spec) continue;
        const form = document.createElement("ha-form");
        form.hass = this._hass;
        form.narrow = !!this._narrow;
        form.schema = spec.schema;
        // Numbers go into the fields as text in the number format, and come back as numbers
        const nums = new Set();
        const walk = (schema) => {
          for (const f of schema) {
            if (f.num) nums.add(f.name);
            if (f.schema) walk(f.schema);
          }
        };
        walk(spec.schema);
        const shown = (d) => Object.fromEntries(Object.entries(d).map(([k, v]) => [k, nums.has(k) && typeof v === "number" ? fieldNumber(this._hass, v) : v]));
        const read = (d) => Object.fromEntries(Object.entries(d).map(([k, v]) => [k, nums.has(k) ? (v === "" || v == null ? null : numOrNull(v)) : v]));
        form.data = shown(spec.data);
        form.computeLabel = (s) => s.label ?? s.name;
        if (spec.aria) this._ariaName(form, spec.aria);
        form.addEventListener("value-changed", (e) => {
          e.stopPropagation();
          form.data = e.detail.value;
          spec.onChange(read(e.detail.value));
        });
        slot.append(form);
      }
      // Home Assistant's segmented control takes its options as a property
      for (const el of root.querySelectorAll("ha-control-select[data-options]")) {
        el.options = JSON.parse(el.dataset.options);
        el.value = el.dataset.value;
      }
    }

    // A redraw while a field has the focus would lose the input
    _typing() {
      const el = this.shadowRoot.activeElement;
      return !!el && el.tagName === "HA-FORM";
    }

    // ---- Drawing ----

    // The view of the box or figure open: the one in the address, if it has it
    get _boxView() {
      const b = this._boxById(this._key);
      const views = b ? this._boxViews(b) : [];
      return views.find(([v]) => v === this._view)?.[0] || views[0]?.[0] || null;
    }

    get _figView() {
      const f = this._figure(this._key);
      const views = f ? this._figViews(f) : [];
      // A creative figure's Tune of before is in Add now; old addresses lead there
      const want = this._view === "tune" && f?.kind === "creative" ? "add" : this._view;
      return views.find(([v]) => v === want)?.[0] || views[0]?.[0] || null;
    }

    get _shownView() {
      return this._sub === "box" ? this._boxView : this._sub === "fig" ? this._figView : null;
    }

    _boxViews(b) {
      return BOX_VIEWS.filter(([v]) => (v === "settings" && b.settings) || (v === "night" && b.night) ||
        ((v === "bedtimes" || v === "wakeup") && b.bedtime) || (v === "battery" && b.battery_stats) ||
        (v === "automations" && b.entities?.player && !this._standalone));
    }

    _figViews(f) {
      // A Tune: its chapters, where it lies or may be laid on, its settings and listening time
      if (f.kind === "tune") return FIG_VIEWS.filter(([v]) => v === "chapters" || v === "place" || v === "settings" || v === "listening");
      // A creative album likewise, and what it is made of
      if (f.kind === "album") return FIG_VIEWS.filter(([v]) => v === "chapters" || v === "place" || v === "album" || v === "settings" || v === "listening");
      return FIG_VIEWS.filter(([v]) => ( v === "chapters" || v === "settings" || v === "listening" ||
        // A creative figure takes its Tune in Add, among the other ways to fill it
        (v === "tune" && f.kind !== "creative" && (this._tuneOn(f.id) || this._tunesFor(f.id).length)) || (v === "add" && f.kind === "creative") ||
        (v === "automations" && !this._standalone && (f.kind === "creative" || this._liveBoxes().length > 0))));
    }

    _render() {
      if (!this._hass) return;
      const sub = this._sub;
      const item = sub === "box" ? this._boxById(this._key) : sub === "fig" ? this._figure(this._key) : null;
      const name = sub ? item?.name || item?.id || "" : "";
      const views = item ? (sub === "box" ? this._boxViews(item) : this._figViews(item)) : [];
      const key = [this._area, this._page, !!this._narrow, this._lang, this._logoutUrl, !!this._standalone, this._textsVersion, sub, this._key, name, views.map(([v]) => v).join(), this._shownView].join("|");
      if (key !== this._frameKey) {
        this._frameKey = key;
        this._frame(sub, name, views);
      }
      this._update();
    }

    // Tabs of Home Assistant's own: the pages of an area, the views of a box or figure
    _tabGroup(id, items, active) {
      return `<ha-tab-group id="${id}" class="subtabs">${items.map(([k, label]) =>
        `<ha-tab-group-tab slot="nav" panel="${k}"${k === active ? " active" : ""}>${esc(this._t[label])}</ha-tab-group-tab>`).join("")}</ha-tab-group>`;
    }

    // The parts that stay while the page is open: Home Assistant's frame with the
    // areas as tabs (a back arrow and the name on a subpage), the pages of the area
    // or the views of the item, the sheet, the save button
    _frame(sub, name, views) {
      const t = this._t;
      const area = AREAS.find((a) => a[0] === this._area);
      const tabs = sub
        ? (views.length > 1 ? this._tabGroup("views", views, this._shownView) : "")
        : area[3].length > 1 ? this._tabGroup("subtabs", area[3], this._page) : "";
      this.shadowRoot.innerHTML = `
        <style>${STYLE}${PAGE_STYLE}</style>
        <hass-tabs-subpage id="frame">
          ${sub ? `<div slot="header" class="subname">${esc(name)}</div>` : ""}
          <div slot="toolbar-icon" class="actions"><span class="stamp" id="stamp"></span>
            ${iconButton("refresh", t.refresh, 'id="refresh" data-act="refresh"')}
            ${this._logoutUrl
              ? iconButton("logout", t.signOut, 'id="signout" data-act="signout"')
              : iconButton("cog", t.integration, 'id="integration" data-act="integration"')}</div>
          <div class="page${this._narrow ? " narrow" : ""}">${tabs}<div class="sheet" id="sheet"></div></div>
          <ha-button slot="fab" id="save" size="l" data-act="save" hidden>${icon("save").replace("<ha-svg-icon", '<ha-svg-icon slot="start"')}${esc(t.save)}</ha-button>
        </hass-tabs-subpage>
        <div id="overlay"></div>
        <div id="sleep"></div>
        <div id="light"></div>
        <div id="suggest"></div>
        <div id="lists"></div>
        <div id="favchoice"></div>
        <div id="listnew"></div>
        <div id="export"></div>
        <input type="file" id="upload" accept="${AUDIO_TYPES}" multiple hidden>
        <input type="file" id="albumimage" accept="${IMAGE_TYPES}" hidden>`;
      const frame = this.shadowRoot.getElementById("frame");
      frame.hass = this._hass;
      frame.narrow = !!this._narrow;
      frame.tabs = sub ? [] : AREAS.map(([id, ic, label]) => ({ path: `${PANEL_PATH}/${id}`, name: t[label], iconPath: MDI[ic] }));
      frame.mainPage = !sub;
      frame.backCallback = sub ? () => this._go(`${this._area}/${this._page}`) : undefined;
      frame.route = this._route || { prefix: PANEL_PATH, path: `/${this._area}/${this._page}` };
      this._sheetHtml = null;
      this._overlayHtml = null;
    }

    // The chapters of what is on a box, in Home Assistant's dialog above the overview: a
    // chapter chosen there plays. The dialog stays while its list is drawn anew
    _renderOverlay() {
      const host = this.shadowRoot.getElementById("overlay");
      if (!host) return;
      this._renderTracks(host, this._tracks && this._area === "boxes" && !this._sub ? this._boxById(this._tracks) : null,
        { busy: !!this._ctlBusy || !!this._starBusy, error: this._note });
      this._renderSleep(this.shadowRoot.getElementById("sleep"), this._sleepFor && this._area === "boxes" && !this._sub ? this._boxById(this._sleepFor) : null);
      this._renderLight(this.shadowRoot.getElementById("light"), this._lightFor && this._area === "boxes" && !this._sub ? this._boxById(this._lightFor) : null);
      // The suggestion stays open while the page draws itself anew
      if (this._sgg && !this.shadowRoot.querySelector("#suggest ha-dialog")) this._renderSuggest();
      this._renderLists();
      this._renderFavChoice();
      this._renderListForm();
      this._renderExport();
    }

    _update() {
      const root = this.shadowRoot;
      const sheet = root.getElementById("sheet");
      if (!sheet) return;
      if (!this._typing()) {
        this._forms = {};
        this._hid = 0;
        const html = this._sheet();
        if (html !== this._sheetHtml) {
          this._sheetHtml = html;
          sheet.innerHTML = html;
          this._hydrate(sheet);
          this._tick();
        }
      }
      this._renderOverlay();
      // The save button of the settings: only while something is changed
      const fab = root.getElementById("save");
      if (fab) {
        const show = this._dirty;
        fab.hidden = !show;
        fab.disabled = this._saving;
        root.getElementById("frame").hasFab = show;
      }
      const stamp = root.getElementById("stamp");
      if (stamp) {
        const at = this._stamps[this._dataKey];
        stamp.textContent = at
          ? fill(this._t.asOf, { t: at.toLocaleTimeString(this._lang, { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }) })
          : "";
      }
      root.getElementById("refresh")?.classList.toggle("spin", this._loading.has(this._dataKey));
    }

    // Only the list under the filters is redrawn, so the search field keeps its focus
    _refreshList() {
      const list = this.shadowRoot.getElementById("figlist");
      if (!list || this._area !== "figures" || this._sub) return this._render();
      list.innerHTML = this._figureList();
      for (const chip of this.shadowRoot.querySelectorAll("ha-filter-chip[data-act=kind]")) chip.selected = chip.dataset.key === this._kind;
      this._forms = {};
      this._hid = 0;
      this._sheetHtml = this._sheet();
    }

    _sheet() {
      const t = this._t;
      let html = this._note ? this._errHtml(this._note) : "";
      if (this._done) {
        html += this._alertHelp(this._done.kind, this._done.text, "",
          `<ha-button slot="action" appearance="plain" data-act="dismiss:done">${esc(t.dismiss)}</ha-button>`);
      }
      const sub = this._sub;
      if (sub === "box") return html + this._boxPage();
      if (sub === "fig") return html + this._figurePage();
      switch (`${this._area}/${this._page}`) {
        case "figures/list": return html + this._figuresPage();
        case "figures/favourites": return html + this._favouritesPage();
        case "figures/lists": return html + this._listsPage();
        case "figures/collection": return html + this._collectionPage();
        case "listening/summary": return html + this._listening(false);
        case "listening/times": return html + this._listening(true);
        case "setup/overview": return html + this._setupPage();
        case "setup/household": return html + this._householdPage();
        case "setup/preferences": return html + this._preferencesPage();
        case "setup/log": return html + this._logPage();
        default: return html + this._boxesPage();
      }
    }

    // The overview's state that stands instead of a page: loading, failed, no account
    _overviewState() {
      const t = this._t;
      const o = this._overview;
      const err = this._errors.overview;
      if (!o) return err ? this._errHtml(err) : this._loadingHtml();
      if (!o.entries.length) return this._alertHelp("info", t.noEntry, t.noEntryHelp);
      if (!o.entries.some((e) => e.loaded)) return this._alertHelp("warning", t.notLoaded, t.notLoadedHelp);
      return "";
    }

    _num(n, d = 1) {
      return this._fmt(n, d);
    }

    _date(key, long = false) {
      const d = parseDay(key);
      if (Number.isNaN(d.getTime())) return "–";
      return d.toLocaleDateString(this._lang, long ? { weekday: "short", day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
    }

    _language(code) {
      if (!code) return "";
      const base = String(code).split(/[-_]/)[0];
      try {
        return new Intl.DisplayNames([this._lang], { type: "language" }).of(base) || code;
      } catch {
        return code;
      }
    }

    // ---------------------------------------------------------------- boxes

    _boxesPage() {
      const t = this._t;
      const o = this._overview;
      const state = this._overviewState();
      if (state) return state;
      let html = this._errors.overview ? this._errHtml(this._errors.overview) : "";
      // Only a Toniebox 2 uses the live channel
      if (!o.push_connected && o.boxes.some((b) => b.generation === "toniebox_2")) html += this._alertHelp("warning", t.pushDown, t.pushDownHelp);
      if (!o.boxes.length) return html + this._section("", `<div class="muted">${esc(t.noBoxes)}</div>`);
      const households = new Set(o.boxes.map((b) => b.household).filter(Boolean));
      const many = households.size > 1;
      // A Toniebox 1 reports nothing live: it gets a small card of its own, after the Toniebox 2
      const live = o.boxes.filter((b) => b.generation === "toniebox_2");
      const rest = o.boxes.filter((b) => b.generation !== "toniebox_2");
      return html + `<div class="grid">${live.map((b) => this._box(b, many)).join("")}${rest.map((b) => this._miniBox(b, many)).join("")}</div>`;
    }

    // A Toniebox 1 as a small card: its settings in a sentence and when it was last
    // seen. The cloud knows no connection state of it; the dot comes from its presence
    // entity and is missing without one
    _miniBox(b, showHousehold) {
      const t = this._t;
      const seen = b.last_seen ? fill(t.lastSeen, { t: this._relative(b.last_seen) }) : "";
      const st = b.settings;
      const chips = (showHousehold && b.household ? this._chip(b.household) : "") +
        (st?.applied === false ? this._chip(t.settingsPending, "warn") : "");
      const summary = st ? this._settingsSummary(st, true) : "";
      const cog = st ? iconButton("cog", t.boxSettingsOf, `class="box-cog" data-act="boxset:${esc(b.id)}"`) : "";
      const lines = [summary, seen].filter(Boolean).map((x) => `<span class="supporting">${esc(x)}</span>`).join("");
      const src = safeUrl(b.image_url);
      const pic = src ? `<img class="box-pic small" src="${esc(src)}" alt="">` : "";
      return `<ha-card class="mini-box"><div class="mini-head">${pic}` +
        `<div class="mini-text"><div class="mini-title"><span class="box-name">${esc(b.name || b.id)}</span>${b.presence_entity ? this._dot(b) : ""}${chips}</div>${lines}</div>` +
        cog + `</div></ha-card>`;
    }

    // The settings in one sentence; a Toniebox 1 names all of its few
    _settingsSummary(st, all = false) {
      const t = this._t;
      const v = st.values || {};
      const parts = [];
      if (v.max_volume != null) parts.push(fill(t.sumVolume, { v: this._fmt(v.max_volume) }));
      if (all && v.max_headphone_volume != null) parts.push(fill(t.sumPhones, { v: this._fmt(v.max_headphone_volume) }));
      if (v.lightring_brightness != null) parts.push(fill(t.sumRing, { v: this._fmt(v.lightring_brightness) }));
      if (v.skipping_enabled) parts.push(t.sumSkip);
      if (v.led_level) parts.push(fill(t.sumLed, { v: t[`v_${v.led_level}`] || v.led_level }));
      if (all && v.accelerometer_enabled) parts.push(t.sumTilt);
      return parts.length ? cap(parts.join(" · ")) : t.noSettings;
    }

    // A box opened: its settings, night mode, wake-up light, bedtimes or battery
    _boxPage() {
      const t = this._t;
      if (!this._overview) return this._overviewState();
      const b = this._boxById(this._key);
      if (!b) return this._errHtml({ text: t.e_not_found, detail: "" });
      switch (this._boxView) {
        case "settings": return this._boxSettings(b);
        case "night": return this._nightView(b);
        case "wakeup": return this._wakeUpLight(b);
        case "bedtimes": return this._bedtimes(b);
        case "battery": return this._battery(b);
        case "automations": return this._automationView(this._boxSnippets(b));
        default: return this._section("", `<div class="muted">${esc(t.noSettings)}</div>`);
      }
    }

    // The limit of a scope as the integration takes it: no minutes, no limit
    _limitMsg(scope) {
      const raw = this._value(scope, "limit_minutes");
      const period = this._value(scope, "limit_period") || "day";
      if (raw === null || raw === undefined || String(raw).trim() === "" || Number(raw) === 0) return { limit_minutes: null };
      const minutes = Math.round(Number(raw));
      if (!Number.isFinite(minutes) || minutes < 1 || minutes > LIMIT_MAX[period]) throw { code: "invalid_format", message: "" };
      return { limit_minutes: minutes, limit_period: period };
    }

    // Whether the account counts listening time, which a limit needs
    _counts(entryId) {
      const entry = this._loadedEntries().find((e) => e.entry_id === entryId);
      return entry?.preferences ? !!entry.preferences.analytics : true;
    }

    // The rows of a listening limit: minutes, span and how much of it is used
    _limitRows(scope, limit, counts) {
      const t = this._t;
      const periods = [{ value: "day", label: t.limitDay }, { value: "week", label: t.limitWeek }];
      const rows = [
        this._row(scope, "limit_minutes", t.limitMinutes, t.limitMinutesHint, { text: { suffix: "min" } }, true),
        this._row(scope, "limit_period", t.limitPeriod, t.limitPeriodHint, { select: { mode: "dropdown", options: periods } }),
      ];
      if (limit?.minutes && counts && Number.isFinite(limit.listened)) {
        rows.push(this._infoRow(t.limitUsed, t.limitUsedHint, fill(t.limitUsedOf, { u: hm(limit.listened), l: hm(limit.minutes * 60) })));
      }
      return rows;
    }

    // The settings of a box by topic, a row each; one save button for all
    _boxSettings(b) {
      const t = this._t;
      const st = b.settings;
      const scope = `box:${b.id}`;
      const values = this._saved(scope);
      const live = b.generation === "toniebox_2";
      const pick = (options) => ({ select: { mode: "dropdown", options } });
      const sides = [["left", t.v_left], ["right", t.v_right]].map(([value, label]) => ({ value, label }));
      const percent = { text: { suffix: "%" } };
      const volumes = [25, 50, 75, 100].map((n) => ({ value: String(n), label: `${this._fmt(n)} %` }));
      const withCurrent = (list, current) => (current && !list.includes(current) ? [...list, current] : list);
      // A Toniebox 2 takes any percent, a classic box the four steps
      const fields = {
        name: [{ text: {} }],
        max_volume: live ? [percent, true] : [pick(volumes)],
        max_headphone_volume: live ? [percent, true] : [pick(volumes)],
        lightring_brightness: [percent, true],
        bedtime_lightring_brightness: [percent, true],
        bedtime_max_volume: [percent, true],
        bedtime_max_headphone_volume: [percent, true],
        skipping_enabled: [{ boolean: {} }],
        skipping_direction: [pick(sides)],
        scrubbing_enabled: [{ boolean: {} }],
        accelerometer_enabled: [{ boolean: {} }],
        tap_direction: [pick(sides)],
        led_level: [pick(["on", "dimmed", "off"].map((value) => ({ value, label: t[`v_${value}`] })))],
        age_mode: [pick(withCurrent(["1+", "3+"], values.age_mode).map((value) => ({ value, label: value })))],
        language: [pick(withCurrent(["de", "en", "en-us", "fr"], values.language).map((value) => ({ value, label: this._language(value) })))],
      };
      let html = "";
      if (st.applied === false) html += this._alertHelp("info", t.settingsPending, t.settingsHint);
      if (st.offline_mode) html += this._alertHelp("warning", t.offlineMode, t.offlineHelp);
      BOX_GROUPS.forEach(([group, names], i) => {
        const rows = names.filter((k) => k in values).map((k) => this._row(scope, k, t[`s_${k}`], t[`h_${k}`], ...fields[k]));
        // The firmware matters seldom; it is noted at the end of the first group
        if (i === 0 && b.firmware) rows.push(this._infoRow(t.firmware, t.h_firmware, b.firmware));
        if (rows.length) html += this._section(t[group], rows.join(""), { cls: "rows" });
      });
      if ("presence_entity" in values && !this._standalone) {
        const filter = [{ domain: "device_tracker" }, { domain: "binary_sensor", device_class: "connectivity" }];
        html += this._section(t.grpPresence, this._row(scope, "presence_entity", t.s_presence_entity, t.h_presence_entity, { entity: { filter } }) +
          this._row(scope, "presence_lag", t.s_presence_lag, t.h_presence_lag, { text: { suffix: "min" } }, true),
          { cls: "rows", help: t.presenceHint });
      }
      if ("keep_awake_mode" in values) {
        const modes = ["off", "always", "charging"].map((value) => ({ value, label: t[`ka_${value}`] }));
        html += this._section(t.grpKeepAwake, this._row(scope, "keep_awake_mode", t.s_keep_awake_mode, t.h_keep_awake_mode, pick(modes)), { cls: "rows" });
      }
      if ("limit_minutes" in values) {
        const counts = this._counts(b.entry_id);
        html += this._section(t.limitBox, (counts ? "" : this._alertHelp("info", t.limitNoStats, t.limitNoStatsHelp)) +
          this._limitRows(scope, b.limit, counts).join(""), { cls: "rows", help: t.limitBoxHint });
      }
      return html;
    }

    // The night mode of the light ring: a row per setting, saved with the others
    _nightView(b) {
      const t = this._t;
      const scope = `night:${b.id}`;
      const percent = { text: { suffix: "%" } };
      let html = "";
      if (b.night.mode?.enabled && b.night.phase) html += this._alertHelp("info", b.night.phase === "night" ? t.nightNow : t.dayNow, t.nightPhaseHelp);
      const rows = [
        this._row(scope, "enabled", t.n_enabled, t.h_n_enabled, { boolean: {} }),
        this._row(scope, "start", t.n_start, t.h_n_start, { time: { no_second: true } }),
        this._row(scope, "end", t.n_end, t.h_n_end, { time: { no_second: true } }),
        this._row(scope, "night", t.n_night, t.h_n_night, percent, true),
        this._row(scope, "day", t.n_day, t.h_n_day, percent, true),
      ];
      return html + this._section(t.nightMode, rows.join(""), { cls: "rows", help: t.nightHint });
    }

    // The weekday names in the language of Home Assistant; 1 January 2024 was a Monday
    _dayName(day, style = "short") {
      const i = WEEKDAYS.indexOf(day);
      return new Date(2024, 0, 1 + Math.max(0, i)).toLocaleDateString(this._lang, { weekday: style });
    }

    _days(days) {
      const set = WEEKDAYS.filter((d) => days.includes(d));
      if (set.length === 7) return this._t.everyDay;
      // A run of days in a row reads as "Mon – Fri"
      const first = WEEKDAYS.indexOf(set[0]);
      if (set.length > 2 && set.every((d, i) => WEEKDAYS.indexOf(d) === first + i)) {
        return `${this._dayName(set[0])} – ${this._dayName(set[set.length - 1])}`;
      }
      return set.map((d) => this._dayName(d)).join(", ");
    }

    // The bedtimes of a Toniebox 2 that rings alarms: the next alarm, the schedules
    // with a switch each, a row opens the form to change one, a button adds one
    _bedtimes(b) {
      const t = this._t;
      const bt = b.bedtime;
      const editing = this._sched?.box === b.id ? this._sched : null;
      let html = "";
      const next = bt.next_alarm;
      if (next) {
        const when = new Date(time(next.at)).toLocaleString(this._lang, { weekday: "short", hour: "2-digit", minute: "2-digit", ...timeOptions(this._hass) });
        const state = next.armed ? t.alarmArmed : next.due ? t.alarmPending : t.alarmLater;
        const what = next.schedule_id === null ? ` (${t.wakeUpLight})` : "";
        html += `<ha-alert alert-type="${next.armed ? "success" : "info"}" class="alarm-next">${esc(`${fill(t.nextAlarm, { t: when })}${what} · ${state}`)}</ha-alert>`;
      }
      if (!bt.schedules) return html + this._section(t.bedtimes, this._alertHelp("warning", t.schedulesUnknown, t.schedulesUnknownHelp), { help: t.alarmHint });
      let rows = bt.schedules.map((s) => {
        if (editing?.id === s.id) return this._scheduleForm(editing);
        const times = `${s.sleep_time || "–"} – ${s.wakeup_time || "–"}`;
        const alarm = s.alarm_enabled ? ` <span class="alarm-mark" role="img" aria-label="${esc(t.alarmOn)}" title="${esc(t.alarmOn)}">${icon("alarm")}</span>` : "";
        return `<div class="item"><ha-switch data-act="son:${esc(b.id)}:${esc(s.id)}"${s.enabled ? " checked" : ""}` +
          ` aria-label="${esc(`${t.scheduleOn}: ${s.name || t.scheduleUnnamed}`)}"${this._sched ? " disabled" : ""}></ha-switch>` +
          `<div class="main" role="button" tabindex="0" data-act="sedit:${esc(b.id)}:${esc(s.id)}" aria-label="${esc(`${t.edit}: ${s.name || t.scheduleUnnamed}`)}">` +
          `<div class="text"><span class="headline">${esc(s.name || t.scheduleUnnamed)}${alarm}</span>` +
          `<span class="supporting">${esc(`${this._days(s.days)} · ${times}`)}</span></div>${icon("pencil")}</div></div>`;
      }).join("");
      if (editing && editing.id === null) rows += this._scheduleForm(editing);
      if (!bt.schedules.length && !editing) rows = `<div class="item muted">${esc(t.noSchedules)}</div>`;
      const actions = editing ? "" : this._btn(`sadd:${b.id}`, t.addSchedule, "plus");
      return html + this._section(t.bedtimes, rows, { help: t.alarmHint, cls: "list", actions });
    }

    // The wake-up light: one alarm at a time of its own, as the app's
    _wakeUpLight(b) {
      const t = this._t;
      const light = b.bedtime.wake_up_light;
      const editing = this._light?.box === b.id ? this._light : null;
      let rows;
      if (editing) rows = this._lightForm(editing);
      else if (light) {
        const when = new Date(time(light.at)).toLocaleString(this._lang, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...timeOptions(this._hass) });
        const facts = [this._toneName(light.tone), `${light.volume} %`];
        if (light.morning_light) facts.push(t.f_alarm_morning_light);
        // Whether the box carries it already; a bedtime's alarm that rings first goes before it
        const next = b.bedtime.next_alarm;
        if (next?.schedule_id === null) facts.push(next.armed ? t.alarmArmed : next.due ? t.alarmPending : t.lightLater);
        rows = `<div class="item"><div class="main" role="button" tabindex="0" data-act="ledit:${esc(b.id)}" aria-label="${esc(`${t.edit}: ${t.wakeUpLight}`)}">` +
          `<div class="text"><span class="headline">${esc(when)} <span class="alarm-mark">${icon("alarm")}</span></span>` +
          `<span class="supporting">${esc(facts.join(" · "))}</span></div>${icon("pencil")}</div></div>`;
      } else rows = `<div class="item muted">${esc(t.noWakeUpLight)}</div>`;
      // Shortcuts ring as the last wake-up light did; a light set replaces the one there
      const busy = this._lightBusy === b.id;
      const actions = editing || this._sched ? "" :
        QUICK_LIGHT.map((m) => this._btn(`lquick:${b.id}:${m}`, fill(t.wakeUpIn, { n: this._fmt(m) }), "alarmPlus", { disabled: busy })).join("") +
        (light ? "" : this._btn(`ledit:${b.id}`, t.setWakeUpLight, "plus", { disabled: busy }));
      return this._section(t.wakeUpLight, rows, { help: t.wakeUpLightHint, cls: "list", actions });
    }

    _toneSelector() {
      return { select: { mode: "dropdown", options: TONES.map((v) => ({ value: v, label: this._toneName(v) })) } };
    }

    _lightForm(edit) {
      const t = this._t;
      const busy = edit.saving;
      const schema = [
        { name: "at", label: t.f_at, required: true, selector: { datetime: {} } },
        { name: "tone", label: t.f_tone, required: true, selector: this._toneSelector() },
        { name: "volume", label: t.f_alarm_volume, num: true, selector: { text: { suffix: "%" } } },
        { name: "morning_light", label: t.f_alarm_morning_light, selector: { boolean: {} } },
      ];
      const form = this._formSlot("light", schema, edit.data, (v) => { edit.data = { ...v }; });
      return `<div class="sched-form">${form}<div class="bar-row">` +
        this._btn("lsave", t.save, "check", { look: "filled", disabled: busy }) + this._btn("lcancel", t.cancel, "close", { disabled: busy }) +
        (edit.existing ? this._btn("ldel", t.deleteSchedule, "remove", { look: "danger", disabled: busy }) : "") + `</div></div>`;
    }

    _lightAction(verb, arg) {
      const edit = this._light;
      switch (verb) {
        case "ledit": {
          const box = this._boxById(arg);
          if (!box?.bedtime || edit || this._sched) return;
          const light = box.bedtime.wake_up_light;
          // The form shows the box's own time, as the schedules do
          const at = light ? light.at.slice(0, 16).replace("T", " ") : this._tomorrowAt("06:30");
          this._light = { box: arg, saving: false, existing: !!light,
            data: { at, tone: light?.tone ?? TONES[0], volume: light?.volume ?? 100, morning_light: light?.morning_light ?? true } };
          break;
        }
        case "lquick":
          this._quickLight(arg);
          return;
        case "lcancel":
          if (edit?.saving) return;
          this._light = null;
          break;
        case "lsave":
          this._saveLight();
          return;
        case "ldel":
          this._saveLight(true);
          return;
        default:
          return;
      }
      this._render();
    }

    // A wake-up light that many minutes from now, ringing as the last one did
    async _quickLight(arg) {
      const [box, minutes] = String(arg).split(":");
      if (!this._hass || this._lightBusy || this._light || this._sched) return;
      this._lightBusy = box;
      this._note = null;
      this._render();
      await this._sendSchedule({ type: "storybox_plus/alarm/set", box_id: box, in_minutes: Number(minutes) });
      this._lightBusy = null;
      this._render();
    }

    _tomorrowAt(hhmm) {
      const d = new Date(Date.now() + 86400000);
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hhmm}`;
    }

    async _saveLight(remove = false) {
      const edit = this._light;
      if (!edit || edit.saving || !this._hass) return;
      const d = edit.data;
      let msg;
      if (remove) msg = { type: "storybox_plus/alarm/clear", box_id: edit.box };
      else {
        const volume = Number(d.volume ?? 100);
        const at = String(d.at || "").trim().replace("T", " ");
        msg = { type: "storybox_plus/alarm/set", box_id: edit.box, at, tone: TONES.includes(d.tone) ? d.tone : TONES[0],
          volume: Math.round(volume), morning_light: !!d.morning_light };
        if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(at) || !Number.isFinite(volume) || volume < 0 || volume > 100) {
          this._note = this._error({ code: "invalid_format", message: "" });
          this._render();
          return;
        }
      }
      edit.saving = true;
      this._note = null;
      this._render();
      const ok = await this._sendSchedule(msg);
      if (ok && this._light === edit) this._light = null;
      else edit.saving = false;
      this._render();
    }

    _scheduleForm(edit) {
      const t = this._t;
      const busy = edit.saving;
      const form = this._formSlot("schedule", this._scheduleSchema(), edit.data, (v) => { edit.data = { ...v }; });
      let html = `<div class="sched-form">${edit.id === null ? `<div class="tile-title">${esc(t.scheduleNew)}</div>` : ""}${form}`;
      if (edit.confirm) {
        html += `<ha-alert alert-type="warning">${esc(fill(t.confirmDelete, { name: edit.data.name || t.scheduleUnnamed }))}` +
          `<ha-button slot="action" appearance="plain" data-act="sdelno">${esc(t.cancel)}</ha-button>` +
          `<ha-button slot="action" variant="danger" data-act="sdelok">${esc(t.deleteSchedule)}</ha-button></ha-alert>`;
      } else {
        html += `<div class="bar-row">${this._btn("ssave", t.save, "check", { look: "filled", disabled: busy })}${this._btn("scancel", t.cancel, "close", { disabled: busy })}` +
          (edit.id !== null ? this._btn("sdel", t.deleteSchedule, "remove", { look: "danger", disabled: busy }) : "") + `</div>`;
      }
      return html + `</div>`;
    }

    _scheduleSchema() {
      const t = this._t;
      const days = WEEKDAYS.map((d) => ({ value: d, label: this._dayName(d, "long") }));
      return [
        { name: "name", label: t.f_name, required: true, selector: { text: {} } },
        { name: "days", label: t.f_days, required: true, selector: { select: { multiple: true, mode: "list", options: days } } },
        { name: "", type: "grid", schema: [
          { name: "sleep_time", label: t.f_sleep_time, required: true, selector: { time: { no_second: true } } },
          { name: "wakeup_time", label: t.f_wakeup_time, required: true, selector: { time: { no_second: true } } },
        ] },
        { name: "enabled", label: t.f_enabled, selector: { boolean: {} } },
        { name: "alarm_enabled", label: t.f_alarm_enabled, selector: { boolean: {} } },
        { name: "alarm_tone", label: t.f_tone, required: true, selector: this._toneSelector() },
        { name: "alarm_volume", label: t.f_alarm_volume, num: true, selector: { text: { suffix: "%" } } },
        { name: "alarm_morning_light", label: t.f_alarm_morning_light, selector: { boolean: {} } },
      ];
    }

    _scheduleAction(verb, arg) {
      const [boxId, id] = arg.split(/:(.*)/s);
      const box = this._boxById(boxId);
      const edit = this._sched;
      switch (verb) {
        case "sadd":
          if (!box || edit || this._light) return;
          this._sched = { box: boxId, id: null, saving: false, confirm: false,
            data: { name: "", days: WEEKDAYS.slice(0, 5), sleep_time: "19:00", wakeup_time: "06:30", enabled: true, alarm_enabled: true, alarm_tone: TONES[0], alarm_volume: 50, alarm_morning_light: true } };
          break;
        case "sedit": {
          const s = box?.bedtime?.schedules?.find((x) => x.id === id);
          if (!s || edit || this._light) return;
          const { id: _id, ...data } = s;
          this._sched = { box: boxId, id: s.id, saving: false, confirm: false, data: { ...data, days: [...s.days] } };
          break;
        }
        case "scancel":
          if (edit?.saving) return;
          this._sched = null;
          break;
        case "ssave":
          this._saveSchedule();
          return;
        case "sdel":
          if (!edit || edit.saving || edit.id === null) return;
          edit.confirm = true;
          break;
        case "sdelno":
          if (edit) edit.confirm = false;
          break;
        case "sdelok":
          this._saveSchedule(true);
          return;
        case "son": {
          const s = box?.bedtime?.schedules?.find((x) => x.id === id);
          if (!s || edit) return;
          this._sendSchedule({ type: "storybox_plus/bedtime/save", box_id: boxId, schedule_id: s.id, enabled: !s.enabled });
          return;
        }
        default:
          return;
      }
      this._render();
    }

    async _saveSchedule(remove = false) {
      const edit = this._sched;
      if (!edit || edit.saving || !this._hass) return;
      const d = edit.data;
      let msg;
      if (remove) {
        msg = { type: "storybox_plus/bedtime/delete", box_id: edit.box, schedule_id: edit.id };
      } else {
        const volume = Number(d.alarm_volume ?? 100);
        msg = {
          type: "storybox_plus/bedtime/save", box_id: edit.box,
          name: String(d.name || "").trim(), days: Array.isArray(d.days) ? d.days : [],
          sleep_time: clock(d.sleep_time), wakeup_time: clock(d.wakeup_time),
          enabled: !!d.enabled, alarm_enabled: !!d.alarm_enabled,
          alarm_volume: Math.round(volume), alarm_morning_light: !!d.alarm_morning_light,
        };
        if (TONES.includes(d.alarm_tone)) msg.alarm_tone = d.alarm_tone;
        if (edit.id !== null) msg.schedule_id = edit.id;
        if (!msg.days.length || !msg.sleep_time || !msg.wakeup_time || !Number.isFinite(volume) || volume < 0 || volume > 100) {
          this._note = this._error({ code: "invalid_format", message: "" });
          this._render();
          return;
        }
      }
      edit.saving = true;
      this._note = null;
      this._render();
      const ok = await this._sendSchedule(msg);
      if (ok && this._sched === edit) this._sched = null;
      else {
        edit.saving = false;
        edit.confirm = false;
      }
      this._render();
    }

    // The integration answers with the box as it is afterwards
    async _sendSchedule(msg) {
      try {
        this._replaceBox(await this._hass.callWS(msg));
        this._render();
        return true;
      } catch (err) {
        this._note = this._error(err);
        this._render();
        return false;
      }
    }

    // Kept in Home Assistant, not on the box: the answer is the box as it is then
    async _setRepeat(boxId, mode) {
      if (!this._hass || this._ctlBusy) return;
      this._ctlError = null;
      try {
        this._replaceBox(await this._hass.callWS({ type: "storybox_plus/box/repeat", box_id: boxId, mode }));
      } catch (err) {
        this._ctlError = { id: boxId, err };
      }
      this._update();
    }

    async _command(boxId, command, value) {
      if (!this._hass || this._ctlBusy) return;
      this._ctlBusy = boxId;
      this._ctlError = null;
      this._render();
      // The wake-up light is kept by Home Assistant; its answer is the box as it is then
      if (command === "light" || command === "light_clear") {
        try {
          this._replaceBox(await this._hass.callWS(command === "light"
            ? { type: "storybox_plus/alarm/set", box_id: boxId, in_minutes: Number(value) }
            : { type: "storybox_plus/alarm/clear", box_id: boxId }));
        } catch (err) {
          this._ctlError = { id: boxId, err };
        }
        this._ctlBusy = null;
        this._update();
        return;
      }
      const msg = { type: "storybox_plus/box/command", box_id: boxId, command };
      if (value !== undefined && value !== "") msg.value = Number(value);
      try {
        await this._hass.callWS(msg);
        // The next press goes on from the level just sent, not from the one the
        // box reported before: its answer comes through the push channel later
        if (command === "volume") {
          this._volSent = { box: boxId, level: msg.value, at: Date.now() };
          this._keepVolume();
        }
      } catch (err) {
        this._ctlError = { id: boxId, err };
      }
      this._ctlBusy = null;
      // The box reports the change through the push channel; the overview shows it soon after
      window.setTimeout(() => this._loadOverview(), 1500);
      this._render();
    }

    // A level sent a moment ago wins over an overview that does not have it yet;
    // once the box reports it, or after a few seconds, the box's word counts again
    _keepVolume() {
      const sent = this._volSent;
      if (!sent) return;
      const b = this._boxById(sent.box);
      if (!b) { this._volSent = null; return; }
      // A fresh overview with the level: the box has it
      if (this._overview !== sent.overview && b.volume === sent.level) { this._volSent = null; return; }
      if (Date.now() - sent.at > 4000) {
        // No word from the box: the next overview shows what it really has
        this._volSent = null;
        this._loadOverview();
        return;
      }
      b.volume = sent.level;
      sent.overview = this._overview;
      window.setTimeout(() => { if (this._volSent === sent) this._loadOverview(); }, 1500);
    }

    // The battery: level, what a charge lasts, and the charge history
    _battery(b) {
      const t = this._t;
      const s = b.battery_stats;
      const cur = s.current;
      const parts = [];
      if (Number.isFinite(b.battery_remaining_hours)) parts.push(fill(t.remaining, { h: hours(b.battery_remaining_hours) }));
      if (Number.isFinite(s.average_full_hours)) parts.push(fill(t.perFull, { h: this._num(s.average_full_hours) }));
      else if (Number.isFinite(cur?.per_full)) parts.push(fill(t.perFullProjected, { h: this._num(cur.per_full) }));
      if (s.count > 0) parts.push(fill(s.count === 1 ? t.charge1 : t.chargesN, { n: this._fmt(s.count) }));
      if (Number.isFinite(cur?.hours) && Number.isFinite(cur?.from)) parts.push(fill(t.nowSince, { t: hours(cur.hours), p: this._fmt(cur.from) }));
      let html = this._section(t.battery, `<div class="batt-big fact">${this._batteryLevel(b)}</div>` +
        `<div class="muted">${esc(cap(parts.length ? parts.join(" · ") : t.noCycles))}</div>`, { help: t.batteryHelp });
      const cycles = Array.isArray(s.cycles) ? s.cycles : [];
      if (cycles.length) {
        const max = Math.max(...cycles.map((c) => c.per_full).filter(Number.isFinite), 0);
        const rows = cycles.map((c) => {
          const width = max > 0 && Number.isFinite(c.per_full) ? ((100 * c.per_full) / max).toFixed(1) : 0;
          const level = Number.isFinite(c.from) && Number.isFinite(c.to) ? `${this._fmt(c.from)} % → ${this._fmt(c.to)} %` : "–";
          return `<tr><td>${esc(this._date(c.day))}</td><td>${esc(hours(c.hours))}</td><td>${esc(level)}</td>` +
            `<td><div class="pf"><div class="bar"><div style="width:${width}%"></div></div><span>${esc(hours(c.per_full))}</span></div></td></tr>`;
        }).join("");
        html += this._section(t.history, `<div class="scroll"><table class="cycles"><thead><tr>` +
          `<th>${esc(t.colDay)}</th><th>${esc(t.colOn)}</th><th>${esc(t.colLevel)}</th><th>${esc(t.colPerFull)}</th></tr></thead>` +
          `<tbody>${rows}</tbody></table></div>`);
      }
      return html;
    }

    // -------------------------------------------------------------- figures

    _libraryState() {
      const lib = this._library;
      const err = this._errors.library;
      if (!lib) return this._overviewState() || (err ? this._errHtml(err) : this._loadingHtml());
      return "";
    }

    _figuresPage() {
      const t = this._t;
      const state = this._libraryState();
      if (state) return state;
      const err = this._errors.library;
      const search = this._formSlot("search", [{ name: "query", label: t.search, selector: { text: { type: "search" } } }], { query: this._query },
        (v) => {
          this._query = v.query || "";
          this._refreshList();
        });
      const kinds = KINDS.map((k) => `<ha-filter-chip data-act="kind" data-key="${k}" label="${esc(t[`kind_${k}`])}"${this._kind === k ? " selected" : ""}></ha-filter-chip>`).join("");
      return (err ? this._errHtml(err) : "") +
        `<div class="filters">${search}<ha-chip-set class="kinds" role="group" aria-label="${esc(t.kindLabel)}">${kinds}</ha-chip-set></div>` +
        this._figureFilters() +
        `<div id="figlist">${this._figureList()}</div>`;
    }

    // Genre, age and language as the bought figures of the accounts carry them, and the dice
    _figureFilters() {
      const t = this._t;
      // What the account's figures carry, worked out by the integration as for the dice
      const c = this._library?.choices || { genres: [], ages: [], languages: [] };
      // The dice, and the figures shown as a CSV file
      const dice = this._btn("sgg:open", t.sggOpen, "dice");
      const lists = this._lists.all;
      // A list deleted meanwhile filters no more
      if (this._fList && !lists.some((l) => l.id === this._fList)) this._fList = null;
      const any = { value: "any", label: t.sggAny };
      // One choice each, the same dropdown each time; several at once are the dice's
      const select = (name, label, options) => ({ name, label, required: true, selector: { select: { mode: "dropdown", options: [any, ...options] } } });
      const fields = [];
      if (c.genres.length || c.ages.length || c.languages.length) {
        fields.push(
          select("genre", t.sggGenre, c.genres.map((g) => ({ value: g.key, label: g.title }))),
          select("age", t.sggAge, c.ages.map(({ age }) => ({ value: String(age), label: fill(age === 1 ? t.sggAge1 : t.sggAgeN, { n: this._fmt(age) }) }))),
          select("language", t.sggLanguage, c.languages.map(({ language }) => ({ value: language, label: this._langName(language) }))));
      }
      if (lists.length) fields.push(select("list", t.listFilter, lists.map((l) => ({ value: l.id, label: l.name }))));
      // Favourite Tonies, figures with favourite chapters, or either
      fields.push(select("fav", t.favFilter, ["tonies", "chapters", "both"].map((v) => ({ value: v, label: t[`favFilter_${v}`] }))));
      const values = { genre: this._fGenres[0] || "any", age: this._fAge === null ? "any" : String(this._fAge), language: this._fLanguages[0] || "any",
        list: this._fList || "any", fav: this._fFav || "any" };
      const take = {
        genre: (v) => { this._fGenres = v && v !== "any" ? [v] : []; },
        age: (v) => { this._fAge = v && v !== "any" ? Number(v) : null; },
        language: (v) => { this._fLanguages = v && v !== "any" ? [v] : []; },
        list: (v) => { this._fList = v && v !== "any" ? v : null; },
        fav: (v) => { this._fFav = v && v !== "any" ? v : null; },
      };
      // One field each, so they sit side by side
      const forms = fields.map((field) => this._formSlot(`figfilter-${field.name}`, [field], { [field.name]: values[field.name] },
        (v) => {
          take[field.name](v[field.name]);
          this._refreshList();
        })).join("");
      return `<div class="filters more">${forms}${dice}</div>`;
    }

    // The figures the search and the filters let through
    _shownFigures() {
      const q = this._query.trim().toLowerCase();
      const genres = new Set(this._fGenres);
      const languages = new Set(this._fLanguages);
      const inList = this._fList ? new Set(this._listById(this._fList)?.tonies || []) : null;
      const chapters = (f) => !!f.favourites?.chapters?.length;
      const fav = { tonies: (f) => !!f.favourite_figure, chapters, both: (f) => !!f.favourite_figure || chapters(f) }[this._fFav];
      const hit = (f) => (!inList || inList.has(f.id)) && (!fav || fav(f)) && (this._kind === "all" || f.kind === this._kind) &&
        (!genres.size || genres.has(f.genre?.key)) &&
        (this._fAge === null || (Number.isFinite(f.min_age) && f.min_age <= this._fAge)) &&
        (!languages.size || languages.has(f.language)) &&
        (!q || [f.name, f.series, ...f.chapters.map((c) => c.title)].some((s) => s && String(s).toLowerCase().includes(q)));
      return this._library.tonies.filter(hit);
    }

    _figureList() {
      const t = this._t;
      const lib = this._library;
      const items = lib.tonies;
      if (!items.length) return this._section("", `<div class="muted">${esc(t.noFigures)}</div>`);
      const list = this._shownFigures();
      const all = list.length === items.length;
      const count = `<div class="muted small count">${esc(all
        ? (list.length === 1 ? t.figure1 : fill(t.figuresAll, { n: this._fmt(list.length) }))
        : fill(t.figuresOf, { n: this._fmt(list.length), m: this._fmt(items.length) }))}</div>`;
      if (!list.length) return count + this._section("", `<div class="muted">${esc(t.noMatch)}</div>`);
      const boxes = new Map((this._overview?.boxes || []).map((b) => [b.id, b.name]));
      const households = new Map(lib.households.length > 1 ? lib.households.map((h) => [h.id, h.name]) : []);
      return count + `<ha-card class="list"><div class="card-content">${list.map((f) => this._figureRow(f, boxes, households)).join("")}</div></ha-card>` +
        `<div class="list-export">${this._btn("refreshall", this._refreshBusy ? t.refreshing : t.refreshTonies, "refresh", { disabled: !!this._refreshBusy })}` +
        `${this._btn("figcsv", t.listExport, "download")}</div>`;
    }

    // What a figure is, in a line: series, language, kind, household
    _figureSub(f, households) {
      const t = this._t;
      return [f.series, this._language(f.language), f.kind !== "content" ? t[`kind1_${f.kind}`] : "", households.get(f.household_id)]
        .filter(Boolean).map(esc).join(" · ");
    }

    _figureBadges(f, boxes) {
      const t = this._t;
      const laid = f.kind === "tune" || f.kind === "album"
        ? (f.assigned.length ? this._chip(fill(t.tuneLaidOn, { f: f.assigned.map((id) => this._figure(id)?.name || id).join(", ") }), "on")
          : this._chip(f.kind === "album" ? t.albumNotLaid : t.tuneNotLaid))
        : "";
      // A creative figure an album was put on: the album, and whether it is behind or was changed
      const on = f.kind === "creative" && !this._tuneOn(f.id) ? this._albumOn(f.id) : null;
      const album = !on ? "" : on.state === "changed" ? this._chip(t.albumState_changed, "warn")
        : this._chip(t.kind1_album, "on") + (on.state === "outdated" ? this._chip(t.albumState_outdated, "warn") : "");
      return laid + (f.on_box ? this._chip(fill(t.onBox, { box: boxes.get(f.on_box) || f.on_box }), "on") : "") +
        (f.favourite_figure ? this._chip(t.favFigChip, "fav") : "") +
        this._listChips(f.id) +
        (f.transcoding ? this._chip(t.transcoding, "warn") : "") +
        (f.favourites?.chapters?.length
          ? this._chip(f.favourites.chapters.length === 1 ? t.favChip1 : fill(t.favChip, { n: this._fmt(f.favourites.chapters.length) }), "fav") : "") +
        (f.volume ? this._chip(fill(t.figVolumeChip, { v: this._fmt(f.volume) })) : "") +
        (f.blocked ? this._chip(t.blockedChip, "warn") : "") +
        (!f.blocked && f.limit?.minutes && f.limit.listened >= f.limit.minutes * 60 ? this._chip(t.limitReachedChip, "warn") : "") +
        (this._tuneOn(f.id) ? this._chip(t.tune, "on") : "") + album +
        (f.live ? this._chip(t.liveChip) : "") +
        (f.locked ? `<span class="lock" role="img" aria-label="${esc(t.locked)}" title="${esc(t.locked)}">${icon("lock")}</span>` : "");
    }

    // A figure's length, where known, and its number of chapters
    _figureMeta(f) {
      const t = this._t;
      const tune = f.kind !== "tune" ? this._tuneOn(f.id) : null;
      const chapters = tune ? tune.chapters || [] : f.chapters;
      const on = !tune && f.kind === "creative" ? this._albumOn(f.id) : null;
      const album = on && on.state !== "changed" ? fill(t.albumNamed, { t: on.album.name }) : "";
      return [tune ? fill(t.tuneNamed, { t: tune.title }) : album, tune ? hm(tune.seconds) : total(f),
        fill(chapters.length === 1 ? t.chapter1 : t.chaptersN, { n: this._fmt(chapters.length) })].filter(Boolean);
    }

    _figureRow(f, boxes, households) {
      const sub = this._figureSub(f, households);
      const meta = this._figureMeta(f).map(esc).join(" · ");
      return this._item("openfig", f.id, this._pic(f.image_url), f.name, [sub, meta].filter(Boolean).join("<br>"),
        `<span class="badges">${this._figureBadges(f, boxes)}</span>`);
    }

    // A figure opened: its chapters, settings, Tune or what can be added
    _figurePage() {
      const t = this._t;
      const state = this._libraryState();
      if (state) return state;
      const f = this._figure(this._key);
      if (!f) return this._errHtml({ text: t.e_not_found, detail: "" });
      switch (this._figView) {
        case "settings": return this._figureSettings(f);
        case "tune": return this._tuneView(f);
        case "place": return f.kind === "album" ? this._albumPlaceView(f) : this._placeView(f);
        case "album": return this._albumEditView(f);
        case "add": return this._addView(f);
        case "automations": return this._automationView(this._figureSnippets(f));
        case "listening": return this._figureListening(f);
        default: return this._chaptersView(f);
      }
    }

    // The figure in short above its chapters: picture, what it is, its state
    _figureHead(f) {
      const t = this._t;
      const lib = this._library;
      const boxes = new Map((this._overview?.boxes || []).map((b) => [b.id, b.name]));
      const households = new Map(lib.households.length > 1 ? lib.households.map((h) => [h.id, h.name]) : []);
      // The head names what the figure is in a line of its own: kind, genre, age, language
      const sub = [f.series, households.get(f.household_id)].filter(Boolean).map(esc).join(" · ");
      const facts = [t[`kind1_${f.kind}`], f.genre?.title || f.genre?.key,
        Number.isFinite(f.min_age) ? fill(t.figAgeFrom, { n: this._fmt(f.min_age) }) : "",
        f.language ? this._langName(f.language) : ""].filter(Boolean);
      const meta = this._figureMeta(f);
      if (f.kind === "creative") {
        meta.push(fill(t.free, { t: hm(f.seconds_remaining) }));
        if (Number.isFinite(f.chapters_remaining)) meta.push(fill(t.chaptersFree, { n: this._fmt(f.chapters_remaining) }));
      }
      return `<ha-card><div class="card-content bare head-fig">${this._pic(f.image_url)}<div class="text">` +
        `${sub ? `<span>${sub}</span>` : ""}<span class="facts-line">${esc(facts.join(" · "))}</span>` +
        `<span class="supporting">${esc(meta.join(" · "))}</span></div>` +
        `<span class="badges">${this._figureBadges(f, boxes)}</span>${this._figureStar(f.id)}${this._figureTools(f.id)}</div></ha-card>`;
    }

    _chaptersView(f) {
      const t = this._t;
      let html = this._figureHead(f) + this._progressHtml(f);
      // A creative figure with a Tune on it has no chapters of its own meanwhile: the Tune plays,
      // its chapters and stars are on its own page
      const tune = f.kind === "creative" ? this._tuneOn(f.id) : null;
      if (tune) {
        return html + this._section(t.vChapters, this._alertHelp("info", fill(t.tunePlays, { t: tune.title }), t.tunePlaysHelp),
          { actions: `<ha-button appearance="plain" data-act="openfig" data-key="${esc(tune.key)}">${esc(t.tuneOpen)}</ha-button>` });
      }
      // Likewise a creative album; one whose chapters were changed elsewhere says so above them
      const on = f.kind === "creative" ? this._albumOn(f.id) : null;
      if (on && on.state !== "changed") return html + this._albumOnSection(f, on);
      if (on) html += this._albumChangedAlert(f, on);
      if (f.kind === "album" && f.missing?.length) html += this._alert(fill(t.albumMissing, { n: this._fmt(f.missing.length) }), "warning");
      // Uploading again happens on the creative figures it lies on: their progress shows here too
      if (f.kind === "album") html += (f.stuck_on || []).map((id) => this._progressHtml({ id })).join("") + this._stuckAlert(f.chapters, f.stuck_on || []);
      // Every chapter with its favourite star
      const fav = { id: f.id, set: new Set(f.favourites?.chapters || []) };
      if (f.kind !== "creative") {
        const body = (untimed(f) && f.kind !== "album" ? `<ha-alert alert-type="info" class="untimed">${esc(t.lengthsLater)}</ha-alert>` : "") +
          (f.kind === "album" && !f.chapters.length ? `<div class="muted">${esc(t.albumNoFiles)}</div>` : "") +
          this._chapterList(f.chapters, false, fav);
        return html + this._section(t.vChapters, body, { help: t.favHint });
      }
      if (f.transcoding_errors?.length) {
        const reasons = [...new Set(f.transcoding_errors)].map((r) => t[`reason_${r}`] || r).join(", ");
        html += this._alertHelp("error", fill(t.convErrors, { r: reasons }), t.convErrorsHelp);
      }
      html += this._stuckAlert(f.chapters, [f.id]);
      // Rearranging happens on a copy and goes to the cloud in one go when saved
      const edit = this._edit?.id === f.id ? this._edit : null;
      if (!edit) {
        const busy = !!this._uploads[f.id] && !this._uploads[f.id].error;
        const actions = f.chapters.length ? this._btn(`edit:${f.id}`, t.edit, "pencil", { disabled: busy }) : "";
        return html + this._section(t.vChapters, this._chapterList(f.chapters, false, fav), { actions, help: `${t.chaptersHelp} ${t.favHint}` });
      }
      const busy = edit.saving;
      let body = "";
      if (edit.chapters.length > 1) {
        body += `<div class="bar-row">${this._btn("sorttitle", t.sortTitle, "sort", { disabled: busy })}${this._btn("shuffle", t.shuffle, "shuffle", { disabled: busy })}</div>`;
      }
      // Removing all chapters asks twice: once whether, once whether the files are kept elsewhere
      if (edit.clearStep === 1 || edit.clearStep === 2) {
        const [text, yes] = edit.clearStep === 1 ? [fill(t.clearAsk1, { n: this._fmt(edit.chapters.length) }), t.clearYes1] : [t.clearAsk2, t.clearYes2];
        body += `<div class="clear-ask"><ha-alert alert-type="${edit.clearStep === 1 ? "warning" : "error"}">${esc(text)}</ha-alert>` +
          // Keeping them is the obvious choice, first and filled; removing comes second
          `<div class="bar-row">${this._btn("clearno", t.clearNo, "check", { look: "filled" })}${this._btn("clearyes", yes, "remove", { look: "danger" })}</div></div>`;
      }
      // One chapter at a time gets a new name, in a form above the list
      if (Number.isInteger(edit.renaming) && edit.chapters[edit.renaming]) {
        body += `<div class="form-row">${this._formSlot("chname", [{ name: "title", label: t.chapterName, required: true, selector: { text: {} } }],
          { title: edit.renameTitle ?? "" }, (v) => { edit.renameTitle = v.title || ""; }, { enter: "chrenameok" })}` +
          `${this._btn("chrenameok", t.apply, "check", { look: "filled" })}${this._btn("chrenamecancel", t.cancel, "close")}</div>`;
      }
      body += this._chapterList(edit.chapters, true);
      const actions = (edit.chapters.length ? this._btn("clearall", t.clearAll, "remove", { look: "danger", disabled: busy || !!edit.clearStep }) : "") +
        this._btn("chcancel", t.cancel, "close", { disabled: busy }) +
        this._btn("chsave", t.save, "check", { look: "filled", disabled: busy || !!edit.clearStep });
      return html + this._section(t.vChapters, body, { actions, help: t.editHint });
    }

    // With `fav` ({ id, set }) every chapter gets a star that marks it as a favourite
    _chapterList(chapters, editing = false, fav = null) {
      const t = this._t;
      if (!chapters.length) return `<div class="muted">${esc(t.noChapters)}</div>`;
      const last = chapters.length - 1;
      return `<ol class="chapters${editing ? " editing" : ""}">${chapters.map((c, i) => {
        const on = !!fav && fav.set.has(i);
        const title = c.title || `${t.chapter} ${i + 1}`;
        const tools = editing
          ? `<span class="ch-tools">` +
            iconButton("pencil", `${t.renameChapter}: ${title}`, `data-act="chrename:${i}"`) +
            iconButton("up", `${t.moveUp}: ${title}`, `data-act="up:${i}"${i === 0 ? " disabled" : ""}`) +
            iconButton("down", `${t.moveDown}: ${title}`, `data-act="down:${i}"${i === last ? " disabled" : ""}`) +
            iconButton("remove", `${t.remove}: ${title}`, `class="danger" data-act="remove:${i}"`) + `</span>`
          : fav
            ? iconButton(on ? "star" : "starOff", `${on ? t.favOff : t.favOn}: ${title}`, `class="star${on ? " on" : ""}" data-act="starch" data-key="${esc(fav.id)}" data-i="${i}" aria-pressed="${on}"`)
            : "";
        return `<li><span class="no">${i + 1}</span><span class="ch-title">${esc(title)}</span>` +
          `${"stuck" in c ? this._chip(t.stuckChip, "bad") : c.transcoding ? this._chip(t.transcoding, "warn") : ""}<span class="len">${esc(mmss(c.seconds))}</span>${tools}</li>`;
      }).join("")}</ol>`;
    }

    // What a figure has to set: a creative one its name, live mode and shuffling on
    // swap, every one its volume and how its favourites play; a bought one its lock
    _figureSettings(f) {
      const t = this._t;
      const scope = `fig:${f.id}`;
      const values = this._saved(scope);
      const levels = [{ value: "box", label: t.figVolumeBox }, ...Array.from({ length: VOLUME_LEVELS }, (_, i) => ({ value: String(i + 1), label: `${this._fmt(i + 1)} / ${this._fmt(VOLUME_LEVELS)}` }))];
      const rows = [];
      if ("name" in values) rows.push(this._row(scope, "name", t.c_name, t.h_c_name, { text: {} }));
      if ("live" in values) rows.push(this._row(scope, "live", t.c_live, t.h_c_live, { boolean: {} }));
      rows.push(this._row(scope, "volume", t.figVolume, t.figVolumeHint, { select: { mode: "dropdown", options: levels } }));
      if ("locked" in values) rows.push(this._row(scope, "locked", t.lockSwitch, t.lockHint, { boolean: {} }));
      // The account's own mode is named in the first choice
      const own = this._figureEntry(f.id);
      const account = own?.preferences?.favourites_mode || "first";
      const modes = [{ value: "account", label: fill(t.favMode_account, { m: t[`favMode_${account}`] }) }, ...FAV_MODES.map((m) => ({ value: m, label: t[`favMode_${m}`] }))];
      rows.push(this._row(scope, "favourites_mode", t.favMode, t.favModeHint, { select: { mode: "dropdown", options: modes } }));
      if ("shuffle_on_swap" in values) rows.push(this._row(scope, "shuffle_on_swap", t.shuffleSwap, t.shuffleSwapHint, { boolean: {} }));
      const owner = own?.entry_id;
      const counts = this._counts(owner);
      const limits = [this._row(scope, "blocked", t.blockSwitch, t.blockHint, { boolean: {} }), ...this._limitRows(scope, f.limit, counts)];
      // Whose settings count: a Tune's wherever it lies, a figure's only while it plays its own
      const on = f.kind !== "tune" ? this._tuneOn(f.id) : null;
      const album = !on && f.kind === "creative" ? this._albumOn(f.id) : null;
      const note = f.kind === "tune" ? this._alert(t.tuneSettings)
        : f.kind === "album" ? this._alert(t.albumSettings)
          : on ? this._alert(fill(t.tuneSettingsOn, { t: on.title }))
            : album && album.state !== "changed" ? this._alert(fill(t.albumSettingsOn, { t: album.album.name })) : "";
      return note + this._section(t.vSettings, rows.join(""), { cls: "rows" }) +
        this._section(t.limitFigure, (counts ? "" : this._alertHelp("info", t.limitNoStats, t.limitNoStatsHelp)) + limits.join(""),
          { cls: "rows", help: t.limitFigureHint });
    }

    _tuneOn(id) {
      return (this._library?.tunes || []).find((x) => x.assigned.includes(id)) || null;
    }

    _tunesFor(id) {
      return (this._library?.tunes || []).filter((x) => x.suitable.includes(id) && !x.assigned.includes(id));
    }

    // A bought Tune on the figure, or the Tunes that fit it to lay one on
    _tuneView(f) {
      const t = this._t;
      const on = this._tuneOn(f.id);
      const busy = this._tuneBusy === f.id;
      const help = f.kind === "creative" ? t.tuneHintCreative : t.tuneHint;
      if (on) {
        return this._section(t.tune, `<div>${esc(fill(t.tuneOn, { t: on.title }))}</div>`,
          { help, actions: this._btn(`tuneoff:${f.id}`, t.tuneRemove, "close", { disabled: busy }) });
      }
      const fits = this._tunesFor(f.id);
      const options = fits.map((x) => ({ value: x.id, label: x.remaining != null ? `${x.title} (${fill(t.tuneLeft, { n: this._fmt(x.remaining) })})` : x.title }));
      const form = this._formSlot(`tune:${f.id}`, [{ name: "tune", label: t.tunePick, required: true, selector: { select: { mode: "dropdown", options } } }],
        { tune: this._tunePick[f.id] || fits[0]?.id }, (v) => { this._tunePick[f.id] = v.tune; });
      return this._section(t.tune, form, { help, actions: this._btn(`tuneon:${f.id}`, t.tuneAssign, "check", { look: "filled", disabled: busy }) });
    }

    // Where a Tune lies, and the figures it may be laid on: from here as from the figure
    _placeView(f) {
      const t = this._t;
      const busy = !!this._tuneBusy;
      const name = (id) => this._figure(id)?.name || id;
      const on = f.assigned.map((id) => `<div class="item"><div class="main" role="button" tabindex="0" data-act="openfig" data-key="${esc(id)}">` +
        `${this._pic(this._figure(id)?.image_url)}<div class="text"><span class="headline">${esc(name(id))}</span></div></div>` +
        this._btn(`tuneoff:${id}`, t.tuneRemove, "close", { disabled: busy }) + `</div>`).join("");
      const fits = f.suitable.filter((id) => !f.assigned.includes(id) && this._figure(id));
      const free = f.remaining == null || f.remaining > 0;
      const rows = fits.map((id) => {
        const other = this._tuneOn(id);
        return `<div class="item"><div class="main" role="button" tabindex="0" data-act="openfig" data-key="${esc(id)}">` +
          `${this._pic(this._figure(id)?.image_url)}<div class="text"><span class="headline">${esc(name(id))}</span>` +
          `${other ? `<span class="supporting">${esc(fill(t.tuneNamed, { t: other.title }))}</span>` : ""}</div></div>` +
          this._btn(`tuneplace:${id}`, t.tuneAssign, "check", { look: "filled", disabled: busy || !free || !!other, data: ` data-tune="${esc(f.tune_id)}"` }) + `</div>`;
      }).join("");
      const left = f.remaining != null ? `<div class="tune-left muted small">${esc(fill(t.tuneLeft, { n: this._fmt(f.remaining) }))}</div>` : "";
      return this._figureHead(f) +
        this._section(t.tuneLiesOn, on || `<div class="item muted">${esc(t.tuneNotLaid)}</div>`, { cls: "list" }) +
        this._section(t.tuneFits, left + (rows || `<div class="item muted">${esc(t.tuneFitsNone)}</div>`),
          { cls: "list", help: t.tuneHintCreative });
    }

    async _setTune(id, tuneId) {
      if (!this._hass || this._tuneBusy) return;
      this._tuneBusy = id;
      this._note = null;
      this._render();
      let toTop = false;
      try {
        const answer = await this._hass.callWS({ type: "storybox_plus/figure/tune", tonie_id: id, tune_id: tuneId });
        this._library.tunes = answer.tunes;
        // A creative figure plays other chapters now; a bought one keeps its own as they were
        if (answer.figure?.kind === "creative") this._replaceTonie(answer.figure);
        // The Tune stands among the figures too: where it lies is read anew with the library
        this._loadLibrary();
        // Laid on from the end of Add, the Tune now stands at its top: show it there
        toTop = !!tuneId && this._figView === "add";
      } catch (err) {
        this._note = this._error(err);
      }
      this._tuneBusy = null;
      this._render();
      if (toTop) this.shadowRoot.getElementById("sheet")?.scrollIntoView({ block: "start", behavior: "smooth" });
    }

    // ------------------------------------------------------------ creative albums

    _albums() {
      return this._library?.albums || [];
    }

    _albumById(id) {
      return this._albums().find((a) => a.id === id) || null;
    }

    // The album put on a creative figure and how the figure holds it ("current", "outdated",
    // "changed"); null without one
    _albumOn(tonieId) {
      const album = this._albums().find((a) => a.placed?.[tonieId]);
      return album ? { album, state: album.placed[tonieId] } : null;
    }

    // The albums of the figure's account that can be laid on: with files, none missing
    _albumsFor(tonieId) {
      const entry = this._figureEntry(tonieId)?.entry_id;
      return this._albums().filter((a) => (!entry || a.entry_id === entry) && a.items.length && !a.missing.length);
    }

    // The album chosen to lay on a figure: the one picked while it fits, else the first
    _albumPicked(tonieId) {
      const fits = this._albumsFor(tonieId);
      return (fits.find((a) => a.id === this._albumPick[tonieId]) || fits[0])?.id;
    }

    _albumBusyOn(tonieId) {
      const up = this._uploads[tonieId];
      return !!up && !up.error;
    }

    // A question before laying on, taking off or deleting, with its two answers
    _albumAskHtml(text, yesAct, yes, kind = "warning") {
      return `<div class="clear-ask"><ha-alert alert-type="${kind}">${esc(text)}</ha-alert>` +
        `<div class="bar-row">${this._btn("album:askno", this._t.cancel, "close", { look: "filled" })}${this._btn(yesAct, yes, "check", { look: "danger" })}</div></div>`;
    }

    // On the page of a creative figure that holds an album: what plays, and what can be done
    _albumOnSection(f, on) {
      const t = this._t;
      const busy = this._albumBusyOn(f.id);
      const ask = this._albumAsk;
      let body = this._alertHelp("info", fill(t.albumPlays, { t: on.album.name }), t.albumPlaysHelp);
      if (on.state === "outdated") body += this._alert(t.albumOutdated, "warning");
      body += this._stuckAlert(f.chapters, [f.id]);
      if (ask?.kind === "off" && ask.tonie === f.id) {
        body += this._albumAskHtml(fill(t.albumRemoveAsk, { n: this._fmt(f.chapters.length), f: f.name }), `album:offyes:${f.id}`, t.albumRemove);
      }
      const actions = `<ha-button appearance="plain" data-act="openfig" data-key="${esc(on.album.key)}">${esc(t.albumOpen)}</ha-button>` +
        this._btn(`album:off:${f.id}`, t.albumRemove, "close", { disabled: busy }) +
        (on.state === "outdated" ? this._btn(`album:lay:${f.id}`, t.albumUpdate, "refresh", { look: "filled", disabled: busy, data: ` data-album="${esc(on.album.id)}"` }) : "");
      return this._progressHtml(f) + this._section(t.kind1_album, body, { actions });
    }

    // Chapters the cloud does not finish converting ("stuck": true when the library keeps the
    // file): a button per creative figure to upload them again, else what to do by hand
    _stuckAlert(chapters, figures) {
      const t = this._t;
      const stuck = chapters.filter((c) => "stuck" in c);
      if (!stuck.length) return "";
      const some = stuck.filter((c) => c.stuck).length;
      let text = stuck.length === 1 ? t.stuckOne : fill(t.stuckMany, { n: this._fmt(stuck.length) });
      if (!some) text += ` ${t.stuckManual}`;
      else if (some < stuck.length) text += ` ${t.stuckSome}`;
      const buttons = some ? figures.map((id) => this._btn(`again:${id}`, t.stuckAgain, "refresh", { disabled: this._albumBusyOn(id) })).join("") : "";
      return this._alertHelp("warning", text, t.stuckHelp, buttons);
    }

    // Above the chapters of a figure whose album chapters were changed elsewhere
    _albumChangedAlert(f, on) {
      const t = this._t;
      const busy = this._albumBusyOn(f.id);
      const ask = this._albumAsk;
      if (ask?.kind === "lay" && ask.tonie === f.id) {
        return this._albumAskHtml(fill(t.albumLayAsk, { f: f.name, n: this._fmt(f.chapters.length) }), `album:layyes:${f.id}`, t.albumLayYes);
      }
      return this._alertHelp("warning", fill(t.albumChanged, { t: on.album.name }), "",
        this._btn(`album:forget:${f.id}`, t.albumForget, "", { disabled: busy }) +
        this._btn(`album:lay:${f.id}`, t.albumRestore, "", { disabled: busy, data: ` data-album="${esc(on.album.id)}"` }));
    }

    // In Add of a creative figure: an album to lay on
    _albumLaySection(f) {
      const t = this._t;
      const fits = this._albumsFor(f.id);
      if (!fits.length) return this._section(t.kind1_album, `<div class="muted">${esc(t.albumNoneFits)}</div>`, { help: t.albumLayHint });
      const busy = this._albumBusyOn(f.id);
      const ask = this._albumAsk;
      const body = ask?.kind === "lay" && ask.tonie === f.id
        ? this._albumAskHtml(fill(t.albumLayAsk, { f: f.name, n: this._fmt(f.chapters.length) }), `album:layyes:${f.id}`, t.albumLayYes)
        : this._formSlot(`albumpick:${f.id}`, [{ name: "album", label: t.albumPick, required: true,
          selector: { select: { mode: "dropdown", options: fits.map((a) => ({ value: a.id, label: a.name })) } } }],
        { album: this._albumPicked(f.id) }, (v) => { this._albumPick[f.id] = v.album; });
      // The button names no album: a pick does not redraw it, so the click reads the pick
      return this._section(t.kind1_album, body, { help: t.albumLayHint,
        actions: this._btn(`album:lay:${f.id}`, t.albumLay, "album", { look: "filled", disabled: busy || !!ask }) });
    }

    // On the page of an album: where it lies, and the creative figures it can be laid on
    _albumPlaceView(f) {
      const t = this._t;
      const a = this._albumById(f.album_id);
      if (!a) return this._errHtml({ text: t.e_unknown_album, detail: "" });
      const ask = this._albumAsk;
      const figures = (this._library.tonies || []).filter((x) => x.kind === "creative" && this._figureEntry(x.id)?.entry_id === a.entry_id);
      const ready = a.items.length && !a.missing.length;
      const rows = figures.map((x) => {
        const busy = this._albumBusyOn(x.id);
        const state = a.placed?.[x.id];
        const other = this._tuneOn(x.id)?.title || (!state ? this._albumOn(x.id)?.album.name : null);
        const up = this._uploads[x.id];
        const sub = [state ? t[`albumState_${state}`] : "", other ? fill(t.albumOther, { t: other }) : "",
          up?.album && !up.error ? this._progressText(up) : ""].filter(Boolean).join(" · ");
        let end;
        if (state === "current") end = this._btn(`album:off:${x.id}`, t.albumRemove, "close", { disabled: busy || this._albumBusy });
        else if (state) end = this._btn(`album:lay:${x.id}`, state === "outdated" ? t.albumUpdateShort : t.albumRestore, "refresh", { look: "filled", disabled: busy || !ready, data: ` data-album="${esc(a.id)}"` });
        else end = this._btn(`album:lay:${x.id}`, t.albumLay, "album", { look: "filled", disabled: busy || !ready || !!this._tuneOn(x.id), data: ` data-album="${esc(a.id)}"` });
        let html = `<div class="item"><div class="main" role="button" tabindex="0" data-act="openfig" data-key="${esc(x.id)}">` +
          `${this._pic(x.image_url)}<div class="text"><span class="headline">${esc(x.name)}</span>${sub ? `<span class="supporting">${esc(sub)}</span>` : ""}</div></div>${end}</div>`;
        if (ask?.tonie === x.id && ask.kind === "lay") html += this._albumAskHtml(fill(t.albumLayAsk, { f: x.name, n: this._fmt(x.chapters.length) }), `album:layyes:${x.id}`, t.albumLayYes);
        if (ask?.tonie === x.id && ask.kind === "off") html += this._albumAskHtml(fill(t.albumRemoveAsk, { n: this._fmt(x.chapters.length), f: x.name }), `album:offyes:${x.id}`, t.albumRemove);
        if (up?.album && up.error) html += this._progressHtml(x);
        return html;
      }).join("");
      const missing = a.missing.length ? this._alert(fill(t.albumMissing, { n: this._fmt(a.missing.length) }), "warning") : "";
      return this._figureHead(f) + missing +
        this._section(t.albumFigures, rows || `<div class="item muted">${esc(t.tuneFitsNone)}</div>`, { cls: "list", help: t.albumFiguresHelp });
    }

    // What laying an album on does now
    _progressText(up) {
      const t = this._t;
      return up.stage === "upload" ? fill(t.albumUploading, { name: up.name, n: this._fmt(up.done + 1), m: this._fmt(up.total) })
        : up.stage === "clear" ? t.albumClear : up.stage === "arrange" ? t.albumArrange : t.albumStart;
    }

    // The album as it is being changed: saved values, or the changes typed
    _albumDraftOf(a) {
      return this._albumDraft[a.id] || { name: a.name, items: [...a.items], genre: a.genre?.key || "", age: a.min_age ?? "", language: a.language || "" };
    }

    _albumChanged(a) {
      const d = this._albumDraft[a.id];
      if (!d) return false;
      return d.name.trim() !== a.name || d.items.join() !== a.items.join() || (d.genre || "") !== (a.genre?.key || "") ||
        String(d.age ?? "") !== String(a.min_age ?? "") || (d.language || "") !== (a.language || "");
    }

    _setAlbumDraft(a, changes) {
      this._albumDraft[a.id] = { ...this._albumDraftOf(a), ...changes };
    }

    // On the page of an album: its name, picture, genre, age and language, and its files
    _albumEditView(f) {
      const t = this._t;
      const a = this._albumById(f.album_id);
      if (!a) return this._errHtml({ text: t.e_unknown_album, detail: "" });
      const d = this._albumDraftOf(a);
      const busy = this._albumBusy;
      const c = this._library.choices || { genres: [], ages: [], languages: [] };
      // What the account's Tonies and Tunes carry, and the album's own value even if none does
      const genres = c.genres.map((g) => ({ value: g.key, label: g.title }));
      if (a.genre && !genres.some((g) => g.value === a.genre.key)) genres.push({ value: a.genre.key, label: a.genre.title || a.genre.key });
      const ages = [...new Set([...c.ages.map((x) => x.age), ...(Number.isFinite(a.min_age) ? [a.min_age] : [])])].sort((x, y) => x - y)
        .map((age) => ({ value: String(age), label: fill(age === 1 ? t.sggAge1 : t.sggAgeN, { n: this._fmt(age) }) }));
      const languages = [...new Set([...c.languages.map((x) => x.language), ...(a.language ? [a.language] : [])])]
        .map((l) => ({ value: l, label: this._langName(l) }));
      // All three are optional: cleared, the album counts like a Tonie without them
      const select = (name, label, options) => ({ name, label, required: false, selector: { select: { mode: "dropdown", options } } });
      const details = this._formSlot(`albumdetails:${a.id}`, [
        { name: "name", label: t.albumName, required: true, selector: { text: {} } },
        select("genre", t.albumGenre, genres), select("age", t.albumAge, ages), select("language", t.albumLanguage, languages),
      ], { name: d.name, genre: d.genre || undefined, age: d.age === "" || d.age === null ? undefined : String(d.age), language: d.language || undefined },
      (v) => {
        this._setAlbumDraft(a, { name: v.name ?? "", genre: v.genre || "", age: v.age ?? "", language: v.language || "" });
        // The save buttons follow; the field being typed in keeps its focus (see _update)
        this._update();
      });
      const picture = `<div class="album-pic">${a.image_url ? this._pic(a.image_url) : `<span class="muted">${esc(t.albumPictureNone)}</span>`}</div>`;
      const picActions = this._btn(`album:img:${a.id}`, t.albumPictureUpload, "image", { disabled: busy }) +
        (a.image_url ? this._btn(`album:imgrm:${a.id}`, t.albumPictureRemove, "remove", { disabled: busy }) : "");
      // The files in order, each with its tools
      const last = d.items.length - 1;
      const library = this._library.collection || [];
      const byId = new Map(library.map((i) => [i.id, i]));
      const files = d.items.length ? `<ol class="chapters editing">${d.items.map((id, i) => {
        const item = byId.get(id);
        const title = item?.title || t.albumFileMissing;
        return `<li><span class="no">${i + 1}</span><span class="ch-title${item ? "" : " muted"}">${esc(title)}</span>` +
          `${item ? "" : this._chip(t.albumFileMissing, "warn")}<span class="ch-tools">` +
          iconButton("up", `${t.moveUp}: ${title}`, `data-act="album:up:${i}" data-key="${esc(a.id)}"${i === 0 || busy ? " disabled" : ""}`) +
          iconButton("down", `${t.moveDown}: ${title}`, `data-act="album:down:${i}" data-key="${esc(a.id)}"${i === last || busy ? " disabled" : ""}`) +
          iconButton("remove", `${t.remove}: ${title}`, `class="danger" data-act="album:rm:${i}" data-key="${esc(a.id)}"${busy ? " disabled" : ""}`) + `</span></li>`;
      }).join("")}</ol>` : `<div class="muted">${esc(t.albumNoFiles)}</div>`;
      // Files of the library not in the album yet
      const inAlbum = new Set(d.items);
      const free = library.filter((i) => !inAlbum.has(i.id));
      const picked = (this._albumAdd[a.id] || []).filter((id) => byId.has(id) && !inAlbum.has(id));
      const add = !library.length ? `<div class="muted">${esc(t.collEmptyAdd)}</div>`
        : !free.length ? `<div class="muted">${esc(t.albumAllIn)}</div>`
          : this._formSlot(`albumadd:${a.id}`, [{ name: "files", label: t.collPick, required: true,
            selector: { select: { multiple: true, mode: "list", options: this._libraryOptions(free) } } }],
          { files: picked }, (v) => { this._albumAdd[a.id] = v.files || []; });
      const changed = this._albumChanged(a);
      const save = this._btn(`album:cancel:${a.id}`, t.cancel, "close", { disabled: busy || !changed }) +
        this._btn(`album:save:${a.id}`, t.save, "check", { look: "filled", disabled: busy || !changed || !d.name.trim() });
      const ask = this._albumAsk;
      const del = ask?.kind === "del" && ask.album === a.id
        ? this._albumAskHtml(fill(t.albumDeleteAsk, { t: a.name }), `album:delyes:${a.id}`, t.albumDelete, "error")
        : `<div class="bar-row">${this._btn(`album:del:${a.id}`, t.albumDelete, "remove", { look: "danger", disabled: busy })}</div>`;
      return this._section(t.albumDetails, details, { help: t.albumDetailsHelp, actions: save }) +
        this._section(t.albumPicture, picture, { help: t.albumPictureHelp, actions: picActions }) +
        this._section(t.albumFilesTitle, files, { help: t.albumFilesHelp, actions: save }) +
        this._section(t.albumAddFiles, add, { actions: free.length ? this._btn(`album:add:${a.id}`, t.add, "plus", { disabled: busy }) : "" }) +
        del;
    }

    // In the library: the creative albums, and a new one
    _albumsSection() {
      const t = this._t;
      const albums = this._albums();
      const busy = this._albumBusy;
      const rows = albums.map((a) => {
        const f = this._figure(a.key);
        const holds = Object.entries(a.placed || {}).filter(([, s]) => s !== "changed").map(([id]) => this._figure(id)?.name || id);
        const sub = [fill(a.items.length === 1 ? t.albumFiles1 : t.albumFilesN, { n: this._fmt(a.items.length) }),
          holds.length ? fill(t.albumLiesOn, { f: holds.join(", ") }) : t.albumNotLaid].map(esc).join(" · ");
        return this._item("openfig", a.key, this._pic(f?.image_url || a.image_url), a.name, sub);
      }).join("") || `<div class="item muted">${esc(t.albumsNone)}</div>`;
      const form = this._albumNew !== null
        ? `<div class="form-row">${this._formSlot("albumnew", [{ name: "name", label: t.albumName, required: true, selector: { text: {} } }],
          { name: this._albumNew }, (v) => { this._albumNew = v.name || ""; }, { enter: "album:newok" })}` +
          `${this._btn("album:newok", t.albumCreate, "check", { look: "filled", disabled: busy })}${this._btn("album:newno", t.cancel, "close", { disabled: busy })}</div>`
        : "";
      return this._section(t.albums, form + rows, { cls: "list", help: t.albumsHelp,
        actions: this._btn("album:new", t.albumNew, "plus", { disabled: busy || this._albumNew !== null }) });
    }

    // Buttons of the creative albums: "album:verb:argument"
    _albumAction(act, el) {
      const [verb, arg = ""] = act.split(/:(.*)/s);
      const albumOf = (id) => this._albumById(id);
      switch (verb) {
        case "new":
          this._albumNew = "";
          break;
        case "newno":
          this._albumNew = null;
          break;
        case "newok":
          this._createAlbum();
          return;
        case "askno":
          this._albumAsk = null;
          break;
        case "lay": {
          // A figure with chapters that are not the album's own asks first
          const album = el?.dataset?.album || this._albumPicked(arg);
          const f = this._figure(arg);
          if (!album || !f) return;
          const own = this._albumOn(arg);
          if (f.chapters.length && !(own && own.album.id === album && own.state !== "changed")) {
            this._albumAsk = { kind: "lay", tonie: arg, album };
            break;
          }
          this._setAlbum(arg, album);
          return;
        }
        case "layyes": {
          const ask = this._albumAsk;
          this._albumAsk = null;
          if (ask?.tonie === arg) this._setAlbum(arg, ask.album);
          return;
        }
        case "off":
          this._albumAsk = { kind: "off", tonie: arg };
          break;
        case "offyes":
          this._albumAsk = null;
          this._setAlbum(arg, null);
          return;
        case "forget":
          this._setAlbum(arg, null, true);
          return;
        case "up":
        case "down":
        case "rm": {
          const a = albumOf(el?.dataset?.key);
          if (!a) return;
          const items = [...this._albumDraftOf(a).items];
          const i = Number(arg);
          if (verb === "rm") items.splice(i, 1);
          else {
            const j = verb === "up" ? i - 1 : i + 1;
            if (j < 0 || j >= items.length) return;
            [items[i], items[j]] = [items[j], items[i]];
          }
          this._setAlbumDraft(a, { items });
          break;
        }
        case "add": {
          const a = albumOf(arg);
          if (!a) return;
          const d = this._albumDraftOf(a);
          const picked = (this._albumAdd[arg] || []).filter((id) => this._collItem(id) && !d.items.includes(id));
          this._setAlbumDraft(a, { items: [...d.items, ...picked] });
          this._albumAdd[arg] = [];
          break;
        }
        case "cancel":
          delete this._albumDraft[arg];
          break;
        case "save":
          this._saveAlbum(arg);
          return;
        case "img":
          this._imageTarget = arg;
          this.shadowRoot.getElementById("albumimage")?.click();
          return;
        case "imgrm":
          this._albumCall({ type: "storybox_plus/album/image", album_id: arg, file_id: null });
          return;
        case "del":
          this._albumAsk = { kind: "del", album: arg };
          break;
        case "delyes":
          this._albumAsk = null;
          this._deleteAlbum(arg);
          return;
        default:
          return;
      }
      this._render();
    }

    // A change of an album; the library is read anew, because the figures show the album too
    async _albumCall(msg, done = null) {
      if (!this._hass || this._albumBusy) return null;
      this._albumBusy = true;
      this._note = null;
      this._render();
      let answer = null;
      try {
        answer = await this._hass.callWS(msg);
        await this._loadLibrary();
        if (done) this._done = { kind: "success", text: done };
      } catch (err) {
        this._note = this._error(err);
      }
      this._albumBusy = false;
      this._render();
      return answer;
    }

    async _createAlbum() {
      const name = String(this._albumNew || "").trim();
      const entry = this._loadedEntries()[0]?.entry_id;
      if (!name || !entry) return;
      const answer = await this._albumCall({ type: "storybox_plus/album/create", entry_id: entry, name });
      if (!answer?.album) return;
      this._albumNew = null;
      // The new album opens where its files are chosen
      this._go(`figures/list?key=${encodeURIComponent(answer.album.key)}&view=album`);
    }

    async _saveAlbum(id) {
      const a = this._albumById(id);
      const d = this._albumDraft[id];
      if (!a || !d) return;
      const genre = d.genre ? (this._library.choices?.genres || []).find((g) => g.key === d.genre) || (a.genre?.key === d.genre ? a.genre : { key: d.genre }) : null;
      const msg = { type: "storybox_plus/album/update", album_id: id, name: d.name.trim(), items: d.items,
        genre: genre ? { key: genre.key, title: genre.title || null } : null,
        min_age: d.age === "" || d.age === null ? null : Number(d.age), language: d.language || null };
      const answer = await this._albumCall(msg, this._t.albumSaved);
      if (answer) delete this._albumDraft[id];
      this._render();
    }

    async _deleteAlbum(id) {
      const a = this._albumById(id);
      if (!a) return;
      const answer = await this._albumCall({ type: "storybox_plus/album/remove", album_id: id });
      if (answer !== null || !this._note) {
        delete this._albumDraft[id];
        this._go("figures/collection");
      }
    }

    // The picture goes to Home Assistant's upload first, then to the album
    async _uploadAlbumImage(id, file) {
      if (!this._hass || this._albumBusy) return;
      try {
        const form = new FormData();
        form.append("file", file);
        const resp = await this._hass.fetchWithAuth("/api/file_upload", { method: "POST", body: form });
        if (!resp.ok) throw { code: resp.status === 413 ? "image_too_large" : "upload_failed", message: `HTTP ${resp.status}` };
        const { file_id } = await resp.json();
        await this._albumCall({ type: "storybox_plus/album/image", album_id: id, file_id });
      } catch (err) {
        this._note = this._error(err);
        this._render();
      }
    }

    // Laying an album on, bringing it up to date or taking it off: the integration reports the
    // stages until done or failed, as for a link
    async _setAlbum(tonieId, albumId, forget = false) {
      if (!this._hass || this._albumBusyOn(tonieId)) return;
      const t = this._t;
      const up = { total: 0, done: 0, name: "", error: null, album: true, stage: "start", unsub: null };
      this._uploads[tonieId] = up;
      this._note = null;
      this._render();
      const end = () => {
        if (up.unsub) up.unsub();
        up.unsub = null;
      };
      const name = this._figure(tonieId)?.name || "";
      try {
        const msg = { type: "storybox_plus/figure/album", tonie_id: tonieId, album_id: albumId };
        if (forget) msg.forget = true;
        up.unsub = await this._hass.connection.subscribeMessage(async (ev) => {
          if (ev.stage === "done") {
            end();
            if (ev.figure) this._replaceTonie(ev.figure);
            if (this._uploads[tonieId] === up) delete this._uploads[tonieId];
            if (!forget) this._done = { kind: "success", text: fill(albumId ? t.albumLaid : t.albumTakenOff, { f: name }) };
            await this._loadLibrary();
          } else if (ev.stage === "error") {
            up.error = this._error({ code: ev.code, message: ev.message });
            end();
            this._loadLibrary();
          } else {
            up.stage = ev.stage;
            if (ev.name) up.name = ev.name;
            if (Number.isFinite(ev.total)) up.total = ev.total;
            if (Number.isFinite(ev.done)) up.done = ev.done;
          }
          this._render();
        }, msg, { resubscribe: false });
      } catch (err) {
        up.error = this._error(err);
        this._render();
      }
    }

    // Stuck chapters of a creative figure go to the cloud again, from the library
    async _uploadAgain(tonieId) {
      if (!this._hass || this._albumBusyOn(tonieId)) return;
      const up = { total: 0, done: 0, name: "", error: null, again: true };
      this._uploads[tonieId] = up;
      this._note = null;
      this._render();
      try {
        this._replaceTonie(await this._hass.callWS({ type: "storybox_plus/chapters/upload_again", tonie_id: tonieId }));
        if (this._uploads[tonieId] === up) delete this._uploads[tonieId];
        this._done = { kind: "success", text: this._t.stuckDone };
        await this._loadLibrary();
      } catch (err) {
        up.error = this._error(err);
      }
      this._render();
    }

    // What a running upload, or a chapter fetched from a link, is doing right now
    _progressHtml(f) {
      const t = this._t;
      const up = this._uploads[f.id];
      if (!up) return "";
      if (up.error) {
        return this._alertHelp("error", up.error.text, up.error.detail ? `${t.errDetail}: ${up.error.detail}` : "",
          `<ha-button slot="action" appearance="plain" data-act="dismiss:${esc(f.id)}">${esc(t.dismiss)}</ha-button>`);
      }
      let text;
      if (up.again) text = t.stuckBusy;
      else if (up.album) text = this._progressText(up);
      else if (!up.link) text = fill(t.uploading, { name: up.name, n: this._fmt(up.done + 1), m: this._fmt(up.total) });
      else if (up.stage === "upload") text = fill(t.linkUpload, { name: up.name });
      else if (up.stage === "convert") text = fill(t.linkConvert, { name: up.name });
      else if (up.stage === "download") text = fill(up.pct == null ? t.linkFetch : t.linkFetchPct, { name: up.name, p: this._fmt(up.pct) });
      else text = t.linkProbe;
      return `<ha-alert alert-type="info">${esc(text)}</ha-alert>`;
    }

    // Chapters added to a creative figure: files, a YouTube link, a text Piper speaks
    _addView(f) {
      const t = this._t;
      const lib = this._library;
      const busy = !!this._uploads[f.id] && !this._uploads[f.id].error;
      let html = this._progressHtml(f);
      // A Tune on the figure is what plays: first; one to lay on comes after the other ways
      const tuneOn = this._tuneOn(f.id);
      const tune = tuneOn || this._tunesFor(f.id).length ? this._tuneView(f) : "";
      if (tuneOn) html += tune;
      // A creative album on the figure owns its chapters: nothing else is added meanwhile
      const albumOn = !tuneOn ? this._albumOn(f.id) : null;
      if (albumOn && albumOn.state !== "changed") return html + this._albumOnSection(f, albumOn);
      if (!tuneOn) html += this._albumLaySection(f);
      html += this._section(t.upload, `<div class="muted">${esc(t.uploadLine)}</div>`,
        { help: t.uploadHint, actions: this._btn(`upload:${f.id}`, t.uploadFiles, "upload", { look: "filled", disabled: busy }) });
      // Links need the Media Fetcher app, a text a Piper voice
      if (lib.fetcher === false) html += this._section(t.fromLink, this._alertHelp("info", t.fetcherMissing, this._overview?.fetcher_setting ? t.fetcherHelpAddress : t.fetcherHelp), { help: t.linkHint });
      else {
        const link = this._link[f.id] || "";
        html += this._section(t.fromLink, this._formSlot(`link:${f.id}`, [{ name: "url", label: t.linkPlaceholder, required: true, selector: { text: { type: "url" } } }],
          { url: link }, (v) => { this._link[f.id] = v.url || ""; }, { enter: `linkadd:${f.id}` }),
        { help: t.linkHint, actions: this._btn(`linkadd:${f.id}`, t.add, "check", { look: "filled", disabled: busy }) });
      }
      html += this._collectionAdd(f, busy);
      if (!lib.speech) html += this._section(t.fromText, this._alertHelp("info", t.speechMissing, t.speechHelp), { help: t.textHint });
      else {
        const sp = this._speak[f.id] || {};
        const body = sp.busy
          ? `<ha-alert alert-type="info">${esc(t.textBusy)}</ha-alert>`
          : this._formSlot(`speak:${f.id}`, [
            { name: "title", label: t.textTitle, selector: { text: {} } },
            { name: "text", label: t.textBody, required: true, selector: { text: { multiline: true } } },
          ], { title: sp.title || "", text: sp.text || "" }, (v) => { this._speak[f.id] = { ...sp, title: v.title || "", text: v.text || "" }; });
        html += this._section(t.fromText, body, { help: t.textHint, actions: this._btn(`speakadd:${f.id}`, t.add, "check", { look: "filled", disabled: !!sp.busy }) });
      }
      // Ready-made content from a code goes onto this figure
      const c = this._code;
      const code = this._formSlot(`code:${f.id}`, [{ name: "token", label: t.codePlaceholder, required: true, selector: { text: {} } }],
        { token: c.tonie === f.id ? c.token : "" }, (d) => { this._code = { ...this._code, tonie: f.id, token: d.token || "" }; }, { enter: `codeadd:${f.id}` });
      html += this._section(t.fromCode, code, { help: t.codeHint, actions: this._btn(`codeadd:${f.id}`, t.add, "check", { look: "filled", disabled: c.busy }) });
      return tuneOn ? html : html + tune;
    }

    // Buttons of the figures: "verb:argument"
    _chapterAction(verb, arg) {
      const edit = this._edit;
      switch (verb) {
        case "edit": {
          const f = this._figure(arg);
          if (f) this._edit = { id: f.id, chapters: f.chapters.map((c) => ({ ...c })), saving: false };
          break;
        }
        case "chcancel":
          if (edit?.saving) return;
          this._edit = null;
          break;
        case "chsave":
          this._saveChapters();
          return;
        case "again":
          this._uploadAgain(arg);
          return;
        case "up":
        case "down": {
          if (!edit || edit.saving) return;
          const i = Number(arg);
          const j = verb === "up" ? i - 1 : i + 1;
          if (i < 0 || j < 0 || i >= edit.chapters.length || j >= edit.chapters.length) return;
          [edit.chapters[i], edit.chapters[j]] = [edit.chapters[j], edit.chapters[i]];
          break;
        }
        case "chrename": {
          if (!edit || edit.saving) return;
          const i = Number(arg);
          if (!edit.chapters[i]) return;
          edit.renaming = i;
          edit.renameTitle = edit.chapters[i].title || "";
          break;
        }
        case "chrenameok": {
          if (!edit || !Number.isInteger(edit.renaming)) return;
          const title = String(edit.renameTitle || "").trim();
          if (title) edit.chapters[edit.renaming] = { ...edit.chapters[edit.renaming], title };
          edit.renaming = null;
          break;
        }
        case "chrenamecancel":
          if (edit) edit.renaming = null;
          break;
        case "clearall":
          if (!edit || edit.saving || !edit.chapters.length) return;
          edit.clearStep = 1;
          break;
        case "clearyes":
          if (!edit || edit.saving || !edit.clearStep) return;
          if (edit.clearStep === 1) edit.clearStep = 2;
          else {
            edit.clearStep = 0;
            edit.chapters = [];
          }
          break;
        case "clearno":
          if (edit) edit.clearStep = 0;
          break;
        case "sorttitle":
          if (!edit || edit.saving) return;
          edit.chapters.sort((a, b) => String(a.title).localeCompare(String(b.title), this._lang, { numeric: true, sensitivity: "base" }));
          break;
        case "shuffle": {
          if (!edit || edit.saving || edit.chapters.length < 2) return;
          // Fisher-Yates; a shuffle that came out unchanged is shuffled again
          const before = edit.chapters.map((c) => c.id).join();
          do {
            for (let i = edit.chapters.length - 1; i > 0; i--) {
              const j = Math.floor(Math.random() * (i + 1));
              [edit.chapters[i], edit.chapters[j]] = [edit.chapters[j], edit.chapters[i]];
            }
          } while (edit.chapters.map((c) => c.id).join() === before);
          break;
        }
        case "remove":
          if (!edit || edit.saving) return;
          edit.chapters.splice(Number(arg), 1);
          break;
        case "upload":
          if (this._uploads[arg] && !this._uploads[arg].error) return;
          delete this._uploads[arg];
          this._uploadTarget = arg;
          this.shadowRoot.getElementById("upload")?.click();
          return;
        case "linkadd":
          this._fetchLink(arg);
          return;
        case "speakadd":
          this._addFromText(arg);
          return;
        default:
          return;
      }
      this._render();
    }

    async _saveChapters() {
      const edit = this._edit;
      if (!edit || edit.saving || !this._hass) return;
      edit.saving = true;
      this._note = null;
      this._render();
      // The chapters go only when they changed, because every change makes the cloud convert
      const before = this._figure(edit.id);
      try {
        const ids = edit.chapters.map((c) => c.id);
        // Only the names that changed go along
        const oldTitles = Object.fromEntries((before?.chapters || []).map((c) => [c.id, c.title]));
        const titles = Object.fromEntries(edit.chapters.filter((c) => c.title && c.title !== oldTitles[c.id]).map((c) => [c.id, c.title]));
        if (!before || ids.join() !== before.chapters.map((c) => c.id).join() || Object.keys(titles).length) {
          const msg = { type: "storybox_plus/chapters/arrange", tonie_id: edit.id, chapters: ids };
          if (Object.keys(titles).length) msg.titles = titles;
          this._replaceTonie(await this._hass.callWS(msg));
        }
        if (this._edit === edit) this._edit = null;
      } catch (err) {
        edit.saving = false;
        this._note = this._error(err);
      }
      this._render();
    }

    // The files go to Home Assistant first (its own upload endpoint keeps them until
    // taken), then the integration keeps each in the library, or moves it into the
    // cloud and appends the chapter to the figure
    async _uploadFiles(id, files) {
      if (!this._hass) return;
      const take = id === COLLECTION
        ? async (file_id, title) => {
          this._library.collection = (await this._hass.callWS({ type: "storybox_plus/collection/add", file_id, title })).collection;
        }
        : async (file_id, title) => this._replaceTonie(await this._hass.callWS({ type: "storybox_plus/chapters/add", tonie_id: id, file_id, title }));
      await this._runSteps(id, files, (file) => file.name, async (file) => {
        const form = new FormData();
        form.append("file", file);
        const resp = await this._hass.fetchWithAuth("/api/file_upload", { method: "POST", body: form });
        if (!resp.ok) throw { code: resp.status === 413 ? "too_large" : "upload_failed", message: `HTTP ${resp.status}` };
        const { file_id } = await resp.json();
        await take(file_id, file.name.replace(/\.[^.]+$/, ""));
      });
      this._render();
    }

    // Runs one step per item, one after the other, with the progress under the id;
    // the first error stops it and stays shown. True when every step went through.
    async _runSteps(id, items, nameOf, step) {
      const up = { total: items.length, done: 0, name: "", error: null };
      this._uploads[id] = up;
      for (const item of items) {
        up.name = nameOf(item);
        this._render();
        try {
          await step(item);
          up.done += 1;
        } catch (err) {
          up.error = this._error(err);
          break;
        }
      }
      if (up.error || this._uploads[id] !== up) return false;
      delete this._uploads[id];
      return true;
    }

    // The link goes to the integration, which fetches the audio through the Media
    // Fetcher app and appends the chapter; it reports the stages until done or failed
    async _fetchLink(id) {
      const url = (this._link[id] || "").trim();
      if (!url || !this._hass || (this._uploads[id] && !this._uploads[id].error)) return;
      const up = { total: 1, done: 0, name: "", error: null, link: true, stage: "probe", pct: null, unsub: null };
      this._uploads[id] = up;
      this._link[id] = "";
      this._render();
      const end = () => {
        if (up.unsub) up.unsub();
        up.unsub = null;
      };
      try {
        up.unsub = await this._hass.connection.subscribeMessage((ev) => {
          if (ev.stage === "done") {
            this._replaceTonie(ev.figure);
            end();
            if (this._uploads[id] === up) delete this._uploads[id];
            this._done = { kind: "success", text: fill(this._t.linkAdded, { name: up.name }) };
          } else if (ev.stage === "error") {
            up.error = this._error({ code: ev.code, message: ev.message });
            end();
          } else {
            up.stage = ev.stage;
            if (ev.title) up.name = ev.title;
            up.pct = ev.total ? Math.floor((ev.done / ev.total) * 100) : null;
          }
          this._render();
        }, { type: "storybox_plus/chapters/add_link", tonie_id: id, url }, { resubscribe: false });
      } catch (err) {
        up.error = this._error(err);
        this._render();
      }
    }

    // Piper speaks in Home Assistant; the integration uploads the recording as a chapter
    async _addFromText(id) {
      const sp = this._speak[id] || {};
      const text = String(sp.text || "").trim();
      if (!text || sp.busy || !this._hass) return;
      this._speak[id] = { ...sp, busy: true };
      this._note = null;
      this._render();
      const msg = { type: "storybox_plus/chapters/add_text", tonie_id: id, text };
      if (String(sp.title || "").trim()) msg.title = sp.title.trim();
      try {
        this._replaceTonie(await this._hass.callWS(msg));
        delete this._speak[id];
        this._done = { kind: "success", text: this._t.textAdded };
      } catch (err) {
        this._speak[id] = { ...sp, busy: false };
        this._note = this._error(err);
      }
      this._render();
    }

    // A star goes to the integration at once; the answer is kept, and every list that
    // shows the chapter follows: the figure, the box it stands on, the listening sums
    async _star(id, index, favourite) {
      if (!this._hass || !id || !Number.isInteger(index) || this._starBusy) return;
      this._note = null;
      // One star at a time: the lists show it as taken until the answer is there
      this._starBusy = true;
      this._update();
      try {
        const msg = { type: "storybox_plus/favourites/star", tonie_id: id, chapter: index };
        if (typeof favourite === "boolean") msg.favourite = favourite;
        const answer = await this._hass.callWS(msg);
        const fav = answer.favourites;
        const f = this._figure(id);
        if (f) f.favourites = fav;
        const set = new Set(fav?.chapters || []);
        for (const b of this._overview?.boxes || []) {
          const p = b.playback;
          if (p?.content_id !== answer.content_id) continue;
          (p.chapter_list || []).forEach((c, i) => { c.favourite = set.has(i); });
          if (p.favourites) p.favourites.chapters = [...set];
        }
        const same = (x) => x.tonie_id === id && x.chapter === index;
        for (const s of Object.values(this._stats)) {
          if (!s?.favourites) continue;
          s.favourites.hidden = s.favourites.hidden.filter((x) => !same(x));
          s.favourites.unheard = s.favourites.unheard.filter((x) => !same(x));
        }
        // How the box is steered and what the sums say changes with the star
        if (this._area === "boxes") this._loadOverview();
        if (this._area === "listening") this._loadStats(this._range);
      } catch (err) {
        this._note = this._error(err);
      }
      this._starBusy = false;
      this._render();
    }

    // The figure on a box plays everything until it is taken off, or follows its favourites again
    // Kept in Home Assistant: the answer is the box as it is then
    async _setKeepAwake(boxId, on) {
      if (!this._hass || this._ctlBusy) return;
      this._ctlError = null;
      try {
        this._replaceBox(await this._hass.callWS({ type: "storybox_plus/box/keep_awake", box_id: boxId, on }));
      } catch (err) {
        this._ctlError = { id: boxId, err };
      }
      this._update();
    }

    async _setEverything(boxId, suspended) {
      if (!this._hass || this._ctlBusy) return;
      this._ctlError = null;
      try {
        this._replaceBox(await this._hass.callWS({ type: "storybox_plus/box/favourites", box_id: boxId, suspended }));
      } catch (err) {
        this._ctlError = { id: boxId, err };
      }
      this._update();
    }

    // A favourite from the list of all favourites plays on the box its figure stands on
    // The figure goes with it: swapped on the box meanwhile, its chapter does not play another one's
    async _playChapter(boxId, index, figureId) {
      if (!this._hass || !boxId) return;
      this._note = null;
      try {
        await this._hass.callWS({ type: "storybox_plus/box/command", box_id: boxId, command: "chapter", value: index, tonie_id: figureId });
        await this._hass.callWS({ type: "storybox_plus/box/command", box_id: boxId, command: "play" });
      } catch (err) {
        this._note = this._error(err);
      }
      this._render();
    }

    // Every chapter with a star, figure by figure; one whose figure stands on a
    // Toniebox 2 that is online plays with a tap
    // ---- Lists of the user's own ----

    // Every list of the loaded accounts with its account, and the lists of each figure: built
    // once for the overview's lists as they are, so a long list of figures asks a map
    get _lists() {
      const entries = this._loadedEntries();
      const sources = entries.map((e) => e.lists);
      const known = this._listIndex?.sources;
      if (!known || known.length !== sources.length || known.some((x, i) => x !== sources[i])) {
        const all = entries.flatMap((e) => (e.lists || []).map((l) => ({ ...l, entry_id: e.entry_id })));
        const byFigure = new Map();
        for (const l of all) for (const id of l.tonies) byFigure.set(id, [...(byFigure.get(id) || []), l]);
        this._listIndex = { sources, all, byFigure };
      }
      return this._listIndex;
    }

    _listById(id) {
      return this._lists.all.find((l) => l.id === id) || null;
    }

    _listsOf(tonieId) {
      return this._lists.byFigure.get(tonieId) || [];
    }

    // The account of a figure: by its household, else by the box it stands on, else the first
    _figureEntry(tonieId) {
      const entries = this._loadedEntries();
      const f = this._figure(tonieId);
      // A creative album names the account that keeps it
      if (f?.entry_id) return entries.find((e) => e.entry_id === f.entry_id) || entries[0] || null;
      const byHome = f && entries.find((e) => (e.households || []).some((h) => h.id === f.household_id));
      const box = (this._overview?.boxes || []).find((b) => b.playback?.tonie_id === tonieId);
      return byHome || entries.find((e) => e.entry_id === box?.entry_id) || entries[0] || null;
    }

    // A list's icon: its own one, else the tag
    _listIcon(l) {
      return l.icon ? `<ha-icon icon="${esc(l.icon)}"></ha-icon>` : icon("tag");
    }

    // The lists of a figure as chips in its row: a few, then how many more
    _listChips(tonieId) {
      const lists = this._listsOf(tonieId);
      const room = this._narrow ? 1 : LIST_CHIPS;
      return lists.slice(0, room).map((l) => this._chip(l.name)).join("") +
        (lists.length > room ? this._chip(fill(this._t.listMore, { n: this._fmt(lists.length - room) })) : "");
    }

    // Beside a figure of the account (in the player, in its head): the tag, filled while it is
    // in a list; a click opens its lists. The player of the shared BoxView asks for it, with
    // what plays (contentId): while a Tune lies on the figure, the lists are the Tune's
    _figureTools(tonieId, contentId = tonieId) {
      const t = this._t;
      const n = this._listsOf(contentId).length;
      const kind = this._figure(contentId)?.kind;
      const label = `${kind === "tune" ? t.listsOpenTune : kind === "album" ? t.listsOpenAlbum : t.listsOpen}: ${n === 0 ? t.listsNone : n === 1 ? t.listsIn1 : fill(t.listsIn, { n: this._fmt(n) })}`;
      return iconButton(n ? "tag" : "tagOutline", label, `class="lists-open${n ? " on" : ""}" data-act="listsfor:${esc(contentId)}" aria-haspopup="dialog"`);
    }

    // The star of a whole Tonie, where no chapter plays: in the head of its page
    _figureStar(tonieId) {
      const t = this._t;
      const fav = this._favouriteFigure(tonieId);
      return iconButton(fav ? "star" : "starOff", fav ? t.favFigOff : t.favFigOn,
        `class="fig-fav${fav ? " on" : ""}" data-act="figfav:${esc(tonieId)}" aria-pressed="${fav}"`);
    }

    // The choice behind the player's star, in Home Assistant's dialog: the chapter that plays
    // and the whole Tonie, each a button with its own star; it stays open for both
    _renderFavChoice() {
      const host = this.shadowRoot.getElementById("favchoice");
      if (!host) return;
      const t = this._t;
      let dialog = host.firstElementChild;
      const b = this._favFor ? this._boxById(this._favFor.box) : null;
      const p = b?.playback;
      if (!p?.tonie_id || this._area !== "boxes" || this._sub) {
        this._favFor = null;
        if (dialog) dialog.open = false;
        return;
      }
      if (!dialog) {
        dialog = document.createElement("ha-dialog");
        this._favHtml = null;
        dialog.addEventListener("closed", (e) => {
          if (e.target !== dialog) return;
          this._favFor = null;
          dialog.remove();
        });
        host.append(dialog);
      }
      dialog.width = "small";
      dialog.headerTitle = t.favWhat;
      dialog.headerSubtitle = playName(p, "");
      const c = this._favFor.chapter;
      const chapter = c != null ? p.chapter_list?.[c] : null;
      const chOn = !!chapter?.favourite;
      const figOn = !!p.favourite_figure;
      const busy = !!this._starBusy || !!this._figFavBusy;
      const choice = (act, on, label, sub, disabled, attrs = "") =>
        `<div class="fav-choice${on ? " on" : ""}" role="button" tabindex="0" aria-pressed="${on}" data-act="${act}"${attrs}${disabled || busy ? ' aria-disabled="true" disabled' : ""}>` +
        `${icon(on ? "star" : "starOff")}<span class="text"><span class="headline">${esc(label)}</span>${sub ? `<span class="supporting">${esc(sub)}</span>` : ""}</span></div>`;
      const html = `<div class="fav-choices">` +
        choice("favch", chOn, c != null ? fill(t.favChapterN, { n: this._fmt(c + 1) }) : t.chapter, chapter?.title || (c == null ? t.favNoChapter : ""), c == null) +
        (p.tune_title
          ? choice(`favfig:${esc(p.content_id)}`, figOn, t.favWholeTune, p.tune_title, false)
          : choice(`favfig:${esc(p.tonie_id)}`, figOn, t.favWholeTonie, p.tonie_name || "", false)) + `</div>`;
      if (html !== this._favHtml) {
        this._favHtml = html;
        dialog.innerHTML = html;
      }
      dialog.open = true;
    }

    // Whether a figure or Tune is a favourite as a whole: as the library or the box it plays on
    // says. The box's mark is that of what plays (a Tune on a creative figure), so by content
    _favouriteFigure(tonieId) {
      const f = this._figure(tonieId);
      if (f) return !!f.favourite_figure;
      return !!(this._overview?.boxes || []).find((b) => b.playback?.content_id === tonieId)?.playback?.favourite_figure;
    }

    // A whole figure marked as a favourite, or the mark taken off; the page follows at once
    async _setFavouriteFigure(tonieId, favourite) {
      if (!this._hass || this._figFavBusy) return;
      this._figFavBusy = true;
      this._note = null;
      try {
        const answer = await this._hass.callWS({ type: "storybox_plus/favourites/figure", tonie_id: tonieId, favourite });
        const f = this._figure(tonieId);
        if (f) f.favourite_figure = answer.favourite_figure;
        for (const b of this._overview?.boxes || []) {
          if (b.playback?.content_id === tonieId) b.playback.favourite_figure = answer.favourite_figure;
        }
      } catch (err) {
        this._note = this._error(err);
      }
      this._figFavBusy = false;
      this._render();
    }

    // The lists of a figure in Home Assistant's dialog: each to tick, and a button to a new one
    _renderLists() {
      const host = this.shadowRoot.getElementById("lists");
      if (!host) return;
      const t = this._t;
      // A dialog closed by the page (for the new list's overlay) is on its way out: a new one
      // takes its place, and its late "closed" changes nothing
      let dialog = host.querySelector("ha-dialog:not(.closing)");
      const id = this._listsFor;
      const entry = id ? this._figureEntry(id) : null;
      if (!id || !entry) {
        this._listsFor = null;
        if (dialog) {
          dialog.classList.add("closing");
          dialog.open = false;
        }
        return;
      }
      if (!dialog) {
        dialog = document.createElement("ha-dialog");
        this._listsHtml = null;
        dialog.addEventListener("closed", (e) => {
          if (e.target !== dialog) return;
          dialog.remove();
          if (dialog.classList.contains("closing")) return;
          this._listsFor = null;
          this._listError = null;
        });
        host.append(dialog);
      }
      const f = this._figure(id);
      const playing = (this._overview?.boxes || []).find((b) => b.playback?.tonie_id === id)?.playback;
      const name = f?.name || playing?.tonie_name || "";
      dialog.width = "medium";
      dialog.headerSubtitle = name;
      // A Tune's lists say so: from the player while it plays, and from its own page
      dialog.headerTitle = f?.kind === "tune" ? t.listsOpenTune : t.listsOpen;
      const busy = this._listBusy ? " disabled" : "";
      const lists = entry.lists || [];
      const rows = lists.map((l) => {
        const on = l.tonies.includes(id);
        return `<li role="checkbox" tabindex="0" aria-checked="${on}" data-act="listtoggle:${esc(l.id)}"${busy ? ' aria-disabled="true" disabled' : ""}>` +
          `${icon(on ? "checkboxOn" : "checkboxOff").replace("<ha-svg-icon", `<ha-svg-icon class="tick${on ? " on" : ""}"`)}` +
          `<span class="list-ic">${this._listIcon(l)}</span><span class="name">${esc(l.name)}</span></li>`;
      }).join("");
      // The lists to tick; below a line, the button to a new one
      const html = `<div class="lists-dlg">${this._listError ? this._errHtml(this._listError) : ""}` +
        (rows ? `<ul class="tracks">${rows}</ul>` : `<div class="muted">${esc(t.listsEmpty)}</div>`) +
        (lists.length >= LISTS_MAX ? "" : `<div class="dlg-actions">${this._btn("listnewopen:fig", t.listNew, "plus", { disabled: !!busy })}</div>`) +
        `</div>`;
      if (html !== this._listsHtml) {
        this._listsHtml = html;
        dialog.innerHTML = html;
      }
      dialog.open = true;
    }

    // A list made or changed in a small overlay: on the page Lists, and from a figure's lists,
    // whose new list takes the figure; closed, the figure's lists come back
    _renderListForm() {
      const host = this.shadowRoot.getElementById("listnew");
      if (!host) return;
      const t = this._t;
      const edit = this._listEdit;
      let dialog = host.firstElementChild;
      if (!edit) {
        if (dialog) dialog.open = false;
        return;
      }
      const key = `${edit.id}|${edit.tonie}`;
      if (dialog && dialog.dataset.key !== key) {
        dialog.remove();
        dialog = null;
      }
      if (!dialog) {
        dialog = document.createElement("ha-dialog");
        dialog.dataset.key = key;
        dialog.addEventListener("closed", (e) => {
          if (e.target !== dialog) return;
          if (this._listEdit && `${this._listEdit.id}|${this._listEdit.tonie}` === key) this._listEdit = null;
          this._listError = null;
          dialog.remove();
          if (edit.tonie) this._listsFor = edit.tonie;
          this._update();
        });
        host.append(dialog);
      }
      dialog.width = "small";
      dialog.headerTitle = edit.id ? t.listEdit : t.listNew;
      const figure = edit.tonie ? this._figure(edit.tonie)?.name ||
        (this._overview?.boxes || []).find((b) => b.playback?.tonie_id === edit.tonie)?.playback?.tonie_name : "";
      dialog.headerSubtitle = edit.id ? this._listById(edit.id)?.name || "" : figure || "";
      this._listFormInto(dialog, edit);
      dialog.open = true;
    }

    // The form of a list inside `box` (the page's overlay, or a figure's lists dialog): its name
    // and icon (and, with several accounts, the account of a new one), the reason of a refusal,
    // and the buttons. Built once per list; afterwards only what changes is set
    _listFormInto(box, edit) {
      const t = this._t;
      const entries = this._loadedEntries();
      const key = `${edit.id}|${edit.tonie}`;
      if (box.dataset.form !== key || !box.querySelector(".list-new-dlg")) {
        box.dataset.form = key;
        // The icon a small field before the name; a click opens Home Assistant's icon search below
        box.innerHTML = `<div class="list-new-dlg"><div class="err"></div><div class="account"></div>` +
          `<div class="name-row"><span class="icon-pick" role="button" tabindex="0" aria-expanded="false" title="${esc(t.listIcon)}" aria-label="${esc(t.listIcon)}"></span>` +
          `<div class="name"></div></div><div class="icon-panel" hidden></div>` +
          `<div class="muted small hint"></div><div class="btns"></div></div>`;
        const field = (schema, data, take) => {
          const form = document.createElement("ha-form");
          form.hass = this._hass;
          form.schema = schema;
          form.data = data;
          form.computeLabel = (f) => f.label ?? f.name;
          form.addEventListener("value-changed", (e) => {
            e.stopPropagation();
            form.data = e.detail.value;
            take(e.detail.value);
          });
          return form;
        };
        if (!edit.id && !edit.tonie && entries.length > 1) {
          box.querySelector(".account").append(field([{ name: "entry", label: t.listAccount, required: true,
            selector: { select: { mode: "dropdown", options: entries.map((e) => ({ value: e.entry_id, label: e.title })) } } }],
          { entry: edit.entry }, (v) => { edit.entry = v.entry || edit.entry; }));
        }
        const name = field([{ name: "name", label: t.listName, required: true, selector: { text: {} } }], { name: edit.name },
          (v) => { edit.name = v.name || ""; });
        // Enter in the name saves, as the button does
        name.addEventListener("keydown", (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            this._listSave();
          }
        });
        box.querySelector(".name").append(name);
        const pick = box.querySelector(".icon-pick");
        const panel = box.querySelector(".icon-panel");
        const shown = () => {
          pick.innerHTML = edit.icon ? `<ha-icon icon="${esc(edit.icon)}"></ha-icon>` : icon("tagOutline");
          pick.classList.toggle("set", !!edit.icon);
          for (const b of panel.querySelectorAll("[role=button]")) b.setAttribute("aria-pressed", String((b.dataset.icon || "") === edit.icon));
        };
        // No icon first, then the icons offered; one a list has from elsewhere stays among them
        const offered = edit.icon && !LIST_ICONS.includes(edit.icon) ? [edit.icon, ...LIST_ICONS] : LIST_ICONS;
        panel.innerHTML = `<span role="button" tabindex="0" data-icon="" title="${esc(t.listNoIcon)}" aria-label="${esc(t.listNoIcon)}">${icon("tagOutline")}</span>` +
          offered.map((i) => `<span role="button" tabindex="0" data-icon="${esc(i)}" aria-label="${esc(i.replace("mdi:", ""))}"><ha-icon icon="${esc(i)}"></ha-icon></span>`).join("");
        const fold = (open) => {
          panel.hidden = !open;
          pick.setAttribute("aria-expanded", String(open));
        };
        pick.addEventListener("click", () => fold(panel.hidden));
        // Enter and Space press them, as a button
        for (const el of [pick, panel]) {
          el.addEventListener("keydown", (e) => {
            if (e.key !== "Enter" && e.key !== " ") return;
            e.preventDefault();
            e.stopPropagation();
            e.target.closest("[role=button]")?.click();
          });
        }
        panel.addEventListener("click", (e) => {
          const b = e.target.closest("[role=button]");
          if (!b) return;
          edit.icon = b.dataset.icon || "";
          shown();
          fold(false);
          pick.focus();
        });
        shown();
      }
      const busy = this._listBusy;
      box.querySelector(".err").innerHTML = this._listError ? this._errHtml(this._listError) : "";
      const own = entries.find((e) => e.entry_id === edit.entry) || this._figureEntry(edit.tonie) || entries[0];
      box.querySelector(".hint").textContent = fill(t.listNameHint, { n: this._fmt(LIST_NAME_MAX) }) +
        (!edit.id && own ? ` · ${fill(t.listUsed, { n: this._fmt((own.lists || []).length), m: this._fmt(LISTS_MAX) })}` : "");
      const save = edit.id ? t.apply : edit.tonie ? t.listCreateFig : t.listCreate;
      const btns = `${this._btn("listformclose", t.cancel, "", { disabled: busy })}${this._btn("listsave", save, "", { look: "filled", disabled: busy })}`;
      const row = box.querySelector(".btns");
      if (row.dataset.html !== btns) {
        row.dataset.html = btns;
        row.innerHTML = btns;
      }
    }

    // Every list command answers with the account's lists as they are now; the page draws once
    async _listCall(msg) {
      if (!this._hass || this._listBusy) return null;
      this._listBusy = true;
      this._listError = null;
      this._update();
      let answer = null;
      try {
        answer = await this._hass.callWS(msg);
        const e = (this._overview?.entries || []).find((x) => x.entry_id === answer.entry_id);
        if (e) e.lists = answer.lists;
      } catch (err) {
        this._listError = this._error(err);
      }
      this._listBusy = false;
      return answer;
    }

    async _listToggle(listId, member) {
      if (!this._listsFor) return;
      await this._listCall({ type: "storybox_plus/lists/assign", list_id: listId, tonie_id: this._listsFor, member });
      this._render();
    }

    // Made or changed in the overlay; made from a figure's lists, the figure goes in at once.
    // Done, the overlay closes; refused, it stays with the reason
    async _listSave() {
      const edit = this._listEdit;
      if (!edit) return;
      const name = String(edit.name || "").trim();
      const icon = edit.icon || null;
      const msg = edit.id ? { type: "storybox_plus/lists/update", list_id: edit.id, name, icon }
        : edit.tonie ? { type: "storybox_plus/lists/create", name, icon, tonie_id: edit.tonie }
          : { type: "storybox_plus/lists/create", name, icon, ...(edit.entry ? { entry_id: edit.entry } : {}) };
      if (await this._listCall(msg) && this._listEdit === edit) this._listEdit = null;
      this._render();
    }

    async _listDelete(listId) {
      if (this._fList === listId) this._fList = null;
      await this._listCall({ type: "storybox_plus/lists/delete", list_id: listId });
      this._listDel = null;
      this._render();
    }

    // A file the browser saves, made here
    _saveFile(name, text, type) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type }));
      a.download = name;
      a.click();
      window.setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }

    // Figures as a CSV file: what they are and their lists, a row each, as a spreadsheet opens it
    // (semicolons, UTF-8 with its mark, so umlauts show; a leading = + - @ tab or return stays text)
    _csv(figures, title) {
      const t = this._t;
      const households = new Map(this._library.households.map((h) => [h.id, h.name]));
      const cell = (v) => {
        // A cell a spreadsheet would read as a formula (also after a tab or line break) stays text
        const text = /^[=+\-@\t\r]/.test(String(v ?? "")) ? `'${v}` : String(v ?? "");
        return /[";\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
      };
      const head = [t.csvName, t.csvSeries, t.csvKind, t.csvGenre, t.csvAge, t.csvLanguage, t.csvChapters, t.csvLength, t.csvHousehold, t.csvLists, t.csvFavourite];
      const rows = figures.map((f) => [
        f.name, f.series, t[`kind1_${f.kind}`], f.genre?.title || f.genre?.key, Number.isFinite(f.min_age) ? f.min_age : "",
        this._language(f.language), f.chapters.length, total(f), households.get(f.household_id),
        this._listsOf(f.id).map((l) => l.name).join(", "), f.favourite_figure ? "★" : ""]);
      const slug = title.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "list";
      this._saveFile(`storybox-${slug}-${new Date().toISOString().slice(0, 10)}.csv`,
        `\ufeff${[head, ...rows].map((r) => r.map(cell).join(";")).join("\r\n")}\r\n`, "text/csv;charset=utf-8");
    }

    // One list as a CSV file
    _listCsv(listId) {
      const l = this._listById(listId);
      if (!l || !this._library) return;
      const members = new Set(l.tonies);
      this._csv(this._library.tonies.filter((f) => members.has(f.id)), l.name);
    }

    // The figures as the list shows them, with the search and the filters, as a CSV file
    _figuresCsv() {
      if (this._library) this._csv(this._shownFigures(), this._t.pgFigures);
    }

    // The page Lists: a new one to make, then every list with its figures, export, change, delete
    _listsPage() {
      const t = this._t;
      const state = this._libraryState();
      if (state) return state;
      const entries = this._loadedEntries();
      const lists = this._lists.all;
      const busy = this._listBusy;
      const full = entries.every((e) => (e.lists || []).length >= LISTS_MAX);
      const err = this._listError && !this._listsFor && !this._listEdit ? this._errHtml(this._listError) : "";
      const known = new Set(this._library.tonies.map((f) => f.id));
      const rows = lists.map((l) => {
        if (this._listDel === l.id) {
          return `<div class="clear-ask"><ha-alert alert-type="warning">${esc(fill(t.listDelAsk, { t: l.name }))}</ha-alert>` +
            `<div class="bar-row">${this._btn("listkeep", t.listKeep, "check", { look: "filled", disabled: busy })}` +
            `${this._btn(`listdelyes:${l.id}`, t.remove, "remove", { look: "danger", disabled: busy })}</div></div>`;
        }
        const n = l.tonies.filter((x) => known.has(x)).length;
        const count = n === 0 ? t.listFiguresNone : n === 1 ? t.listFigures1 : fill(t.listFigures, { n: this._fmt(n) });
        const off = busy ? " disabled" : "";
        return `<div class="item"><div class="main" role="button" tabindex="0" data-act="listshow:${esc(l.id)}" title="${esc(t.listShow)}">` +
          `<span class="list-ic big">${this._listIcon(l)}</span><div class="text"><span class="headline">${esc(l.name)}</span>` +
          `<span class="supporting">${esc(count)}</span></div></div><span class="ch-tools">` +
          iconButton("download", `${t.listExport}: ${l.name}`, `data-act="listcsv:${esc(l.id)}"${n ? "" : " disabled"}`) +
          iconButton("pencil", `${t.listEdit}: ${l.name}`, `data-act="listedit:${esc(l.id)}"${off}`) +
          iconButton("remove", `${t.remove}: ${l.name}`, `class="danger" data-act="listdel:${esc(l.id)}"${off}`) + `</span></div>`;
      }).join("") || `<div class="item muted">${esc(t.listNone)}</div>`;
      const used = entries.length === 1 ? `<span class="muted small list-used">${esc(fill(t.listUsed, { n: this._fmt(lists.length), m: this._fmt(LISTS_MAX) }))}</span>` : "";
      return err + this._section(t.pgLists, rows, { cls: "list", help: t.listsHelp,
        actions: used + this._btn("listnewopen", t.listNew, "plus", { look: "filled", disabled: busy || full }) });
    }

    _favouritesPage() {
      const t = this._t;
      const state = this._libraryState();
      if (state) return state;
      const boxes = new Map((this._overview?.boxes || []).map((b) => [b.id, b]));
      const figures = this._library.tonies.filter((f) => f.favourites?.chapters?.length);
      const whole = this._library.tonies.filter((f) => f.favourite_figure);
      if (!figures.length && !whole.length) return this._section("", `<div class="muted">${esc(t.favListNone)}</div>`);
      // The favourite Tonies, each opening its page, its star taking the mark off
      const tonies = whole.length ? this._section(t.favFigures, whole.map((f) => {
        const box = boxes.get(f.on_box);
        const sub = [f.series, box ? fill(t.favOnBox, { box: box.name || box.id }) : ""].filter(Boolean).map(esc).join(" · ");
        return `<div class="item"><div class="main" role="button" tabindex="0" data-act="openfig" data-key="${esc(f.id)}" title="${esc(t.openFigure)}">` +
          `${this._pic(f.image_url)}<div class="text"><span class="headline">${esc(f.name)}</span>${sub ? `<span class="supporting">${sub}</span>` : ""}</div></div>` +
          iconButton("star", `${t.favFigOff}: ${f.name}`, `class="fig-fav on" data-act="figfav:${esc(f.id)}" aria-pressed="true"`) + `</div>`;
      }).join(""), { cls: "list", help: t.favFiguresHelp }) : "";
      return tonies + figures.map((f, at) => {
        const box = boxes.get(f.on_box);
        const live = box?.generation === "toniebox_2" && box.online === true;
        const where = box ? fill(live ? t.favPlay : t.favOnBox, { box: box.name || box.id }) : "";
        const rows = f.favourites.chapters.map((i) => {
          const c = f.chapters[i] || {};
          const title = c.title || `${t.chapter} ${i + 1}`;
          const play = live ? ` role="button" tabindex="0" class="playable" data-act="favplay" data-key="${esc(box.id)}" data-fig="${esc(f.id)}" data-i="${i}" title="${esc(where)}"` : "";
          return `<li${play}><span class="no">${i + 1}</span><span class="ch-title">${esc(title)}</span><span class="len">${esc(mmss(c.seconds))}</span>` +
            iconButton("star", `${t.favOff}: ${title}`, `class="star on" data-act="starch" data-key="${esc(f.id)}" data-i="${i}" aria-pressed="true"`) + `</li>`;
        }).join("");
        const head = `<div class="fav-fig">${this._pic(f.image_url, " small")}<div class="text"><span class="supporting">` +
          `${esc([f.series, where].filter(Boolean).join(" · "))}</span></div>` +
          `<ha-button appearance="plain" size="s" data-act="openfig" data-key="${esc(f.id)}">${esc(t.vChapters)}</ha-button></div>`;
        return this._section(f.name, `${head}<ol class="chapters">${rows}</ol>`, { help: at === 0 ? t.favListHelp : "" });
      }).join("");
    }

    // While the cloud converts a creative figure, it is read again now and then
    async _refreshConverting() {
      if (!this._hass || !this._library || this._loading.has("convert")) return;
      // Chapters the cloud does not finish converting are not waited for
      const waits = (f) => f.chapters.some((c) => c.transcoding && !("stuck" in c)) || !f.chapters.some((c) => "stuck" in c);
      const converting = this._library.tonies.filter((f) => f.kind === "creative" && f.transcoding && waits(f));
      if (!converting.length) return;
      this._loading.add("convert");
      try {
        for (const f of converting) this._replaceTonie(await this._hass.callWS({ type: "storybox_plus/figure/refresh", tonie_id: f.id }));
      } catch {
        // The next poll of the integration catches up
      }
      this._loading.delete("convert");
      this._render();
    }

    // ---------------------------------------------------------------- library

    // Own audio files kept in Home Assistant, to go onto creative figures as chapters
    _collectionPage() {
      const t = this._t;
      const state = this._libraryState();
      if (state) return state;
      const items = this._library.collection || [];
      const c = this._coll;
      const up = this._uploads[COLLECTION];
      const busy = (!!up && !up.error) || !!c.busy;
      let body = this._progressHtml({ id: COLLECTION });
      if (c.renaming && items.some((i) => i.id === c.renaming)) {
        body += `<div class="form-row">${this._formSlot("collname", [{ name: "title", label: t.collTitle, required: true, selector: { text: {} } }],
          { title: c.title }, (v) => { c.title = v.title || ""; }, { enter: "collrenok" })}` +
          `${this._btn("collrenok", t.apply, "check", { look: "filled", disabled: busy })}${this._btn("collno", t.cancel, "close", { disabled: busy })}</div>`;
      }
      const rows = items.map((i) => {
        if (c.del === i.id) {
          const inAlbums = this._albumNamesOf(i.id);
          const ask = fill(t.collDelAsk, { t: i.title }) + (inAlbums.length ? ` ${fill(t.collInAlbums, { t: inAlbums.join(", ") })}` : "");
          return `<div class="clear-ask"><ha-alert alert-type="warning">${esc(ask)}</ha-alert>` +
            `<div class="bar-row">${this._btn("collno", t.collKeep, "check", { look: "filled", disabled: busy })}${this._btn("colldelyes", t.remove, "remove", { look: "danger", disabled: busy })}</div></div>`;
        }
        // The name it came with tells two entries of the same title apart
        const came = i.original && i.original.replace(/\.[^.]+$/, "") !== i.title ? ` · ${i.original}` : "";
        const hint = this._inAlbumsHint(i.id);
        const sub = `${this._fmt(i.size / 1048576, 1)} MB · ${new Date(i.added).toLocaleDateString(this._lang)}${came}${hint ? ` · ${hint}` : ""}`;
        return `<div class="item${hint ? " in-album" : ""}"><div class="text"><span class="headline">${esc(i.title)}</span><span class="supporting">${esc(sub)}</span></div>` +
          `<span class="ch-tools">${iconButton("download", `${t.collDownload}: ${i.title}`, `data-act="colldl:${esc(i.id)}"`)}` +
          `${iconButton("pencil", `${t.collRename}: ${i.title}`, `data-act="collren:${esc(i.id)}"${busy ? " disabled" : ""}`)}` +
          `${iconButton("remove", `${t.remove}: ${i.title}`, `class="danger" data-act="colldel:${esc(i.id)}"${busy ? " disabled" : ""}`)}</span></div>`;
      }).join("") || `<div class="item muted">${esc(t.collEmpty)}</div>`;
      return this._uploadInfo() + this._albumsSection() + this._section(t.pgCollection, body + rows, { cls: "list", help: t.collHelp,
        actions: this._btn(`upload:${COLLECTION}`, t.uploadFiles, "upload", { look: "filled", disabled: busy }) });
    }

    // How other devices reach the library: the link to share, or that it is switched off.
    // Who may is a setting of the integration, under Setup → Preferences
    _uploadInfo() {
      const t = this._t;
      const access = this._library.upload_access || "off";
      const settings = this._btn("upsettings", t.upSettings, "setup");
      if (access === "off") {
        return this._section(t.upAccessTitle, `<div class="muted">${esc(t.upInfo_off)}</div>`, { help: t.upAccessHelp, actions: settings });
      }
      const url = this._uploadUrl();
      const link = `<a class="upload-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a>`;
      const open = access === "local" ? this._btn("upopen", t.upOpen, "link", { look: "filled" }) : "";
      return this._section(t.upAccessTitle, `<div class="muted">${esc(t[`upInfo_${access}`])}</div>${link}`,
        { help: t.upAccessHelp, actions: open + this._btn("upcopy", t.upCopy, "copy") + settings });
    }

    _uploadUrl() {
      return `${location.origin}/api/storybox_plus/upload`;
    }

    // Renaming or deleting a file of the library; the answer is the library as it is then
    async _changeCollection(kind, msg) {
      const c = this._coll;
      if (!this._hass || c.busy || !msg.item_id || (kind === "rename" && !msg.title)) return;
      c.busy = true;
      this._note = null;
      this._render();
      try {
        this._library.collection = (await this._hass.callWS({ type: `storybox_plus/collection/${kind}`, ...msg })).collection;
        this._coll = {};
      } catch (err) {
        c.busy = false;
        this._note = this._error(err);
      }
      this._render();
    }

    // A file of the library saved in a format picked in a small overlay: as it is first, then those
    // Home Assistant converts to. A row picked starts at once; while it converts, the overlay says so
    _renderExport() {
      const host = this.shadowRoot.getElementById("export");
      if (!host) return;
      const t = this._t;
      let dialog = host.firstElementChild;
      const ex = this._export;
      const item = ex ? this._collItem(ex.id) : null;
      if (!item || this._area !== "figures" || this._page !== "collection") {
        if (!ex?.busy) this._export = null;
        if (dialog) dialog.open = false;
        return;
      }
      if (!dialog) {
        dialog = document.createElement("ha-dialog");
        this._exportHtml = null;
        dialog.addEventListener("closed", (e) => {
          if (e.target !== dialog) return;
          // A conversion under way still ends in the download
          if (!this._export?.busy) this._export = null;
          else this._export.hidden = true;
          dialog.remove();
        });
        host.append(dialog);
      }
      if (ex.hidden) return;
      dialog.width = "small";
      dialog.headerTitle = t.collSaveAs;
      dialog.headerSubtitle = item.title;
      const own = (/\.([^./]+)$/.exec(item.media_id)?.[1] || "").toLowerCase();
      const choice = (fmt, label, sub) => {
        const running = ex.busy === fmt;
        return `<div class="fav-choice" role="button" tabindex="0" data-act="colldlfmt:${fmt}"${ex.busy ? ' aria-disabled="true" disabled' : ""}>` +
          `${running ? '<ha-spinner size="small"></ha-spinner>' : icon("download")}` +
          `<span class="text"><span class="headline">${esc(label)}</span><span class="supporting">${esc(running ? t.collConverting : sub)}</span></span></div>`;
      };
      const html = `<div class="fav-choices">` +
        choice("original", fill(t.collOriginal, { e: own.toUpperCase() || "?" }), t.collAsIs) +
        EXPORT_FORMATS.filter((f) => f.value !== own)
          .map((f) => choice(f.value, f.label, f.lossless ? t.collLossless : t.collLossy)).join("") +
        `</div>${ex.error ? this._errHtml(ex.error) : ""}`;
      if (html !== this._exportHtml) {
        this._exportHtml = html;
        dialog.innerHTML = html;
      }
      dialog.open = true;
    }

    // The format picked: the file as it is, or converted by Home Assistant first; done, the overlay closes
    async _exportItem(fmt) {
      const ex = this._export;
      const item = ex ? this._collItem(ex.id) : null;
      if (!this._hass || !item || ex.busy) return;
      if (fmt === "original") {
        this._export = null;
        this._render();
        await this._downloadItem(item);
        return;
      }
      ex.busy = fmt;
      ex.error = null;
      this._render();
      try {
        const { url, name } = await this._hass.callWS({ type: "storybox_plus/collection/export", item_id: item.id, format: fmt });
        this._saveLink(url, name);
        if (this._export === ex) this._export = null;
      } catch (err) {
        ex.busy = null;
        ex.hidden = false;
        ex.error = this._error(err);
      }
      this._render();
    }

    // A file of the library as it is, named after its title with its own ending;
    // Home Assistant hands out a signed address for it, the browser stores it as it comes
    async _downloadItem(item) {
      try {
        const { url } = await this._hass.callWS({ type: "media_source/resolve_media", media_content_id: item.media_id });
        const ending = /\.[^./]+$/.exec(item.media_id)?.[0] || "";
        const name = item.title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_").trim() || "audio";
        this._saveLink(url, `${name}${ending}`);
      } catch (err) {
        this._note = this._error(err);
        this._render();
      }
    }

    // Lets the browser save what a signed address of Home Assistant hands out
    _saveLink(url, name) {
      const link = document.createElement("a");
      link.href = this._hass.hassUrl(url);
      link.download = name;
      link.rel = "noopener";
      document.body.append(link);
      link.click();
      link.remove();
    }

    // The creative albums a file of the library is in, as quoted names
    _albumNamesOf(itemId) {
      return this._albums().filter((a) => a.items.includes(itemId)).map((a) => `„${a.name}“`);
    }

    // A short note that a file is in creative albums already, or ""
    _inAlbumsHint(itemId) {
      const names = this._albumNamesOf(itemId);
      return names.length ? fill(names.length === 1 ? this._t.collInAlbum1 : this._t.collInAlbumN, { t: names.join(", ") }) : "";
    }

    // Files of the library to pick: those in no creative album first, the others with a note where they are
    _libraryOptions(items) {
      const options = items.map((i) => {
        const hint = this._inAlbumsHint(i.id);
        return { value: i.id, label: hint ? `${i.title} · ${hint}` : i.title, used: !!hint };
      });
      return [...options.filter((o) => !o.used), ...options.filter((o) => o.used)].map(({ value, label }) => ({ value, label }));
    }

    // The library as one more way to add chapters to a creative figure
    _collectionAdd(f, busy) {
      const t = this._t;
      const items = this._library.collection || [];
      if (!items.length) return this._section(t.fromCollection, `<div class="muted">${esc(t.collEmptyAdd)}</div>`, { help: t.collAddHint });
      const picked = this._collPicked(f.id);
      const form = this._formSlot(`coll:${f.id}`, [{ name: "files", label: t.collPick, required: true,
        selector: { select: { multiple: true, mode: "list", options: this._libraryOptions(items) } } }],
      { files: picked }, (v) => { this._collPick[f.id] = v.files || []; });
      return this._section(t.fromCollection, form, { help: t.collAddHint,
        actions: this._btn(`colladd:${f.id}`, t.add, "check", { look: "filled", disabled: busy }) });
    }

    _collItem(itemId) {
      return (this._library?.collection || []).find((i) => i.id === itemId);
    }

    // The files picked for a figure that are still in the library
    _collPicked(id) {
      return (this._collPick[id] || []).filter((n) => this._collItem(n));
    }

    // Each file picked becomes a chapter, one after the other, as an upload does
    async _addFromCollection(id) {
      const picked = this._collPicked(id);
      if (!picked.length || !this._hass || (this._uploads[id] && !this._uploads[id].error)) return;
      const done = await this._runSteps(id, picked, (n) => this._collItem(n)?.title || n, async (itemId) => {
        this._replaceTonie(await this._hass.callWS({ type: "storybox_plus/chapters/add_from_collection", tonie_id: id, item_id: itemId }));
      });
      if (done) {
        this._collPick[id] = [];
        this._done = { kind: "success", text: fill(this._t.collAdded, { n: this._fmt(picked.length) }) };
      }
      this._render();
    }

    // Everything read from the cloud now, not at the next poll: figures, discs and Tunes;
    // then the page reads the library and the boxes anew
    async _refreshAll() {
      if (!this._hass || this._refreshBusy) return;
      this._refreshBusy = true;
      this._note = null;
      this._render();
      try {
        await this._hass.callWS({ type: "storybox_plus/refresh" });
        await Promise.all([this._loadLibrary(), this._loadOverview()]);
      } catch (err) {
        this._note = this._error(err);
      }
      this._refreshBusy = false;
      this._render();
    }

    async _redeemCode(tonie) {
      const c = this._code;
      const token = c.tonie === tonie ? String(c.token || "").trim() : "";
      if (!tonie || !token || c.busy || !this._hass) return;
      this._code = { ...c, tonie, busy: true };
      this._note = null;
      this._render();
      try {
        this._replaceTonie(await this._hass.callWS({ type: "storybox_plus/figure/redeem_token", tonie_id: tonie, token }));
        this._code = { tonie, token: "", busy: false };
        this._done = { kind: "success", text: fill(this._t.codeAdded, { f: this._figure(tonie)?.name || "" }) };
      } catch (err) {
        this._code = { ...this._code, busy: false };
        this._note = this._error(err);
      }
      this._render();
    }

    // ------------------------------------------------------------ listening

    _listening(times) {
      const t = this._t;
      const range = this._range;
      const s = this._stats[range];
      const err = this._errors[`stats:${range}`];
      const options = RANGES.map(([k]) => ({ value: k, label: t[`range_${k}`] }));
      let html = `<ha-control-select id="range" class="range" label="${esc(t.rangeLabel)}" data-options="${esc(JSON.stringify(options))}" data-value="${esc(range)}"></ha-control-select>`;
      if (!s) return html + (err ? this._errHtml(err) : this._loadingHtml());
      if (err) html += this._errHtml(err);
      if (!s.enabled) {
        html += this._alertHelp("info", t.disabled, t.disabledHelp,
          `<ha-button slot="action" appearance="plain" data-act="go" data-key="setup/preferences">${esc(t.pgPreferences)}</ha-button>`);
      }
      // How long a Toniebox 1 was in the network: beside the listening time, never in it
      const active = s.active_per_box?.length
        ? this._section(t.activeTime, `<table class="kv">${s.active_per_box.map((b) =>
          `<tr><th>${esc(b.name || b.box_id)}</th><td>${esc(hm(b.seconds))} h</td></tr>`).join("")}</table>`, { help: t.activeHelp })
        : "";
      const empty = !s.total_seconds && !s.top.length && !s.top_placed?.length;
      if (times) {
        if (empty) return html + this._section("", `<div class="muted">${esc(t.noStats)}</div>`);
        return html + this._dayChart(s) + this._heatmap(s);
      }
      const label = s.days ? fill(t.lastDays, { n: this._fmt(s.days) }) : s.first_day ? fill(t.since, { d: this._date(s.first_day, true) }) : t.sinceSetup;
      // Where the numbers come from, and so what they cannot contain: behind the total's (i)
      html += this._section(t.total, `<div class="total"><span class="big">${esc(hm(s.total_seconds))}</span><span class="unit">h</span></div>` +
        `<div class="muted">${esc(label)}</div>` + this._comparison(s), { help: t.noteLocal });
      if (empty) return html + (active || this._section("", `<div class="muted">${esc(t.noStats)}</div>`));
      const bar = (v, max) => `<div class="bar" role="img" aria-label="${esc(`${this._fmt((100 * v) / max)} %`)}"><div style="width:${((100 * v) / max).toFixed(1)}%"></div></div>`;
      if (s.top.length) {
        const max = Math.max(...s.top.map((x) => x.seconds), 1);
        html += this._section(t.top, `<ol class="top">${s.top.map((x, i) =>
          `<li><span class="rank">${i + 1}</span>${this._pic(x.image_url, " small")}<div class="text"><span class="headline">${esc(x.name || t.unknownFigure)}</span>` +
          `${bar(x.seconds, max)}</div><span class="len">${esc(hm(x.seconds))}</span></li>`).join("")}</ol>`);
      }
      if (s.top_placed?.length) {
        const max = Math.max(...s.top_placed.map((x) => x.times), 1);
        html += this._section(t.topPlaced, `<ol class="top placed">${s.top_placed.map((x, i) =>
          `<li><span class="rank">${i + 1}</span>${this._pic(x.image_url, " small")}<div class="text"><span class="headline">${esc(x.name || t.unknownFigure)}</span>` +
          `${bar(x.times, max)}</div><span class="len">${esc(fill(t.placedTimes, { n: this._fmt(x.times) }))}</span></li>`).join("")}</ol>`);
      }
      if (s.top_chapters?.length) {
        const max = Math.max(...s.top_chapters.map((x) => x.seconds), 1);
        html += this._section(t.topChapters, `<ol class="top">${s.top_chapters.map((x, i) =>
          `<li><span class="rank">${i + 1}</span>${this._pic(x.image_url, " small")}<div class="text"><span class="headline">${esc(x.title || `${t.chapter} ${x.chapter + 1}`)}</span>` +
          `<span class="supporting">${esc(x.name || t.unknownFigure)} · ${esc(t.chapter)} ${x.chapter + 1}</span>` +
          `${bar(x.seconds, max)}</div><span class="len">${esc(hm(x.seconds))}</span></li>`).join("")}</ol>`);
      }
      // The favourites over these days: their share, and what the stars could learn from the listening
      const fv = s.favourites;
      if (fv) {
        const row = (x, on) => `<li>${this._pic(x.image_url, " small")}<div class="text"><span class="headline">${esc(x.title || `${t.chapter} ${x.chapter + 1}`)}</span>` +
          `<span class="supporting">${esc(x.name || t.unknownFigure)} · ${esc(t.chapter)} ${x.chapter + 1}</span></div>` +
          `<span class="len">${esc(hm(x.seconds))}${Number.isFinite(x.plays) && x.plays >= 1 ? `<br><span class="supporting">${esc(fill(t.statPlays, { n: this._fmt(Math.round(x.plays)) }))}</span>` : ""}</span>` +
          iconButton(on ? "star" : "starOff", `${on ? t.favOff : t.favOn}: ${x.title || `${t.chapter} ${x.chapter + 1}`}`,
            `class="star${on ? " on" : ""}" data-act="starch" data-key="${esc(x.tonie_id)}" data-i="${x.chapter}" aria-pressed="${on}"`) + `</li>`;
        let body = !fv.count ? `<div class="muted">${esc(t.statFavNone)}</div>` : "";
        if (fv.count && fv.share !== null) {
          body += `<div class="total"><span class="big">${esc(this._fmt(Math.round(100 * fv.share)))}</span><span class="unit">%</span></div>` +
            `<div class="muted">${esc(t.statFavShare)}</div>`;
        }
        if (fv.per_tonie.length) {
          body += `<ol class="top fav-share">${fv.per_tonie.map((x) =>
            `<li>${this._pic(x.image_url, " small")}<div class="text"><span class="headline">${esc(x.name || t.unknownFigure)}</span>` +
            `${bar(x.share || 0, 1)}</div><span class="len">${esc(this._fmt(Math.round(100 * (x.share || 0))))} %</span></li>`).join("")}</ol>`;
        }
        html += this._section(t.statFav, body, { help: t.statFavHelp });
        if (fv.hidden.length) html += this._section(t.statHidden, `<ol class="top">${fv.hidden.map((x) => row(x, false)).join("")}</ol>`, { help: t.statHiddenHelp });
        if (fv.unheard.length) html += this._section(t.statUnheard, `<ol class="top">${fv.unheard.map((x) => row(x, true)).join("")}</ol>`, { help: t.statUnheardHelp });
      }
      if (s.per_box.length) {
        html += this._section(t.perBox, `<table class="kv">${s.per_box.map((b) =>
          `<tr><th>${esc(b.name || b.box_id)}</th><td>${esc(hm(b.seconds))} h</td></tr>`).join("")}</table>`);
      }
      return html + active;
    }

    // The change against the window of the same length before, while that one was counted
    _comparison(s) {
      if (!s.days || !Number.isFinite(s.previous_total_seconds) || s.previous_total_seconds <= 0) return "";
      const change = Math.round(((s.total_seconds - s.previous_total_seconds) / s.previous_total_seconds) * 100);
      const p = `${change > 0 ? "+" : change < 0 ? "−" : "±"}${this._fmt(Math.abs(change))} %`;
      const kind = change > 0 ? "ok" : change < 0 ? "warn" : "";
      return `<div class="compare">${this._chip(fill(this._t.vsBefore, { p, n: this._fmt(s.days) }), kind)}</div>`;
    }

    // Weekdays as rows, hours as columns; the shade is the share of the busiest cell,
    // each cell says its time in words. With several boxes, one or all of them
    _heatmap(s) {
      const t = this._t;
      const boxes = Array.isArray(s.heatmap_boxes) ? s.heatmap_boxes : [];
      const pick = boxes.find((b) => b.box_id === this._heatBox);
      const grid = pick ? pick.grid : s.heatmap;
      if (!Array.isArray(grid) || !grid.flat().some((v) => v > 0)) return "";
      const max = Math.max(...grid.flat(), 1);
      const days = WEEKDAYS.map((d) => this._dayName(d));
      let rows = "";
      grid.forEach((hrs, w) => {
        rows += `<div class="hm-day" aria-hidden="true">${esc(days[w])}</div>` + hrs.map((v, h) => {
          const label = `${days[w]} ${pad(h)}:00 · ${hm(v)} h`;
          return `<div class="hm-cell" role="img" style="--a:${(v / max).toFixed(3)}" aria-label="${esc(label)}" title="${esc(label)}"></div>`;
        }).join("");
      });
      const scale = `<div></div>` + Array.from({ length: 24 }, (_, h) => `<div class="hm-hour" aria-hidden="true">${h % 6 === 0 ? pad(h) : ""}</div>`).join("");
      const options = [{ value: "*", label: t.allBoxes }, ...boxes.map((b) => ({ value: b.box_id, label: b.name || b.box_id }))];
      const choose = boxes.length > 1
        ? `<ha-control-select id="heatbox" class="range heat-boxes" label="${esc(t.heatBoxLabel)}" data-options="${esc(JSON.stringify(options))}" data-value="${esc(pick ? pick.box_id : "*")}"></ha-control-select>`
        : "";
      return this._section(t.whenListened, `${choose}<div class="heatmap">${rows}${scale}</div>`, { help: t.whenHint });
    }

    // One bar per day of the window, per week when there are many; empty days stay empty
    // One figure's listening time: the sums, when it first and last played, how often it was
    // placed and its place, the last 30 days, the boxes and its chapters
    _figureListening(f) {
      const t = this._t;
      const key = `figlisten:${f.id}`;
      const s = this._figStats?.[f.id];
      const err = this._errors[key];
      if (!s) {
        if (!err && !this._loading.has(key)) this._loadFigureStats(f.id);
        return err ? this._errHtml(err) : this._loadingHtml();
      }
      let html = err ? this._errHtml(err) : "";
      if (!s.enabled) {
        return html + this._alertHelp("info", t.disabled, t.disabledHelp,
          `<ha-button slot="action" appearance="plain" data-act="go" data-key="setup/preferences">${esc(t.pgPreferences)}</ha-button>`);
      }
      const when = (iso) => {
        if (!iso) return "–";
        // A day only, where the exact time was not noted yet
        if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return this._date(iso, true);
        const d = new Date(iso);
        return Number.isFinite(d.getTime())
          ? d.toLocaleString(this._lang, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", ...timeOptions(this._hass) })
          : "–";
      };
      const row = (label, value) => `<tr><th>${esc(label)}</th><td>${esc(value)}</td></tr>`;
      const tt = s.totals;
      const sums = row(t.flToday, `${hm(tt.today)} h`) + row(fill(t.lastDays, { n: this._fmt(7) }), `${hm(tt["7"])} h`) +
        row(fill(t.lastDays, { n: this._fmt(30) }), `${hm(tt["30"])} h`) + row(fill(t.lastDays, { n: this._fmt(365) }), `${hm(tt["365"])} h`) +
        row(s.since ? fill(t.since, { d: this._date(s.since, true) }) : t.sinceSetup, `${hm(tt.all)} h`);
      html += this._section(t.total, `<table class="kv">${sums}</table>`, { help: t.noteLocal });
      if (!tt.all && !s.placed.all && !s.first) return html + this._section("", `<div class="muted">${esc(t.flNever)}</div>`);
      const facts = row(t.flFirst, when(s.first)) + row(t.flLast, s.playing ? t.flNow : when(s.last)) +
        row(t.flPlaced, fill(t.flPlacedValue, { a: this._fmt(s.placed["7"]), b: this._fmt(s.placed["30"]), c: this._fmt(s.placed.all) })) +
        (s.rank_30 ? row(t.flRank, fill(t.flRankValue, { r: this._fmt(s.rank_30), n: this._fmt(s.ranked_30) })) : "");
      html += this._section(t.flFacts, `<table class="kv">${facts}</table>`, { help: s.exact ? t.flFactsHint : t.flFactsDayHint });
      html += this._dayChart({ per_day: s.days, days: 30 });
      if (s.boxes.length) {
        html += this._section(t.flBoxes, `<table class="kv">${s.boxes.map((b) => row(b.name || b.box_id, `${hm(b.seconds)} h`)).join("")}</table>`);
      }
      if (s.chapters.length) {
        const max = Math.max(...s.chapters.map((c) => c.seconds), 1);
        html += this._section(t.flChapters, `<table class="kv">${s.chapters.map((c) =>
          `<tr><th>${esc(`${c.chapter + 1} · ${c.title || `${t.chapter} ${c.chapter + 1}`}`)}</th>` +
          `<td><span class="fl-bar"><span style="width:${((100 * c.seconds) / max).toFixed(1)}%"></span></span>${esc(hm(c.seconds))} h</td></tr>`).join("")}</table>`,
          { help: t.flChaptersHint });
      }
      return html;
    }

    _dayChart(s) {
      const t = this._t;
      const seconds = new Map(s.per_day.map((d) => [d.day, d.seconds]));
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      let start;
      if (s.days) {
        start = new Date(today);
        start.setDate(start.getDate() - (s.days - 1));
      } else {
        const first = s.first_day || s.per_day[0]?.day;
        if (!first) return "";
        start = parseDay(first);
      }
      if (Number.isNaN(start.getTime()) || start > today) return "";
      const days = [];
      for (const d = new Date(start); d <= today && days.length < 4000; d.setDate(d.getDate() + 1)) days.push(dayKey(d));
      const weekly = days.length > WEEKS_FROM;
      let bars;
      if (weekly) {
        const weeks = new Map();
        for (const k of days) {
          const d = parseDay(k);
          d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
          const w = dayKey(d);
          weeks.set(w, (weeks.get(w) || 0) + (seconds.get(k) || 0));
        }
        bars = [...weeks].map(([key, v]) => ({ key, v }));
      } else bars = days.map((key) => ({ key, v: seconds.get(key) || 0 }));
      const W = 800, H = 200, L = 44, R = 8, T = 10, B = 26;
      const top = Math.max(...bars.map((b) => b.v), 1);
      const step = [900, 1800, 3600, 7200, 10800, 18000, 36000, 72000, 180000, 360000, 720000].find((v) => top / v <= 4) || 720000;
      const yMax = Math.ceil(top / step) * step;
      const py = (v) => T + (1 - v / yMax) * (H - T - B);
      const slot = (W - L - R) / bars.length;
      const bw = Math.max(1, slot * 0.72);
      let grid = "";
      for (let v = 0; v <= yMax; v += step) {
        grid += `<line x1="${L}" x2="${W - R}" y1="${py(v).toFixed(1)}" y2="${py(v).toFixed(1)}" class="grid"/>` +
          `<text x="${L - 6}" y="${(py(v) + 4).toFixed(1)}" text-anchor="end">${esc(hm(v))}</text>`;
      }
      const marks = [0, Math.floor((bars.length - 1) / 2), bars.length - 1];
      const labels = [...new Set(marks)].map((i, n) =>
        `<text x="${(L + slot * (i + 0.5)).toFixed(1)}" y="${H - 8}" text-anchor="${["start", "middle", "end"][n]}">${esc(this._date(bars[i].key))}</text>`).join("");
      const rects = bars.map((b, i) => {
        const x = L + slot * i;
        const y = py(b.v);
        const tip = `${weekly ? fill(t.weekOf, { d: this._date(b.key, true) }) : this._date(b.key, true)}: ${hm(b.v)} h`;
        return `<rect class="hit" x="${x.toFixed(1)}" y="${T}" width="${slot.toFixed(2)}" height="${H - T - B}"><title>${esc(tip)}</title></rect>` +
          (b.v > 0 ? `<rect class="fill" x="${(x + (slot - bw) / 2).toFixed(2)}" y="${y.toFixed(1)}" width="${bw.toFixed(2)}" height="${(H - B - y).toFixed(1)}" rx="1"><title>${esc(tip)}</title></rect>` : "");
      }).join("");
      const busiest = bars.reduce((a, b) => (b.v > a.v ? b : a), bars[0]);
      const summary = fill(weekly ? t.chartWeeks : t.chartDays, {
        n: this._fmt(bars.length), total: hm(bars.reduce((a, b) => a + b.v, 0)),
        top: weekly ? fill(t.weekOf, { d: this._date(busiest.key, true) }) : this._date(busiest.key, true), v: hm(busiest.v),
      });
      return this._section(weekly ? t.perWeek : t.perDay, `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(summary)}">${grid}${labels}${rects}</svg>`);
    }

    // ---------------------------------------------------------------- setup

    // The steps of the setup with their state, leading to the first open one; the version below
    _setupPage() {
      const t = this._t;
      const o = this._overview;
      if (!o) return this._overviewState();
      const loaded = o.entries.filter((e) => e.loaded);
      const homes = this._households();
      const prefs = this._loadedEntries();
      const onOff = (v) => (v ? t.sOn : t.sOff);
      const prefLine = prefs.length
        ? [["analytics", t.prefAnalyticsShort], ["auto_lock", t.prefAutoLockShort], ["mark_read", t.prefMarkReadShort]]
          .map(([k, label]) => `${label} ${onOff(prefs[0].preferences[k])}`).join(" · ")
        : t.sOpen;
      const steps = [
        [INTEGRATION_PATH, t.stepAccount, loaded.length > 0,
          loaded.length ? loaded.map((e) => e.title).join(", ") : o.entries.length ? t.notLoaded : t.noEntry],
        ["setup/household", t.stepHousehold, homes.length > 0 && homes.every((h) => String(h.name || "").trim()),
          homes.length ? homes.map((h) => h.name).join(", ") : t.sOpen],
        ["setup/preferences", t.stepPreferences, prefs.length > 0, prefLine],
      ];
      const next = steps.find((x) => !x[2]);
      const items = steps.map(([path, title, done, sub], i) => this._item("go", path,
        `<span class="step${done ? " done" : ""}" role="img" aria-label="${esc(done ? t.stepDone : t.stepOpen)}">${done ? icon("check") : `<b>${i + 1}</b>`}</span>`,
        title, esc(sub))).join("");
      const actions = next ? this._btn("go", t.next, "", { look: "filled", data: ` data-key="${esc(next[0])}"` }) : "";
      let html = this._section(t.setupTitle, items, { cls: "list", help: t.setupHelp, actions });
      // What makes more possible, not needed for the rest
      const lib = this._library;
      const known = (v) => (lib ? !!v : null);
      const extras = [
        [t.stepFetcher, known(lib?.fetcher), this._overview?.fetcher_setting ? t.h_fetcherAddress : t.h_fetcher],
        [t.stepPiper, known(lib?.speech), t.h_piper],
      ].map(([title, done, help]) => `<div class="item"><span class="step${done ? " done" : ""}" role="img" aria-label="${esc(done ? t.stepDone : t.stepOpen)}">` +
        `${icon(done ? "check" : "plus")}</span><div class="text"><span class="headline">${esc(title)}</span>` +
        `<span class="supporting">${esc(done == null ? "…" : done ? t.sInstalled : t.sOptional)}</span></div>${this._help(help)}</div>`).join("");
      html += this._section(t.extrasTitle, extras, { cls: "list" });
      const a = o.about;
      if (a?.version) html += `<div class="about">${esc(fill(t.about, a))}</div>`;
      return html;
    }

    // The name of each household, and its members as the cloud shows them
    _householdPage() {
      const t = this._t;
      const state = this._overviewState();
      if (state) return state;
      const homes = this._households();
      if (!homes.length) return this._section("", `<div class="muted">${esc(t.noHouseholds)}</div>`);
      return homes.map((h) => {
        const scope = `home:${h.id}`;
        const title = homes.length > 1 ? h.name || h.id : t.prefHousehold;
        return this._section(title, this._row(scope, "name", t.householdName, t.h_householdName, { text: {} }), { cls: "rows" }) + this._members(h);
      }).join("");
    }

    // Who belongs to a household: shown only, managed in the app
    _members(h) {
      const t = this._t;
      if (!Array.isArray(h.members)) return this._alertHelp("info", t.membersUnknown, t.membersHint);
      const order = { owner: 0, full: 1, limited: 2 };
      const list = [...h.members].sort((a, b) => (order[a.role] ?? 3) - (order[b.role] ?? 3) || String(a.name).localeCompare(String(b.name)));
      const rows = list.map((m) => {
        const full = [m.first_name, m.last_name].filter(Boolean).join(" ");
        const title = full || m.name;
        const sub = [full && m.name !== full && m.name !== m.first_name ? m.name : "", m.email && m.email !== title ? m.email : ""].filter(Boolean).join(" · ");
        const initial = String(title || "?").trim().charAt(0).toUpperCase();
        return `<div class="item member"><span class="member-avatar" aria-hidden="true">${esc(initial)}</span>` +
          `<div class="text"><span class="headline">${esc(title)}</span>${sub ? `<span class="supporting">${esc(sub)}</span>` : ""}</div>` +
          `<span class="badges">${m.self ? this._chip(t.memberYou, "on") : ""}${this._chip(t[`role_${m.role}`] || t.role_unknown, m.role === "owner" ? "ok" : "")}</span></div>`;
      }).join("");
      return this._section(fill(t.membersCount, { n: this._fmt(list.length) }), rows, { cls: "list", help: t.membersHint });
    }

    // The integration's log: its level, kept across restarts, and the latest lines
    _logPage() {
      const t = this._t;
      const log = this._log;
      if (!log) return this._errors.log ? this._errHtml(this._errors.log) : this._loadingHtml();
      const options = LOG_LEVELS.map((l) => ({ value: l, label: t[`logL_${l}`] }));
      let level = this._row("log:all", "level", t.logLevel, t.logLevelHint, { select: { mode: "dropdown", options } }) +
        this._row("log:all", "days", t.logDays, t.logDaysHint, { text: { suffix: t.logDaysUnit } }, true);
      // Recording the live channel: for a day or two, then it ends by itself
      const capture = [{ value: "off", label: t.logCaptureOff }, { value: "24", label: t.logCapture24 }, { value: "48", label: t.logCapture48 }];
      if (log.capture_until) {
        const until = new Date(time(log.capture_until)).toLocaleString(this._lang, { weekday: "short", hour: "2-digit", minute: "2-digit", ...timeOptions(this._hass) });
        capture.unshift({ value: "on", label: fill(t.logCaptureUntil, { t: until }) });
      }
      level += this._row("log:all", "capture", t.logCapture, t.logCaptureHint, { select: { mode: "dropdown", options: capture } });
      if (LOG_LEVELS.indexOf(log.effective) >= 0 && LOG_LEVELS.indexOf(log.effective) < LOG_LEVELS.indexOf(log.level)) {
        level += this._alert(fill(t.logEffective, { l: t[`logL_${log.effective}`] }), "info");
      }
      let html = this._section(t.logLevel, level, { cls: "rows" });
      const lines = log.lines || [];
      const body = lines.length
        ? `<div class="log">${lines.map((l) => `<div class="log-line ${esc(l.level)}"><span class="log-time">${esc(this._logTime(l.time))}</span>` +
          `<span class="log-level">${esc(l.level.toUpperCase())}</span><span class="log-source">${esc(l.source)}</span>` +
          `<span class="log-msg">${esc(l.message)}</span></div>`).join("")}</div>`
        : `<div class="muted">${esc(t.logEmpty)}</div>`;
      const actions = lines.length
        ? this._btn("logcopy", t.logCopy, "copy") + (log.days ? this._btn("logsave", t.logDownload, "download") : "")
        : "";
      html += this._section(t.logLines, body, { help: log.days ? t.logLinesHint : t.logLinesMemoryHint, actions });
      return html;
    }

    // ---- Automations ----

    // The Tonieboxes 2 with the entities automations need, their names beside them
    _liveBoxes() {
      return (this._overview?.boxes || []).filter((b) => b.entities?.player && b.entities?.figure);
    }

    // Ready-made automations for one figure, with its ID and the boxes' entities filled in.
    // The ID, not the name: a figure renamed later keeps its automations
    _figureSnippets(f) {
      const t = this._t;
      const q = (v) => JSON.stringify(v);
      const out = [];
      const boxes = this._liveBoxes();
      if (boxes.length) {
        const triggers = boxes.map((b) => `  - trigger: state\n    entity_id: ${b.entities.figure}\n` +
          `    not_from: [unavailable, unknown]\n    id: ${b.entities.player}`).join("\n");
        const test = `{{ trigger.to_state.attributes.event_type == 'placed' and trigger.to_state.attributes.tonie_id == '${f.id}' }}`;
        // Each begins the same way: this figure placed on any Toniebox 2; the box is trigger.id
        const placed = `triggers:\n${triggers}\nconditions:\n  - condition: template\n    value_template: ${q(test)}\n`;
        const box = '    target:\n      entity_id: "{{ trigger.id }}"\n';
        out.push([t.autoPlacedTitle, t.autoPlacedHint,
          `alias: ${q(fill(t.autoPlacedAlias, { n: f.name }))}\n${placed}actions:\n` +
          `  - action: storybox_plus.set_sleep_timer\n${box}    data:\n      minutes: 45\n`]);
        out.push([t.autoRepeatTitle, t.autoRepeatHint,
          `alias: ${q(fill(t.autoRepeatAlias, { n: f.name }))}\n${placed}actions:\n` +
          `  - action: media_player.repeat_set\n${box}    data:\n      repeat: all\n`]);
        out.push([t.autoLateTitle, t.autoLateHint,
          `alias: ${q(fill(t.autoLateAlias, { n: f.name }))}\n${placed}` +
          '  - condition: time\n    after: "19:30:00"\n    before: "06:00:00"\nactions:\n' +
          `  - action: media_player.media_pause\n${box}`]);
        out.push([t.autoTellTitle, t.autoTellHint,
          `alias: ${q(fill(t.autoTellAlias, { n: f.name }))}\n${placed}actions:\n` +
          `  - action: persistent_notification.create\n    data:\n      notification_id: ${q(`storybox_plus_placed_${f.id}`)}\n      title: ${q(f.name)}\n` +
          `      message: ${q(fill(t.autoTellText, { n: f.name, box: "{{ state_attr(trigger.id, 'friendly_name') }}" }))}\n`]);
      }
      if (f.kind === "creative") {
        out.push([t.autoGreetTitle, t.autoGreetHint,
          `alias: ${q(fill(t.autoGreetAlias, { n: f.name }))}\ntriggers:\n  - trigger: time\n    at: "18:30:00"\nactions:\n` +
          `  - action: storybox_plus.add_chapter\n    data:\n      figure: ${q(f.id)}\n      text: ${q(t.autoGreetText)}\n` +
          `      title: ${q(t.autoGreetChapter)}\n      replace: true\n`]);
        out.push([t.autoShuffleTitle, t.autoShuffleHint,
          `alias: ${q(fill(t.autoShuffleAlias, { n: f.name }))}\ntriggers:\n  - trigger: time\n    at: "07:00:00"\nactions:\n` +
          `  - action: storybox_plus.shuffle_chapters\n    data:\n      figure: ${q(f.id)}\n`]);
        out.push([t.autoCleanTitle, t.autoCleanHint,
          `alias: ${q(fill(t.autoCleanAlias, { n: f.name }))}\ntriggers:\n  - trigger: time\n    at: "20:00:00"\n    weekday: sun\nactions:\n` +
          `  - action: storybox_plus.remove_chapters\n    data:\n      figure: ${q(f.id)}\n      keep_last: 10\n`]);
      }
      return out;
    }

    // The data of the suggestion action for the filters chosen, in YAML lines below "data:"
    _suggestData({ genres, age, languages, lists, favourite }, indent) {
      const q = (v) => JSON.stringify(v);
      const pad = " ".repeat(indent);
      const lines = [];
      if (genres?.size || genres?.length) lines.push(`${pad}genre: [${[...genres].map(q).join(", ")}]`);
      if (Number.isFinite(age)) lines.push(`${pad}age: ${age}`);
      if (languages?.size || languages?.length) lines.push(`${pad}language: [${[...languages].map(q).join(", ")}]`);
      if (lists?.size || lists?.length) lines.push(`${pad}list: [${[...lists].map(q).join(", ")}]`);
      if (favourite) lines.push(`${pad}favourite: true`);
      return lines.length ? `${" ".repeat(indent - 2)}data:\n${lines.join("\n")}\n` : "";
    }

    // A suggestion every afternoon with the dialog's filters, as a notification
    // The page is for administrators: the suggestion's figure opens, its choice copies as an automation
    get _isPage() {
      return true;
    }

    // The actions of an automation with a suggestion: ask for one, note it under the title
    _suggestActions(filters, title, id) {
      const t = this._t;
      const q = (v) => JSON.stringify(v);
      return `actions:\n  - action: storybox_plus.suggest_figure\n${this._suggestData(filters, 6)}    response_variable: idea\n` +
        `  - if: "{{ idea.figure is not none }}"\n    then:\n      - action: persistent_notification.create\n        data:\n` +
        // Nothing to wait for: the next suggestion replaces this one
        `          notification_id: ${q(id)}\n` +
        `          title: ${q(title)}\n          message: ${q(fill(t.autoSuggestText, { n: "{{ idea.figure.name }}" }))}\n`;
    }

    // A suggestion every afternoon with the dialog's filters
    _suggestYaml(s) {
      const t = this._t;
      return `alias: ${JSON.stringify(t.autoSuggestAlias)}\ntriggers:\n  - trigger: time\n    at: "15:30:00"\n` +
        this._suggestActions(s, t.sggTitle, "storybox_plus_suggestion");
    }

    // Ready-made automations for a Toniebox 2: quieter in the evening and back in the
    // morning, a sleep timer every evening, a note when the battery runs low
    _boxSnippets(b) {
      const t = this._t;
      const q = (v) => JSON.stringify(v);
      const usual = b.settings?.values?.max_volume ?? 75;
      const evening = Math.max(1, Math.min(usual, Math.round(usual * 0.6)));
      const name = b.name || b.id;
      const out = [[t.autoQuietTitle, t.autoQuietHint,
        `alias: ${q(fill(t.autoQuietAlias, { n: name }))}\ntriggers:\n` +
        `  - trigger: time\n    at: "19:00:00"\n    id: evening\n  - trigger: time\n    at: "07:00:00"\n    id: morning\nactions:\n` +
        `  - action: storybox_plus.set_box_settings\n    target:\n      entity_id: ${b.entities.player}\n    data:\n` +
        `      max_volume: "{{ ${evening} if trigger.id == 'evening' else ${usual} }}"\n`],
      [t.autoSleepTitle, t.autoSleepHint,
        `alias: ${q(fill(t.autoSleepAlias, { n: name }))}\ntriggers:\n  - trigger: time\n    at: "19:30:00"\nconditions:\n` +
        `  - condition: state\n    entity_id: ${b.entities.player}\n    state: playing\nactions:\n` +
        `  - action: storybox_plus.set_sleep_timer\n    target:\n      entity_id: ${b.entities.player}\n    data:\n      minutes: 30\n`]];
      // A figure taken off: the next one to fetch from the shelf
      if (b.entities.figure) {
        out.push([t.autoNextTitle, t.autoNextHint,
          `alias: ${q(fill(t.autoNextAlias, { n: name }))}\ntriggers:\n  - trigger: state\n    entity_id: ${b.entities.figure}\n` +
          `    not_from: [unavailable, unknown]\nconditions:\n  - condition: template\n` +
          `    value_template: "{{ trigger.to_state.attributes.event_type == 'removed' }}"\n` +
          // No filters: the hint says to add genre, age and language under data
          this._suggestActions({}, name, `storybox_plus_suggestion_${b.id}`)]);
      }
      if (b.entities.battery) {
        // Raised below, cleared above; switched off, the box tells neither
        const { battery } = b.entities;
        const note = battery.split(".")[1];
        out.push([t.autoBatteryTitle, t.autoBatteryHint,
          `alias: ${q(fill(t.autoBatteryAlias, { n: name }))}\ntriggers:\n` +
          `  - trigger: numeric_state\n    entity_id: ${battery}\n    below: 20\n` +
          `  - trigger: numeric_state\n    entity_id: ${battery}\n    above: 20\n` +
          `  - trigger: homeassistant\n    event: start\nactions:\n  - choose:\n` +
          `      - conditions:\n          - condition: numeric_state\n            entity_id: ${battery}\n            below: 20\n` +
          `        sequence:\n          - action: persistent_notification.create\n            data:\n              notification_id: ${note}\n` +
          `              title: ${q(name)}\n              message: ${q(t.autoBatteryText)}\n` +
          `      - conditions:\n          - condition: numeric_state\n            entity_id: ${battery}\n            above: 20\n` +
          `        sequence:\n          - action: persistent_notification.dismiss\n            data:\n              notification_id: ${note}\n`]);
      }
      return out;
    }

    // The view: how to use a snippet, then each with its copy button
    _automationView(snippets) {
      const t = this._t;
      this._snippets = snippets.map(([, , yaml]) => yaml);
      let html = this._section(t.vAutomations, `<div class="muted">${esc(t.autoIntro)}</div>`,
        { help: t.autoIntroHelp, actions: this._btn("autonew", t.autoNew, "plus") });
      if (!snippets.length) return html + this._section("", `<div class="muted">${esc(t.autoNoBox)}</div>`);
      snippets.forEach(([title, hint, yaml], i) => {
        html += this._section(title, `<div class="muted">${esc(hint)}</div><pre class="snippet">${esc(yaml)}</pre>`,
          { actions: this._btn(`autocopy:${i}`, t.autoCopy, "copy") });
      });
      return html;
    }

    async _copySnippet(i) {
      await this._copyText(this._snippets?.[i]);
    }

    async _copyText(text, said = this._t.autoCopied) {
      if (!text) return;
      try {
        await navigator.clipboard.writeText(text);
        this._done = { kind: "success", text: said };
      } catch (err) {
        this._note = this._error(err);
      }
      this._render();
    }

    _logTime(iso) {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return iso;
      const ms = String(d.getMilliseconds()).padStart(3, "0");
      return `${d.toLocaleDateString(this._lang, { day: "2-digit", month: "2-digit" })} ${d.toLocaleTimeString(this._lang, { hour12: false })}.${ms}`;
    }

    _logText(lines) {
      return lines.map((l) => `${l.time} ${l.level.toUpperCase()} [${l.source}] ${l.message}`).join("\n");
    }

    // Every line kept on disk, oldest first, as a text file
    async _downloadLog() {
      try {
        const all = await this._hass.callWS({ type: "storybox_plus/log" });
        this._saveFile(`storybox_plus-${new Date().toISOString().slice(0, 10)}.log`, `${this._logText([...all.lines].reverse())}\n`, "text/plain");
      } catch (err) {
        this._note = this._error(err);
        this._render();
      }
    }

    async _copyLog() {
      const lines = this._log?.lines || [];
      const text = this._logText(lines);
      try {
        await navigator.clipboard.writeText(text);
        this._done = { kind: "success", text: this._t.logCopied };
      } catch (err) {
        this._note = this._error(err);
      }
      this._render();
    }

    // Who speaks text chapters: any text-to-speech entity of Home Assistant (none chosen:
    // Piper, if it is set up), and one of its voices in the page's language or its default
    _voiceRows(scope, e) {
      const t = this._t;
      const chosen = this._value(scope, "speech_engine") || null;
      const rows = this._row(scope, "speech_engine", t.prefEngine, t.prefEngineHint, { entity: { filter: [{ domain: "tts" }] } });
      const engine = chosen || e.speech_auto;
      if (!engine) return rows + this._infoRow(t.prefVoice, t.prefVoiceHint, t.prefVoiceNone);
      const voices = (this._voices ||= {})[engine];
      if (!voices) {
        this._loadVoices(engine);
        return rows + this._infoRow(t.prefVoice, t.prefVoiceHint, t.loading);
      }
      const options = [{ value: DEFAULT_VOICE, label: t.prefVoiceDefault }, ...voices];
      const current = this._value(scope, "voice");
      if (current && current !== DEFAULT_VOICE && !options.some((o) => o.value === current)) options.push({ value: current, label: current.split("|")[1] });
      return rows + this._row(scope, "voice", t.prefVoice, t.prefVoiceHint, { select: { mode: "dropdown", options } });
    }

    async _loadVoices(engine) {
      const loading = (this._voicesLoading ||= new Set());
      if (loading.has(engine)) return;
      loading.add(engine);
      const voices = [];
      try {
        const info = await this._hass.callWS({ type: "tts/engine/get", engine_id: engine });
        const base = String(this._hass.locale?.language || this._hass.language || "en").split(/[-_]/)[0].toLowerCase();
        const langs = (info.provider?.supported_languages || []).filter((l) => l.split(/[-_]/)[0].toLowerCase() === base);
        for (const language of langs) {
          const answer = await this._hass.callWS({ type: "tts/engine/voices", engine_id: engine, language });
          for (const v of answer.voices || []) voices.push({ value: `${language}|${v.voice_id}`, label: langs.length > 1 ? `${v.name} · ${language}` : v.name });
        }
      } catch (err) {
        // An engine without a list of voices keeps its default one
      }
      (this._voices ||= {})[engine] = voices;
      loading.delete(engine);
      this._render();
    }

    // The settings of each account by topic, and the version of the cloud
    _preferencesPage() {
      const t = this._t;
      const state = this._overviewState();
      if (state) return state;
      const entries = this._loadedEntries();
      let html = "";
      for (const e of entries) {
        const scope = `pref:${e.entry_id}`;
        const named = (title) => (entries.length > 1 ? `${title} · ${e.title}` : title);
        const keep = ANALYTICS_DAYS.map((d) => ({ value: d, label: t[`prefKeep_${d}`] }));
        html += this._section(named(t.prefListening),
          this._row(scope, "analytics", t.prefAnalytics, t.prefAnalyticsHint, { boolean: {} }) +
          this._row(scope, "analytics_days", t.prefKeep, t.prefKeepHint, { select: { mode: "dropdown", options: keep } }), { cls: "rows" });
        html += this._section(named(t.prefFigures), this._row(scope, "auto_lock", t.prefAutoLock, t.prefAutoLockHint, { boolean: {} }), { cls: "rows" });
        html += this._section(named(t.prefFavourites), this._row(scope, "favourites_mode", t.prefFavMode, t.prefFavModeHint,
          { select: { mode: "dropdown", options: FAV_MODES.map((m) => ({ value: m, label: t[`favMode_${m}`] })) } }), { cls: "rows" });
        html += this._section(named(t.prefNotices), this._row(scope, "mark_read", t.prefMarkRead, t.prefMarkReadHint, { boolean: {} }), { cls: "rows" });
        html += this._section(named(t.prefChapters),
          this._voiceRows(scope, e) +
          this._row(scope, "fetch_max_mb", t.prefFetchMax, t.prefFetchMaxHint, { text: { suffix: "MB" } }, true), { cls: "rows" });
        html += this._cloudSection(e, named(t.prefCloud));
      }
      // For the integration as a whole, whatever the accounts
      if (this._overview?.upload_access) {
        html += this._section(t.upAccessTitle, this._row("upload:all", "access", t.upAccess, t.upAccessHelp,
          { select: { mode: "dropdown", options: ["off", "users", "local"].map((v) => ({ value: v, label: t[`upAccess_${v}`] })) } }), { cls: "rows" });
      }
      // Without the Supervisor the Media Fetcher app is not found by itself: its address is set here
      const fetch = this._overview?.fetcher_setting;
      if (fetch) {
        html += this._section(t.fetchSetTitle,
          this._row("fetcher:all", "url", t.fetchSetUrl, t.fetchSetUrlHint, { text: { type: "url" } }) +
          this._row("fetcher:all", "token", t.fetchSetToken, fetch.token ? t.fetchSetTokenKept : t.fetchSetTokenHint, { text: { type: "password" } }),
          { cls: "rows" });
      }
      return html;
    }

    // The cloud in one line: it fits, it was updated and is not tested yet, or it answers
    // differently than expected. The versions and when it was last tested are behind
    // the (i). The test is offered while the cloud runs a release this version was not
    // tested with and no test of it passed, or while the last test found something;
    // what it found goes into the issue on GitHub, not onto the page
    _cloudSection(e, title) {
      const t = this._t;
      const c = e.cloud || {};
      const k = c.check;
      const differs = (k?.results || []).some((r) => r.status === "changed" || r.status === "failed");
      const passed = !!k && !differs && k.release === c.release;
      const at = time(k?.at);
      const help = [
        c.version ? fill(t.cloudDetail, { v: c.version, t: c.tested || "?" }) : "",
        Number.isFinite(at)
          ? fill(t.cloudChecked, { d: new Date(at).toLocaleString(this._lang, { dateStyle: "medium", timeStyle: "short", ...timeOptions(this._hass) }) }) : "",
        t.cloudCheckHelp,
      ].filter(Boolean).join(" ");
      let body;
      if (!c.version) body = this._alertHelp("info", t.cloudUnknown);
      else if (differs) body = this._alertHelp("warning", t.cloudBad);
      else if (c.matches || passed) body = this._alertHelp("success", t.cloudFits);
      else body = this._alertHelp("info", t.cloudNew);
      if (differs || (c.version && !c.matches && !passed)) {
        const busy = this._cloudBusy === e.entry_id;
        body += `<div class="bar-row">${this._btn(`cloudcheck:${e.entry_id}`, t.cloudCheck, "refresh", { look: differs ? "plain" : "filled", disabled: busy })}` +
          `${differs ? this._btn(`cloudissue:${e.entry_id}`, t.cloudIssue, "upload") + this._help(t.cloudIssueHelp) : ""}</div>`;
      }
      return this._section(title, body, { help });
    }

    // Reads only; the integration answers with what it found
    async _checkCloud(entryId) {
      if (!this._hass || this._cloudBusy) return;
      this._cloudBusy = entryId;
      this._note = null;
      this._render();
      try {
        const report = await this._hass.callWS({ type: "storybox_plus/cloud/check", entry_id: entryId });
        const entry = this._loadedEntries().find((e) => e.entry_id === entryId);
        if (entry) entry.cloud = { ...entry.cloud, check: report };
      } catch (err) {
        this._note = this._error(err);
      }
      this._cloudBusy = null;
      this._render();
    }

    // A new issue on GitHub with what the check found: requests by their shape, field
    // names, kinds and versions, nothing of the account. In English, as the issues are
    _reportCloud(entryId) {
      const c = this._loadedEntries().find((e) => e.entry_id === entryId)?.cloud;
      const k = c?.check;
      if (!k) return;
      const differs = k.results.filter((r) => r.status === "changed" || r.status === "failed");
      const what = [
        "The check of the cloud interface (Setup → Preferences → Cloud) found requests that answer differently than expected.",
        "",
        `Cloud release: ${k.release || "unknown"} (tested with ${k.tested || "unknown"})`,
        `Checked: ${k.at}`,
        "",
        ...differs.map((r) => `- \`${r.name}\` ${r.status}${r.detail.length ? `: ${r.detail.join("; ")}` : ""}`),
      ].join("\n");
      const query = new URLSearchParams({
        template: "bug_report.yml",
        title: `Cloud interface changed (${k.release || "unknown release"})`,
        what,
        version: this._overview?.about?.version || "",
        ha_version: this._hass?.config?.version || "",
        // The form asks for a device; this report is about none
        display: "none (cloud interface check)",
      });
      window.open(`${ISSUES_URL}/new?${query}`, "_blank", "noopener,noreferrer");
    }
  }

  customElements.define("storybox-plus-panel", StoryboxPlusPanel);
}
