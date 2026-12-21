# SPDX-License-Identifier: GPL-3.0-or-later
"""Applying the preview and undoing it, the service's side (Phase 6; M2, M3).

Apply and undo are jobs in the library's own queue, one album per unit, so they never
run beside a match of the same library. The undo record is the UndoStore's; workers hand
records over through the slot socket ('undo.keep', 'undo.written') before each change.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from .body import NO_JOB, NO_LIBRARY, NO_PROPOSAL, album_is, read_json, refuse
from .editing import UPLOADS_KEY, prune_uploads
from .jobs import SCHEDULER_KEY, Hooks, Jobs, Scheduler
from .library import Libraries, cover_file
from .outside import USER_AGENT

# ID3 version for MP3s when a library sets none: ID3v2.4, beets' own default.
from .players import ID3_DEFAULT
from .proposals import IN_PREVIEW, Proposals
from .undo import UndoStore


def _always() -> bool:
    return True


@dataclass
class ApplyService:
    proposals: Proposals
    libraries: Libraries
    jobs: Jobs
    undo: UndoStore
    # Whether the Cover Art Archive plugin is on; set when the app is made.
    covers: Callable[[], bool] = _always

    def busy(self) -> set[int]:
        return {j["id"] for j in self.jobs.runnable() if j["kind"] in ("apply", "undo")}

    def hand_cover(self, library: int, folder: str) -> bool:
        """Whether a cover chosen by hand was written into this album and not put back
        (decision 0064): a later apply keeps it rather than fetching one."""
        rows = self.jobs.conn.execute(
            "SELECT j.id FROM jobs j JOIN units u ON u.job_id = j.id"
            " WHERE j.kind = 'apply' AND j.library = ? AND u.subject = ? AND u.state = 'done'"
            " AND json_extract(j.params, '$.cover_only') IS NOT NULL",
            (str(library), folder),
        ).fetchall()
        return any(folder in self.undo.folders(int(row[0])) for row in rows)

    def poke(self, request: web.Request) -> None:
        if SCHEDULER_KEY in request.app:
            request.app[SCHEDULER_KEY].poke()


def _cover(cover: dict[str, Any] | None, caa_on: bool) -> dict[str, Any] | None:
    if not cover:
        return None
    if cover.get("source", "caa") == "caa" and not caa_on:
        return None
    return cover


def _cover_only(service: ApplyService, job: dict[str, Any], folder: str) -> dict[str, Any]:
    """A cover chosen by hand, written at once (decision 0064): only the cover, embedded in
    the album's files and saved as its cover file, whatever else waits in the preview."""
    library = service.libraries.get(job["params"]["library"])
    album = service.libraries.album(job["params"]["library"], folder)
    if library is None or album is None:
        return {"gone": True}
    landing = service.libraries.landing(library)
    return {
        "job": job["id"],
        "library": library["id"],
        "root": library["folder"],
        "target": library["folder"],
        "mode": "inplace",
        "changes": [
            {"file": f["name"], "tags": [], "path": None}
            for f in album["files"]
            if not f.get("error")
        ],
        "cover": None,
        "release": None,
        "cover_path": job["params"]["cover_only"],
        "by_hand": True,
        "aside": None,
        "moves_only": False,
        "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
        "cover_file": album.get("cover"),
        "user_agent": USER_AGENT,
    }


def _cover_written(
    service: ApplyService,
    library: int,
    folder: str,
    found: dict[str, Any] | None,
    outcome: str,
    detail: Any,
) -> Any:
    """A cover chosen by hand, written or not: whatever waits for the album in the preview
    is left as it is; the index takes its files as they are now."""
    if outcome != "done" or detail.get("state") != "applied":
        if outcome == "done" and detail.get("state") == "failed":
            for result in detail.get("results", []):
                service.undo.mark(result["id"], result["outcome"], result["note"] or None)
        why = detail.get("reason") if isinstance(detail, dict) else str(detail)
        return {"state": "not applied", "reason": why}
    if "files" in detail:
        service.libraries.moved(
            library, folder, detail["to"], detail["files"], cover_file(detail["names"])
        )
        # The curator's own writing is no change a later match should take the album again for.
        if found and found["detail"].get("seen") is not None:
            seen = service.libraries.signature(library, detail["to"])
            service.proposals.set_state(
                found["id"], found["state"], {**found["detail"], "seen": seen}
            )
    keep = ("from", "to", "written", "renamed", "moved", "cover", "cover_note")
    return {
        "state": "applied",
        "mode": "inplace",
        "cover_only": True,
        **{k: detail.get(k) for k in keep},
    }


