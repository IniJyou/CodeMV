"""Build the 24 fps caption timeline from a local Markdown table or neutral shapes.

    python cues.py --placeholder
    python cues.py path/to/歌词.md [output.json]

Times are in seconds. Each interval includes the start and excludes the end.
This layout is specific to the reference edit. The input text stays local.
"""
import argparse
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
SECTION_COUNTS = (6, 17, 18, 15, 7)
SECTIONS = tuple(n for n, count in enumerate(SECTION_COUNTS, 1) for _ in range(count))
# (start, end, expected length, (offset of next phrase, time), ...)
# Offsets are zero-based Unicode code point indices, including punctuation and spaces.
TIMES = (
    # Section 1
    (2.55, 4.32, 11, (5, 3.54)),
    (4.46, 6.28, 10, (5, 5.41)),
    (6.36, 9.70, 19, (8, 7.82), (13, 8.65)),
    (9.74, 12.09, 16, (3, 10.26), (7, 10.83)),
    (12.11, 14.08, 11, (3, 12.88)),
    (14.27, 17.72, 17, (7, 15.67), (12, 16.66)),
    # Section 2
    (33.24, 35.03, 11, (5, 34.25)),
    (35.08, 36.99, 11, (5, 36.09)),
    (37.02, 40.55, 19, (9, 38.52), (13, 39.58)),
    (40.63, 42.78, 13, (3, 40.98), (5, 41.40)),
    (42.83, 44.89, 11, (3, 43.48), (8, 44.12)),
    (46.46, 47.75, 6),
    (47.91, 55.93, 12, (2, 49.84), (4, 53.35), (6, 54.13), (8, 54.86)),
    (55.98, 57.84, 11, (5, 56.69)),
    (57.94, 59.04, 7),
    (59.04, 63.11, 10, (3, 59.68), (5, 61.68)),
    (63.14, 64.66, 8),
    (64.66, 65.64, 8),
    (65.64, 67.00, 7),
    (67.00, 70.96, 22, (3, 67.64), (5, 67.98), (8, 68.46), (12, 69.08), (15, 69.86)),
    (70.96, 74.55, 20, (7, 72.13), (15, 73.16)),
    (74.70, 76.00, 5),
    (76.18, 77.67, 7),
    # Section 3
    (92.76, 94.57, 12, (5, 93.76)),
    (94.64, 96.49, 12, (3, 95.23)),
    (96.53, 97.94, 9, (3, 96.98)),
    (97.94, 100.36, 15, (5, 98.74), (7, 99.14)),
    (100.36, 102.29, 11, (2, 100.98)),
    (102.34, 104.42, 12, (7, 103.43)),
    (105.91, 107.29, 7),
    (107.38, 115.53, 12, (3, 109.89), (6, 113.16), (8, 114.15)),
    (115.53, 117.27, 12, (8, 116.56)),
    (117.31, 120.90, 10, (6, 118.24), (8, 119.00)),
    (121.47, 124.51, 10, (3, 122.30), (7, 123.28)),
    (124.57, 125.99, 7),
    (125.99, 128.34, 15, (3, 126.22), (8, 127.08)),
    (128.42, 131.36, 17, (2, 128.98), (5, 129.44), (9, 130.04)),
    (131.36, 132.39, 6),
    (132.39, 136.07, 20, (9, 133.77), (15, 134.60)),
    (136.20, 137.49, 7),
    (137.65, 139.16, 7),
    # Section 4
    (154.19, 155.99, 11, (5, 155.17)),
    (156.11, 157.96, 12, (8, 157.16)),
    (158.04, 159.87, 10, (4, 158.79)),
    (159.94, 162.03, 11, (4, 160.52), (8, 161.20)),
    (165.01, 166.64, 8),
    (168.84, 170.70, 8),
    (172.70, 174.53, 8),
    (176.51, 178.29, 8),
    (189.91, 192.39, 16, (9, 191.36)),
    (192.39, 193.75, 7),
    (193.75, 196.63, 15, (3, 194.37), (5, 194.71), (8, 195.20), (12, 195.81)),
    (196.63, 197.68, 8),
    (197.68, 201.34, 19, (6, 198.91), (14, 199.89)),
    (201.47, 202.79, 7),
    (202.94, 204.55, 7),
    # Section 5
    (221.35, 223.28, 10, (4, 222.02)),
    (223.32, 225.19, 11, (3, 223.79), (8, 224.50)),
    (225.24, 226.85, 9, (4, 225.88)),
    (226.87, 229.66, 18, (8, 227.91), (12, 228.27)),
    (230.43, 235.34, 17, (4, 231.50), (10, 233.45), (12, 234.02)),
    (236.13, 237.74, 5),
    (239.98, 243.29, 11, (5, 241.34), (8, 242.31)),
)

