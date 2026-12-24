"""Build the TT avatars from a local TTBT checkout that holds assets/player-photos.

Needs opencv-python-headless 4.x (version 5 has no face cascade).
Usage: python scripts/build_tt_player_photos.py <photo root> <elite official.json>
Matches the TT Elite roster to the catalogue by exact full name, unique on both sides.
Writes face crops to web/assets/player-photos/tt and prints the keys for app.js.
"""
import base64
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]/"web/assets/player-photos/tt"
SIZE = 144
# So common that an equal name says nothing about being the same person.
SKIP = {"jakub-nowak"}


def key(name):
    text = unicodedata.normalize("NFKD",name.replace("ł","l").replace("Ł","L"))
    return "-".join(sorted(re.findall("[a-z]+",text.encode("ascii","ignore").decode().lower())))


def catalogue(root):
    names,images = {},{}
    for path in root.glob("docs/*player-photos/*provenance.json"):
        for p in json.loads(path.read_text(encoding="utf-8"))["players"]:
            names[p["source_id"]] = p["name"]
    for path in root.glob("assets/player-photos/*/*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = [*(data.get("photos") or {}).items(),*((p["source_id"],p) for p in data.get("players") or [])]
        for source,p in rows:
            images[source] = p["base64"]
            if p.get("name"):
                names.setdefault(source,p["name"])
    return names,images


def matches(names,images,official):
    roster,people = collections.defaultdict(set),collections.defaultdict(set)
    for r in official.values():
        roster[key(r[2])].add(r[8])
        roster[key(r[3])].add(r[9])
    for source,name in names.items():
        people[key(name)].add(source)
    return {k:next(iter(people[k])) for k,ids in sorted(roster.items())
            if len(ids)==1 and len(people.get(k,()))==1 and next(iter(people[k])) in images and k not in SKIP}


def crop(raw):
    import cv2
    import numpy as np
    image = cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    h,w = image.shape[:2]
    finder = cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
    faces = [f for f in finder.detectMultiScale(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),1.05,5,minSize=(h//9,h//9))
             if f[1]+f[3]/2<.6*h and .38*w<f[0]+f[2]/2<.62*w]
    if faces:
        x,y,fw,fh = max(faces,key=lambda f:f[2])
        side,cx,cy = min(2.1*fw,h,w),x+fw/2,y+fh*.55
    else:
        side,cx,cy = .62*min(h,w),w/2,.36*h
    left,top = int(max(0,min(cx-side/2,w-side))),int(max(0,min(cy-side/2,h-side)))
    side = int(side)
    return cv2.resize(image[top:top+side,left:left+side],(SIZE,SIZE),interpolation=cv2.INTER_AREA)


def main():
    import cv2
    root,official = Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    names,images = catalogue(root)
    found = matches(names,images,official)
    OUT.mkdir(parents=True,exist_ok=True)
    for old in OUT.glob("*.webp"):
        old.unlink()
    for k,source in found.items():
        cv2.imwrite(str(OUT/f"{k}.webp"),crop(base64.b64decode(images[source])),[cv2.IMWRITE_WEBP_QUALITY,84])
    print(" ".join(found))


if __name__=="__main__":
    main()
