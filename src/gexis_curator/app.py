# SPDX-License-Identifier: GPL-3.0-or-later
"""The web service: the JSON API under /api/ and the built screens everywhere else."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import (
    __version__,
    access,
    acoustid,
    answers,
    apply,
    art,
    artists,
    catalogue,
    changed_before,
    cover_rights,
    covers,
    damage,
    diagnostics,
    duplicates,
    events,
    fanart,
    filters,
    finding,
    first_start,
    fresh,
    history,
    jobs,
    keys,
    letting_go,
    library,
    library_profiles,
    limits,
    logs,
    loose_rows,
    lyrics,
    mirror,
    moving,
    notify,
    one_go,
    pictures,
    players,
    playing,
    plugins,
    proposals,
    refreshing,
    releases,
    removing,
    sorting,
    sound,
    sources,
    tidying,
    unread,
    watch,
)
from .access import ACCESS_KEY, Access, BreachCheck, PasswordFile, Scrypt, Sessions
from .albums import add_routes as add_album_routes
from .albums import covers_ahead
from .alone import alone
from .apply import (
    APPLY_KEY,
    ApplyService,
    apply_hooks,
    apply_sure,
    edits_written,
    tidied,
    undo_asked,
    undo_hooks,
    undone_at,
    use_picked,
    write_waiting,
)
from .body import refuse
from .breach import seen_in_breach
from .catalogue import CATALOGUE_KEY, Catalogue, Installs
from .config import Config
from .db import open_database
from .editing import UPLOADS_KEY, edit_hooks
from .editing import add_routes as add_edit_routes
from .folders import add_routes as add_browse_routes
from .jobs import SCHEDULER_KEY, Hooks, Jobs, Scheduler
from .keys import KEYS_KEY, Keys, KeyService
from .library import (
    SERVICE_KEY,
    Libraries,
    LibraryService,
    check_after,
    mounted_folders,
    report_hooks,
    scan_hooks,
)
from .limits import Limiter
from .mirror import MIRROR_KEY, Mirror, MirrorService, check
from .notify import NOTIFY_KEY, Notifications, Results
from .outside import CLIENT_KEY, OPEN_KEY, new_client, new_open_client
from .players import PLAYERS_KEY, PlayerService
from .plugins import PLUGINS_KEY, PluginService, PluginStore
from .proposals import (
    MATCH_KEY,
    MatchService,
    Proposals,
    as_it_ends,
    gather,
    identify_after,
    match_hooks,
    pick_hooks,
    together_no_more,
)
from .settings import Settings
from .slots import SlotServer
from .undo import UndoStore

log = logging.getLogger(__name__)

CONFIG_KEY = web.AppKey("config", Config)

# Sent with every response, errors included. Svelte sets inline styles, hence
# 'unsafe-inline' for styles only; no script comes from anywhere but the service.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

# A file at the top of the built screens, such as the icon: one plain name.
_ROOT_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


async def _add_security_headers(request: web.Request, response: web.StreamResponse) -> None:
    response.headers.update(SECURITY_HEADERS)
    if request.path.startswith("/assets/") and response.status in (200, 304):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


async def health(_request: web.Request) -> web.Response:
    """Docker's health check; reachable without logging in (decision 0019)."""
    return web.json_response({"status": "ok", "version": __version__})


async def api_not_found(_request: web.Request) -> web.Response:
    return refuse(
        "not found",
        "the screen asked for something this curator doesn’t have. Reload the page: it may be "
        "older than the curator.",
        404,
    )


async def screens(request: web.Request) -> web.StreamResponse:
    """The screens decide what each path shows, so any other path gets index.html."""
    ui_dir = request.app[CONFIG_KEY].ui_dir
    name = request.match_info["tail"]
    if _ROOT_FILE.match(name) and name != "index.html":
        candidate = ui_dir / name
        if candidate.is_file():
            return web.FileResponse(candidate)
    index = ui_dir / "index.html"
    if not index.is_file():
        return web.Response(status=503, text="The screens have not been built.\n")
    response = web.FileResponse(index)
    response.headers["Cache-Control"] = "no-cache"
    return response


