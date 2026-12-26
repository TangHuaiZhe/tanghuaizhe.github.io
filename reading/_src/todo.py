import json, re, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
def slugify(title):
    s = title.strip()
    s = re.sub(r"[《》（）()「」『』【】\[\]：:，,。.、；;！!？?“”\"'‘’｜|/\\\-–—~·]+", "-", s)
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "note"
manifest = json.load(open(ROOT/"_src/manifest.json"))
notes = ROOT/"_src/notes"
topic = sys.argv[1] if len(sys.argv) > 1 else None
allmode = "--all" in sys.argv
for t in manifest["topics"]:
    if topic and t["name"] != topic and not allmode:
        continue
    print(f"## {t['name']}")
    for title, pid in t["books"]:
        sl = slugify(title)
        done = (notes/f"{sl}.md").exists()
        print(("  OK  " if done else "  TODO"), sl, pid, title)