# Preserve the four gaps in the layout when previewing without a text source.
GAPS = {6: (6,), 50: (8,), 61: (3, 9)}
SPACE = "\u3000"


def lines(path):
    """Read the first column under each numbered heading, ignoring table padding."""
    section = 0
    for row in Path(path).read_text(encoding="utf-8-sig").splitlines():
        label = re.match(r"^\s*(?:[-*+]\s+)?###\s*段落\s+(\d+)\b", row)
        if label:
            section = int(label.group(1))
        elif row.lstrip().startswith("|"):
            text = row.split("|", 2)[1].strip(" \t")
            if text and text != "日文" and not re.fullmatch(r":?-+:?", text):
                yield section, text


def placeholders():
    """Give each phrase a distinct shape, keeping the original space allocation."""
    for i, (section, spec) in enumerate(zip(SECTIONS, TIMES, strict=True), 1):
        _, _, length, *anchors = spec
        cuts = [0, *(offset for offset, _ in anchors), length]
        shapes = "●◆■"
        row = list("".join(shapes[k % len(shapes)] * (end - start)
                           for k, (start, end) in enumerate(zip(cuts, cuts[1:]))))
        for gap in GAPS.get(i, ()):
            row[gap] = SPACE
        yield section, "".join(row)


def build(source=None, *, placeholder=False):
    """Return JSON-ready cues. Never read a sidecar file in placeholder mode."""
    if placeholder == (source is not None):
        raise ValueError("Choose one Markdown file or --placeholder.")
    rows = list(placeholders() if placeholder else lines(source))
    if tuple(s for s, _ in rows) != SECTIONS:
        raise ValueError(f"Expected sections 1 to 5 in order with row counts {SECTION_COUNTS}.")
    cues = []
    last_end = 0
    for i, ((section, text), spec) in enumerate(zip(rows, TIMES, strict=True), 1):
        start, end, length, *anchors = spec
        if len(text) != length:
            raise ValueError(f"Cue {i} expected {length} characters, got {len(text)}. "
                             "Check punctuation and full-width spaces.")
        if not last_end <= start < end <= 5908 / 24:
            raise ValueError(f"Invalid interval for cue {i}.")
        last_end = end
        bounds = [(0, start), *anchors, (length, end)]
        parts = []
        for (a, t), (b, next_t) in zip(bounds, bounds[1:]):
            if not a < b or not t < next_t or not text[a:b].strip():
                raise ValueError(f"Invalid phrase boundary or empty phrase in cue {i}.")
            parts.append(dict(start=t, text=text[a:b]))
        cues.append(dict(id=i, section=section, start=start, end=end, text=text, parts=parts))
    return cues


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, nargs="?", help="Markdown file with five numbered sections")
    parser.add_argument("output", type=Path, nargs="?", help="Optional JSON destination")
    parser.add_argument("-o", "--output", dest="destination", type=Path, help="Default is cues.json next to cues.py")
    parser.add_argument("--placeholder", action="store_true", help="Preview the layout with symbols only")
    args = parser.parse_args(argv)

    source = args.source
    if args.placeholder:
        if args.output or (source and args.destination):
            parser.error("--placeholder takes only a JSON destination.")
        destination = args.destination or source
        source = None
    else:
        if args.output and args.destination:
            parser.error("Specify the JSON destination only once.")
        source = source or HERE.parents[1] / "歌词.md"
        destination = args.destination or args.output
    destination = destination or HERE / "cues.json"
    if destination.suffix.lower() != ".json" or (source and source.resolve() == destination.resolve()):
        parser.error("Choose a separate .json output path.")

    try:
        cues = build(source, placeholder=args.placeholder)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(cues, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{len(cues)} lines, {sum(len(c['parts']) for c in cues)} phrases, "
          f"{sum(len(c['text']) for c in cues)} characters")


if __name__ == "__main__":
    main()
