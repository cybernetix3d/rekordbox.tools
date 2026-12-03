"""One page style for every HTML report."""
from html import escape as esc

CSS = ("body{font:14px system-ui;margin:2em;color:#222}h1{font-size:1.4em}table{border-collapse:collapse}"
       "td,th{padding:.2em 1em .2em 0;text-align:left;vertical-align:top}small{font-weight:400;color:#666}img{max-width:100%}")


def page(path, title, body, css=""):
    """Write a standalone HTML page to path."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"<!doctype html><meta charset=utf-8><title>{esc(title)}</title><style>{CSS}{css}</style>"
                f"<h1>{esc(title)}</h1>{body}")
