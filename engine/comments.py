"""Intensity ratings in rekordbox's comment field, one per playlist: "Psytech": 3, "Psytrance": 1.

Intensity is relative to a playlist, so a track keeps a rating for each playlist it was rated in, keyed by the
playlist's name. The comment belongs to this tool: anything else in it (text that came in with the file tags) is
dropped when a rating is written. A rating already in the comment is never recalculated or overwritten."""
import re

ENTRY = re.compile(r'"((?:[^"\\]|\\.)*)"\s*:\s*([1-5])')


def parse(comment):
    """{playlist name: rating} from a comment; {} for none or foreign text."""
    unq = lambda s: re.sub(r"\\(.)", r"\1", s)
    return {unq(m.group(1)): int(m.group(2)) for m in ENTRY.finditer(comment or "")}


def _quote(name):
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def format(ratings):
    return ", ".join(f"{_quote(k)}: {v}" for k, v in ratings.items())


def merged(comment, name, rating):
    """The comment with `name` rated `rating`: existing ratings kept (in order), anything else dropped."""
    r = parse(comment)
    r[name] = rating
    return format(r)


def write(db_path, name, ratings):
    """Write {contentId: 1-5} for playlist `name` into the comments of the database at db_path, skipping tracks that
    already have a rating for it. One commit, rolled back on any error; then read back. Returns {written, kept}."""
    from pyrekordbox import MasterDatabase
    from pyrekordbox.masterdb.models import DjmdContent
    import rekordbox as L
    db = MasterDatabase(db_path, unlock=True)
    done, kept = {}, 0
    try:
        for cid, v in ratings.items():
            c = db.query(DjmdContent).filter_by(ID=str(cid)).one()
            if name in parse(c.Commnt):
                kept += 1
                continue
            c.Commnt = merged(c.Commnt, name, int(v))
            done[str(cid)] = int(v)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        L.close_db(db)
    db = MasterDatabase(db_path, unlock=True)
    try:
        bad = [cid for cid, v in done.items() if parse(db.query(DjmdContent).filter_by(ID=cid).one().Commnt).get(name) != v]
    finally:
        L.close_db(db)
    if bad:
        raise RuntimeError(f"read-back mismatch: {len(bad)} comment(s) don't hold the rating written")
    return {"written": len(done), "kept": kept}
