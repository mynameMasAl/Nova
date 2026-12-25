"""Ringkas teks UTF-8 dari file atau stdin menjadi Markdown secara lokal."""
import argparse
import re
import sys
from pathlib import Path

from sumy.nlp.stemmers import null_stemmer
from sumy.parsers.plaintext import PlaintextParser
from sumy.summarizers.luhn import LuhnSummarizer


class ChatTokenizer:
    """Keep each chat line separate and preserve clock notation such as 09.30."""

    def to_sentences(self, paragraph):
        return tuple(part.strip() for part in
                     re.split(r"\n+|(?<=[.!?])\s+", paragraph) if part.strip())

    def to_words(self, sentence):
        return tuple(re.findall(r"[^\W_]+(?:[.:/-]\d+)*", sentence.lower(), re.UNICODE))


def summarize(message, limit=3):
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    if not lines:
        return ""
    # Separate chat turns with paragraphs so the parser preserves speaker boundaries.
    document = PlaintextParser.from_string("\n\n".join(lines), ChatTokenizer()).document
    summarizer = LuhnSummarizer(null_stemmer)
    summarizer.stop_words = frozenset("dan yang untuk di ke dari ini itu saya kita dengan atau".split())
    selected = {str(s) for s in summarizer(document, limit)}
    sentences = [str(s) for s in document.sentences]
    # A short correction can otherwise lose to an older, longer announcement.
    revisions = [s for s in sentences if re.search(r"\b(ralat|direvisi|dimajukan|diundur|dibatalkan)\b", s, re.I)]
    if revisions:
        latest = revisions[-1]
        ordered = [s for s in sentences if s in selected and s != latest][:limit-1]
        selected = set(ordered + [latest])
    output = []
    for sentence in sentences:
        if sentence in selected:
            output.append("- " + sentence)
            selected.remove(sentence)
    return "\n".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--kalimat", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    message = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.read()
    print(summarize(message, args.kalimat))
