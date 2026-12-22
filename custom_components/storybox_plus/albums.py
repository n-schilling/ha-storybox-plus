"""Creative albums: files of the library that belong together and go onto a creative figure as one.

An account keeps its own creative albums: a name, the library files in the
order they play, and, if wanted, a picture, a genre, the age it is meant from
and a language, as bought figures carry them. An album goes onto a creative
figure as a whole: the figure's chapters become the album's files, nothing
else. While the figure holds exactly the chapters the album put there, it
plays like a bought figure of its own (ALBUM_PREFIX and the album's ID): its
stars, lists, settings and listening belong to the album, on whichever figure
it lies.

Only this integration knows that a figure carries an album. What it put there
is kept as a placement: the cloud's chapter IDs and the files they came from.
A figure whose chapters were changed elsewhere (the Tonies app) no longer
matches its placement: it is a creative figure again, and the page offers to
put the album back. An album changed after it was laid on keeps playing as it
was on that figure; the page says so and offers to bring the figure up to date.

The pictures lie hidden in the library's folder (``.albums``), so a backup
with the media folder keeps them, under a name with a random part that the
page and the dashboard card load without signing in.
"""

from __future__ import annotations

from collections.abc import Iterable
import contextlib
from dataclasses import dataclass, field, replace
from http import HTTPStatus
import logging
from pathlib import Path
import re
import secrets
from typing import Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_hex

from . import collection
from .const import ALBUM_PREFIX, DOMAIN
from .lists import clean_name

_LOGGER = logging.getLogger(__name__)

# The longest name of an album, the most albums an account keeps, the most files of one
NAME_MAX = 60
ALBUMS_MAX = 100
# The cloud keeps at most this many chapters on a creative figure
ITEMS_MAX = 250
# The ages a figure can be meant from, as the cloud names them
AGE_MAX = 18
LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
GENRE_MAX = 64
# The pictures: where they lie inside the library's folder, what they may be, how large
IMAGE_FOLDER = ".albums"
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
IMAGE_MAX_BYTES = 5 * 1024 * 1024
IMAGE_URL = f"/api/{DOMAIN}/album_image"
IMAGE_NAME = re.compile(r"^[0-9a-f]{32}-[0-9a-f]{32}\.(png|jpg|jpeg|webp)$")

DATA_IMAGE_VIEW: HassKey[bool] = HassKey(f"{DOMAIN}_album_image_view")

_MESSAGES = {
    "unknown_album": "The account has no such creative album",
    "invalid_name": "A creative album needs a name",
    "too_many": f"An account keeps at most {ALBUMS_MAX} creative albums",
    "too_many_items": f"A creative figure takes at most {ITEMS_MAX} chapters",
    "unknown_item": "The library has no such file",
    "double_item": "A file can be in a creative album only once",
    "not_image": "A picture must be a PNG, JPEG or WebP file",
    "image_too_large": "A picture may be at most 5 MB",
    "unknown_file": "The uploaded file is not there any more",
}


class AlbumError(Exception):
    """A change of the creative albums that is refused; the code names why."""

    def __init__(self, code: str) -> None:
        """Keep the code and its message."""
        super().__init__(code)
        self.code = code
        self.message = _MESSAGES[code]


@dataclass(frozen=True, slots=True)
class Album:
    """A creative album of an account."""

    id: str
    name: str
    # Library IDs, in the order the figure plays them
    items: tuple[str, ...] = ()
    # The picture's file name in IMAGE_FOLDER; None: the figure's picture shows
    image: str | None = None
    genre_key: str | None = None
    genre_title: str | None = None
    min_age: int | None = None
    language: str | None = None

    @property
    def key(self) -> str:
        """What the album stands as among the figures: ALBUM_PREFIX and its ID."""
        return ALBUM_PREFIX + self.id

    @property
    def image_url(self) -> str | None:
        """Where the page and the card load its picture."""
        return f"{IMAGE_URL}/{self.image}" if self.image else None


@dataclass(frozen=True, slots=True)
class Placed:
    """One chapter an album put on a figure: the cloud's ID, the file and the title it had."""

    chapter_id: str
    item_id: str
    title: str