LIMITER_KEY = web.AppKey("limiter", Limiter)
JOBS_KEY = web.AppKey("jobs", Jobs)
ONE_KEY = web.AppKey("one_go", one_go.OneGo)


async def _client(app: web.Application) -> AsyncIterator[None]:
    app[CLIENT_KEY] = new_client(app[LIMITER_KEY])
    app[OPEN_KEY] = new_open_client()
    yield
    await app[CLIENT_KEY].close()
    await app[OPEN_KEY].close()


def _nothing(_: Exception) -> None:
    """What a step that couldn't be taken leaves."""


def _describer(app: web.Application) -> Any:
    """How a job's subjects are named in its progress: album titles, artist names, files."""

    def describe(job: dict[str, Any], subjects: list[str]) -> list[str]:
        if job["kind"] == "artists":
            names = job["params"].get("names") or {}
            return [str(names.get(s, s)) for s in subjects]
        if job["kind"] == "models":
            return [Path(s).name for s in subjects]
        if job["kind"] == "report":
            return []  # the whole library, which its name says
        head = str(job["library"]).split(":")[0]
        if not head.isdigit():
            return subjects
        if job["kind"] == "undo" and (one := job["params"].get("album")):
            # One album of the job's: that album, not the folder it was taken out of.
            folder = str(one["folder"])
            [title] = app[SERVICE_KEY].libraries.titles(int(one["library"]), [folder])
            # Gone from the library once it is put back: its folder's name, without its year.
            return [
                re.sub(r"^\d{4} - (?=.)", "", title) if title == folder.rsplit("/")[-1] else title
            ]
        return app[SERVICE_KEY].libraries.titles(int(head), subjects)

    return describe


_BEGUN: set[asyncio.Task[None]] = set()


def _undo_asked(
    app: web.Application, letting: letting_go.LettingGo, _scheduler: Scheduler, job: dict[str, Any]
) -> None:
    """A job that stopped or wrote an album, and had an Undo asked for: begun in the background,
    after what a stop left half done is put right."""

    async def begin() -> None:
        try:
            while letting.tasks:
                await asyncio.wait(set(letting.tasks))
            await undo_asked(app[APPLY_KEY], int(job["id"]))
            app[SCHEDULER_KEY].poke()
        except Exception:
            log.exception("Job %d: an Undo kept for it couldn't be begun", job["id"])

    task = asyncio.create_task(begin())
    _BEGUN.add(task)
    task.add_done_callback(_BEGUN.discard)


def _needs(app: web.Application) -> Any:
    """The hosts a job can't go on without: MusicBrainz, or the mirror that stands in for it."""

    def needs(job: dict[str, Any]) -> list[str]:
        if jobs.first_of(job) not in jobs.NEEDS_MUSICBRAINZ:
            return []
        mirror = app[MIRROR_KEY].current()
        return [mirror.host if mirror else "musicbrainz.org"]

    return needs


def _answers(app: web.Application) -> Any:
    """Whether MusicBrainz, or the mirror, answers a look-up and a search it always knows."""

    async def answers(_host: str) -> bool:
        mirror = app[MIRROR_KEY].current() or Mirror("https://musicbrainz.org")
        return await check(app[CLIENT_KEY], mirror) is None

    return answers


def _caller(app: web.Application) -> Any:
    """How a job's report names its albums."""

    def called(job: dict[str, Any], subjects: list[str]) -> dict[str, str]:
        head = str(job["library"]).split(":")[0]
        if not head.isdigit() or job["kind"] in ("artists", "models"):
            return {}
        return app[SERVICE_KEY].libraries.called(int(head), subjects)

    return called


