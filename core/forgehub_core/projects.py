"""Projects: everything a creator works on lives in one project folder.

    <root>/<project id>/
        project.json     scenes, routes, shots (all parameters), takes, assets, favourites, layout
        media/           imported files
        takes/           rendered versions
        trash/           deleted files (never removed for good from here)
        revisions/       the last saved states, newest last

Edits go through `ProjectStore.apply(op)`: each one is saved at once (atomic
write), remembered for undo/redo, and announced to listeners. Undo works on
whole-project snapshots: a project file is small, and a snapshot can never
miss a field the way hand-written inverse operations can.
"""
from __future__ import annotations

import copy
import itertools
import json
import math
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterator

from . import library as L, lines as LN, places as PL, routes as R, shared as SH
from .characters import MAX_REFS, mentioned
from .engines.continuity import FPS, snap_carry
from .films.build import FILM0
from .recycle import recycle
from .safe_files import put_aside, read_json, write_json, write_text

SCRATCH_ID = "scratch"
SCRATCH_NAME = "草稿本"
MAX_UNDO = 100
MAX_UNDO_CHARS = 150_000_000
MAX_REVISIONS = 30                                      # every one of the latest; of those before, the last of each hour
MAX_HOURS = 60
MEDIA_KINDS = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".mp4": "video", ".mov": "video", ".mkv": "video", ".webm": "video",
    ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".m4a": "audio", ".ogg": "audio",
}


TRASH = ("trashed_shots", "trashed_takes", "trashed_assets")


def texts_in(x: Any) -> Iterator[str]:
    if isinstance(x, str):
        yield x
    elif isinstance(x, (dict, list)):
        for y in x.values() if isinstance(x, dict) else x:
            yield from texts_in(y)


def is_inside(folder: Path, rel: str) -> bool:
    try:
        f = (folder / rel).resolve()
        return f.is_relative_to(folder.resolve()) and f.is_file()
    except (OSError, ValueError):
        return False


def files_of(take: dict) -> list[str]:
    """A version's own files: the picture or video, its rendering of the frames it took over, what a stopped one can be gone on from, and the parts it was made of."""
    return [take["file"], *(x["file"] for k in ("lead", "half") if (x := take.get(k) or {}).get("file")),
            *(f for x in take.get("segs") or [] for f in (x.get("file"), x.get("raw")) if f)]


class ProjectError(ValueError):
    """A request that cannot be done; the message goes to the user."""


def new_id(prefix: str) -> str:
    return f"{prefix}{secrets.token_hex(4)}"


def kind_of(path: str | Path) -> str:
    return MEDIA_KINDS.get(Path(path).suffix.lower(), "other")


def slug(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", name, flags=re.UNICODE).strip("_")
    s = s[:40].strip("_") or "project"
    return f"{s}_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", s) else s       # names Windows keeps for itself


def empty_project(pid: str, name: str) -> dict:
    scene = {"id": "sc1", "name": "第 1 场", "settings": {}}
    return {
        "format": "forgehub-project", "version": 3,
        "id": pid, "name": name, "created": time.time(), "updated": time.time(),
        "scenes": [scene],
        "routes": [{"id": "r1", "name": "主线", "scene": "sc1", "ids": [], "loop": False, "overrides": {}, "settings": {}, "sounds": []}],
        "current_route": "r1",
        "shots": {},
        "assets": [],
        "characters": [],      # {id, name, desc, refs, voice, refmods, shelf}; @name in a prompt
        "bins": ["角色", "场景", "声音"],
        "stars": [],
        "defaults": {},        # what all shots share, see shared.py
        "library": "",         # the user's own folder of material, in the place of media/
        "layout": {},
    }


def recap(d: dict, route: dict) -> str:
    """What happens on a route, short enough to read: what was written about it, and its shots with what is said in them."""
    from .audio.voice import said_in
    film = next((f for f in d.get("films") or [] if f.get("route") == route["id"]), {})
    told = str((route.get("publish") or {}).get("text") or film.get("idea") or "").strip()
    rows = []
    for i, sid in enumerate(route["ids"], 1):
        s = d["shots"][sid]
        said = " ".join(f"{x.get('who') or ''}「{x['text']}」" for x in said_in(str(s["params"].get("prompt") or ""), d["characters"]))
        rows.append(f"{i}. {s['name']}" + (f" {said}" if said else ""))
    return "\n".join(x for x in (told[:1500], *rows) if x)[:6000]


class Project:
    """One open project: its data plus undo history. Use through ProjectStore."""

    def __init__(self, folder: Path, data: dict):
        self.folder = folder
        self.data = data
        self.undo: list[str] = []
        self.redo: list[str] = []
        self.lock = threading.RLock()

    # ---- paths -------------------------------------------------------------------
    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def library(self) -> Path | None:
        """A folder of the user's, used by any number of projects. Its files are called media/... like a project's own; nothing in it is ever moved or deleted."""
        return Path(self.data["library"]) if self.data.get("library") else None

    def media_dir(self) -> Path:
        if self.library and not self.library.is_dir():
            raise ProjectError(f"library_missing:{self.library}")
        return self.library or self.folder / "media"

    def made_dir(self, source: str, english: bool = False) -> Path:
        """For what the program itself makes on the way: masks and stills."""
        d = self.media_dir() / L.made_folder(L.group_of({"source": source}), english)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def owns(self, path: Path) -> bool:
        f = path.resolve()
        return self.folder.resolve() in f.parents or bool(self.library and self.library.resolve() in f.parents)

    def in_library(self, rel: str) -> bool:
        return bool(self.library) and rel.startswith("media/")

    def has(self, rel: str) -> bool:
        try:
            return self.abs(rel).is_file()
        except (ProjectError, OSError, ValueError):
            return False

    def takes_dir(self) -> Path:
        return self.folder / "takes"

    def trash_dir(self) -> Path:
        return self.folder / "trash"

    def rel(self, path: Path) -> str:
        f = path.resolve()
        if self.library and f.is_relative_to(self.library.resolve()):
            return f"media/{f.relative_to(self.library.resolve()).as_posix()}"
        return f.relative_to(self.folder.resolve()).as_posix()

    def abs(self, rel: str) -> Path:
        base, rest = (self.library, rel[6:]) if self.in_library(rel) else (self.folder, rel)
        p = (base / rest).resolve()
        if base.resolve() not in p.parents:
            raise ProjectError("path outside the project")
        return p

    # ---- lookups -----------------------------------------------------------------
    def shot(self, sid: str) -> dict:
        try:
            return self.data["shots"][sid]
        except KeyError:
            raise ProjectError(f"no such shot: {sid}") from None

    def route(self, rid: str) -> dict:
        for r in self.data["routes"]:
            if r["id"] == rid:
                return r
        raise ProjectError(f"no such route: {rid}")

    def take(self, sid: str, tid: str) -> dict:
        for t in self.shot(sid)["takes"]:
            if t["id"] == tid:
                return t
        raise ProjectError(f"no such version: {tid}")

    def film(self, fid: str) -> dict:
        f = next((x for x in self.data.get("films") or [] if x["id"] == fid), None)
        if f is None:
            raise ProjectError(f"no such film: {fid}")
        return f

    def floor(self, fid: str) -> dict:
        f = next((x for x in self.data.get("floors") or [] if x["id"] == fid), None)
        if f is None:
            raise ProjectError(f"no such stage: {fid}")
        return f

    def set3d(self, sid: str) -> dict:
        s = next((x for x in self.data.get("sets") or [] if x["id"] == sid), None)
        if s is None or not re.fullmatch(r"s3[0-9a-f]{4,16}", sid):          # it names a folder; a project can come from somebody else
            raise ProjectError(f"no such set: {sid}")
        return s

    def asset(self, aid: str) -> dict:
        for a in self.data["assets"]:
            if a["id"] == aid:
                return a
        raise ProjectError(f"no such asset: {aid}")

    def summary(self) -> dict:
        d = self.data
        thumb = ""
        for s in d["shots"].values():
            t = next((x for x in s["takes"] if x["id"] == s.get("active")), None)
            if t:
                thumb = t["file"]
                break
        return {"id": d["id"], "name": d["name"], "updated": d["updated"], "created": d["created"],
                "shots": len(d["shots"]), "takes": sum(len(s["takes"]) for s in d["shots"].values()),
                "thumb": thumb, "folder": str(self.folder)}


Listener = Callable[[dict], None]