@dataclass(frozen=True, slots=True)
class Placement:
    """What an album put on a creative figure, in the figure's order."""

    album_id: str
    chapters: tuple[Placed, ...]
    # The cloud's IDs of the chapters, in order: compared on every look at the figure
    chapter_ids: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        """Keep the chapters' IDs once."""
        object.__setattr__(self, "chapter_ids", tuple(c.chapter_id for c in self.chapters))


class CreativeAlbums:
    """The creative albums of one account and what they put on its figures."""

    def __init__(self, store: Store[dict[str, Any]] | None) -> None:
        """Start empty; async_load reads the store (none: kept in memory only)."""
        self._store = store
        self._albums: dict[str, Album] = {}
        # tonie_id -> what an album put there
        self._placements: dict[str, Placement] = {}

    async def async_load(self) -> None:
        """Read the store; what does not fit is left out."""
        raw = await self._store.async_load() if self._store is not None else None
        if not isinstance(raw, dict):
            return
        for item in raw.get("albums") or ():
            if (album := _album_from(item)) is not None:
                self._albums[album.id] = album
        placements = raw.get("placements")
        for tonie_id, item in placements.items() if isinstance(placements, dict) else ():
            if (placement := _placement_from(item)) is not None and placement.album_id in (
                self._albums
            ):
                self._placements[str(tonie_id)] = placement

    # ------------------------------------------------------------ reading

    def images(self) -> set[str]:
        """The file names of the albums' own pictures."""
        return {album.image for album in self._albums.values() if album.image}

    def all(self) -> list[Album]:
        """Every album, by name."""
        return sorted(self._albums.values(), key=lambda a: (a.name.casefold(), a.id))

    def get(self, album_id: str) -> Album | None:
        """The album with the ID, if any."""
        return self._albums.get(album_id)

    def keys(self) -> set[str]:
        """What the albums stand as among the figures."""
        return {a.key for a in self._albums.values()}

    def placement(self, tonie_id: str) -> Placement | None:
        """What an album put on the figure, if anything."""
        return self._placements.get(tonie_id)

    def placed_on(self, album_id: str) -> list[str]:
        """The figures the album was put on (whether they still hold it or not)."""
        return sorted(t for t, p in self._placements.items() if p.album_id == album_id)

    # ------------------------------------------------------------ changing

    def _get(self, album_id: str) -> Album:
        if (album := self._albums.get(album_id)) is None:
            raise AlbumError("unknown_album")
        return album

    async def async_create(self, name: str) -> Album:
        """Make an empty album with a name."""
        if len(self._albums) >= ALBUMS_MAX:
            raise AlbumError("too_many")
        album = Album(id=ulid_hex(), name=_check_name(name))
        self._albums[album.id] = album
        await self.async_save()
        return album

    async def async_update(
        self, album_id: str, known_items: Iterable[str], **changes: Any
    ) -> Album:
        """Change what is given: name, items, genre (key and title), min_age, language."""
        album = self._get(album_id)
        fields: dict[str, Any] = {}
        if "name" in changes:
            fields["name"] = _check_name(changes["name"])
        if "items" in changes:
            items = tuple(changes["items"])
            if len(items) > ITEMS_MAX:
                raise AlbumError("too_many_items")
            if len(set(items)) != len(items):
                raise AlbumError("double_item")
            known = set(known_items)
            # Files the album has already keep their place even if the library lost them
            if any(i not in known and i not in album.items for i in items):
                raise AlbumError("unknown_item")
            fields["items"] = items
        if "genre" in changes:
            genre = changes["genre"]
            fields["genre_key"] = genre["key"][:GENRE_MAX] if genre else None
            fields["genre_title"] = (
                (genre.get("title") or genre["key"])[:GENRE_MAX] if genre else None
            )
        if "min_age" in changes:
            fields["min_age"] = changes["min_age"]
        if "language" in changes:
            fields["language"] = changes["language"]
        album = replace(album, **fields)
        self._albums[album_id] = album
        await self.async_save()
        return album

    async def async_set_image(
        self, hass: HomeAssistant, album_id: str, image: tuple[bytes, str] | None
    ) -> Album:
        """Give the album a picture (its bytes and the file's ending), or take it away (None)."""
        album = self._get(album_id)
        name: str | None = None
        if image is not None:
            data, suffix = image[0], image[1].lower()
            if suffix not in IMAGE_TYPES:
                raise AlbumError("not_image")
            check_image(data)
            name = f"{album.id}-{secrets.token_hex(16)}{suffix}"
            await hass.async_add_executor_job(_store_image, image_folder(hass), data, name)
        if album.image:
            await hass.async_add_executor_job(_remove_image, image_folder(hass), album.image)
        album = replace(album, image=name)
        self._albums[album_id] = album
        await self.async_save()
        return album

    async def async_remove(self, hass: HomeAssistant, album_id: str) -> None:
        """Delete an album; the figures it lies on keep their chapters as creative ones."""
        album = self._get(album_id)
        if album.image:
            await hass.async_add_executor_job(_remove_image, image_folder(hass), album.image)
        del self._albums[album_id]
        for tonie_id in self.placed_on(album_id):
            del self._placements[tonie_id]
        await self.async_save()

    async def async_place(self, tonie_id: str, placement: Placement | None) -> None:
        """Keep what an album put on a figure, or forget it (None)."""
        if placement is None:
            if self._placements.pop(tonie_id, None) is None:
                return
        else:
            self._placements[tonie_id] = placement
        await self.async_save()

    async def async_save(self) -> None:
        """Write everything now."""
        if self._store is None:
            return
        await self._store.async_save(
            {
                "albums": [_album_data(a) for a in self._albums.values()],
                "placements": {t: _placement_data(p) for t, p in self._placements.items()},
            }
        )


