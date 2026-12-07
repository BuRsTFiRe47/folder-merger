"""Save / restore the working session. / Oturumu kaydet, geri yükle."""
from __future__ import annotations

from pathlib import Path

from . import config, core


def pair_key(pair) -> str:
    return f"{pair.source}|{pair.target}"


def stamp(path: Path) -> list:
    try:
        st = path.stat()
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return []


def remember(items) -> dict:
    """The user's choice per file, with enough detail to tell if it is stale."""
    return {str(i.rel): [i.state, i.action, str(i.match or ""), stamp(i.path),
                         stamp(i.match) if i.match else []] for i in items}


def restore(items, saved: dict, allowed: dict) -> None:
    """Re-apply a choice only if neither file changed since it was made."""
    for i in items:
        old = saved.get(str(i.rel))
        if (old and old[0] == i.state and old[1] in allowed[i.state] and old[2] == str(i.match or "")
                and old[3] == stamp(i.path) and old[4] == (stamp(i.match) if i.match else [])):
            i.action = old[1]


def pairs_to_json(pairs) -> list:
    return [[str(p.source), str(p.target), p.identical, p.total, p.by_name] for p in pairs]


def pairs_from_json(rows) -> list:
    out = []
    for row in rows:
        try:
            pair = core.Pair(Path(row[0]), Path(row[1]), int(row[2]), int(row[3]), bool(row[4]))
        except (IndexError, TypeError, ValueError):
            continue
        if pair.source.is_dir() and pair.target.is_dir():
            out.append(pair)
    return out


def load_hashes() -> dict:
    out = {}
    for name, row in config.read_json("hashes.json").items():
        if isinstance(row, list) and len(row) == 3:
            out[Path(name)] = tuple(row)
    return out


def save_hashes(hashes: dict) -> None:
    config.write_json("hashes.json", {str(k): list(v) for k, v in hashes.items()})