def _queue(
    kinds: Mapping[str, str],
    hooks: Mapping[str, Hooks],
    calls: Mapping[str, Any],
    finished: list[Any],
    paces: Mapping[str, Any] | None = None,
    stopped: list[Any] | None = None,
) -> object:
    """The slot socket for workers, and the scheduler, for the life of the service."""

    async def run(app: web.Application) -> AsyncIterator[None]:
        slots = SlotServer(app[LIMITER_KEY], asyncio.get_running_loop())
        slots.calls.update(calls)
        scheduler = Scheduler(app[JOBS_KEY], kinds, slots, hooks)
        slots.calls["check.found"] = scheduler.told_found
        scheduler.finished.extend(finished)
        scheduler.stopped.extend(stopped or [])
        scheduler.ending.append(as_it_ends(app[MATCH_KEY]))
        scheduler.paces.update(paces or {})
        scheduler.held, scheduler.there = app[ONE_KEY].held, app[ONE_KEY].there
        scheduler.coming, scheduler.unwritten = app[ONE_KEY].coming, app[ONE_KEY].unwritten
        letting = letting_go.LettingGo(app[APPLY_KEY], app[artists.ARTISTS_KEY])
        scheduler.let_go = partial(letting.of, scheduler)
        scheduler.give_up = partial(letting.given_up, scheduler)
        scheduler.finished.append(letting.ended)
        scheduler.stopped.append(letting.ended)
        scheduler.missing = partial(letting_go.missing, app[JOBS_KEY], app[SERVICE_KEY].libraries)
        scheduler.at_now = undone_at(app[APPLY_KEY])
        app[SERVICE_KEY].libraries.on = scheduler.on
        scheduler.describe = _describer(app)
        scheduler.needs, scheduler.answers = _needs(app), _answers(app)
        scheduler.called = _caller(app)
        # The log names units by number, and workers send their records to it (0061).
        scheduler.about = diagnostics.about_units(app)
        scheduler.logs = app[diagnostics.DIAGNOSTICS_KEY].pipeline.worker_queue()
        scheduler.debugging = logs.debugging_on
        app[SCHEDULER_KEY] = scheduler
        if said := getattr(app[JOBS_KEY].conn, "opened", ""):
            log.info(said)
        # Nothing kept in the database may stop the service from starting: a step that can't
        # be taken is told in the log, and the next is taken.
        for what, step in (
            (
                "duplicates left half done",
                partial(duplicates.recover, app[duplicates.DUPLICATES_KEY]),
            ),
            ("moves left half done", partial(moving.adopt, app[SERVICE_KEY], app[MATCH_KEY])),
            ("loose folders kept by an older version", partial(together_no_more, app[MATCH_KEY])),
            (
                "what was asked before it stopped",
                partial(
                    one_go.adopt_once,
                    app[filters.FILTERS_KEY],
                    partial(
                        one_go.adopt, app[MATCH_KEY], app[JOBS_KEY], write_waiting(app[APPLY_KEY])
                    ),
                    partial(artists.adopt, app[artists.ARTISTS_KEY]),
                ),
            ),
        ):
            alone(step, _nothing, log, f"Start-up couldn't take up {what}")
        letting.start(scheduler)
        # Undos pressed while a job was under way, begun as what they are for is written.
        asked = partial(_undo_asked, app, letting)
        scheduler.stopped.append(asked)
        scheduler.written.append(asked)
        for number in alone(
            app[APPLY_KEY].jobs.undo_kept,
            lambda _: [],
            log,
            "Start-up couldn't read the Undos kept",
        ):
            alone(
                partial(asked, scheduler, {"id": number}),
                _nothing,
                log,
                "Start-up couldn't begin an Undo kept",
                number,
            )
        scheduler.settling = app[PLAYERS_KEY].settling
        app[PLAYERS_KEY].carry_on()
        task = asyncio.create_task(scheduler.run())
        yield
        task.cancel()
        letting.stop()
        app[PLAYERS_KEY].stop()
        await scheduler.stop()
        slots.close()

    return run


