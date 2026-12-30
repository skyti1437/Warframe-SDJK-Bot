"""第三方布局的本机草稿、复核、安装与恢复。卡片、交互和面板可分别指定来源。"""

from __future__ import annotations

import json
import secrets
from copy import deepcopy
from threading import RLock
import time

if "." in __package__:
    from ..core import paths
    from ..core.profile import PROFILE
    from ..presentation.interfaces import archive, catalog, schema, templates
else:
    from core import paths
    from core.profile import PROFILE
    from presentation.interfaces import archive, catalog, schema, templates

from . import pack_painter

require = schema.require
MAX_INSTALLED = 6
MAX_STATE = (MAX_INSTALLED + 1) * (4 * ((archive.MAX_ZIP + 2) // 3)) + 128_000
REVIEW_SECONDS = 600


class Library:
    def __init__(self, host, downloads):
        self.host = host
        self.downloads = downloads
        self.path = host.data_dir / "interface-packs-v2.json"
        self._lock = RLock()
        self._review = None
        self._packs = {}
        self._targets = {}
        self._undo = None
        self._closed = False
        self._errors = {}
        self._revision = secrets.randbits(46)
        self._views = tuple(v.name for v in PROFILE.views if v.name in catalog.SLOTS)
        self._corrupt = False
        self._load()

    def _slots(self, pack):
        m = pack.manifest
        return [
            *(f"card:{v}" for v in m["cards"]),
            *(f"view:{v}" for v in m["views"] if v in self._views),
            *(["console"] if m["console"] else []),
        ]

    def _load(self):
        if not self.path.exists():
            return
        try:
            require(
                not self.path.is_symlink() and self.path.stat().st_size <= MAX_STATE,
                "state",
                "size",
            )
            data = json.loads(self.path.read_bytes())
            require(
                data["version"] == 2
                and type(data["blobs"]) is dict
                and len(data["blobs"]) <= MAX_INSTALLED + 1,
                "state",
            )
            verified = {}
            for digest, raw in data["blobs"].items():
                pack = archive.unpack(archive.decoded(raw))
                require(pack.digest == digest, "state", "digest")
                verified[digest] = pack

            def snapshot(item):
                require(
                    type(item["approved"]) is dict and len(item["approved"]) <= MAX_INSTALLED,
                    "state",
                )
                packs = {k: verified[v] for k, v in item["approved"].items()}
                require(all(p.manifest["id"] == k for k, p in packs.items()), "state")
                slots = item["targets"]
                require(
                    type(slots) is dict
                    and all(t in self._slots(packs[k]) for t, k in slots.items()),
                    "state",
                )
                return packs, dict(slots)

            undo = snapshot(data["previous"]) if data.get("previous") is not None else None
            self._packs, self._targets = snapshot(data["current"])
            self._undo = undo
        except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
            # 校验不完整的安装不能自动恢复为已授权。保留原始文件，重置需显式操作。
            self._corrupt = True

    def _commit(self, packs, targets, *, remember=True, recovery=False):
        require(not self._closed, "state", "closed")
        require(not self._corrupt or recovery, "state", "corrupt")
        require(len(packs) <= MAX_INSTALLED, "manifest.json", "capacity")
        require(
            all(k in packs and t in self._slots(packs[k]) for t, k in targets.items()),
            "targets",
            "binding",
        )
        previous = (self._packs, self._targets) if remember else None
        blobs = {}

        def snapshot(packages, choices):
            for p in packages.values():
                blobs[p.digest] = archive.encoded(p.raw)
            return {"approved": {k: p.digest for k, p in packages.items()}, "targets": choices}

        data = {
            "version": 2,
            "current": snapshot(packs, targets),
            "previous": snapshot(*previous) if previous else None,
            "blobs": blobs,
        }
        document = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        require(len(document.encode()) <= MAX_STATE, "state", "capacity")
        require(not self.path.is_symlink(), "state", "path")
        if recovery and self._corrupt and self.path.exists():
            # 只移动当前的损坏状态文件，绝不覆盖历史备份。
            require(self.path.is_file(), "state", "path")
            backup = self.path.with_name("invalid-layout-" + secrets.token_hex(10) + ".json")
            self.path.replace(backup)
            try:
                paths.atomic_write_text(self.path, document, sync=True)
            except OSError:
                if not self.path.exists():
                    backup.replace(self.path)
                raise
        else:
            paths.atomic_write_text(self.path, document, sync=True)
        self._packs, self._targets, self._undo = packs, targets, previous
        self._revision += 1
        self._review = None
        self._corrupt = False
        self._errors = {}

    def _summary(self, pack):
        return {
            **pack.info(),
            "slots": self._slots(pack),
            "unsupported": [n for n in pack.manifest["views"] if n not in self._views],
        }

    def status(self):
        with self._lock:
            return {
                "version": 2,
                "revision": self._revision,
                "targets": dict(self._targets),
                "installed": [self._summary(p) for p in self._packs.values()],
                "undo": bool(self._undo),
                "corrupt": self._corrupt,
                "fallback": dict(self._errors),
                "views": list(self._views),
                "console": deepcopy(self._descriptor("console")),
                "fields": catalog.FIELDS,
                "labels": catalog.LABELS,
                "titles": catalog.TITLES,
                "groups": catalog.GROUPS,
                "slots": catalog.SLOTS,
                "metrics": catalog.METRICS,
                "cases": {k: catalog.cases_for(k) for k in catalog.FIELDS},
                "fixedPages": sorted(catalog.FIXED_PAGES),
                "collections": {"base": catalog.BASE_CARDS, **catalog.COLLECTIONS},
                "maxFiles": archive.MAX_COUNT,
                "maxBytes": archive.MAX_ZIP,
            }

    def overview(self):
        with self._lock:
            doc = self._descriptor("console")
            return deepcopy(doc)

    def _resolve(self, slot):
        if self._closed:
            return None
        return self._packs.get(self._targets.get(slot))

    def _descriptor(self, slot):
        pack = self._resolve(slot)
        if pack is None:
            return None
        file = "console/overview.json" if slot == "console" else f"views/{slot[5:]}.json"
        return {
            "api": 2,
            "theme": pack.theme,
            "layout": pack.docs[file],
            "revision": self._revision,
        }

    def view(self, name):
        with self._lock:
            descriptor = self._descriptor("view:" + name) if name in self._views else None
            return deepcopy(descriptor)

    def decorate(self, result, view_name=None):
        """不得信任上次消息快照中的视觉参数，恢复和撤权后总是重新取值。"""
        if result is None:
            return result
        if isinstance(result, dict):
            name = view_name or result.get("name")
            data = result.get("data")
        else:
            name = view_name or getattr(result, "name", None)
            data = getattr(result, "data", None)
        if type(data) is dict and name in self._views:
            info = self.view(name)
            data.pop("sdjk_layout", None)
            if info is not None:
                # 宿主已经验证过原快照。附加布局也必须能通过相同的 1 MiB 限制。
                try:
                    size = len(
                        json.dumps(
                            {**data, "sdjk_layout": info}, allow_nan=False, ensure_ascii=False
                        ).encode()
                    )
                    if size <= 1024 * 1024:
                        data["sdjk_layout"] = info
                except (TypeError, ValueError, RecursionError):
                    pass
        return result

    def plan(self, reply, parsed):
        if reply is None or reply.raw_text is not None or reply.text_only:
            return reply, ()
        try:
            with self._lock:
                if self._closed or not self._targets:
                    return reply, ()
                return pack_painter.plan(reply, parsed, self._resolve)
        except Exception:
            self.fallback("card", "data")
            return reply, ()

    def fallback(self, route, reason):
        with self._lock:
            if not self._closed:
                self._errors[route if route in catalog.TITLES else "card"] = reason

    def _version(self, body):
        require(
            type(body.get("revision")) is int and body["revision"] == self._revision,
            "revision",
            "stale",
        )
        require(not self._closed, "state", "closed")

    def _known(self, body):
        name = body["id"]
        require(type(name) is str and name in self._packs, "id", "not_installed")
        return self._packs[name]

    def request(self, body):
        require(type(body) is dict and type(body.get("op")) is str, "request")
        op = body["op"]
        with self._lock:
            self._version(body)
        params = {
            "template": {"template"},
            "cards": {"template", "cards"},
            "read": {"id"},
            "inspect": {"data"},
            "preview": {"document", "locale", "sample", "case", "page"},
            "export": {"document"},
            "validate": {"document"},
            "edit": {"document", "file", "source"},
            "review": {"document"},
            "install": {"token", "digest"},
            "apply": {"id", "targets"},
            "reset": set(),
            "recover": set(),
            "remove": {"id"},
            "undo": set(),
        }
        require(op in params and set(body) == params[op] | {"op", "revision"}, "request", "unknown")
        if op == "template":
            require(body["template"] in ("orbit", "index"), "template")
            return {"document": templates.starter(body["template"])}
        if op == "cards":
            require(body["template"] in ("orbit", "index"), "template")
            names = body["cards"]
            schema.strings(names, catalog.FIELDS, "cards")
            require(0 < len(names) <= archive.MAX_COUNT - 2, "cards", "files")
            return {"document": templates.starter(body["template"], cards=names)}
        if op == "inspect":
            pack = archive.unpack(archive.decoded(body["data"]))
            return {"document": pack.document(), "info": self._summary(pack)}
        if op == "edit":
            pack = archive.replace_source(body["document"], body["file"], body["source"])
            return {"document": pack.document(), "info": self._summary(pack)}
        if op in ("preview", "export", "review", "validate"):
            pack = archive.compile_document(body["document"])
            if op == "validate":
                return {"document": pack.document(), "info": self._summary(pack)}
            if op == "preview":
                return pack_painter.preview(self.host.renderer, pack, body)
            if op == "export":
                filename = f"{pack.manifest['id']}-{pack.manifest['version']}.zip"
                with self._lock:
                    self._version(body)
                    ticket = self.downloads.put(pack.raw, filename, "zip")
                return {"ticket": ticket, "filename": filename, "info": self._summary(pack)}
            require(bool(self._slots(pack)), "manifest.json", "unsupported")
            probes = pack_painter.check_pack(self.host.renderer, pack)
            token = secrets.token_urlsafe(26)
            with self._lock:
                self._version(body)
                self._review = (token, time.monotonic() + REVIEW_SECONDS, pack)
            return {
                "token": token,
                "info": self._summary(pack),
                "checks": probes,
                "expires": REVIEW_SECONDS,
            }
        with self._lock:
            self._version(body)
            if op == "read":
                return {"document": self._known(body).document()}
            if op == "install":
                require(self._review is not None, "review", "expired")
                ticket, end, pack = self._review
                require(
                    end > time.monotonic()
                    and body["token"] == ticket
                    and body["digest"] == pack.digest,
                    "review",
                    "expired",
                )
                k = pack.manifest["id"]
                # 安装和启用分离。更新同名包也不让改过的界面未经选择自动生效。
                targets = {t: name for t, name in self._targets.items() if name != k}
                self._commit({**self._packs, k: pack}, targets)
            elif op == "apply":
                pack = self._known(body)
                name = body["id"]
                schema.strings(body["targets"], self._slots(pack), "targets")
                targets = {k: v for k, v in self._targets.items() if v != name}
                targets.update({k: name for k in body["targets"]})
                self._commit(self._packs, targets)
            elif op == "remove":
                self._known(body)
                packs = {k: v for k, v in self._packs.items() if k != body["id"]}
                self._commit(
                    packs, {t: k for t, k in self._targets.items() if k in packs}, remember=False
                )
            elif op == "reset":
                self._commit(self._packs, {})
            elif op == "recover":
                require(self._corrupt, "state", "recovery")
                self._commit({}, {}, remember=False, recovery=True)
            elif op == "undo":
                require(self._undo is not None, "state", "history")
                self._commit(*self._undo, remember=False)
            return self.status()

    def close(self):
        with self._lock:
            self._closed = True
            self._packs = {}
            self._targets = {}
            self._undo = None
            self._review = None
            self._errors = {}
