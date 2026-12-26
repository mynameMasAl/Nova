"""CLI ringan untuk skill `cari-dokumen` Nova (delegasi ke modul `docs_tool`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DESKTOP_DIR = ROOT / "desktop"
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))

from nova_desktop.tools.docs_tool import DEFAULT_DOC_DB, index_folder, open_doc_db, search_docs  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Skill pencarian dokumen hemat token Nova")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_idx = sub.add_parser("index", help="Indeks folder secara inkremental (SHA-256)")
    p_idx.add_argument("folder")
    p_idx.add_argument("--db", default=str(DEFAULT_DOC_DB))
    p_src = sub.add_parser("search", help="Cari kutipan BM25 (0 token LLM)")
    p_src.add_argument("query")
    p_src.add_argument("--db", default=str(DEFAULT_DOC_DB))
    p_src.add_argument("--file", action="append", default=[])
    p_src.add_argument("-k", type=int, default=5)
    args = ap.parse_args()

    if args.cmd == "index":
        stats = index_folder(Path(args.folder), db_path=Path(args.db))
        print(stats)
        return 0

    db = open_doc_db(Path(args.db))
    try:
        hits = search_docs(db, args.query, files=args.file, k=args.k)
    finally:
        db.close()
    for h in hits:
        print(f"[{h['name']}#{h['chunk']}] {h['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