def create_app(
    config: Config,
    *,
    cost: Scrypt | None = None,
    breach_check: BreachCheck | None = None,
    acoustid_api: str = acoustid.API,
    fanart_api: str = fanart.API,
    lyrics_api: str = lyrics.API,
    kinds: Mapping[str, str] = jobs.KINDS,
    intervals: Mapping[str, float] = limits.INTERVALS,
) -> web.Application:
    """The service. Tests pass a cheaper scrypt cost and stand-ins for outside services."""
    # Each request logged by its route, and any unexpected failure answered with a
    # reference (decision 0061), outside the login so they cover it too.
    app = web.Application(
        middlewares=[
            answers.compressed,
            diagnostics.requests_logged,
            diagnostics.errors_explained,
            access.require_login,
        ]
    )
    app[CONFIG_KEY] = config
    conn = open_database(config.config_dir / "curator.db")
    # What changed, told to the screens at once (rc.13 findings).
    app[events.EVENTS_KEY] = live = events.Events()

    async def ask_pwned_passwords(password: str) -> bool | None:
        return await seen_in_breach(password, app[CLIENT_KEY])

    settings = Settings(conn)
    app[filters.FILTERS_KEY] = settings
    app[ACCESS_KEY] = Access(
        PasswordFile(config.config_dir / "password", cost or Scrypt()),
        Sessions(conn),
        breach_check or ask_pwned_passwords,
        settings,
    )
    app[KEYS_KEY] = KeyService(
        Keys(conn), config.acoustid_app_key, acoustid_api, fanart_api=fanart_api
    )
    app[LIMITER_KEY] = Limiter(intervals)
    app[MIRROR_KEY] = MirrorService(settings, app[LIMITER_KEY])
    app[JOBS_KEY] = Jobs(conn)
    app[JOBS_KEY].changed = live.store("jobs")
    app[PLUGINS_KEY] = PluginService(config.plugin_folder, PluginStore(conn), app[LIMITER_KEY])
    app[CATALOGUE_KEY] = Catalogue(
        config.config_dir / "catalogue",
        app[PLUGINS_KEY],
        Installs(conn),
        url=config.catalogue_url or catalogue.INDEX,
        key=config.catalogue_key or catalogue.KEY,
    )
    libraries = Libraries(conn)
    libraries.changed = live.store("libraries")
    app[ACCESS_KEY].first = libraries.first
    app[first_start.FIRST_KEY] = settings
    libraries.reported = live.store("report")
    folders = (
        list(config.folders)
        if config.folders is not None
        else mounted_folders(
            Path("/proc/self/mountinfo"), [config.config_dir, config.plugin_folder]
        )
    )
    app[SERVICE_KEY] = LibraryService(libraries, app[JOBS_KEY], folders)
    # Library profiles (decision 0070): how each library's files are written.
    app[library_profiles.PROFILES_KEY] = app[SERVICE_KEY].profiles = library_profiles.Profiles(conn)
    app[MATCH_KEY] = MatchService(
        Proposals(conn), libraries, app[JOBS_KEY], app[KEYS_KEY], app[PLUGINS_KEY]
    )
    app[MATCH_KEY].server = app[MIRROR_KEY].params
    app[SERVICE_KEY].identifies = app[MATCH_KEY].on
    libraries.noticed = app[MATCH_KEY].noticed
    app[MATCH_KEY].proposals.changed = live.store("proposals")
    app[MATCH_KEY].settings = settings
    app[sources.SOURCES_KEY] = settings
    # Artist pictures and biographies (Phase 15): found pictures wait in /config/artists.
    app[artists.ARTISTS_KEY] = artists.ArtistService(
        artists.Artists(conn),
        libraries,
        app[JOBS_KEY],
        app[KEYS_KEY],
        config.config_dir / "artists",
        server=app[MIRROR_KEY].params,
        settings=settings,
        places=app[MATCH_KEY].places,
        places_mark=app[MATCH_KEY].standing_mark,
    )
    app[artists.ARTISTS_KEY].artists.changed = live.store("artists")
    # Covers as the lists show them (decision 0096), in /config/covers.
    app[covers.COVERS_KEY] = covers.Covers(config.config_dir / "covers")
    libraries.read_in = covers_ahead(app[covers.COVERS_KEY], libraries, folders)
    app.on_shutdown.append(lambda ended: ended[covers.COVERS_KEY].stop())
    # Find a cover or a picture (decision 0063): what each service offers, kept a day.
    app[art.ART_KEY] = art.ArtService(config.config_dir / "find-art")
    app[artists.ARTISTS_KEY].of_others = lambda mbid: app[art.ART_KEY].bios.get(mbid) or []
    app[pictures.WEB_KEY] = pictures.WebSearch(settings, app[KEYS_KEY].keys, app[LIMITER_KEY])
    app[PLAYERS_KEY] = PlayerService(
        app[PLUGINS_KEY], libraries, app[MATCH_KEY].proposals, settings
    )
    app[SERVICE_KEY].players = app[PLAYERS_KEY].ids
    app[SERVICE_KEY].shown = app[PLAYERS_KEY].shown
    app[MATCH_KEY].forms = app[PLAYERS_KEY].forms
    # What Library's actions find is written album by album (decision 0107).
    one = app[ONE_KEY] = one_go.OneGo(app[MATCH_KEY])
    # What refreshes came to (decision 0131).
    store = app[fresh.FRESH_KEY] = fresh.Store(config.config_dir / "refresh")
    hooks = {
        "scan": scan_hooks(libraries),
        "report": report_hooks(
            libraries, app[PLUGINS_KEY], partial(playing.lengths, app[MATCH_KEY])
        ),
        "match": match_hooks(app[MATCH_KEY]),
        "pick": pick_hooks(app[MATCH_KEY]),
        "edit": edit_hooks(app[MATCH_KEY], one, store),
        "release-tags": releases.tag_hooks(app[MATCH_KEY], one, store),
        "artists": artists.artist_hooks(app[artists.ARTISTS_KEY], store),
        "artist-files": artists.file_hooks(app[artists.ARTISTS_KEY]),
        "album-artist": artists.album_hooks(app[artists.ARTISTS_KEY]),
    }
    undo = UndoStore(conn, config.config_dir / "undo-images")
    # Covers uploaded from a browser, kept until the undo records are cleared (Phase 12).
    app[UPLOADS_KEY] = config.config_dir / "uploads"
    # What is damaged of the music, and what happens to it (decision 0127).
    app[damage.DAMAGE_KEY] = damage.DamageService(libraries, app[MATCH_KEY], settings)
    app[MATCH_KEY].damaged = app[damage.DAMAGE_KEY].albums
    app[MATCH_KEY].damage_mark = app[damage.DAMAGE_KEY].stamp
    app[APPLY_KEY] = ApplyService(
        app[MATCH_KEY].proposals,
        libraries,
        app[JOBS_KEY],
        undo,
        covers=lambda: app[PLUGINS_KEY].is_on("caa"),
        apart=lambda library: app[MATCH_KEY].same(library) == "apart",
        marks=app[damage.DAMAGE_KEY].marks,
        limits=app[MATCH_KEY].limits,
    )
    app[MATCH_KEY].picked = app[APPLY_KEY].picked
    app[APPLY_KEY].rehoused = store.rehoused
    app[APPLY_KEY].curators = partial(artists.curators_in, app[artists.ARTISTS_KEY])
    app[APPLY_KEY].curators_gone = partial(artists.curators_gone, app[artists.ARTISTS_KEY])
    app[APPLY_KEY].listed = partial(artists.still_written, app[artists.ARTISTS_KEY])
    # The rows of folders of loose tracks, and the jobs that write them (decision 0129).
    book = loose_rows.LooseBook(
        app[MATCH_KEY].proposals,
        libraries,
        app[JOBS_KEY],
        app[MATCH_KEY].limits,
        app[MATCH_KEY].places,
        app[damage.DAMAGE_KEY].marks,
    )
    app[MATCH_KEY].book = app[APPLY_KEY].book = book
    app[sorting.SORT_KEY] = sorting.SortService(app[APPLY_KEY], app[MATCH_KEY], book)
    hooks["song-tags"] = app[sorting.SORT_KEY].hooks()
    app[NOTIFY_KEY] = Notifications(
        app[PLUGINS_KEY],
        libraries,
        app[JOBS_KEY],
        Results(conn),
        app[MATCH_KEY].proposals,
        folders,
    )
    hooks["apply"] = apply_hooks(app[APPLY_KEY], one)
    hooks["undo"] = undo_hooks(app[APPLY_KEY])
    # The sound analysis (Phase 16): MTG's models, once downloaded, in /config/models.
    app[sound.SOUND_KEY] = sound.SoundService(
        sound.Sound(conn),
        app[MATCH_KEY],
        libraries,
        app[JOBS_KEY],
        settings,
        config.config_dir / "models" / "essentia",
    )
    hooks["sound"] = sound.sound_hooks(app[sound.SOUND_KEY], one, store)
    # The health check (decision 0113), which plays every file and writes nothing.
    app[playing.HEALTH_KEY] = playing.HealthService(libraries, app[JOBS_KEY], app[MATCH_KEY])
    hooks[playing.KIND] = playing.health_hooks(app[playing.HEALTH_KEY])
    # Lyrics from LRCLIB (Phase 17), off until the user turns them on.
    app[lyrics.LYRICS_KEY] = lyrics.LyricsService(
        lyrics.Lyrics(conn), app[MATCH_KEY], libraries, app[JOBS_KEY], settings, lyrics_api
    )
    hooks["lyrics"] = lyrics.lyrics_hooks(app[lyrics.LYRICS_KEY], one, store)
    app[refreshing.REFRESH_KEY] = refreshing.service_of(app, store)
    # The folder a library's music comes from (decision 0092).
    app[moving.MOVING_KEY] = moving.MovingService(
        libraries, app[JOBS_KEY], app[MATCH_KEY], app[damage.DAMAGE_KEY]
    )
    # A watched folder for each library's new music (decision 0056).
    app[watch.WATCH_KEY] = watch.WatchService(libraries, app[JOBS_KEY], app[MATCH_KEY], undo)
    # A release in more than one folder, and deleting a copy (decision 0087).
    copies = app[duplicates.DUPLICATES_KEY] = duplicates.DuplicateService(
        app[MATCH_KEY],
        libraries,
        app[JOBS_KEY],
        undo,
        duplicates.KeptCopies(conn),
        duplicates.Deletions(conn),
    )
    app[MATCH_KEY].keeps = copies.kept_in_identify
    hooks[duplicates.KIND] = duplicates.delete_hooks(copies)
    calls = {
        "match.heard": app[MATCH_KEY].heard_so_far,
        "undo.keep": undo.keep,
        "undo.keep_all": undo.keep_all,
        "undo.written": undo.written,
        "undo.written_all": undo.written_all,
        "undo.marked": undo.marked,
        "undo.starting": undo.starting,
        "undo.across": undo.across,
        "undo.going": undo.going,
        "undo.making": undo.making,
        "undo.coming": undo.coming,
        "undo.came": undo.came,
        "undo.moved_on": undo.moved_on,
        "undo.passed_on": undo.passed_on,
        "deleting.note": copies.deletions.note,
    }

    # The log (decision 0061): first to start and last to stop, so it hears everything.
    app[diagnostics.DIAGNOSTICS_KEY] = diagnostics.Diagnostics(
        logs.Pipeline(config.config_dir / "logs"),
        settings,
        config,
        app[JOBS_KEY],
        app[LIMITER_KEY],
        libraries,
    )

    async def close_database(_app: web.Application) -> None:
        # A tidying of undo's records in a thread ends first: what is left goes with the next.
        undo.stopping.set()
        await asyncio.to_thread(undo.ended)
        conn.close()

    app.cleanup_ctx.append(diagnostics.lifecycle())
    app.cleanup_ctx.append(events.lifecycle())
    app.cleanup_ctx.append(_client)
    app.cleanup_ctx.append(catalogue.daily())
    app.cleanup_ctx.append(
        _queue(
            # A notification's strip of covers: like its sending, a unit outside any job.
            {**jobs.KINDS, "strip": "gexis_curator.strip:draw", **kinds},
            hooks,
            calls,
            [
                gather(app[MATCH_KEY]),
                identify_after(app[MATCH_KEY]),
                apply_sure(app[APPLY_KEY]),
                use_picked(app[APPLY_KEY]),
                edits_written(app[APPLY_KEY]),
                playing.identified_again(app[MATCH_KEY]),
                app[NOTIFY_KEY].finished,
                sound.models_finished(app[sound.SOUND_KEY]),
                watch.finished(app[watch.WATCH_KEY]),
                duplicates.copies_deleted(copies),
                check_after(app[SERVICE_KEY], app[watch.WATCH_KEY].soon),
                tidied(app[APPLY_KEY]),
            ],  # type: ignore[arg-type]
            {"sound": sound.make_pace(app[sound.SOUND_KEY])},
            [
                duplicates.copies_deleted(copies),
                duplicates.only(check_after(app[SERVICE_KEY], app[watch.WATCH_KEY].soon)),
                tidied(app[APPLY_KEY]),
            ],
        )
    )
    app.cleanup_ctx.append(watch.poller())
    app.cleanup_ctx.append(unread.renewing())
    app.cleanup_ctx.append(cover_rights.lifecycle())
    app.cleanup_ctx.append(changed_before.lifecycle())
    # Libraries removed whose records are still going (decision 0093).
    app[removing.REMOVALS_KEY] = removing.Removals(app)
    app.cleanup_ctx.append(removing.lifecycle())
    app.cleanup_ctx.append(tidying.daily())
    app.on_cleanup.append(close_database)
    app.on_response_prepare.append(_add_security_headers)
    app[answers.ANSWERS_KEY] = answers.Answers(conn)
    app.router.add_get("/api/health", health)
    access.add_routes(app)
    events.add_routes(app)
    keys.add_routes(app)
    jobs.add_routes(app)
    plugins.add_routes(app)
    catalogue.add_routes(app)
    notify.add_routes(app)
    mirror.add_routes(app)
    library.add_routes(app)
    removing.add_routes(app)
    moving.add_routes(app)
    add_browse_routes(app)
    add_album_routes(app)
    add_edit_routes(app)
    artists.add_routes(app)
    art.add_routes(app)
    pictures.add_routes(app)
    sources.add_routes(app)
    library_profiles.add_routes(app)
    first_start.add_routes(app)
    sound.add_routes(app)
    lyrics.add_routes(app)
    duplicates.add_routes(app)
    watch.add_routes(app)
    filters.add_routes(app)
    proposals.add_routes(app)
    finding.add_routes(app)
    apply.add_routes(app)
    history.add_routes(app)
    sorting.add_routes(app)
    refreshing.add_routes(app)
    unread.add_routes(app)
    damage.add_routes(app)
    playing.add_routes(app)
    players.add_routes(app)
    diagnostics.add_routes(app)
    app.router.add_route("*", "/api/{tail:.*}", api_not_found)
    assets = config.ui_dir / "assets"
    if assets.is_dir():
        # Named for what they hold (Vite), so a browser that has one never asks for it again;
        # each has a compressed copy beside it, which aiohttp serves in its place.
        app.router.add_static("/assets", assets, follow_symlinks=False, show_index=False)
    app.router.add_get("/{tail:.*}", screens)
    return app