def queue_cover(service: ApplyService, library: dict[str, Any], folder: str, path: str) -> int:
    """An apply job writing only a cover chosen by hand into one album (decision 0064)."""
    return service.jobs.add(
        str(library["id"]),
        "apply",
        [folder],
        {"library": library["id"], "albums": 1, "cover_only": path},
    )


def apply_hooks(service: ApplyService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        if job["params"].get("cover_only"):
            return _cover_only(service, job, folder)
        library = service.libraries.get(job["params"]["library"])
        found = service.proposals.find(job["params"]["library"], folder)
        if library is None or found is None or found["state"] != "applying" or not found["chosen"]:
            return {"gone": True}
        landing = service.libraries.landing(library)
        copy = library["mode"] == "copy" and bool(library["copy_to"])
        # A watched folder's album moves into its library; a file set aside or folders put
        # together stay in the watched folder.
        move = (
            library["mode"] == "move"
            and bool(library["copy_to"])
            and not found["chosen"].get("aside")
            and found["chosen"].get("together") is None
        )
        album = service.libraries.album(library["id"], folder) or {}
        # A cover chosen by hand and written stays: no other is fetched over it (0064).
        kept = not found["chosen"].get("cover_path") and service.hand_cover(library["id"], folder)
        return {
            "job": job["id"],
            "library": library["id"],
            "root": library["folder"],
            "target": library["copy_to"] if copy or move else library["folder"],
            "mode": "copy" if copy else "move" if move else "inplace",
            "changes": found["chosen"]["changes"],
            # A Cover Art Archive cover only while its plugin is on; fanart.tv's and
            # TheAudioDB's follow the order of sources (Phase 15).
            "cover": None if kept else _cover(found["chosen"].get("cover"), service.covers()),
            "release": found["chosen"]["release"],
            # A cover chosen by hand, and whether the changes were edited by hand (Phase 12).
            "cover_path": found["chosen"].get("cover_path"),
            "by_hand": bool(found["chosen"].get("by_hand")),
            # Files set aside, rather than the album's changes written (Phase 12).
            "aside": found["chosen"].get("aside"),
            "moves_only": found["chosen"].get("together") is not None,
            "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
            "cover_file": album.get("cover"),
            "user_agent": USER_AGENT,
            # An album of disc folders (decision 0076): their names inside the album's folder.
            "pieces": [p.rsplit("/", 1)[-1] for p in album.get("pieces") or []],
            # A folder holding two albums (decision 0077): each one's release, cover and files.
            "parts": [
                {
                    "release": part["release"],
                    "cover": None if kept else _cover(part.get("cover"), service.covers()),
                    "files": part["files"],
                }
                for part in found["chosen"].get("parts") or []
            ],
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        found = service.proposals.find(library, folder)
        if job["params"].get("cover_only"):
            return _cover_written(service, library, folder, found, outcome, detail)
        was = (found or {}).get("detail", {}).get("was", "sure")
        if outcome != "done" or detail.get("state") != "applied":
            if outcome == "done" and detail.get("state") == "failed":
                for result in detail.get("results", []):
                    service.undo.mark(result["id"], result["outcome"], result["note"] or None)
            why = detail.get("reason") if isinstance(detail, dict) else str(detail)
            if found:
                service.proposals.set_state(
                    found["id"], was, {**found["detail"], "apply_error": why}
                )
            return {"state": "not applied", "reason": why}
        seen = found["detail"].get("seen") if found else None
        chosen = (found or {}).get("chosen") or {}
        into = None
        if detail.get("mode") == "move":
            # Moved from a watched folder: the album, and its proposal, are the library's now.
            source = service.libraries.get(library)
            into = service.libraries.landing(source)["id"] if source else None
        if into is not None and into != library:
            service.libraries.carry(
                library, folder, into, detail["to"], detail["files"], cover_file(detail["names"])
            )
            seen = service.libraries.signature(into, detail["to"])
        elif "files" in detail:  # in place: the album's folder is now its new one
            service.libraries.moved(
                library,
                folder,
                detail["to"],
                detail["files"],
                cover_file(detail["names"]),
                [f"{folder}/{p}" if folder else p for p in detail.get("pieces") or []],
            )
            # The other albums of a folder holding two come in as just read (decision 0077).
            for other in detail.get("also_to") or []:
                if "files" in other:
                    to, files = other["to"], other["files"]
                    service.libraries.moved(library, to, to, files, cover_file(other["names"]))
            # The curator's own writing is no change a later run should match again.
            seen = service.libraries.signature(library, detail["to"])
            if chosen.get("aside") or chosen.get("together") is not None:
                # A file set aside, or another folder's put with it, changes what the album
                # is: the next match takes it again.
                seen = ""
        if found:
            # Fields edited by hand stay edited when the album is matched again (0040).
            by_hand = (found.get("chosen") or {}).get("by_hand") or []
            hand = sorted(set(found["detail"].get("hand") or []) | set(by_hand))
            service.proposals.move(
                found["id"],
                detail["to"] if "files" in detail else folder,
                "applied",
                {
                    **{k: v for k, v in found["detail"].items() if k != "pre_edit"},
                    "apply_error": None,
                    "applied_by": job["id"],
                    "from": folder,
                    "seen": seen,
                    **({"hand": hand} if hand else {}),
                },
                library=into,
            )
        keep = ("from", "to", "written", "renamed", "moved", "cover", "cover_note", "pieces")
        # How it was written, so Put back follows it after the library's mode changes; and
        # the folder it was put together into, whose own files Put back leaves (Phase 12).
        how = "move" if into is not None else "inplace" if "files" in detail else "copy"
        together = {"together": chosen["together"]} if chosen.get("together") is not None else {}
        moved = {"into": into} if into is not None else {}
        return {
            "state": "applied",
            "mode": how,
            **{k: detail.get(k) for k in keep},
            **together,
            **moved,
        }

    return Hooks(prepare=prepare, record=record)


def undo_hooks(service: ApplyService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        records, images = service.undo.records(job["params"]["of"], folder)
        library = service.libraries.get(job["params"]["library"])
        # As the album was written; an apply from before ph-first-release by the library's mode.
        applied = service.jobs.result(job["params"]["of"], folder) or {}
        written = applied.get("mode")
        in_place = library is not None and (written or library["mode"]) != "copy"
        return {
            "records": records,
            "images": images,
            "root": library["folder"] if library and in_place else None,
            "also": applied.get("together"),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        if outcome != "done":
            return detail
        library, of = job["params"]["library"], job["params"]["of"]
        for result in detail["results"]:
            service.undo.mark(result["id"], result["outcome"], result["note"] or None)
        applied = service.jobs.result(of, folder) or {}
        moved_to = applied.get("to", folder)
        # Moved from a watched folder: back out of the library, into the watched folder.
        into = applied.get("into") if applied.get("mode") == "move" else None
        if into is not None and "files" in detail:
            service.libraries.carry(
                into, moved_to, library, folder, detail["files"], cover_file(detail["names"])
            )
        elif "files" in detail:
            service.libraries.moved(
                library, moved_to, folder, detail["files"], cover_file(detail["names"])
            )
            if "also_files" in detail:
                # The folder it was put together into keeps its own files.
                service.libraries.replace(
                    library, moved_to, detail["also_files"], cover_file(detail["also_names"])
                )
        found = service.proposals.find(
            into if into is not None else library, moved_to if "files" in detail else folder
        )
        # Putting back a cover chosen by hand leaves the album's proposal as it is (0064).
        cover_only = bool(((service.jobs.get(of) or {}).get("params") or {}).get("cover_only"))
        if found and found["state"] == "applied" and not cover_only:
            back = {k: v for k, v in found["detail"].items() if k not in ("applied_by", "from")}
            # Put back, the fields edited by hand have their old values again.
            by_hand = set((found.get("chosen") or {}).get("by_hand") or [])
            if by_hand and back.get("hand"):
                left = sorted(set(back["hand"]) - by_hand)
                if left:
                    back["hand"] = left
                else:
                    back.pop("hand")
            if "files" in detail:
                back["seen"] = service.libraries.signature(library, folder)
            service.proposals.move(
                found["id"], folder, back.pop("was", "sure"), back, library=library
            )
        elif cover_only and found and "files" in detail and found["detail"].get("seen"):
            seen = service.libraries.signature(library, folder)
            service.proposals.set_state(
                found["id"], found["state"], {**found["detail"], "seen": seen}
            )
        service.undo.prune()
        left = [r for r in detail["results"] if r["outcome"] != "undone"]
        return {
            "state": "undone" if not left else "partly undone",
            "left": [r["note"] for r in left],
        }

    return Hooks(prepare=prepare, record=record)


APPLY_KEY = web.AppKey("apply", ApplyService)


def queue_apply(
    service: ApplyService,
    library: dict[str, Any],
    chosen: list[dict[str, Any]],
    after: int | None = None,
) -> int:
    """An apply job for these albums; after: the match whose sure albums they are."""
    for found in chosen:
        service.proposals.set_state(
            found["id"], "applying", {**found["detail"], "was": found["state"]}
        )
    return service.jobs.add(
        str(library["id"]),
        "apply",
        [f["folder"] for f in chosen],
        {
            "library": library["id"],
            "albums": len(chosen),
            **({"after": after} if after is not None else {}),
        },
    )


def _queue_apply(
    request: web.Request,
    service: ApplyService,
    library: dict[str, Any],
    chosen: list[dict[str, Any]],
) -> web.Response:
    if not chosen:
        return refuse("nothing", _nothing(service, library), 409)
    job = queue_apply(service, library, chosen)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


def _nothing(service: ApplyService, library: dict[str, Any]) -> str:
    """Why there is nothing to apply: nothing chosen waits in the preview, or what did is
    being applied already."""
    applying = sum(1 for p in service.proposals.all(library["id"]) if p["state"] == "applying")
    if applying:
        return (
            f"{applying} {'album is' if applying == 1 else 'albums are'} being applied already: "
            "see Jobs. Nothing else chosen waits in the preview."
        )
    return "nothing chosen waits in the preview. Reload the page: it may have changed."


def apply_sure(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each finished job: a match started with sure matches set to be applied
    (decision 0041) has the albums it chose without asking applied at once, in the same
    library's queue. Albums picked in review or edited by hand wait in the preview."""

    def finished(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] != "match" or not job["params"].get("apply"):
            return
        library = service.libraries.get(int(job["params"]["library"]))
        if library is None:
            return
        matched = {u["subject"] for u in service.jobs.results(int(job["id"]))}
        chosen = [
            p
            for p in service.proposals.all(library["id"])
            if p["folder"] in matched and p["state"] == "sure" and p["chosen"]
        ]
        if chosen:
            queue_apply(service, library, chosen, after=int(job["id"]))
            scheduler.poke()

    return finished


async def apply_preview(request: web.Request) -> web.Response:
    """Apply the albums ticked in the preview, or every album in it."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"proposals": list}, optional=("proposals",))
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    wanted = body.get("proposals")
    chosen = [
        p
        for p in service.proposals.all(library["id"])
        if p["state"] in IN_PREVIEW and p["chosen"] and (wanted is None or p["id"] in wanted)
    ]
    return _queue_apply(request, service, library, chosen)


async def apply_one(request: web.Request) -> web.Response:
    service = request.app[APPLY_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] not in IN_PREVIEW or not found["chosen"]:
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    library = service.libraries.get(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    return _queue_apply(request, service, library, [found])


async def undo_job(request: web.Request) -> web.Response:
    """Put back what an apply job changed: every album, or the one named."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"folder": str}, optional=("folder",))
    of = service.jobs.get(int(request.match_info["job"]))
    if of is None or of["kind"] != "apply":
        return refuse("not found", NO_JOB, 404)
    if of["state"] in ("queued", "running", "paused"):
        return refuse(
            "running", "that apply hasn’t finished yet. Put it back once it has finished.", 409
        )
    folders = service.undo.folders(of["id"])
    if body.get("folder") is not None:
        folders = [f for f in folders if f == body["folder"]]
    if not folders:
        one = body.get("folder") is not None
        return refuse(
            "nothing",
            (
                "that album was put back already, or its undo record was cleared in "
                "Settings → Undo."
                if one
                else "nothing from that apply can be put back: it was put back already, or "
                "its undo records were cleared in Settings → Undo."
            ),
            409,
        )
    params = {"library": of["params"]["library"], "of": of["id"], "albums": len(folders)}
    job = service.jobs.add(of["library"], "undo", folders, params)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def undo_space(request: web.Request) -> web.Response:
    service = request.app[APPLY_KEY]
    jobs: dict[str, dict[str, int]] = {}
    for library in service.libraries.all():
        jobs.update({str(k): v for k, v in service.undo.jobs(library["id"]).items()})
    return web.json_response({**service.undo.space(), "jobs": jobs})


async def clear_undo(request: web.Request) -> web.Response:
    """Clear the undo records. Records of a job still running stay, and so do uploaded
    covers an album in the preview still needs."""
    service = request.app[APPLY_KEY]
    await read_json(request, {})
    service.undo.clear(service.busy())
    kept = {
        str(p["chosen"]["cover_path"])
        for library in service.libraries.all(counts=False)
        for p in service.proposals.all(library["id"])
        if p["chosen"] and p["chosen"].get("cover_path") and p["state"] in (*IN_PREVIEW, "applying")
    }
    prune_uploads(request.app[UPLOADS_KEY], kept)
    return web.json_response(service.undo.space())


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/libraries/{id:\d+}/apply", apply_preview)
    app.router.add_post(r"/api/proposals/{pid:\d+}/apply", apply_one)
    app.router.add_post(r"/api/jobs/{job:\d+}/undo", undo_job)
    app.router.add_get("/api/undo", undo_space)
    app.router.add_post("/api/undo/clear", clear_undo)
