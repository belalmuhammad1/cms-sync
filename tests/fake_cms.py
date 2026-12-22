# SPDX-License-Identifier: GPL-3.0-or-later
"""A pretend GUC CMS for testing, built from the made-up course page next to it."""
import base64
import hashlib
import os
import re
import sys
from pathlib import Path

from fastapi import FastAPI, Request, Response
import uvicorn

HERE = Path(__file__).parent
REAL = (HERE / "sample_course_page.htm").read_text(encoding="utf-8", errors="ignore")
BASE = f"http://127.0.0.1:{os.environ.get('FAKE_CMS_PORT', '9100')}"
USER, PASS = "student.test", "secret"
STATE = {"bump": {},        # url path -> new timestamp (simulates a re-upload)
         "seasons": ["70"],  # the semesters whose courses the home page lists
         "log": []}         # course pages and files that were asked for

app = FastAPI()


def content_for(path: str) -> bytes:
    h = hashlib.sha256(path.encode()).digest()
    return (b"%PDF-fake " + h) * (50 + h[0])


def authed(req: Request) -> bool:
    a = req.headers.get("authorization", "")
    if not a.startswith("Basic "):
        return False
    return base64.b64decode(a[6:]).decode() == f"{USER}:{PASS}"


def deny():
    return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="cms"'})


# made-up names for the other courses (61 keeps that page's "Compiler Optimization and Program Analysis")
NAMES = {"202": ("ENGR501", "Power Engines"), "203": ("ASTR503", "Stellar Evolution"),
         "405": ("ARTS502", "Colour Theory"), "201": ("STAT502", "Statistics V"),
         "508": ("FILM504", "Digital Images and Vision")}


def page_for(cid: str) -> str:
    html = REAL.replace("https://cms.guc.edu.eg", BASE)
    if cid in NAMES:
        code, name = NAMES[cid]
        html = re.sub(r'(LabelCourseName">)[^<]*', rf"\g<1>(|{code}|) {name} ({cid})", html)
    if cid != "61":
        # a smaller made-up page for other courses
        items = {
            "202": [("Sheet 8 - Gears and Couplings", "Exercise"), ("Sheet 8 Solution", "Tutorial notes"),
                    ("Lab 7", "Lab"), ("Detailed Discussion of Sheet 8 - Problem 3", "Other")],
            "203": [("Lecture 1", "Lecture slides"), ("Lecture 2 - Orbits", "Lecture slides")],
            "201": [("Lecture 15", "Lecture slides"), ("In-Class Assignment 2", ""), ("Sheet 7 (Solution)", "Tutorial notes")],
        }.get(cid, [("Lecture 1", "Lecture slides")])
        cards = "".join(
            f'''<div class="card-body"><div id="content{cid}{i}"><strong>{i+1} - {t}</strong> ({c})</div><div>desc</div>
            <div><div><a class="btn btn-primary contentbtn" data-contentid="{cid}{i}" data-seen="no" download="{t}.pdf"
            href="{BASE}/Uploads/70/{cid}/1/GUC_{cid}_{i}_2026-11-0{i+1}T10_00_00.pdf">Download Content</a></div></div></div>'''
            for i, (t, c) in enumerate(items))
        body_start = html.index('<div class="card mb-5 weeksdata"')
        html = html[:body_start] + f'<div class="card mb-5 weeksdata"><p>Week 3: test</p>{cards}</div></body></html>'
    for old, new in STATE["bump"].items():
        html = html.replace(old, new)
    return html


@app.get("/apps/student/HomePageStn.aspx")
def home(req: Request):
    if not authed(req):
        return deny()
    html = page_for("61")
    if "70" not in STATE["seasons"]:
        html = html.replace("sid=70", "old=70")
    if "71" in STATE["seasons"]:        # next semester: two courses
        html += "".join(f'<a href="{BASE}/apps/student/CourseViewStn.aspx?id={i}&amp;sid=71">(|{c}|) Next</a>'
                        for i, c in (("202", "ENGR601"), ("203", "ASTR603")))
    return Response(html, media_type="text/html")


@app.get("/apps/student/CourseViewStn.aspx")
def course(req: Request, id: str, sid: str):
    if not authed(req):
        return deny()
    STATE["log"].append(f"{id}-{sid}")
    html = page_for(id)
    if sid != "70":                     # other content ids and links than last year's
        html = html.replace(f'content{id}', f'content{sid}{id}').replace(f'data-contentid="{id}', f'data-contentid="{sid}{id}').replace("/Uploads/70/", f"/Uploads/{sid}/")
    return Response(html, media_type="text/html")


@app.api_route("/Uploads/{rest:path}", methods=["GET", "HEAD"])
def upload(rest: str, req: Request):
    if not authed(req):
        return deny()
    data = content_for("/Uploads/" + rest)
    if req.method == "GET":
        STATE["log"].append(rest)
    return Response(data if req.method == "GET" else b"", headers={"Content-Length": str(len(data))},
                    media_type="application/octet-stream")


@app.post("/_bump")
async def bump(req: Request):
    b = await req.json()
    STATE["bump"][b["old"]] = b["new"]
    return {"ok": True}


@app.post("/_seasons/{which}")
def seasons(which: str):
    STATE["seasons"] = which.split(",")
    return {"ok": True}


@app.get("/_log")
def log():
    """What was asked for since the last time."""
    out, STATE["log"] = STATE["log"], []
    return out


@app.post("/_reset")
def reset():
    """Forget simulated re-uploads, so e2e.py can be rerun without restarting this server."""
    STATE["bump"].clear()
    STATE["seasons"] = ["70"]
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else int(BASE.rpartition(":")[2]), log_level="warning")