# ---------------------------------------------------------------- pictures


def image_folder(hass: HomeAssistant) -> Path:
    """Where the pictures of the albums lie: hidden in the library's folder."""
    return collection.folder(hass) / IMAGE_FOLDER


def read_image(source: Path) -> tuple[bytes, str]:
    """Read an uploaded picture with its ending, refusing what is no picture (blocking)."""
    if source.suffix.lower() not in IMAGE_TYPES:
        raise AlbumError("not_image")
    if source.stat().st_size > IMAGE_MAX_BYTES:
        raise AlbumError("image_too_large")
    return source.read_bytes(), source.suffix.lower()


def check_image(data: bytes) -> None:
    """Refuse bytes that are empty, too many or no PNG, JPEG or WebP picture."""
    if not data:
        raise AlbumError("unknown_file")
    if len(data) > IMAGE_MAX_BYTES:
        raise AlbumError("image_too_large")
    if not _looks_like_image(data):
        raise AlbumError("not_image")


def _store_image(folder: Path, data: bytes, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)


def _looks_like_image(data: bytes) -> bool:
    """Whether the bytes start as a PNG, a JPEG or a WebP file do."""
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def _remove_image(folder: Path, name: str) -> None:
    (folder / name).unlink(missing_ok=True)


def _remove_images(folder: Path, names: set[str] | None) -> int:
    """Delete pictures by name (None: every one), only such as albums name; returns how many went.

    A picture that cannot be deleted is logged and left; with every picture gone,
    the folder goes as well.
    """
    if not folder.is_dir():
        return 0
    removed = 0
    for path in folder.iterdir() if names is None else (folder / n for n in names):
        if not IMAGE_NAME.match(path.name) or not path.is_file():
            continue
        try:
            path.unlink()
        except OSError as err:
            _LOGGER.warning("The album picture %s could not be deleted: %s", path.name, err)
            continue
        removed += 1
    if names is None:
        with contextlib.suppress(OSError):
            folder.rmdir()
    return removed


async def _async_remove(hass: HomeAssistant, names: set[str] | None) -> int:
    """Delete pictures; a folder that cannot be read is logged, never raised."""
    try:
        return await hass.async_add_executor_job(_remove_images, image_folder(hass), names)
    except OSError as err:
        _LOGGER.warning("The album pictures could not be deleted: %s", err)
        return 0