class ProjectStore:
    """Projects are made in the folder the user set (`place`), or in the program's own (`root`), where the scratch project always is.
    Every folder one was ever made in is remembered, so changing the setting loses none."""

    def __init__(self, root: Path, place: Callable[[], str] = lambda: "", known: Path | None = None, english: Callable[[], bool] = lambda: False):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.place, self.known, self.english = place, known, english
        self._places: list[str] = [x for x in read_json(known, list, []) if isinstance(x, str)] if known else []
        self._open: dict[str, Project] = {}
        self._lock = threading.RLock()
        self._listeners: list[Listener] = []
        if not (self.root / SCRATCH_ID / "project.json").exists():
            self._create(SCRATCH_ID, SCRATCH_NAME)

    # ---- events -------------------------------------------------------------------
    def subscribe(self, fn: Listener) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn)

    def _emit(self, p: Project, what: str) -> None:
        ev = {"type": "project", "id": p.id, "what": what, "updated": p.data["updated"],
              "can_undo": bool(p.undo), "can_redo": bool(p.redo)}
        for fn in list(self._listeners):
            try:
                fn(ev)
            except Exception:  # noqa: BLE001 - a broken listener must not break saving
                pass

    # ---- folders ------------------------------------------------------------------
    def default_place(self) -> Path:
        chosen = self.place().strip()
        return Path(chosen) if chosen else self.root

    def _remember(self, place: Path) -> None:
        with self._lock:
            if place.resolve() != self.root.resolve() and str(place) not in self._places:
                self._places.append(str(place))
                if self.known:
                    write_json(self.known, self._places)

    def places(self) -> list[Path]:
        """Where projects are looked for; one on a disk that is not connected is left out for now."""
        now = self.default_place()
        if now.is_dir():
            self._remember(now)
        return [self.root, *(p for x in self._places if (p := Path(x)).is_dir())]

    def folders(self) -> dict[str, Path]:
        """Every project's folder by its id."""
        out: dict[str, Path] = {}
        for place in self.places():
            for f in sorted(place.glob("*/project.json")):
                out.setdefault(f.parent.name, f.parent)
        return out

    def _folder(self, pid: str) -> Path | None:
        return next((f for place in self.places() if ((f := place / pid) / "project.json").is_file()), None)

    def holds(self, target: Path) -> bool:
        """Is this file in one of the projects? Beside them, in a folder of the user's, there may be anything."""
        if self.root.resolve() in target.parents:
            return True
        if kind_of(target) != "other" and any(p.library and p.library.resolve() in target.parents for p in list(self._open.values())):
            return True
        return any(place in target.parents and (place / target.relative_to(place).parts[0] / "project.json").is_file() for x in self.places()[1:] for place in (x.resolve(),))

    def _create(self, pid: str, name: str, place: Path | None = None, library: str = "") -> Project:
        folder = (place or self.root) / pid
        for sub in (*(() if library else ("media",)), "takes", "trash", "revisions"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        p = Project(folder, empty_project(pid, name) | {"library": library})
        self._write(p)
        self._open[pid] = p
        return p

    def _write(self, p: Project) -> None:
        p.data["updated"] = time.time()
        text = json.dumps(p.data, ensure_ascii=False)          # with an indent Python writes it itself, ten times slower
        write_text(p.folder / "project.json", text)
        rev = p.folder / "revisions"
        n = int(p.data["updated"] * 1000)
        while (rev / f"{n}.json").exists():                    # two changes within a millisecond keep a state each
            n += 1
        state = rev / f"{n}.json"
        try:
            rev.mkdir(exist_ok=True)
            state.write_text(text, encoding="utf-8")
        except OSError:                                        # the project itself is saved
            state.unlink(missing_ok=True)
            return
        old = sorted(rev.glob("*.json"))
        hours: dict[int, Path] = {}
        for f in old[:-MAX_REVISIONS]:
            hours[int(f.stem) // 3_600_000 if f.stem.isdigit() else 0] = f
        kept = set(list(hours.values())[-MAX_HOURS:])
        for f in old[:-MAX_REVISIONS]:
            if f not in kept:
                f.unlink(missing_ok=True)

    def revisions(self, pid: str) -> list[dict]:
        """The saved states of a project, newest first; the first one is how it is now. `changed`: what differs from the state before."""
        out: list[dict] = []
        before: dict = {}
        for f in sorted((self.get(pid).folder / "revisions").glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                now = {**{x["id"]: x for x in [*d["routes"], *d["assets"], *d["scenes"]]}, **d["shots"]}
                changed = [str(x.get("name") or "") for k, x in {**before, **now}.items() if before.get(k) != now.get(k)] if before else []
                out.append({"id": f.stem, "time": d["updated"], "shots": len(d["shots"]), "takes": sum(len(s["takes"]) for s in d["shots"].values()),
                            "changed": [x for x in dict.fromkeys(changed) if x][:6]})
                before = now
            except (ValueError, KeyError, OSError):
                continue
        return out[::-1]

    def restore(self, pid: str, revision: str) -> None:
        """Back to a saved state, as one undo step. Versions rendered since then stay."""
        p = self.get(pid)
        f = p.folder / "revisions" / f"{revision}.json"
        if not revision.isdigit() or not f.is_file():
            raise ProjectError(f"no such revision: {revision}")
        with p.lock:
            old = R.upgrade(json.loads(f.read_text(encoding="utf-8")))
            p.undo.append(json.dumps(p.data, ensure_ascii=False))
            p.redo.clear()
            old = L.caught_up(old, p.data.get("moved") or [])
            _keep_renders(p.data, old)
            p.data = old
            self._write(p)
        self._emit(p, "restore")

    def list(self) -> list[dict]:
        out = []
        for pid in self.folders():
            try:
                out.append(self.get(pid).summary())
            except (ProjectError, ValueError, OSError):
                continue
        out.sort(key=lambda s: (s["id"] != SCRATCH_ID, -s["updated"]))
        return out

    def get(self, pid: str) -> Project:
        with self._lock:
            if pid in self._open:
                return self._open[pid]
            folder = self._folder(pid)
            if folder is None:
                raise ProjectError(f"no such project: {pid}")
            f = folder / "project.json"
            data = self._load(f)
            base = empty_project(pid, data.get("name", pid))
            base.update(data)                 # older files get any new top-level keys
            base["version"] = data.get("version", 1)
            p = Project(f.parent, R.upgrade(base))
            self._open[pid] = p
            return p

    @staticmethod
    def _load(f: Path) -> dict:
        """The project; if its file is damaged (power cut, full disk), its newest saved state that can be read."""
        def read(x: Path) -> dict | None:
            try:
                d = json.loads(x.read_text(encoding="utf-8"))
            except ValueError:
                return None
            return d if isinstance(d, dict) and isinstance(d.get("shots"), dict) and isinstance(d.get("routes"), list) and d["routes"] else None
        data = read(f)
        if data is None:
            data = next((d for x in sorted((f.parent / "revisions").glob("*.json"), reverse=True) if (d := read(x))), None)
            if data is None:
                raise ProjectError(f"the project file is damaged and has no saved state: {f}")
            put_aside(f)
            write_text(f, json.dumps(data, ensure_ascii=False))
        return data

    def create(self, name: str, place: str = "", library: str = "") -> Project:
        """place: a folder for this one project; without it, the usual one. library: a folder of material it uses instead of one of its own."""
        library = library_path(library) if library.strip() else ""
        name = name.strip() or "未命名项目"
        where = Path(place.strip()) if place.strip() else self.default_place()
        if not where.is_absolute():
            raise ProjectError(f"not a full path: {where}")
        with self._lock:
            pid = slug(name)
            n = 2
            while any((p / pid).exists() for p in (where, *self.places())):
                pid = f"{slug(name)}_{n}"
                n += 1
            try:
                p = self._create(pid, name, where, library)
            except OSError as e:
                raise ProjectError(f"cannot make a project in {where}: {e.strerror or e}") from None
            self._remember(where)
            return p

    def duplicate(self, pid: str, name: str = "") -> Project:
        src = self.get(pid)
        with src.lock:
            dst = self.create(name or f"{src.data['name']} 副本", library=src.data.get("library") or "")
            data = copy.deepcopy(src.data)
            data.update(id=dst.id, name=dst.data["name"], created=time.time())
            for sub in ("takes",) if src.library else ("media", "takes"):
                shutil.copytree(src.folder / sub, dst.folder / sub, dirs_exist_ok=True)
            if (src.folder / "sets").is_dir():
                shutil.copytree(src.folder / "sets", dst.folder / "sets", dirs_exist_ok=True)
            dst.data = data
            self._write(dst)
            return dst

    def next_episode(self, pid: str, name: str) -> Project:
        """A new project with the characters, places, props and shared settings of this one, and none of its shots."""
        src = self.get(pid)
        with src.lock:
            old, route = src.data, src.route(src.data["current_route"])
            scene = next(s for s in old["scenes"] if s["id"] == route["scene"])
            kept = copy.deepcopy({"characters": old["characters"], "defaults": old["defaults"], "settings": scene.get("settings") or {}, "route": route.get("settings") or {}})
            files = {t for t in texts_in(kept) if t and src.has(t)}
            dst = self.create(name, library=src.data.get("library") or "")
            for f in files:
                if src.in_library(f):                     # both use the same one
                    continue
                (dst.folder / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src.folder / f, dst.folder / f)
            sets = [copy.deepcopy(s) for s in old.get("sets") or [] if any(c.get("set") == s["id"] for c in kept["characters"])]
            for s in sets:
                if (src.folder / "sets" / s["id"]).is_dir():
                    shutil.copytree(src.folder / "sets" / s["id"], dst.folder / "sets" / s["id"], dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.blend1"))
            data = empty_project(dst.id, dst.data["name"]) | {"library": dst.data["library"], **({"sets": sets} if sets else {})}
            data |= {"before": recap(old, route), "characters": kept["characters"], "defaults": kept["defaults"], "bins": list(old["bins"]), "assets": copy.deepcopy([a for a in old["assets"] if a["file"] in files])}
            data["scenes"][0]["settings"], data["routes"][0]["settings"] = kept["settings"], kept["route"]
            for a in data["assets"]:
                if a.get("cover") and a["cover"] not in files:
                    a.pop("cover")
            dst.data = data
            self._write(dst)
            return dst

    def delete(self, pid: str) -> str:
        """Move a whole project into the store's trash. The scratch project stays."""
        if pid == SCRATCH_ID:
            raise ProjectError("the scratch project cannot be deleted")
        p = self.get(pid)
        with self._lock:
            trash = p.folder.parent / ".trash"                  # on the same disk
            trash.mkdir(exist_ok=True)
            dest = trash / f"{pid}_{time.strftime('%Y%m%d_%H%M%S')}"
            with p.lock:
                for wait in (.1, .3, .6, 1, 1, 0):              # a player or a scanner may hold a file for a moment
                    try:
                        os.rename(p.folder, dest)              # all or nothing: moving file by file would leave half a project
                        break
                    except OSError as e:
                        if not wait:
                            raise ProjectError(f"project_in_use:{getattr(e, 'filename', '') or ''}") from None
                        time.sleep(wait)
            self._open.pop(pid, None)
            return str(dest)

    # ---- edits --------------------------------------------------------------------
    def apply(self, pid: str, op: str, args: dict | None = None, *, undoable: bool = True) -> Any:
        """Run one edit. Returns what the op returns (new id etc.)."""
        p = self.get(pid)
        fn = OPS.get(op)
        if fn is None:
            raise ProjectError(f"unknown operation: {op}")
        with p.lock:
            before = json.dumps(p.data, ensure_ascii=False)
            try:
                result = fn(p, **(args or {}))
                if op != "add_take":
                    _number_shots(p.data)
            except (TypeError, AttributeError, KeyError, IndexError) as e:
                p.data = json.loads(before)
                raise ProjectError(f"bad arguments for {op}: {e}") from None
            except Exception as e:
                p.data = json.loads(before)
                if type(e) is ValueError and "not in list" in str(e):      # ids.index() of a shot another window took away
                    raise ProjectError("the shot is not on this route") from None
                raise
            if undoable:
                p.undo.append(before)
                size = 0
                for n, x in enumerate(reversed(p.undo), 1):          # as many steps back as fit: a very large project keeps fewer
                    size += len(x)
                    if n > MAX_UNDO or (size > MAX_UNDO_CHARS and n > 10):
                        del p.undo[:1 - n]
                        break
                p.redo.clear()
            self._write(p)
        self._emit(p, op)
        return result

    def trashed_files(self, pid: str, busy: Any = ()) -> list[Path]:
        """Files only the project's trash still has a use for. busy: what running jobs work with."""
        p = self.get(pid)
        alive = {(p.folder / f).resolve() for f in texts_in([{k: v for k, v in p.data.items() if k not in TRASH}, busy]) if len(f) < 500 and "\n" not in f and ("/" in f or "\\" in f)}
        gone = {(p.folder / f).resolve() for f in texts_in([p.data.get(k) for k in TRASH]) if len(f) < 500 and "/" in f and "\n" not in f and not p.in_library(f) and is_inside(p.folder, f)}
        return sorted(gone - alive)

    def empty_trash(self, pid: str, busy: Any = ()) -> int:
        """Gives the bytes back. There is no undo past this point; the files go to the system's recycle bin."""
        p = self.get(pid)
        with p.lock:
            files = self.trashed_files(pid, busy)
            size = sum(f.stat().st_size for f in files)
            if p.library:                                       # taken off the list for good: a look through the folder does not bring them back
                p.data["library_left"] = sorted({*(p.data.get("library_left") or []), *(a["file"] for a in p.data.get("trashed_assets") or [] if p.in_library(a["file"]))})
            for k in TRASH:
                p.data.pop(k, None)
            p.undo.clear()
            p.redo.clear()
            self._write(p)
        recycle(files)
        self._emit(p, "empty_trash")
        return size

    def undo(self, pid: str) -> bool:
        return self._step(pid, back=True)

    def redo(self, pid: str) -> bool:
        return self._step(pid, back=False)

    def _step(self, pid: str, back: bool) -> bool:
        p = self.get(pid)
        with p.lock:
            src, dst = (p.undo, p.redo) if back else (p.redo, p.undo)
            if not src:
                return False
            dst.append(json.dumps(p.data, ensure_ascii=False))
            restored = json.loads(src.pop())
            restored = L.caught_up(restored, p.data.get("moved") or [])
            _keep_renders(p.data, restored)
            p.data = restored
            self._write(p)
        self._emit(p, "undo" if back else "redo")
        return True

    # ---- files --------------------------------------------------------------------
    def import_files(self, pid: str, paths: list[str], bin: str = "", folder: str = "") -> list[dict]:
        """Copy files into a folder of media/ and add them as assets (one undo step)."""
        p = self.get(pid)
        into = p.media_dir() / L.clean(folder)
        made: list[dict] = []
        for src in paths:                                   # nothing is copied when one of them cannot be
            s = Path(src)
            if not s.is_file():
                raise ProjectError(f"file not found: {src}")
            if not s.stat().st_size:
                raise ProjectError(f"empty file: {s.name}")
            if kind_of(s) == "other":
                raise ProjectError(f"unsupported file: {s.name}")
        there: dict[str, dict] = {}
        for src in paths:
            s = Path(src)
            if s.resolve().is_relative_to(p.media_dir().resolve()):      # it lies in the library already
                rel = p.rel(s)
                if old := next((a for a in p.data["assets"] if a["file"] == rel), None):
                    there[rel] = old
                else:
                    made.append({"name": s.stem, "file": rel, "kind": kind_of(s), "bin": bin})
                continue
            into.mkdir(parents=True, exist_ok=True)
            dest = L.free_name(into, s.name)
            shutil.copy2(s, dest)
            made.append({"name": s.stem, "file": p.rel(dest), "kind": kind_of(dest), "bin": bin})
        return [*there.values(), *(self.apply(pid, "add_assets", {"items": made}) if made else [])]

    def take_path(self, pid: str, sid: str, ext: str) -> Path:
        p = self.get(pid)
        shot = p.data["shots"].get(sid)                      # a shot's files bear its name
        name = f"{slug(shot['name']) if shot else sid}_{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(2)}{ext}"
        return p.takes_dir() / name

    def to_trash(self, p: Project, rel: str) -> str:
        """Move a project file into its trash/ folder; returns the new relative path."""
        src = p.abs(rel)
        if not src.exists() or p.in_library(rel):
            return ""
        p.trash_dir().mkdir(exist_ok=True)
        dest = p.trash_dir() / src.name
        if dest.exists():
            dest = p.trash_dir() / f"{src.stem}_{secrets.token_hex(2)}{src.suffix}"
        shutil.move(str(src), str(dest))
        return p.rel(dest)

    def storage(self, pid: str) -> dict:
        p = self.get(pid)
        used = set()
        for s in p.data["shots"].values():
            for t in s["takes"]:
                used.update(files_of(t))
        for a in p.data["assets"]:
            used.add(a["file"])
        out = {}
        for sub in ("media", "takes", "trash", "revisions"):
            files = [f for f in (p.folder / sub).rglob("*") if f.is_file()]
            out[sub] = {"files": len(files), "bytes": sum(f.stat().st_size for f in files)}
        unused = [f for f in p.takes_dir().glob("*") if f.is_file() and p.rel(f) not in used]
        out["unused_takes"] = {"files": len(unused), "bytes": sum(f.stat().st_size for f in unused)}
        return out

    def export_zip(self, pid: str, dest: Path, mode: str = "all") -> Path:
        """mode: all (every version) | used (current versions only) | none (no renders)."""
        p = self.get(pid)
        data = copy.deepcopy(p.data)
        for s in data["shots"].values():
            if mode == "none":
                s["takes"], s["active"] = [], ""
            elif mode == "used":
                s["takes"] = [t for t in s["takes"] if t["id"] == s.get("active")]
        if mode != "all":
            for k in TRASH:
                data.pop(k, None)
        keep = {f for f in texts_in(data) if len(f) < 500 and "/" in f and "\n" not in f and not p.in_library(f) and is_inside(p.folder, f)}      # wherever it is used: on a track, by a character, as a shot's sound
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(f"{dest.name}.part")               # a zip that is there is whole
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("project.json", json.dumps(data, ensure_ascii=False))
                for rel in sorted(keep):
                    f = p.folder / rel
                    if f.is_file():                              # pictures, films and most sounds are packed already
                        z.write(f, rel, zipfile.ZIP_DEFLATED if f.suffix.lower() in (".wav", ".json", ".txt", ".srt", ".bmp") else zipfile.ZIP_STORED)
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
        return dest

    def import_zip(self, src: Path) -> Project:
        with zipfile.ZipFile(src) as z:
            data = json.loads(z.read("project.json").decode("utf-8"))
            if data.get("format") != "forgehub-project":
                raise ProjectError("not a Forgehub project zip")
            name, taken = str(data.get("name") or src.stem), {x["name"] for x in self.list()}
            p = self.create(next(x for x in (name, *(f"{name} {i}" for i in range(2, 9999))) if x not in taken))
            try:
                for info in z.infolist():
                    name = info.filename
                    if name == "project.json" or name.endswith("/"):
                        continue
                    target = (p.folder / name).resolve()
                    if p.folder.resolve() not in target.parents:   # zip slip
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as fsrc, target.open("wb") as fdst:
                        shutil.copyfileobj(fsrc, fdst)
            except BaseException:                             # a damaged package leaves no half project
                self._open.pop(p.id, None)
                shutil.rmtree(p.folder, ignore_errors=True)
                raise
            data.update(id=p.id, name=p.data["name"])
            p.data = R.upgrade({**empty_project(p.id, p.data["name"]), "version": data.get("version", 1), **data})
            self._write(p)
            return p

    def scan_library(self, pid: str) -> dict:
        """What the folder holds becomes the project's list of material, its first level of folders the groups; what is gone from it leaves the list unless something uses it."""
        p = self.get(pid)
        L.tidy(self, pid)
        base = p.media_dir().resolve()
        there: list[str] = []
        for at, dirs, files in os.walk(base):
            dirs[:] = sorted(x for x in dirs if not x.startswith((".", "$")))
            there += [f"media/{(Path(at) / x).relative_to(base).as_posix()}" for x in sorted(files) if not x.startswith(".") and kind_of(x) != "other"]
        known = {a["file"] for k in ("assets", "trashed_assets") for a in p.data.get(k) or []} | set(p.data.get("library_left") or [])
        new = [f for f in there if f not in known]
        here = set(there)
        lost = [a for a in p.data["assets"] if a["file"].startswith("media/") and a["file"] not in here]
        if lost:
            used = set(texts_in({k: v for k, v in p.data.items() if k not in ("assets", *TRASH)}))
            lost = [a for a in lost if not any(x == a["file"] or x.startswith(f"{a['file']}:") for x in used)]
        if new or lost:
            self.apply(pid, "sync_library", {"new": new, "gone": [a["id"] for a in lost]}, undoable=False)
        return {"added": len(new), "gone": len(lost), "total": len(there), "folders": L.folders(base), "made": L.made_before(p, self.english())}


def library_path(path: str) -> str:
    f = Path(path.strip().strip('"'))
    if not f.is_absolute() or not f.is_dir():
        raise ProjectError(f"library_missing:{f}")
    return str(f)


def _keep_renders(now: dict, restored: dict) -> None:
    """Undo and redo step through edits, never through renders: versions made since the snapshot are
    carried into it. A shot that only exists now (undoing its creation) keeps its versions in the trash."""
    trashed = restored.setdefault("trashed_shots", [])
    known = {a["id"] for a in [*restored["assets"], *restored.get("trashed_assets", [])]}
    restored["assets"] += [copy.deepcopy(a) for a in now["assets"] if a["source"] == "generated" and a["id"] not in known]
    for c in restored["characters"]:                       # pictures and voices made meanwhile
        n = next((x for x in now["characters"] if x["id"] == c["id"]), None)
        for view, f in ((n or {}).get("looks") or {}).items():
            if f not in c["refs"] and len(c["refs"]) < MAX_REFS and not (c.get("looks") or {}).get(view):
                c["refs"].insert(0 if view == "face" else len(c["refs"]), f)
                c["looks"] = {**(c.get("looks") or {}), view: f}
        had = {m["file"] for m in c.get("refmods") or []}
        c["refmods"] = [*(c.get("refmods") or []), *(copy.deepcopy(m) for m in (n or {}).get("refmods") or [] if m.get("of") and m["file"] not in had)]
        if n and n.get("voice_id") and not c.get("voice"):
            c["voice"], c["voice_id"] = n["voice"], n["voice_id"]
    for sid, shot in [*((x["id"], x) for x in now.get("trashed_shots", [])), *now["shots"].items()]:
        old = restored["shots"].get(sid)
        if old is not None and shot.get("board") and "board" not in old:
            old["board"] = shot["board"]
        if not shot["takes"]:
            continue
        if old is None:
            if not any(x["id"] == sid for x in trashed):
                trashed.append(copy.deepcopy(shot))
            continue
        have = {t["id"] for t in old["takes"]} | {t["id"] for t in restored.get("trashed_takes", [])}
        for t in shot["takes"]:
            if t["id"] not in have:
                old["takes"].append(copy.deepcopy(t))
                _number(old, old["takes"][-1])
                if shot.get("active") == t["id"]:
                    old["active"] = t["id"]
                for r in now["routes"]:
                    if R.look(r, sid).get("active") == t["id"]:
                        for o in restored["routes"]:
                            if o["id"] == r["id"]:
                                R.card(o, sid)["active"] = t["id"]


def _number(shot: dict, take: dict) -> None:
    """A version that comes back keeps its number, unless another one has it by now."""
    others = [t["no"] for t in shot["takes"] if t is not take]
    if take["no"] in others:
        take["no"] = max(others) + 1


# ---- operations -----------------------------------------------------------------------
# Each op edits p.data in place and may return a value. Raise ProjectError for bad requests.

def _shot_defaults(scene: str, name: str, params: dict | None) -> dict:
    return {"id": new_id("s"), "scene": scene, "name": name, "params": params or {}, "carry": False,
            "takes": [], "active": "", "created": time.time()}


def op_rename(p: Project, name: str) -> None:
    if not name.strip():
        raise ProjectError("name is empty")
    p.data["name"] = name.strip()


def op_add_scene(p: Project, name: str = "") -> str:
    sid = new_id("sc")
    p.data["scenes"].append({"id": sid, "name": name or f"第 {len(p.data['scenes']) + 1} 场", "settings": {}})
    rid = new_id("r")
    p.data["routes"].append({"id": rid, "name": "主线", "scene": sid, "ids": [], "loop": False, "overrides": {}, "settings": copy.deepcopy(p.data["defaults"].get("route") or {})})
    return sid


def op_delete_scene(p: Project, id: str) -> None:
    """With its routes; its shots go to the project's trash. A film made there stays as a plan."""
    if not any(s["id"] == id for s in p.data["scenes"]):
        raise ProjectError(f"no such scene: {id}")
    if len(p.data["scenes"]) < 2:
        raise ProjectError("last_scene")
    for sid in [k for k, s in p.data["shots"].items() if s["scene"] == id]:
        op_delete_shot(p, sid)
    p.data["scenes"] = [s for s in p.data["scenes"] if s["id"] != id]
    p.data["routes"] = [r for r in p.data["routes"] if r["scene"] != id]
    if all(r["id"] != p.data["current_route"] for r in p.data["routes"]):
        p.data["current_route"] = p.data["routes"][0]["id"]
    for f in p.data.get("films") or []:
        if f.get("scene") == id:
            f["scene"] = f["route"] = ""


def op_update_scene(p: Project, id: str, name: str | None = None, settings: dict | None = None, follow: bool | None = None) -> None:
    """follow: switch the shared settings on (or off) for every shot of the scene."""
    sc = next((s for s in p.data["scenes"] if s["id"] == id), None)
    if sc is None:
        raise ProjectError(f"no such scene: {id}")
    if name is not None:
        sc["name"] = name
    was = _refs_seen(p)
    if settings is not None:
        sc["settings"].update(settings)
    if follow is not None:
        for s in p.data["shots"].values():
            if s["scene"] == id:
                s["params"]["_shared"] = follow
    _renumber(p, was)


def _refs_seen(p: Project) -> dict[str, list[str]]:
    """{shot: the shared references it is rendered with}."""
    at = {sc["id"]: [x for x in SH.of(p.data, sc)["ref_items"] if str(x).strip()] for sc in p.data["scenes"]}
    return {sid: at.get(s["scene"], []) if s["params"].get("_shared") and not s["params"].get("_alone") else [] for sid, s in p.data["shots"].items()}


def _renumber(p: Project, was: dict[str, list[str]]) -> None:
    now = _refs_seen(p)
    for sid, s in p.data["shots"].items():
        a, b = was[sid], now[sid]
        if a == b:
            continue
        # the shared references are numbered first: when they change, the numbers in the shots' prompts go along
        for q in [s["params"], *(x["params"] for r in p.data["routes"] if (x := r["overrides"].get(sid)) and x.get("params"))]:
            if q.get("prompt"):
                own = q.get("ref_items", s["params"].get("ref_items")) or []
                q["prompt"] = R.renumber(q["prompt"], [*a, *own], [*b, *own])


def op_add_shot(p: Project, name: str = "", params: dict | None = None, scene: str = "",
                route: str = "", after: str = "", before: str = "", join: dict | None = None, like: str = "") -> str:
    """New shot at the end of a route (or right after shot `after` / before shot `before`), joined to its neighbours
    as `join` says. `like`: a shot whose model, size and sampling it takes over."""
    r = p.route(route or p.data["current_route"])
    sc = scene or r["scene"]
    if not any(x["id"] == sc for x in p.data["scenes"]):
        raise ProjectError(f"no such scene: {sc}")
    if like:
        params = {**R.follow_params({**p.shot(like)["params"], **(R.look(r, like).get("params") or {})}), **(params or {})}
    names = {x["name"] for x in p.data["shots"].values()}
    s = _shot_defaults(sc, name or next(x for n in itertools.count(len(names) + 1) if (x := f"镜头 {n}") not in names), params)
    p.data["shots"][s["id"]] = s
    ids = r["ids"]
    ids.insert(ids.index(after) + 1 if after in ids else ids.index(before) if before in ids else len(ids), s["id"])
    if join:
        op_set_join(p, route=r["id"], shot=s["id"], **join)
    return s["id"]


AUTO = re.compile(r"(镜头|Shot) \d+")


def _number_shots(data: dict) -> None:
    """A shot nobody named is called after its place in the film, so one that is put in between counts from there."""
    done: set[str] = set()
    for sc in data["scenes"]:
        rs = [r for r in data["routes"] if r["scene"] == sc["id"]]
        r = next((x for x in rs if x["id"] == data["current_route"]), rs[0] if rs else None)
        for n, sid in enumerate(r["ids"] if r else [], 1):
            s = data["shots"].get(sid)
            if s and sid not in done and not s.get("named") and (m := AUTO.fullmatch(s["name"])):
                s["name"] = f"{m[1]} {n}"
            done.add(sid)


def op_update_shot(p: Project, id: str, name: str | None = None, params: dict | None = None,
                   carry: bool | None = None, replace: bool = False, route: str = "", clip: dict | None = None) -> None:
    """With `route`: while other routes use the shot too, the settings change on that route only."""
    s = p.shot(id)
    if clip is not None and s.get("clip"):
        s["clip"] = {**s["clip"], **clip}
    if params is not None and route and len(R.users(p.data, id)) > 1:
        c = R.card(p.route(route), id)
        c["params"] = {**(c.get("params") or {}), **params}
        params = None
    elif params is not None and route and R.look(p.route(route), id).get("params"):      # shared once, now this route's alone
        params = {**p.route(route)["overrides"][id].pop("params"), **params}
    if name is not None:
        s["name"], s["named"] = name, not AUTO.fullmatch(name)
    if params is not None:
        s["params"] = params if replace else {**s["params"], **params}
    if carry is not None:
        s["carry"] = carry


def op_duplicate_shot(p: Project, id: str) -> str:
    s = p.shot(id)
    r = p.route(p.data["current_route"])
    params = {**s["params"], **(R.look(r, id).get("params") or {})}
    if id not in r["ids"]:                       # beside the original, on a route that shows it
        r = next((x for x in p.data["routes"] if id in x["ids"]), r)
    return op_add_shot(p, name=f"{s['name']} 副本", params=copy.deepcopy(params), scene=s["scene"],
                       route=r["id"], after=id)


def op_delete_shot(p: Project, id: str) -> None:
    """The shot leaves every route and goes to the project's trash list (files stay, so it can come back)."""
    s = p.data["shots"].pop(id, None)
    if s is None:
        raise ProjectError(f"no such shot: {id}")
    for r in p.data["routes"]:
        r["ids"] = [x for x in r["ids"] if x != id]
        r["overrides"].pop(id, None)
    p.data.setdefault("trashed_shots", []).append(s)


def op_set_active(p: Project, shot: str, take: str, route: str = "") -> None:
    """The version shown, and nothing else. Other routes that use this shot keep showing theirs."""
    s = p.shot(shot)
    t = p.take(shot, take)
    r = p.route(route or p.data["current_route"])
    if shot in r["ids"]:
        LN._point(p.data, r, shot, t, False)
        return
    s["active"] = take


def op_pick_take(p: Project, shot: str, take: str, route: str = "") -> list[str]:
    """Chooses a version, with the settings it was made with. The versions it was made from come along, and so do the ones made from it."""
    r = p.route(route or p.data["current_route"])
    t = p.take(shot, take)
    if shot not in r["ids"]:
        s = p.shot(shot)
        old = next((x for x in s["takes"] if x["id"] == s["active"]), None)
        if old is not t:
            now = LN.settings_now(p.data, None, shot)
            if old:
                LN._stash(old, now)
            if t.get("stage") != "clip":
                s["params"] = LN.made_with(t, now)["params"]
        s["active"] = take
        return [shot]
    return LN.pick(p.data, r, {shot: t})


def op_link_takes(p: Project, first: str, first_take: str, second: str, second_take: str, route: str = "") -> list[str]:
    """Two versions one after the other as they are, with a cut in between, whatever they were made for. Shots between them are left out."""
    r = p.route(route or p.data["current_route"])
    a, b = r["ids"].index(first), r["ids"].index(second)
    if a >= b:
        raise ProjectError("link_back")
    ta, tb = p.take(first, first_take), p.take(second, second_take)
    if tb.get("srcs") and not any(x["dir"] == "prev" and x["shot"] == first and LN.matches(ta, x["take"]) for x in tb["srcs"]):
        tb["loose"] = list(dict.fromkeys([*(tb.get("loose") or []), R.src_name(ta)]))
    for sid in r["ids"][a + 1:b]:
        LN._point(p.data, r, sid, None, True)
    moved = LN.pick(p.data, r, {first: ta, second: tb})
    LN._seams(p.data, r, {first, second})
    return moved


def op_leave_out(p: Project, shot: str, on: bool = True, route: str = "") -> list[str]:
    """This line does without a shot, or takes it in again. Its versions stay."""
    r = p.route(route or p.data["current_route"])
    now = LN.shown(p.data, r)
    if shot not in now:
        raise ProjectError("the shot is not on this route")
    off = LN.left_out(p.data, r)
    if on:
        off |= {shot}
        new = LN.choose(p.data, r, {}, None, off)
        return LN.show(p.data, r, new, off=off)
    R.look(r, shot).pop("empty", None)
    takes = p.shot(shot)["takes"]
    if not takes:
        return [shot]
    fit = next((t for t in [*([x for x in takes if x["id"] == p.shot(shot)["active"]]), *reversed(takes)] if LN.fits(shot, t, now)), None)
    if fit is None:
        R.card(r, shot)["empty"] = True
        return [shot]
    return LN.pick(p.data, r, {shot: fit}) or [shot]


def op_cut_take(p: Project, shot: str, take: str, at: float, route: str = "") -> str:
    """The start of a version up to second `at` as a version of its own, to go on from there. The whole one stays as it is."""
    r = p.route(route or p.data["current_route"])
    s, t = p.shot(shot), p.take(shot, take)
    a, b = R.span_of(r if shot in r["ids"] else None, shot, t)
    f = round(float(at) * FPS)
    if not a + 5 <= f < b:
        raise ProjectError("cut_outside")
    n = {**copy.deepcopy({k: v for k, v in t.items() if k not in ("like", "line", "half", "segs")}), "id": new_id("t"), "no": max(x["no"] for x in s["takes"]) + 1,
         "created": time.time(), "trim": {"in": a / FPS, "out": f / FPS}, "from": t["id"], "parent": t["id"], "part": f / FPS}
    n["srcs"] = [x for x in n.get("srcs") or [] if x["dir"] == "prev"]              # its end is another one now
    s["takes"].append(n)
    op_pick_take(p, shot, n["id"], r["id"])
    return n["id"]


def op_add_take(p: Project, shot: str, take: dict, activate: bool = True, route: str = "", live: int | None = None) -> str:
    """A shot deleted while it was being rendered gets its version in the trash, and brings it back along.
    It is shown when it goes with the versions on show. live: how often another version had been picked when it was asked for; if that is still so,
    the settings on the form are the ones it was made with, plus whatever was typed since."""
    s = next((x for x in p.data.get("trashed_shots", []) if x["id"] == shot), None) or p.shot(shot)
    t = {"id": new_id("t"), "no": max([x["no"] for x in s["takes"]] or [0]) + 1, "created": time.time(),
         "stage": "draft", "parent": "", "from": "", "trim": None, **take}
    r = next((x for x in p.data["routes"] if x["id"] == (route or p.data["current_route"]) and shot in x["ids"]), None)
    before = LN.shown(p.data, r) if r else {}
    if r and t.get("after") and not t["after"]["take"]:
        prev = before.get(t["after"]["shot"])
        t["after"] = {**t["after"], "take": R.src_name(prev) if prev else ""}
    first = not s["takes"]
    s["takes"].append(t)
    if first or not s["active"] or shot not in p.data["shots"]:
        s["active"] = t["id"]
        if first and not r:
            return t["id"]
    elif not activate:
        return t["id"]
    if shot not in p.data["shots"]:
        return t["id"]
    if r is None:
        s["active"] = t["id"]
        return t["id"]
    if not LN.fits(shot, t, {**before, shot: t}):          # made for another line than the one on show
        if first:
            R.card(r, shot)["empty"] = True
        return t["id"]
    old = before.get(shot)
    keep = first or (live == s.get("picks", 0) if live is not None else old is None or t["parent"] in ("", old["id"]))
    if first:                                             # nothing was on show before it: only the others may have to make room
        R.look(r, shot).pop("empty", None)
        LN.show(p.data, r, LN.choose(p.data, r, {shot: t}, None, LN.left_out(p.data, r) - {shot}), off=LN.left_out(p.data, r) - {shot}, keep={shot})
        return t["id"]
    off = LN.left_out(p.data, r) - {shot}
    LN.show(p.data, r, LN.choose(p.data, r, {shot: t}, None, off), off=off, keep={shot} if keep else frozenset())
    return t["id"]


def op_update_take(p: Project, shot: str, id: str, route: str = "", **fields) -> None:
    t = p.take(shot, id)
    if "trim" in fields and route and len(R.users(p.data, shot)) > 1:
        c = R.card(p.route(route), shot)
        c["trims"] = {**(c.get("trims") or {}), id: fields.pop("trim")}
    elif "trim" in fields:
        for r in R.users(p.data, shot):
            (R.look(r, shot).get("trims") or {}).pop(id, None)
    allowed = {"trim", "note", "stage"}
    bad = set(fields) - allowed
    if bad:
        raise ProjectError(f"cannot change: {', '.join(sorted(bad))}")
    t.update(fields)


def op_delete_take(p: Project, shot: str, id: str, cascade: bool = False) -> None:
    """cascade: also every version that was made from this one."""
    s = p.shot(shot)
    t = p.take(shot, id)
    if cascade:
        for sid, kid in R.children(p.data, id):
            op_delete_take(p, sid, kid["id"])
    on = [r for r in R.users(p.data, shot) if (R.take_of(p.data, r, shot) or {}).get("id") == id]
    rest = [x for x in s["takes"] if x["id"] != id]
    for r in on:                                         # the newest that goes with the others takes its place
        now = LN.shown(p.data, r)
        off = LN.left_out(p.data, r)
        fit = next((x for x in reversed(rest) if LN.fits(shot, x, now)), None) or next((x for x in reversed(rest) if LN.fits(shot, x, {k: v for k, v in now.items() if v and LN.fits(k, v, now)})), None)
        gone, s["takes"] = s["takes"], rest
        try:
            new = LN.choose(p.data, r, {shot: fit}, None, off) if fit else LN.choose(p.data, r, {}, None, off | {shot})
            fit = fit or next((x for x in reversed(rest) if LN.fits(shot, x, {**new, shot: x})), None)
        finally:
            s["takes"] = gone
        LN.show(p.data, r, {**new, shot: fit}, off=off)
    s["takes"] = rest
    p.data.setdefault("trashed_takes", []).append({"shot": shot, **t})
    if s["active"] == id:
        s["active"] = s["takes"][-1]["id"] if s["takes"] else ""
    for r in p.data["routes"]:
        c = R.look(r, shot)
        if c.get("active") == id:
            c.pop("active")
        if not s["takes"] and c.get("empty") is True:
            c.pop("empty")
    p.data["stars"] = [x for x in p.data["stars"] if x != id]


def op_star(p: Project, take: str, on: bool = True) -> None:
    stars = [x for x in p.data["stars"] if x != take]
    if on:
        stars.append(take)
    p.data["stars"] = stars


def op_add_route(p: Project, name: str, ids: list[str] = (), scene: str = "", loop: bool = False,
                 switch: bool = True) -> str:
    for x in ids:
        p.shot(x)
    rid = new_id("r")
    p.data["routes"].append({"id": rid, "name": name, "scene": scene or p.route(p.data["current_route"])["scene"],
                             "ids": list(ids), "loop": loop, "overrides": {}, "settings": copy.deepcopy(p.data["defaults"].get("route") or {})})
    if switch:
        p.data["current_route"] = rid
    return rid


def op_update_route(p: Project, id: str, name: str | None = None, ids: list[str] | None = None,
                    loop: bool | None = None, settings: dict | None = None, sounds: list[dict] | None = None, notes: list[dict] | None = None, ignored: list[str] | None = None, publish: dict | None = None) -> None:
    """settings: {anchor, cont_lora, seam_color, seam_rife ...}. sounds: the sound tracks' clips, as a whole.
    notes: [{shot, take, frame, box: [x, y, w, h] 0..1, text, done}]. ignored: keys of check results that are fine."""
    r = p.route(id)
    if settings is not None:
        r["settings"] = {**(r.get("settings") or {}), **settings}
    if sounds is not None:
        r["sounds"] = [{"id": x.get("id") or new_id("m"), **{k: v for k, v in x.items() if k != "id"}} for x in sounds]
    if notes is not None:
        r["notes"] = [{"id": x.get("id") or new_id("n"), **{k: v for k, v in x.items() if k != "id"}} for x in notes]
    if publish is not None:                             # {titles, text, tags, cover: its prompt, picture: its file}
        r["publish"] = {**(r.get("publish") or {}), **publish}
    if ignored is not None:
        r["ignored"] = list(dict.fromkeys(ignored))
    if name is not None:
        r["name"] = name
    if ids is not None:
        for x in ids:
            p.shot(x)
        r["ids"] = list(ids)
    if loop is not None:
        r["loop"] = loop


def op_delete_route(p: Project, id: str, with_shots: bool = False) -> None:
    """with_shots: shots only this route used go to the trash with it."""
    r = p.route(id)
    same_scene = [x for x in p.data["routes"] if x["scene"] == r["scene"]]
    if len(same_scene) < 2:
        raise ProjectError("a scene needs at least one route")
    p.data["routes"] = [x for x in p.data["routes"] if x["id"] != id]
    if with_shots:
        for sid in r["ids"]:
            if sid in p.data["shots"] and not R.users(p.data, sid):
                op_delete_shot(p, sid)
    if p.data["current_route"] == id:
        p.data["current_route"] = next(x["id"] for x in p.data["routes"] if x["scene"] == r["scene"])


def op_switch_route(p: Project, id: str) -> None:
    p.route(id)
    p.data["current_route"] = id


# ---- joining shots, storyboard branches, cutting ----------------------------------------------

def op_set_join(p: Project, route: str, shot: str, head: int | None = None, tail: int | None = None,
                redraw: float | None = None, redraw_tail: float | None = None) -> None:
    """How a shot hangs on its neighbours. A seam has one direction: joining it one way frees the other."""
    r = p.route(route)
    if shot not in r["ids"]:
        raise ProjectError("the shot is not on this route")
    i = r["ids"].index(shot)
    c = R.card(r, shot)
    j = {**R.JOIN0, **(c.get("join") or {})}
    for k, v in (("redraw", redraw), ("redraw_tail", redraw_tail)):
        if v is not None:
            j[k] = max(0.0, min(0.95, float(v)))
    if head is not None:
        j["head"] = snap_carry(head)
        if j["head"] and (k := R.beside(p.data, r, i, -1)) is not None:
            before = R.look(r, r["ids"][k]).get("join")
            if before:
                before["tail"] = 0
    if tail is not None:
        j["tail"] = snap_carry(tail)
        if j["tail"] and (k := R.beside(p.data, r, i, 1)) is not None:
            after = R.look(r, r["ids"][k]).get("join")
            if after:
                after["head"] = 0
    c["join"] = j


def _branch_name(p: Project) -> str:
    names = {r["name"] for r in p.data["routes"]}
    n = 2
    while f"路线 {n}" in names:
        n += 1
    return f"路线 {n}"


def _made(p: Project, r: dict, sid: str) -> dict:
    t = R.take_of(p.data, r, sid)
    if t is None:
        raise ProjectError(f"「{p.shot(sid)['name']}」还没有成片")
    return t


def _carry(p: Project, r: dict, new: dict, upto: str = "") -> None:
    """A route made from another one keeps its settings and its sound; `upto`: only what starts by the end of that shot."""
    new["settings"] = copy.deepcopy(r.get("settings") or {})
    end = float("inf")
    if upto:
        end = 0
        for sid in r["ids"][:r["ids"].index(upto) + 1]:
            if t := R.take_of(p.data, r, sid):
                a, b = R.span_of(r, sid, t)
                end += (b - a) / FPS
    new["sounds"] = [{**copy.deepcopy(x), "id": new_id("m")} for x in r.get("sounds") or [] if float(x.get("start") or 0) < end]


def op_fork(p: Project, route: str, shot: str, cut: float | None = None, name: str = "") -> dict:
    """A new route that shares everything up to `shot` and goes on from its end (or from second `cut` of it)."""
    r = p.route(route)
    t = _made(p, r, shot)
    ids = r["ids"][:r["ids"].index(shot) + 1]
    cards = R.pinned(p.data, r, ids)
    if cut is not None:
        a, _ = R.span_of(r, shot, t)
        cards[shot]["trims"] = {**(cards[shot].get("trims") or {}), t["id"]: {"in": a / FPS, "out": float(cut)}}
    rid = op_add_route(p, name or _branch_name(p), ids, scene=r["scene"])
    new = p.route(rid)
    new["overrides"] = cards
    _carry(p, r, new, shot)
    sid = op_add_shot(p, route=rid, after=shot, scene=p.shot(shot)["scene"], like=shot, join={"head": 22})
    return {"route": rid, "shot": sid}


def op_join_to(p: Project, route: str, shot: str, target_route: str, target: str, name: str = "") -> dict:
    """From the end of `shot` to the opening of another shot (on any route), with a new shot in between; the target and
    what follows it come along. The route's own first shot closes the circle."""
    r, tr = p.route(route), p.route(target_route)
    _made(p, r, shot)
    _made(p, tr, target)
    head = r["ids"][:r["ids"].index(shot) + 1]
    loop = target == head[0]
    rest = [] if loop else tr["ids"][tr["ids"].index(target):]
    if set(rest) & set(head):
        raise ProjectError("那一镜在这条路线前面已经出现过，接上去会重复；想让整片循环，就选第 1 镜")
    cards = {**R.pinned(p.data, tr, rest), **R.pinned(p.data, r, head)}
    rid = op_add_route(p, name or _branch_name(p), [*head, *rest], scene=r["scene"], loop=loop)
    new = p.route(rid)
    new["overrides"] = cards
    _carry(p, r, new, shot)
    sid = op_add_shot(p, route=rid, after=shot, scene=p.shot(shot)["scene"], like=shot, join={"head": 22, "tail": 22})
    return {"route": rid, "shot": sid}


def op_retake(p: Project, route: str, shot: str, name: str = "") -> dict:
    """A new route where this shot is made again between the same neighbours: every joined seam stays locked, and the
    clips before and after stay as they are."""
    r = p.route(route)
    i = r["ids"].index(shot)
    js = R.joins(p.data, r)
    up = js[i]["head"] or (js[i - 1]["tail"] if i else 0)
    down = js[i]["tail"] or (js[i + 1]["head"] if i + 1 < len(js) else 0)
    # the seam may be set to a cut for the next render while the version shown does hang on its neighbour
    was = lambda k, d, to: next((x["ctx"] for x in (R.take_of(p.data, r, r["ids"][k]) or {}).get("srcs") or [] if x["dir"] == d and x["shot"] == r["ids"][to]), 0)     # noqa: E731
    if i:
        up = up or was(i, "prev", i - 1) or was(i - 1, "next", i)
    if i + 1 < len(js):
        down = down or was(i, "next", i + 1) or was(i + 1, "prev", i)
    if not up and not down:
        raise ProjectError("这一镜和前后都是硬切，不用锁接缝，点“再抽一次”就行")
    if up:
        _made(p, r, r["ids"][i - 1])
    if down:
        _made(p, r, r["ids"][(i + 1) % len(r["ids"])])
    cards = R.pinned(p.data, r, r["ids"])
    s = p.shot(shot)
    n = _shot_defaults(s["scene"], s["name"], copy.deepcopy({**s["params"], **(R.look(r, shot).get("params") or {})}))
    p.data["shots"][n["id"]] = n
    ids = [n["id"] if x == shot else x for x in r["ids"]]
    cards.pop(shot)
    rid = op_add_route(p, name or _branch_name(p), ids, scene=r["scene"], loop=bool(r.get("loop")))
    new = p.route(rid)
    new["overrides"] = cards
    _carry(p, r, new)
    op_set_join(p, rid, n["id"], head=up, tail=down)
    return {"route": rid, "shot": n["id"]}


def op_split_shot(p: Project, route: str, shot: str, at: float) -> str:
    """Cuts a shot in two at second `at` of its version. Both halves show the same file."""
    r = p.route(route)
    t = _made(p, r, shot)
    a, b = R.span_of(r, shot, t)
    f = round(at * FPS)
    if not a < f < b:
        raise ProjectError("分割点不在这一镜里")
    s = p.shot(shot)
    n = _shot_defaults(s["scene"], f"{s['name']} B", copy.deepcopy({**s["params"], **(R.look(r, shot).get("params") or {})}))
    n["takes"] = [{**copy.deepcopy(t), "id": new_id("t"), "no": 1, "trim": {"in": f / FPS, "out": b / FPS}, "from": t["id"], "srcs": []}]
    n["active"] = n["takes"][0]["id"]
    if s.get("clip"):
        n["clip"] = copy.deepcopy(s["clip"])
    p.data["shots"][n["id"]] = n
    r["ids"].insert(r["ids"].index(shot) + 1, n["id"])
    c = R.card(r, n["id"])
    old = R.card(r, shot)
    c["edit"] = {k: v for k, v in copy.deepcopy(old.get("edit") or {}).items() if k not in ("fade_in", "transition")}
    old["edit"] = {k: v for k, v in (old.get("edit") or {}).items() if k != "fade_out"}
    op_update_take(p, shot, t["id"], route=route, trim={"in": a / FPS, "out": f / FPS})
    return n["id"]


def op_update_card(p: Project, route: str, shot: str, edit: dict) -> None:
    """Speed, volume, fades, crop, colour, transition of a shot on this route. An empty value removes the key."""
    p.shot(shot)
    c = R.card(p.route(route), shot)
    c["edit"] = R.neat({**(c.get("edit") or {}), **edit})


def op_add_clip(p: Project, take: dict, clip: dict, name: str = "", route: str = "", after: str = "", scene: str = "") -> str:
    """A finished video as a shot of its own: others can hang on it, it hangs on nothing."""
    sid = op_add_shot(p, name=name, route=route, after=after, scene=scene)
    p.shot(sid)["clip"] = clip
    op_add_take(p, sid, {**take, "stage": "clip"})
    return sid


def op_merge_shots(p: Project, route: str, shot: str, take: dict, name: str = "") -> str:
    """`take` replaces a shot and the one after it on a route. The two shots stay in the project."""
    r = p.route(route)
    i = r["ids"].index(shot)
    k = R.beside(p.data, r, i, 1)
    if k is None:
        raise ProjectError("the shot is not on this route")
    first, second = r["ids"][i], r["ids"][k]
    sid = op_add_clip(p, take, {"file": take["file"], "start": 0, "end": None}, name=name, route=route, after=second, scene=p.shot(shot)["scene"])
    p.shot(sid)["params"] = copy.deepcopy({**p.shot(shot)["params"], **(R.look(r, shot).get("params") or {})})
    r["ids"] = [x for x in r["ids"] if x not in (first, second)]
    return sid


def op_apply_script(p: Project, look: str, shots: list[dict], like: str = "", route: str = "", after: str = "") -> list[str]:
    """Shots written from a script, in one undo step. Their prompts are plain sentences and leave out what holds for all of them: `look` opens
    each one. A project without a style of its own takes it as that."""
    r = p.route(route or p.data["current_route"])
    theirs = SH.of(p.data, SH.scene_of(p.data, r["scene"]))
    if look and not theirs["style"]:
        p.data["defaults"]["style"] = look
    follows = bool(theirs["params"] or theirs["ref_items"]) and not like           # one made after another shot does as that one
    made = []
    for x in shots:
        text = x.get("prompt", "")
        params = {"prompt": f"{look}\n{text}" if look else text, "seconds": x.get("seconds", 5), **({"_shared": True} if follows else {})}
        sid = op_add_shot(p, name=x.get("title", ""), params=params, route=r["id"], after=after, like=like,
                          join={"head": 22} if x.get("join") == "continue" and (made or after or len(r["ids"])) else None)
        made.append(sid)
        after = sid
    return made


def op_set_board(p: Project, shot: str, file: str = "", route: str = "", use: bool | None = None) -> None:
    """The still that stands for a shot until it has a version. One that was the first frame hands that place on."""
    s = p.shot(shot)
    old, s["board"] = s.get("board") or "", file          # "": taken away; without the key none was drawn yet (see _keep_renders)
    if use or (old and _opens_with(s, old)):              # a shot that opens on its still goes on doing so
        op_use_boards(p, route or p.data["current_route"], [shot], old=old)


def _opens_with(s: dict, file: str) -> bool:
    return s["params"].get("first_frame") == file or any(x.get("file") == file and not x.get("at") for x in s["params"].get("mid_frames") or [])


def op_use_boards(p: Project, route: str, shots: list[str] | None = None, on: bool = True, old: str = "") -> int:
    """The stills become the shots' first frames (on = False: no longer); returns how many. A shot with characters or references keeps those, so its
    still is pinned to the first moment instead. One that goes on from the shot before starts with that one's last frames."""
    r, n = p.route(route), 0
    joins = dict(zip(r["ids"], R.joins(p.data, r)))
    for sid in shots or r["ids"]:
        s = p.shot(sid)
        board, q = s.get("board") or "", s["params"]
        gone = {board, old} - {""}
        if gone:
            n += not on and any(_opens_with(s, x) for x in gone)
            if q.get("first_frame") in gone:
                q.pop("first_frame")
            mid = [x for x in q.pop("mid_frames", None) or [] if x.get("at") or x.get("file") not in gone]
            if mid:
                q["mid_frames"] = mid
        if not board or not on or joins.get(sid, {}).get("head"):
            continue
        used = R.params_of(p.data, r, sid)
        with_refs = any(str(x).strip() for x in used.get("ref_items") or []) or used.get("refmods") or any(c.get("refs") or c.get("refmods") for c in mentioned(str(used.get("prompt") or ""), PL.people(p.data, used.get("place_views"))))
        if with_refs:
            q["mid_frames"] = [{"file": board, "at": 0}, *(x for x in q.get("mid_frames") or [] if x.get("at"))]
        else:
            q["first_frame"] = board
        n += 1
    return n


def op_add_assets(p: Project, items: list[dict]) -> list[dict]:
    made = []
    for it in items:
        if old := next((x for x in p.data["assets"] if x["file"] == it["file"] and x["source"] == "library"), None):      # a look through the folder was quicker
            p.data["assets"].remove(old)
        a = {"id": old["id"] if old else new_id("a"), "name": it.get("name", ""), "file": it["file"], "kind": it.get("kind") or kind_of(it["file"]),
             "bin": it.get("bin", ""), "source": it.get("source", "import"), "created": time.time(),
             **{k: it[k] for k in ("params", "seed", "size", "seconds", "command", "parent", "label", "duration", "heard", "board", "drawn", "frame_of") if it.get(k)}}      # how a generated one was made
        p.data["assets"].append(a)
        made.append(a)
    return made


def op_update_asset(p: Project, id: str, name: str | None = None, bin: str | None = None, heard: dict | None = None, scores: dict | None = None, cover: str | None = None) -> None:
    a = p.asset(id)
    if cover is not None:                               # a song's picture; empty takes it away
        a["cover"] = cover
    if scores is not None:
        a["params"] = {**(a.get("params") or {}), "scores": scores}
    if heard is not None:
        a["heard"] = heard
    if name is not None:
        a["name"] = name
    if bin is not None:
        if bin and bin not in p.data["bins"]:
            p.data["bins"].append(bin)
        a["bin"] = bin


def op_delete_asset(p: Project, id: str) -> None:
    a = p.asset(id)
    p.data["assets"] = [x for x in p.data["assets"] if x["id"] != id]
    p.data.setdefault("trashed_assets", []).append(a)
    for s in p.data["shots"].values():
        if s.get("board") == a["file"]:
            s["board"] = ""


# style, voice_say, line: what its pictures and voice are made from; voice_id: the voice in VoiceStudio; looks: view -> picture
CHARACTER = ("kind", "desc", "head", "refs", "voice", "refmods", "shelf", "style", "voice_say", "line", "voice_id", "idea", "main", "bring", "grade", "set", "layout")


def op_add_character(p: Project, name: str, **fields) -> str:
    c = {"id": new_id("c"), "name": "", "desc": "", "refs": [], "voice": "", "refmods": []}
    p.data["characters"].append(c)
    op_update_character(p, c["id"], name=name, **fields)
    return c["id"]


def op_update_character(p: Project, id: str, **fields) -> None:
    c = next((x for x in p.data["characters"] if x["id"] == id), None)
    if c is None:
        raise ProjectError(f"no such character: {id}")
    if "name" in fields:
        name = str(fields["name"]).strip().lstrip("@").strip()
        if not name:
            raise ProjectError("a character needs a name")
        if any(x["name"] == name and x["id"] != id for x in p.data["characters"]):
            raise ProjectError(f"character_exists:{name}")
        old, c["name"] = c["name"], name
        if old:                                         # prompts go on naming the same character
            from .characters import rename
            sigs = lambda: {(r["id"], x): R.signature(R.params_of(p.data, r, x)) for r in p.data["routes"] for x in r["ids"]}      # noqa: E731
            was = sigs()
            for s in p.data["shots"].values():
                if isinstance(s["params"].get("prompt"), str):
                    s["params"]["prompt"] = rename(s["params"]["prompt"], p.data["characters"], c, old)
                floor = s["params"].get("_floor")
                if isinstance(floor, dict) and isinstance(floor.get("words"), str):          # what the 3D stage wrote is found again by its words
                    floor["words"] = rename(floor["words"], p.data["characters"], c, old)
            swap = {(x, was[r, x]): now for (r, x), now in sigs().items() if was[r, x] != now}
            for sid, s in p.data["shots"].items():               # and versions made with the old name are still up to date
                for t in s["takes"]:
                    t["sig"] = swap.get((sid, t.get("sig")), t.get("sig", ""))
    if fields.get("kind", "") not in ("", "place", "prop"):
        raise ProjectError(f"no such kind: {fields['kind']}")
    if fields.get("grade", "") not in PL.GRADES:
        raise ProjectError(f"no such grade: {fields['grade']}")
    if fields.get("set"):
        p.set3d(fields["set"])
    for k in CHARACTER:
        if k in fields:
            c[k] = fields[k][:MAX_REFS] if k == "refs" else fields[k]
    if "looks" in c:
        c["looks"] = {k: f for k, f in c["looks"].items() if f in c["refs"]}
    if "main" in c:
        c["main"] = [f for f in c["refs"] if f in (c["main"] or [])]


def op_take_place(p: Project, set: dict, id: str = "", **fields) -> str:
    """A place from the shelf with its 3D set, in one step. id: the place it brings up to date."""
    p.data.setdefault("sets", []).append({**copy.deepcopy(SET0), "created": time.time(), **set})
    if not id:
        return op_add_character(p, **fields, set=set["id"])
    was = next(c.get("set") for c in p.data["characters"] if c["id"] == id)
    op_update_character(p, id, **fields, set=set["id"])
    for f in p.data.get("floors") or []:
        if was and f.get("set") == was:
            f["set"] = set["id"]
    p.data["sets"] = [s for s in p.data["sets"] if s["id"] != was]
    return id


def op_attach_look(p: Project, id: str, view: str, file: str, voice_id: str = "") -> None:
    """A picture made for a character takes the place of the last one of the same view; "voice": how it sounds."""
    c = next((x for x in p.data["characters"] if x["id"] == id), None)
    if c is None:
        raise ProjectError(f"no such character: {id}")
    if view == "voice":
        c["voice"], c["voice_id"] = file, voice_id or c.get("voice_id", "")
        return
    looks, refs = {**(c.get("looks") or {})}, list(c["refs"])
    if (old := looks.get(view)) in refs:
        refs[refs.index(old)] = file
        c["main"] = [file if f == old else f for f in c.get("main") or []]
    elif view in ("four", "wide", "angles") or view in ("face", "item") and not any(looks.get(v) for v in ("four", "angles")):               # the one the list shows, and the first the model sees
        refs.insert(0, file)
    else:
        refs.append(file)
    c["refs"] = refs[:MAX_REFS]
    c["looks"] = {k: f for k, f in {**looks, view: file}.items() if f in c["refs"]}


def op_attach_refmod(p: Project, id: str, file: str, refs: list[str]) -> None:
    """A RefMod made from a character's pictures becomes the character's; `of` says from which, to be told when others were chosen since."""
    c = next((x for x in p.data["characters"] if x["id"] == id), None)
    if c is None:
        raise ProjectError(f"no such character: {id}")
    old = next((m for m in c["refmods"] if m["file"] == file), None)
    c["refmods"] = [*(m for m in c["refmods"] if m["file"] != file), {"strength": (old or {}).get("strength", 1), "file": file, "of": list(refs)}]


def op_delete_character(p: Project, id: str) -> None:
    """A place takes its 3D set along, unless a stage still plays in it."""
    gone = next((x.get("set") for x in p.data["characters"] if x["id"] == id), "")
    for f in p.data.get("floors") or []:
        if f.get("place") == id:
            f["place"] = ""
    if gone and not any(f.get("set") == gone for f in p.data.get("floors") or []):
        p.data["sets"] = [s for s in p.data.get("sets") or [] if s["id"] != gone]
    p.data["characters"] = [x for x in p.data["characters"] if x["id"] != id]
    for q in [*(s["params"] for s in p.data["shots"].values()), *(c.get("params") or {} for r in p.data["routes"] for c in r["overrides"].values())]:
        for m in (q.get("material") or {}).values():
            if m.get("owner") == id:
                m["owner"] = ""


def op_set_defaults(p: Project, follow: bool | None = None, route_patch: dict | None = None, **values) -> None:
    """follow: every shot uses them, or none. route_patch: how shots go on, for the routes that are there and new ones."""
    was = _refs_seen(p)
    p.data["defaults"].update(values)
    if follow is not None:
        for s in p.data["shots"].values():
            s["params"]["_shared"] = follow
    _renumber(p, was)
    if route_patch:
        for x in (*p.data["routes"], p.data["defaults"]):
            k = "route" if x is p.data["defaults"] else "settings"
            x[k] = {**(x.get(k) or {}), **copy.deepcopy(route_patch)}


def op_set_library(p: Project, path: str) -> None:
    """Points to the user's folder. A project that has material of its own keeps that."""
    path = library_path(path)
    if not p.library and any(f.is_file() for f in p.media_dir().rglob("*")):
        raise ProjectError("library_own_material")
    p.data["library"] = path


def op_sync_library(p: Project, new: list[str], gone: list[str]) -> None:
    op_add_assets(p, [{"name": Path(f).stem, "file": f, "source": "library"} for f in new])
    p.data["assets"] = [a for a in p.data["assets"] if a["id"] not in gone]


def op_set_layout(p: Project, **values) -> None:
    p.data["layout"].update(values)


def op_restore(p: Project, kind: str, id: str) -> None:
    """Bring a deleted shot / version / asset back from the project's trash list."""
    if kind == "shot":
        lst = p.data.get("trashed_shots", [])
        s = next((x for x in lst if x["id"] == id), None)
        if s is None:
            raise ProjectError("not in the trash")
        lst.remove(s)
        p.data["shots"][id] = s
        r = p.route(p.data["current_route"])
        if all(x["id"] != s["scene"] for x in p.data["scenes"]):        # its scene is gone
            s["scene"] = r["scene"]
        r["ids"].append(id)
    elif kind == "take":
        lst = p.data.get("trashed_takes", [])
        t = next((x for x in lst if x["id"] == id), None)
        if t is None:
            raise ProjectError("not in the trash")
        lst.remove(t)
        shot = t.pop("shot")
        s = p.shot(shot)
        s["takes"].append(t)
        _number(s, t)
        s["active"] = s["active"] or t["id"]
        for r in R.users(p.data, shot):                  # a place that stood empty takes it, if it goes with the others
            if R.take_of(p.data, r, shot) in (None, t):
                R.look(r, shot).pop("empty", None)
                if not LN.fits(shot, t, {**LN.shown(p.data, r), shot: t}):
                    R.card(r, shot)["empty"] = True
                elif s["active"] != t["id"]:
                    LN._point(p.data, r, shot, t, False)
    elif kind == "asset":
        lst = p.data.get("trashed_assets", [])
        a = next((x for x in lst if x["id"] == id), None)
        if a is None:
            raise ProjectError("not in the trash")
        lst.remove(a)
        p.data["assets"].append(a)
    else:
        raise ProjectError(f"unknown kind: {kind}")


# ---- whole films ------------------------------------------------------------------------------
def op_add_film(p: Project, **fields) -> str:
    films = p.data.setdefault("films", [])
    f = {**copy.deepcopy(FILM0), "id": new_id("f"), "created": time.time()}
    # it goes on with what the project is made with already: the last film's settings, or the first scene's that has any
    f["settings"] = copy.deepcopy(next((x for x in (*(y["settings"] for y in reversed(films)), *((y.get("settings") or {}).get("params") for y in p.data["scenes"]), p.data["defaults"].get("params")) if x), {}))
    films.append(f)
    op_update_film(p, f["id"], **fields)
    f["name"] = f["name"] or f"成片 {len(films)}"
    return f["id"]


def op_update_film(p: Project, id: str, **fields) -> None:
    f = p.film(id)
    for k, v in fields.items():
        if k not in FILM0:
            raise ProjectError(f"unknown field: {k}")
        f[k] = v
    if {"song", "narration", "lyrics", "narration_text", "voice", "lang", "kind"} & set(fields) and "timing" not in fields:
        f["timing"] = None                       # heard from something else
    if "settings" in fields and f["scene"]:      # the shots already there follow
        sc = next((x for x in p.data["scenes"] if x["id"] == f["scene"]), None)
        if sc:
            sc["settings"]["params"] = f["settings"]


def op_delete_film(p: Project, id: str) -> None:
    """The scene with its shots stays."""
    p.data["films"].remove(p.film(id))


def op_build_film(p: Project, id: str, direction: dict, cards: list[dict], sounds: list[dict], volume: float = 1.0) -> str:
    """The film's shots on a scene of their own. Shots from an earlier go that were never rendered make way."""
    f = p.film(id)
    old = next((x for x in p.data["scenes"] if x["id"] == f["scene"]), None)
    if old and not any(p.data["shots"][s]["takes"] for s in p.data["shots"] if p.data["shots"][s]["scene"] == old["id"]):
        for s in [s for s, x in p.data["shots"].items() if x["scene"] == old["id"]]:
            op_delete_shot(p, s)
        p.data["trashed_shots"] = [x for x in p.data.get("trashed_shots", []) if x["scene"] != old["id"]]
        sid = old["id"]
        p.data["routes"] = [x for x in p.data["routes"] if x["scene"] != sid or x["id"] == f["route"]]
    else:
        n = sum(x["name"].split(" · ")[0] == f["name"] for x in p.data["scenes"])
        sid = op_add_scene(p, f["name"] if not n else f"{f['name']} · {n + 1}")
    sc = next(x for x in p.data["scenes"] if x["id"] == sid)
    r = next(x for x in p.data["routes"] if x["scene"] == sid)
    sc["settings"] = {"params": f["settings"], "style": direction["style"] if f["kind"] != "lipsync" else "", "refs_own": True}
    r["sounds"], made = [{"id": new_id("m"), **x} for x in sounds], {}
    for i, c in enumerate(cards, 1):
        s = op_add_shot(p, name=f"{i:02d} {c.get('title') or ''}".strip(), params=c["params"], scene=sid, route=r["id"], join={"head": 22} if c["joined"] and i > 1 else None)
        if volume != 1:
            op_update_card(p, r["id"], s, {"volume": volume})
        made[s] = {k: c[k] for k in ("start", "frames", "section", "lines", "place", "kind", "joined", "prompt", "mood", "outfit", "run") if k in c}
    f.update(direction=direction, cards=made, scene=sid, route=r["id"])
    p.data["current_route"] = r["id"]
    return r["id"]


def op_film_shots(p: Project, id: str, direction: dict, params: dict[str, dict]) -> None:
    f = p.film(id)
    f["direction"] = direction
    sc = next((x for x in p.data["scenes"] if x["id"] == f["scene"]), None)
    if sc and f["kind"] != "lipsync":
        sc["settings"]["style"] = direction["style"]
    for sid, x in params.items():
        p.shot(sid)["params"].update(x)


# ---- 3D stages ("floor" in the code; "stage" is the picture of a page there) --------------------
# What is in one and how it moves is described in app/src/create/floor.ts; here it is only kept.
FLOOR0: dict[str, Any] = {"name": "", "grade": "grey", "seconds": 5, "size": "864x480", "items": [], "actors": [], "cams": [], "set": "", "place": "", "shot": "", "plan": {}, "light": {}}


def op_add_floor(p: Project, **fields) -> str:
    floors = p.data.setdefault("floors", [])
    f = {**copy.deepcopy(FLOOR0), "id": new_id("g"), "created": time.time()}
    floors.append(f)
    op_update_floor(p, f["id"], **fields)
    f["name"] = f["name"] or f"片场 {len(floors)}"
    return f["id"]


def op_update_floor(p: Project, id: str, **fields) -> None:
    f = p.floor(id)
    for k, v in fields.items():
        if k not in FLOOR0 or type(v) is not type(FLOOR0[k]) and not (k == "seconds" and isinstance(v, float)):
            raise ProjectError(f"unknown field: {k}")
        f[k] = v


def op_delete_floor(p: Project, id: str) -> None:
    """The videos made of it, and the shots they were given to, stay."""
    p.data["floors"].remove(p.floor(id))


# ---- finely made places, see api_sets.py ----------------------------------------------------------
SET0: dict[str, Any] = {"name": "", "picture": "", "said": [], "spec": {}, "built": "", "views": [], "plan": "", "glb": "", "blend": "", "things": {}, "notes": [], "box": [], "source": "", "names": {}, "cams": [], "plain": [], "look": ""}
NEW_PLACE = "场景"                                          # and a number: a place nobody has named yet


def _housed(p: Project, id: str, place: str = "") -> None:
    """Every set belongs to a place that prompts can name; without one it gets its own."""
    s, cast = p.set3d(id), p.data["characters"]
    if any(c.get("set") == id for c in cast):
        return
    c = next((c for c in cast if c["id"] == place), None)
    if c is None:
        base, n = re.sub(r"[\s@＠<>|]+", "", s["name"])[:30] or NEW_PLACE, 1
        name = base if s["name"].strip() else f"{base}1"
        while any(x["name"] == name for x in cast):
            n += 1
            name = f"{base}{n}"
        new = op_add_character(p, name, kind="place")
        c = next(x for x in cast if x["id"] == new)
    elif c.get("kind") != "place":
        raise ProjectError(f"not a place: {c['name']}")
    old, c["set"], c["grade"] = c.get("set"), id, "fine"
    if old and not any(f.get("set") == old for f in p.data.get("floors") or []):          # one that was given up half way
        p.data["sets"] = [x for x in p.data["sets"] if x["id"] != old]


def op_add_set(p: Project, place: str = "", **fields) -> str:
    """place: the character it is the 3D form of; without one a new place is made for it."""
    sets = p.data.setdefault("sets", [])
    s = {**copy.deepcopy(SET0), "id": new_id("s3"), "created": time.time()}
    sets.append(s)
    op_update_set(p, s["id"], **fields)
    _housed(p, s["id"], place)
    return s["id"]


def op_update_set(p: Project, id: str, **fields) -> None:
    s = p.set3d(id)
    for k, v in fields.items():
        if k not in SET0 or type(v) is not type(SET0[k]):
            raise ProjectError(f"unknown field: {k}")
        s[k] = v


def op_store_set(p: Project, set: dict, place: str = "", **fields) -> None:
    """A finished build. The set may have been undone while it was being built: then it is there again."""
    if not any(s["id"] == set["id"] for s in p.data.get("sets") or []):
        p.data.setdefault("sets", []).append({**copy.deepcopy(SET0), **copy.deepcopy(set)})
    op_update_set(p, set["id"], **fields)
    _housed(p, set["id"], place)
    c = next(c for c in p.data["characters"] if c.get("set") == set["id"])
    c["desc"] = c.get("desc") or " ".join((fields.get("said") or [])[:1])
    name = re.sub(r"[\s@＠<>|]+", "", str(fields.get("name") or ""))[:30]
    if name and re.fullmatch(NEW_PLACE + r"\d+", c["name"]) and not any(x["name"] == name for x in p.data["characters"]):
        op_update_character(p, c["id"], name=name)


def _whole(s: dict) -> dict:
    """With everything a set can have: it may come from a project of before."""
    for k, v in SET0.items():
        s.setdefault(k, copy.deepcopy(v))
    return s


def op_add_set_cam(p: Project, id: str, pos: list, aim: list, lens: float = 28, tall: bool = False, name: str = "") -> str:
    """Somewhere the user stood with the camera: a view of the set like the others, and it stays one when the set is changed. Its key."""
    s = _whole(p.set3d(id))
    nums = [float(v) for v in [*pos, *aim, lens]]
    if len(nums) != 7 or not all(math.isfinite(v) and abs(v) < 500 for v in nums) or sum((a - b) ** 2 for a, b in zip(nums[:3], nums[3:6])) < 1e-6:
        raise ProjectError("a camera needs a place to stand and something to look at")
    n = 1 + max([int(c["name"].split()[1]) for c in s["cams"]] or [0])
    s["cams"].append({"name": f"photo {n}", "pos": [round(v, 3) for v in nums[:3]], "aim": [round(v, 3) for v in nums[3:6]], "lens": round(min(120, max(10, nums[6])), 1), **({"tall": True} if tall else {})})
    if name.strip():
        s["names"] = {**s["names"], f"photo {n}": name.strip()[:40]}
    return f"photo {n}"


def op_drop_set_cam(p: Project, id: str, name: str) -> None:
    s = _whole(p.set3d(id))
    if not any(c["name"] == name for c in s["cams"]):
        raise ProjectError(f"no such view: {name}")
    s["cams"] = [c for c in s["cams"] if c["name"] != name]
    s["views"] = [v for v in s["views"] if v["name"] != name]
    s["names"] = {k: v for k, v in s["names"].items() if k != name}


def op_set_photos(p: Project, id: str, built: str, files: dict, real: bool = False) -> None:
    """Pictures that were taken of a build: of the cameras that were added, or real: made to look like photographs. Of an older build nothing is said."""
    s = _whole(p.set3d(id))
    if s["built"] != built:
        return
    if real:
        s["views"] = [{**v, "real": files[v["name"]]} if v["name"] in files else v for v in s["views"]]
        s["plain"] = [n for n in s["plain"] if n not in files]
        return
    have = {v["name"]: v for v in s["views"]}
    s["views"] = [*(v for v in s["views"] if v["name"] not in files), *({**have.get(c["name"], {}), **c, "file": files[c["name"]]} for c in s["cams"] if c["name"] in files)]


def op_delete_set(p: Project, id: str) -> None:
    """Its files stay with the project, so that undo brings it back whole; stages that use it become plain ones."""
    p.data["sets"].remove(p.set3d(id))
    for c in p.data["characters"]:
        if c.get("set") == id:
            c["set"], c["grade"] = "", ""
    for f in p.data.get("floors") or []:
        if f.get("set") == id:
            f["set"] = ""
            f["grade"] = "grey"


OPS: dict[str, Callable[..., Any]] = {
    "take_place": op_take_place, "add_set": op_add_set, "update_set": op_update_set, "store_set": op_store_set, "delete_set": op_delete_set, "add_set_cam": op_add_set_cam, "drop_set_cam": op_drop_set_cam, "set_photos": op_set_photos,
    "add_floor": op_add_floor, "update_floor": op_update_floor, "delete_floor": op_delete_floor,
    "add_film": op_add_film, "update_film": op_update_film, "delete_film": op_delete_film, "build_film": op_build_film, "film_shots": op_film_shots,
    "rename": op_rename,
    "add_scene": op_add_scene, "update_scene": op_update_scene, "delete_scene": op_delete_scene,
    "add_shot": op_add_shot, "update_shot": op_update_shot, "duplicate_shot": op_duplicate_shot,
    "delete_shot": op_delete_shot, "set_active": op_set_active, "pick_take": op_pick_take, "link_takes": op_link_takes, "leave_out": op_leave_out, "cut_take": op_cut_take,
    "add_take": op_add_take, "update_take": op_update_take, "delete_take": op_delete_take, "set_board": op_set_board, "use_boards": op_use_boards, "star": op_star,
    "add_route": op_add_route, "update_route": op_update_route, "delete_route": op_delete_route,
    "switch_route": op_switch_route,
    "set_join": op_set_join, "fork": op_fork, "join_to": op_join_to, "retake": op_retake, "split_shot": op_split_shot,
    "update_card": op_update_card, "add_clip": op_add_clip, "merge_shots": op_merge_shots, "apply_script": op_apply_script,
    "add_assets": op_add_assets, "update_asset": op_update_asset, "delete_asset": op_delete_asset,
    "add_character": op_add_character, "update_character": op_update_character, "delete_character": op_delete_character, "attach_look": op_attach_look, "attach_refmod": op_attach_refmod,
    "set_defaults": op_set_defaults, "set_library": op_set_library, "sync_library": op_sync_library, "set_layout": op_set_layout,
    "restore": op_restore,
}
