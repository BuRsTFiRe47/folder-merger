"""Scan, pair folders, plan and apply merges. No Qt here.
Tarama, klasör eşleştirme, plan ve uygulama. Burada Qt yok."""
from __future__ import annotations

import difflib
import filecmp
import hashlib
import os
import re
import shutil
import struct
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

JUNK = {"thumbs.db", "desktop.ini", ".ds_store"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif"}
ZIP_EXT = {".zip", ".3mf", ".cbz", ".docx", ".xlsx", ".pptx", ".epub", ".jar"}
TEXT_EXT = {".txt", ".json", ".md", ".yaml", ".yml", ".csv", ".ini", ".cfg", ".info",
            ".html", ".xml", ".py", ".js", ".css", ".srt", ".gcode", ".scad"}
MAX_NAME_GROUP = 5      # "images" gibi çok yaygın adlar eşleştirilmez

IDENTICAL, SAME_CONTENT, CHANGED, UNIQUE = "identical", "same_content", "changed", "unique"
DELETE, MOVE, REPLACE, KEEP = "delete", "move", "replace", "keep"


class Cancelled(Exception):
    pass


@dataclass
class Index:
    roots: list
    files: dict = field(default_factory=dict)    # dir -> [file paths] (direct, no junk)
    subdirs: dict = field(default_factory=dict)  # dir -> [dir paths]
    errors: list = field(default_factory=list)
    hashes: dict = field(default_factory=dict)   # path -> (size, mtime_ns, digest)

    def tree_files(self, d: Path):
        stack = [d]
        while stack:
            cur = stack.pop()
            yield from self.files.get(cur, ())
            stack.extend(self.subdirs.get(cur, ()))

    def digest(self, path: Path) -> str:
        st = path.stat()
        hit = self.hashes.get(path)
        if hit and hit[:2] == (st.st_size, st.st_mtime_ns):
            return hit[2]
        h = hashlib.blake2b(digest_size=20)
        with open(path, "rb") as fh:
            while chunk := fh.read(1 << 20):
                h.update(chunk)
        value = h.hexdigest()
        self.hashes[path] = (st.st_size, st.st_mtime_ns, value)
        return value


@dataclass
class Pair:
    source: Path          # boşaltılacak / will be emptied
    target: Path          # kalacak / kept
    identical: int = 0
    total: int = 0        # source file count
    by_name: bool = False

    @property
    def ratio(self) -> float:
        return self.identical / self.total if self.total else 0.0


@dataclass
class Item:
    path: Path
    rel: Path
    state: str
    match: Path | None = None
    reason: str = ""
    action: str = KEEP


def _is_link(p: str) -> bool:
    isjunction = getattr(os.path, "isjunction", None)
    return os.path.islink(p) or bool(isjunction and isjunction(p))


def clean_roots(roots) -> list:
    """Resolve, drop missing ones and roots nested in another root (order kept)."""
    out = []
    for r in roots:
        p = Path(r).resolve()
        if p.is_dir() and p not in out:
            out.append(p)
    return [p for p in out if not any(o in p.parents for o in out)]


def scan(roots, cancel=lambda: False) -> Index:
    index = Index(clean_roots(roots))
    for root in index.roots:
        _walk(index, root, cancel)
    return index


def _walk(index: Index, top: Path, cancel) -> None:
    stack = [top]
    while stack:
        if cancel():
            raise Cancelled
        d = stack.pop()
        files, dirs = [], []
        try:
            with os.scandir(d) as it:
                for e in it:
                    if _is_link(e.path):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name not in (".git", "$RECYCLE.BIN", "System Volume Information"):
                            dirs.append(Path(e.path))
                    elif e.is_file(follow_symlinks=False) and e.name.lower() not in JUNK:
                        files.append(Path(e.path))
        except OSError as exc:
            index.errors.append(f"{d}: {exc}")
        index.files[d] = sorted(files)
        index.subdirs[d] = sorted(dirs)
        stack.extend(dirs)


def duplicate_groups(index: Index, progress=lambda _p: None, cancel=lambda: False) -> list:
    """Byte-identical files: size first, then hash. Empty files are ignored."""
    by_size = defaultdict(list)
    for files in index.files.values():
        for f in files:
            try:
                size = f.stat().st_size
            except OSError as exc:
                index.errors.append(f"{f}: {exc}")
                continue
            if size:
                by_size[size].append(f)
    todo = [f for group in by_size.values() if len(group) > 1 for f in group]
    by_hash = defaultdict(list)
    for n, f in enumerate(todo, 1):
        if cancel():
            raise Cancelled
        try:
            by_hash[index.digest(f)].append(f)
        except OSError as exc:
            index.errors.append(f"{f}: {exc}")
        progress(int(n * 100 / len(todo)))
    return [sorted(g) for g in by_hash.values() if len(g) > 1]


def norm_name(name: str) -> str:
    """'Model (1)', 'model - Kopya', 'Model_copy' -> 'model'."""
    s = name.casefold()
    s = re.sub(r"(\s*\(\d+\)|[\s_-]+(copy|kopya)(\s*\(\d+\))?)+$", "", s)
    return re.sub(r"[\s_.-]+", " ", s).strip()


def _nested(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def _rank(index: Index, d: Path):
    """Smaller = better to keep: earlier root, more files, clean name, short path."""
    root = next((i for i, r in enumerate(index.roots) if d == r or r in d.parents), len(index.roots))
    messy = norm_name(d.name) != re.sub(r"[\s_.-]+", " ", d.name.casefold()).strip()
    return (root, -sum(1 for _ in index.tree_files(d)), messy, len(str(d)), str(d))


def make_pair(index: Index, source: Path, target: Path, by_name=False) -> Pair:
    sizes = defaultdict(list)
    for t in index.tree_files(target):
        sizes[t.stat().st_size].append(t)
    total = identical = 0
    for f in index.tree_files(source):
        total += 1
        size = f.stat().st_size
        if size and any(index.digest(t) == index.digest(f) for t in sizes.get(size, ())):
            identical += 1
    return Pair(source, target, identical, total, by_name)


def pair_from_disk(source: Path, target: Path, hashes: dict, by_name=False) -> Pair:
    index = Index([source, target], hashes=hashes)
    _walk(index, source, lambda: False)
    _walk(index, target, lambda: False)
    return make_pair(index, source, target, by_name)


def find_pairs(index: Index, groups: list, cancel=lambda: False) -> list:
    roots = set(index.roots)
    found = set()                       # frozenset({dirA, dirB})
    for group in groups:
        dirs = sorted({f.parent for f in group})
        # keep the work linear for files repeated in hundreds of folders
        combos = ([(a, b) for i, a in enumerate(dirs) for b in dirs[i + 1:]]
                  if len(dirs) <= 20 else [(dirs[0], b) for b in dirs[1:]])
        for a, b in combos:
            while not _nested(a, b):
                found.add(frozenset((a, b)))
                # climb only while folder AND parent names match: two unrelated
                # download folders that both hold "set" are not merged as a whole
                if (a in roots or b in roots or norm_name(a.name) != norm_name(b.name)
                        or norm_name(a.parent.name) != norm_name(b.parent.name)):
                    break
                a, b = a.parent, b.parent

    named = set()
    by_name = defaultdict(list)
    for d in index.files:
        if d not in roots and next(index.tree_files(d), None) is not None:
            by_name[norm_name(d.name)].append(d)
    for key, dirs in by_name.items():
        if key and 1 < len(dirs) <= MAX_NAME_GROUP:
            for i, a in enumerate(sorted(dirs)):
                for b in sorted(dirs)[i + 1:]:
                    if not _nested(a, b) and frozenset((a, b)) not in found:
                        named.add(frozenset((a, b)))

    def covered(a: Path, b: Path, pool) -> bool:
        """A parent pair already compares these two at the same relative place."""
        x, y = a, b
        while x.parent != x and y.parent != y and norm_name(x.name) == norm_name(y.name):
            x, y = x.parent, y.parent
            if frozenset((x, y)) in pool:
                return True
        return False

    pairs = []
    every = found | named
    for key in every:
        if cancel():
            raise Cancelled
        a, b = sorted(key)
        if covered(a, b, every):
            continue
        target, source = sorted((a, b), key=lambda d: _rank(index, d))
        try:
            pair = make_pair(index, source, target, key in named)
        except OSError as exc:
            index.errors.append(f"{source}: {exc}")
            continue
        if pair.total:
            pairs.append(pair)
    pairs.sort(key=lambda p: (-p.ratio, -p.identical, str(p.source)))
    return pairs


# ---------------------------------------------------------------- near matches
def content_reason(a: Path, b: Path) -> str:
    """Bytes differ: is the real content still the same? Returns a reason key."""
    ext = a.suffix.lower()
    if ext != b.suffix.lower():
        return ""
    try:
        if ext in IMAGE_EXT:
            return "pixels" if _same_pixels(a, b) else ""
        if ext in ZIP_EXT:
            return "archive" if _zip_sig(a) == _zip_sig(b) else ""
        if ext == ".safetensors":
            x, y = _tensor_digest(a), _tensor_digest(b)
            return "tensors" if x and x == y else ""
        if ext in TEXT_EXT and max(a.stat().st_size, b.stat().st_size) < 5_000_000:
            return "text" if _text(a) == _text(b) else ""
    except Exception:   # noqa: BLE001 - broken file: treat as different
        return ""
    return ""


def _same_pixels(a: Path, b: Path) -> bool:
    from PIL import Image, ImageSequence
    with Image.open(a) as x, Image.open(b) as y:
        if x.size != y.size or getattr(x, "n_frames", 1) != getattr(y, "n_frames", 1):
            return False
        return all(f.convert("RGBA").tobytes() == g.convert("RGBA").tobytes()
                   for f, g in zip(ImageSequence.Iterator(x), ImageSequence.Iterator(y)))


def _zip_sig(p: Path):
    with zipfile.ZipFile(p) as z:
        return sorted((i.filename, i.CRC, i.file_size) for i in z.infolist() if not i.is_dir())


def _tensor_digest(p: Path) -> str:
    """Hash of tensor layout + data, ignoring the __metadata__ block."""
    import json
    with open(p, "rb") as fh:
        n = struct.unpack("<Q", fh.read(8))[0]
        if not 0 < n < 100_000_000:
            return ""
        header = json.loads(fh.read(n))
        header.pop("__metadata__", None)
        h = hashlib.blake2b(json.dumps(header, sort_keys=True).encode())
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _text(p: Path) -> list:
    raw = p.read_bytes().removeprefix(b"\xef\xbb\xbf")
    lines = [ln.rstrip() for ln in raw.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _similar(f: Path, rel: Path, candidates: list, target: Path) -> list:
    """Counterpart candidates in the target, best first."""
    ext = f.suffix.lower()
    stem = norm_name(f.stem)
    digits = re.findall(r"\d+", stem)
    scored = []
    for c in candidates:
        if str(c.relative_to(target)).casefold() == str(rel).casefold():
            score = 4.0
        elif c.name.casefold() == f.name.casefold():
            score = 3.0
        elif c.suffix.lower() == ext and norm_name(c.stem) == stem:
            score = 2.0
        elif c.suffix.lower() == ext and re.findall(r"\d+", norm_name(c.stem)) == digits:
            score = difflib.SequenceMatcher(None, stem, norm_name(c.stem)).ratio()
            if score < 0.8:
                continue
        else:
            continue
        scored.append((score, c))
    return [c for _s, c in sorted(scored, key=lambda t: (-t[0], str(t[1])))]


def build_plan(source: Path, target: Path, index: Index | None = None) -> list:
    """Read both folders fresh from disk and classify every source file."""
    if _nested(source.resolve(), target.resolve()):
        raise ValueError("source and target overlap")
    fresh = Index([source, target], hashes=index.hashes if index else {})
    _walk(fresh, source, lambda: False)
    _walk(fresh, target, lambda: False)
    targets = list(fresh.tree_files(target))
    by_size = defaultdict(list)
    for t in targets:
        by_size[t.stat().st_size].append(t)

    items = []
    for f in sorted(fresh.tree_files(source)):
        rel = f.relative_to(source)
        same = [t for t in by_size.get(f.stat().st_size, ()) if fresh.digest(t) == fresh.digest(f)
                and (f.stat().st_size or t.name == f.name)]
        if same:
            best = next((t for t in same if t.relative_to(target) == rel), same[0])
            items.append(Item(f, rel, IDENTICAL, best, "bytes", DELETE))
            continue
        near = _similar(f, rel, targets, target)
        if not near:
            items.append(Item(f, rel, UNIQUE, None, "", MOVE))
            continue
        for c in near[:5]:
            reason = content_reason(f, c)
            if reason:
                items.append(Item(f, rel, SAME_CONTENT, c, reason, KEEP))
                break
        else:
            items.append(Item(f, rel, CHANGED, near[0], "", KEEP))
    return items


# --------------------------------------------------------------------- apply
def free_name(dest: Path) -> Path:
    n, candidate = 2, dest
    while os.path.lexists(candidate):
        candidate = dest.with_name(f"{dest.stem} ({n}){dest.suffix}")
        n += 1
    return candidate


def trash(path: Path) -> None:
    from send2trash import send2trash
    send2trash(str(path))


def apply_plan(source: Path, target: Path, items: list, roots=(), remove=trash,
               progress=lambda _p: None, cancel=lambda: False) -> dict:
    """Identical deletes run first, while their twins are still in place."""
    result = {"deleted": 0, "moved": 0, "replaced": 0, "kept": [], "errors": [], "dirs": 0}
    ordered = sorted(items, key=lambda i: not (i.state == IDENTICAL and i.action == DELETE))
    for n, item in enumerate(ordered, 1):
        if cancel():
            result["errors"].append("cancelled")
            break
        try:
            if item.action == DELETE:
                if item.state == IDENTICAL and (
                        os.path.samefile(item.path, item.match)
                        or not filecmp.cmp(item.path, item.match, shallow=False)):
                    raise OSError("file changed since the comparison, not deleted")
                remove(item.path)
                result["deleted"] += 1
            elif item.action == MOVE:
                dest = target / item.rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(item.path), str(free_name(dest)))
                result["moved"] += 1
            elif item.action == REPLACE and item.match:
                if not item.path.is_file():
                    raise OSError("source file is gone")
                if item.match.exists():
                    remove(item.match)
                shutil.move(str(item.path), str(free_name(item.match.parent / item.path.name)))
                result["replaced"] += 1
            else:
                result["kept"].append(item.path)
        except Exception as exc:  # noqa: BLE001 - reported per file
            result["errors"].append(f"{item.path}: {exc}")
        progress(int(n * 100 / len(ordered)))
    keep = {Path(r).resolve() for r in roots}
    result["dirs"] = remove_empty(source, keep)
    return result


def remove_empty(top: Path, keep=frozenset()) -> int:
    """Delete folders holding nothing but OS junk. Roots themselves stay."""
    if not top.is_dir() or _is_link(str(top)):
        return 0
    count = 0
    for child in list(top.iterdir()):
        if child.is_dir() and not _is_link(str(child)):
            count += remove_empty(child, keep)
    left = list(top.iterdir())
    if top.resolve() not in keep and all(c.is_file() and c.name.lower() in JUNK for c in left):
        try:
            for c in left:
                c.unlink()
            top.rmdir()
            count += 1
        except OSError:
            pass
    return count