async def async_remove_account_images(
    hass: HomeAssistant, store: Store[dict[str, Any]], others: list[Store[dict[str, Any]]]
) -> int:
    """Delete the pictures of an account's albums that no album of another account names.

    Read from the stores, so it works for an entry that is not loaded too; the
    caller removes the account's store afterwards. Returns how many went.
    """

    async def names(source: Store[dict[str, Any]]) -> set[str]:
        albums = CreativeAlbums(source)
        await albums.async_load()
        return albums.images()

    own = await names(store)
    if not own:
        return 0
    for other in others:
        own -= await names(other)
    removed = await _async_remove(hass, own)
    if removed:
        _LOGGER.info("Deleted %s pictures of the removed account's albums", removed)
    return removed


async def async_remove_all_images(hass: HomeAssistant) -> int:
    """Delete every album picture: the last account went, and with it every album.

    Nothing else uses the folder: only an album's picture is written there, the
    library does not list hidden folders, and an account set up again starts
    without albums. Files of other names stay. Returns how many went.
    """
    removed = await _async_remove(hass, None)
    if removed:
        _LOGGER.info("Deleted %s pictures of the albums with the last account", removed)
    return removed


class AlbumImageView(HomeAssistantView):
    """Serves the pictures of the albums; the random part of the name is the key."""

    url = IMAGE_URL + "/{name}"
    name = f"api:{DOMAIN}:album_image"
    requires_auth = False

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        """Answer with the picture, or 404."""
        if not IMAGE_NAME.match(name):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        hass: HomeAssistant = request.app["hass"]
        path = image_folder(hass) / name
        if not await hass.async_add_executor_job(path.is_file):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.FileResponse(
            path,
            headers={
                "Content-Type": IMAGE_TYPES[path.suffix.lower()],
                # A new picture gets a new name: the old one may be kept for long
                "Cache-Control": "public, max-age=31536000, immutable",
            },
        )


@callback
def async_register_image_view(hass: HomeAssistant) -> None:
    """Serve the pictures, once per run of Home Assistant."""
    if hass.data.get(DATA_IMAGE_VIEW):
        return
    hass.data[DATA_IMAGE_VIEW] = True
    hass.http.register_view(AlbumImageView())


# ---------------------------------------------------------------- store


def _check_name(name: Any) -> str:
    cleaned = clean_name(name)[:NAME_MAX].rstrip()
    if not cleaned:
        raise AlbumError("invalid_name")
    return cleaned


def _album_data(album: Album) -> dict[str, Any]:
    return {
        "id": album.id,
        "name": album.name,
        "items": list(album.items),
        "image": album.image,
        "genre_key": album.genre_key,
        "genre_title": album.genre_title,
        "min_age": album.min_age,
        "language": album.language,
    }


def _album_from(raw: Any) -> Album | None:
    if not isinstance(raw, dict):
        return None
    album_id, name = raw.get("id"), raw.get("name")
    if not isinstance(album_id, str) or not isinstance(name, str) or not name.strip():
        return None
    items = raw.get("items")
    image = raw.get("image")
    min_age = raw.get("min_age")

    def text(key: str) -> str | None:
        value = raw.get(key)
        return value if isinstance(value, str) and value else None

    return Album(
        id=album_id,
        name=name.strip()[:NAME_MAX],
        items=tuple(
            dict.fromkeys(i for i in items if isinstance(i, str)) if isinstance(items, list) else ()
        ),
        image=image if isinstance(image, str) and IMAGE_NAME.match(image) else None,
        genre_key=text("genre_key"),
        genre_title=text("genre_title"),
        min_age=min_age
        if isinstance(min_age, int) and not isinstance(min_age, bool) and 0 <= min_age <= AGE_MAX
        else None,
        language=text("language"),
    )


def _placement_data(placement: Placement) -> dict[str, Any]:
    return {
        "album_id": placement.album_id,
        "chapters": [[c.chapter_id, c.item_id, c.title] for c in placement.chapters],
    }


def _placement_from(raw: Any) -> Placement | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("album_id"), str):
        return None
    chapters = raw.get("chapters")
    if not isinstance(chapters, list):
        return None
    placed = []
    for item in chapters:
        if (
            not isinstance(item, list)
            or len(item) != 3
            or not all(isinstance(part, str) for part in item)
        ):
            return None
        placed.append(Placed(item[0], item[1], item[2]))
    return Placement(raw["album_id"], tuple(placed))
