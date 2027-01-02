"""The free things sets are furnished with: Poly Haven's models, materials and surroundings, all CC0.

Their list is kept for a week in <folder>/list.json. Files lie as the Blender script looks for them: <id>/<id>.gltf with what belongs to it, or
<id>/<id>.blend where there is no glTF; tex/<id>_Diffuse.jpg, _Rough, _nor_gl; hdri/<id>.hdr. Their terms ask programs to call themselves by
their name and to say where the things come from: the page does."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import requests

from ..downloads import AGENT, Stopped
from ..safe_files import read_json, write_json

API, FILES = "https://api.polyhaven.com", "https://dl.polyhaven.org/"
WEEK = 7 * 86400
MAPS = ("Diffuse", "Rough", "nor_gl")
BOOKS = "decorative_book_set_01"                        # single books, for filling shelves
# what is too large, too odd or no use for furnishing a place
NOT = re.compile(r"cliff|coast_|dutch_ship|ship_|modular_|_fort|cannon|treasure|rocks?_|moon|root|bark|debris|stump|trunk|namaqua|weapon|gun|pistol|rifle|sword|axe|grenade|stationery_supplies", re.I)      # the last one: loose pens in the air
# views out of a window, by day: few are enough, and the model does not have to read hundreds
OUTSIDE = {"old_apartments_walkway": "houses, a railing and bare trees, overcast", "urban_courtyard": "a city courtyard", "residential_garden": "a garden with trees", "suburban_garden": "a green suburban garden",
           "german_town_street": "an old town street", "wide_street_01": "a wide city street", "stuttgart_suburbs": "a view over a suburb on a hill", "overcast_industrial_courtyard": "an industrial yard, grey sky"}


class Library:
    def __init__(self, folder: Path):
        self.folder = folder
        self._lock = threading.Lock()
        self._list: dict = {}

    # ---- what there is ---------------------------------------------------------------------------------------------
    def _get(self, path: str) -> dict:
        r = requests.get(API + path, headers=AGENT, timeout=30)
        r.raise_for_status()
        return r.json()

    def listing(self) -> dict:
        """{models: {id: {name, size, about}}, textures: {id: {metres, about}}}; an old one when the net is away."""
        with self._lock:
            if self._list:
                return self._list
            f = self.folder / "list.json"
            old = read_json(f, dict, {})
            if old.get("models") and time.time() - old.get("at", 0) < WEEK:
                self._list = old
                return old
            try:
                m, t = self._get("/assets?type=models"), self._get("/assets?type=textures")
            except (requests.RequestException, ValueError):
                if old.get("models"):
                    self._list = old
                    return old
                raise
            self._list = {"at": time.time(), "models": {k: self._model(v) for k, v in m.items() if self._fits(k, v)}, "textures": {k: self._texture(v) for k, v in t.items() if self._flat(v)}}
            self.folder.mkdir(parents=True, exist_ok=True)
            write_json(f, self._list)
            return self._list

    @staticmethod
    def _about(v: dict) -> str:
        s = re.sub(r"^Free \d+K (?:3D )?(?:model|texture|scan)?s? ?(?:of )?(?:an? |the )?", "", str(v.get("description") or ""))
        return re.split(r" - | – |\. ", s)[0][:90] or ", ".join(v.get("tags") or [])[:80]

    def _model(self, v: dict) -> dict:
        w, d, h = ([round(x / 1000, 2) for x in v.get("dimensions") or []] + [0, 0, 0])[:3]
        return {"name": v.get("name") or "", "size": [w, h, d], "about": self._about(v), "kind": (v.get("category") or "").split("/")[0]}

    def _texture(self, v: dict) -> dict:
        return {"metres": round((v.get("dimensions") or [1500])[0] / 1000, 2), "about": self._about(v), "kind": (v.get("category") or "").split("/")[0]}

    @staticmethod
    def _fits(k: str, v: dict) -> bool:
        size = v.get("dimensions") or [0]
        return not NOT.search(k) and not NOT.search(" ".join(v.get("categories") or [])) and max(size) < 9000 and (v.get("polycount") or 0) < 400000

    @staticmethod
    def _flat(v: dict) -> bool:
        c = set(v.get("categories") or [])
        return bool(c & {"wood", "fabric", "plaster", "plaster-concrete", "brick", "tiles", "indoor", "concrete", "cobblestone", "asphalt", "metal", "leather", "snow", "gravel"}) and not c & {"terrain", "aerial", "collection: moon"}

    def has(self, kind: str, k: str) -> bool:
        d = self.folder / k
        if kind == "model":
            return any((d / f"{k}.{x}").is_file() and not (d / "part").exists() for x in ("gltf", "blend"))
        return (self.folder / "hdri" / f"{k}.hdr").is_file() if kind == "sky" else (self.folder / "tex" / f"{k}_Diffuse.jpg").is_file()

    def known(self, kind: str, k: str) -> bool:
        if self.has(kind, k) or kind == "sky":
            return self.has(kind, k) or k in OUTSIDE
        try:
            return k in self.listing()["models" if kind == "model" else "textures"]
        except (requests.RequestException, ValueError):       # no net and no list: what is here can still be used
            return False

    def metres(self, tex: str) -> float:
        """How wide a piece of the real thing its picture shows."""
        try:
            return (self.listing()["textures"].get(tex) or {}).get("metres") or 1.5
        except (requests.RequestException, ValueError):
            return 1.5

    # ---- fetching ---------------------------------------------------------------------------------------------------
    def _files(self, kind: str, k: str) -> list[tuple[str, Path, str, int]]:
        d = self._get(f"/files/{k}")
        if kind == "sky":
            x = d["hdri"]["2k"]["hdr"]
            return [(x["url"], self.folder / "hdri" / f"{k}.hdr", x["md5"], x["size"])]
        if kind == "tex":
            return [(x["url"], self.folder / "tex" / f"{k}_{m}.jpg", x["md5"], x["size"]) for m in MAPS if (x := ((d.get(m) or {}).get("2k") or {}).get("jpg"))]
        for fmt, res in (("gltf", ("2k", "1k")), ("blend", ("1k", "2k"))):
            for q in res:
                if x := ((d.get(fmt) or {}).get(q) or {}).get(fmt):
                    top = self.folder / k
                    # the file that is looked for comes last: a folder without it is not there yet
                    return [(i["url"], top / n, i["md5"], i["size"]) for n, i in (x.get("include") or {}).items()] + [(x["url"], top / f"{k}.{fmt}", x["md5"], x["size"])]
        raise OSError(f"no files: {k}")

    def missing(self, needs: list[tuple[str, str]]) -> list[tuple[str, str]]:
        return [n for n in dict.fromkeys(needs) if not self.has(*n)]

    def fetch(self, needs: list[tuple[str, str]], report: Callable[[float, str], None], stop: Callable[[], bool]) -> list[str]:
        """What is not here yet. Returns the names that could not be had: the set is then built without them."""
        todo, bad = [], []
        with ThreadPoolExecutor(6) as pool:
            for (kind, k), got in zip(list(needs), pool.map(lambda n: self._try(n), needs)):
                if got is None:
                    bad.append(k)
                else:
                    todo.append((k, got))
        all_ = sum(f[3] for _, fs in todo for f in fs) or 1
        done, lock = [0], threading.Lock()

        def one(x: tuple[str, list]) -> str:
            k, fs = x
            for url, dst, md5, size in fs:
                if stop():
                    raise Stopped
                if not (dst.is_file() and dst.stat().st_size == size) and not self._one(url, dst, md5):
                    return k
                with lock:
                    done[0] += size
                    report(done[0] / all_, f"{done[0] / 1e6:.0f} / {all_ / 1e6:.0f} MB")
            return ""
        with ThreadPoolExecutor(6) as pool:
            bad += [k for k in pool.map(one, todo) if k]
        return bad

    def _try(self, n: tuple[str, str]) -> list | None:
        try:
            return self._files(*n)
        except (requests.RequestException, ValueError, KeyError, OSError):
            return None

    def _one(self, url: str, dst: Path, md5: str) -> bool:
        """Only from their file server, only into this folder, and only when it is what the list says."""
        if not url.startswith(FILES) or not dst.resolve().is_relative_to(self.folder.resolve()):
            return False
        for n in range(3):
            try:
                r = requests.get(url, headers=AGENT, timeout=90)
                r.raise_for_status()
                if hashlib.md5(r.content).hexdigest() == md5:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    part = dst.with_name(dst.name + ".part")
                    part.write_bytes(r.content)
                    os.replace(part, dst)
                    return True
            except (requests.RequestException, OSError):
                time.sleep(1 + n)
        return False

    # ---- for the language model -----------------------------------------------------------------------------------------
    def told(self, here_only: bool = False) -> str:
        """The list in a form that is short to read."""
        x = self.listing()
        m = [f"{k} | {' x '.join(f'{v:g}' for v in a['size'])} | {a['about']}" for k, a in sorted(x["models"].items(), key=lambda y: (y[1]["kind"], y[0])) if not here_only or self.has("model", k)]
        t = [f"{k} | {a['about']}" for k, a in sorted(x["textures"].items(), key=lambda y: (y[1]["kind"], y[0])) if not here_only or self.has("tex", k)]
        o = [f"{k} | {v}" for k, v in OUTSIDE.items() if not here_only or self.has("sky", k)]
        return "MODELS (id | width x height x depth in metres | what it is)\n" + "\n".join(m) + "\n\nMATERIALS (id | what it is)\n" + "\n".join(t) + "\n\nOUTSIDE THE WINDOW (id | what is seen)\n" + "\n".join(o)


def load_things(path: Path | None = None) -> dict:
    return json.loads((path or Path(__file__).parents[1] / "assets" / "things.json").read_text(encoding="utf-8"))
