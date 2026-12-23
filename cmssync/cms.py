# SPDX-License-Identifier: GPL-3.0-or-later
"""Talking to the GUC CMS: logging in, listing courses, and reading a course page.

From the student's point of view: this is the part that "opens the CMS for you"
with your username and password and reads what files each course has posted.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, asdict
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .errors import Said

DEFAULT_BASE = "https://cms.guc.edu.eg"
HOME_PATH = "/apps/student/HomePageStn.aspx"
COURSE_PATH = "/apps/student/CourseViewStn.aspx"
COURSE_LINK_RE = re.compile(r"CourseViewStn\.aspx\?id=(\d+)&sid=(\d+)$", re.I)
CODE_RE = re.compile(r"\|\s*([A-Z]{2,5}\s?\d{3,4})\s*\|")
UPLOAD_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2})")


class LoginError(Said):
    pass


@dataclass
class Course:
    cms_id: str
    season_id: str
    code: str
    name: str = ""

    @property
    def key(self) -> str:
        return f"{self.cms_id}-{self.season_id}"


@dataclass
class Item:
    content_id: str
    course_key: str
    title: str          # e.g. "Sheet 9 (Solution)"
    category: str       # e.g. "Tutorial notes"
    description: str    # e.g. "Valves"
    week: str           # e.g. "Week 10: Valves"
    url: str            # absolute download link
    ext: str            # ".pdf"
    upload_ts: str      # "2026-11-23T09_29_08" (changes when re-uploaded)
    seen: bool          # has the student opened it on the CMS
    cms_filename: str   # the CMS's own suggested file name

    def to_dict(self):
        return asdict(self)


# ---------------------------------------------------------------- parsing

def parse_courses(html: str, base: str = DEFAULT_BASE) -> list[Course]:
    """Read the course list in the CMS sidebar."""
    soup = BeautifulSoup(html, "html.parser")
    out: dict[str, Course] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        m = COURSE_LINK_RE.search(href)
        if not m:
            continue
        text = a.get_text(" ", strip=True)
        cm = CODE_RE.search(text)
        code = cm.group(1).replace(" ", "") if cm else f"COURSE{m.group(1)}"
        c = Course(cms_id=m.group(1), season_id=m.group(2), code=code)
        out.setdefault(c.key, c)
    return list(out.values())


def parse_course_name(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    sp = soup.find("span", id=re.compile(r"LabelCourseName$"))
    if not sp:
        return ""
    name = sp.get_text(" ", strip=True)
    name = re.sub(r"^\(\|[^|]*\|\)\s*", "", name)      # drop "(|CSEN407|)"
    name = re.sub(r"\s*\(\d+\)\s*$", "", name)         # drop "(61)"
    return name.strip()


def parse_student_name(html: str) -> str:
    """The name in the page's "Hello, ..." line. The CMS usually shows only the login there (GUC\\first.last): then none."""
    sp = BeautifulSoup(html, "html.parser").find("span", id=re.compile(r"person_lbl_login$"))
    text = " ".join(sp.get_text(" ", strip=True).split()) if sp else ""
    return text if " " in text and not re.search(r"[\\@\d]", text) else ""


def parse_items(html: str, course_key: str, base: str = DEFAULT_BASE) -> list[Item]:
    """Read every downloadable file on a course page."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    seen_ids = set()
    for head in soup.find_all("div", id=re.compile(r"^content\d+$")):
        cid = head["id"][len("content"):]
        if cid in seen_ids:
            continue
        body = head.find_parent("div", class_="card-body")
        if body is None:
            continue
        a = body.find("a", class_="contentbtn", href=True)
        if a is None:
            continue
        seen_ids.add(cid)

        strong = head.find("strong")
        raw_title = strong.get_text(" ", strip=True) if strong else head.get_text(" ", strip=True)
        title = re.sub(r"^\d+\s*-\s*", "", raw_title).strip()
        rest = head.get_text(" ", strip=True)[len(raw_title):].strip()
        cat_m = re.search(r"\(([^()]*)\)\s*$", rest)
        category = cat_m.group(1).strip() if cat_m else ""

        desc_div = head.find_next_sibling("div")
        description = desc_div.get_text(" ", strip=True) if desc_div else ""

        week = ""
        wk = head.find_parent("div", class_="weeksdata")
        if wk is not None:
            for p in wk.find_all("p"):
                t = p.get_text(" ", strip=True)
                if t.lower().startswith("week"):
                    week = t
                    break
            if not week:
                h = wk.find("h2")
                week = h.get_text(" ", strip=True) if h else ""

        url = urljoin(base + "/", a["href"].strip())
        path = urlparse(url).path
        ext = ""
        m = re.search(r"(\.[A-Za-z0-9]{1,6})$", path)
        if m:
            ext = m.group(1).lower()
        ts = UPLOAD_TS_RE.search(path)
        items.append(Item(
            content_id=cid,
            course_key=course_key,
            title=title,
            category=category,
            description=description,
            week=week,
            url=url,
            ext=ext,
            upload_ts=ts.group(1) if ts else path,
            seen=(a.get("data-seen", "").lower() == "yes"),
            cms_filename=a.get("download") or "",
        ))
    return items


# ---------------------------------------------------------------- client

class CMSClient:
    """A logged-in session with the CMS (Windows/NTLM login, the browser pop-up box)."""

    def __init__(self, username: str, password: str, base: str = DEFAULT_BASE,
                 delay: float = 0.7, auth_mode: str = "auto"):
        self.base = base.rstrip("/")
        self.delay = delay      # be gentle with the CMS between requests
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "CMS-Sync (student tool)"
        self.username, self.password = username, password
        self.student = ""           # your name, if the CMS's home page shows one
        self.auth_mode = auth_mode
        self._apply_auth(auth_mode if auth_mode != "auto" else "ntlm")

    def _apply_auth(self, mode: str):
        if mode == "ntlm":
            from requests_ntlm import HttpNtlmAuth
            self.s.auth = HttpNtlmAuth(self.username, self.password)
        else:
            self.s.auth = (self.username, self.password)
        self.active_auth = mode

    def _get(self, url: str, **kw) -> requests.Response:
        time.sleep(self.delay)
        r = self.s.get(url, timeout=60, **kw)
        if r.status_code == 401 and self.auth_mode == "auto" and self.active_auth == "ntlm":
            self._apply_auth("basic")          # some setups accept plain HTTP auth
            r = self.s.get(url, timeout=60, **kw)
        if r.status_code == 401:
            # say what the server asked for, so a failed login can be diagnosed without retrying
            offered = ", ".join(sorted({h.split()[0] for h in r.headers.get("WWW-Authenticate", "").split(",")
                                        if h.strip() and h.split()[0][0].isupper()})) or "nothing"
            print(f"[login] 401 from {urlparse(r.url).path}; tried {self.active_auth}; server offers {offered}")
            raise LoginError("The CMS rejected your username or password.")
        r.raise_for_status()
        return r

    def login(self) -> str:
        """Check the credentials work; returns the home page HTML."""
        return self._get(self.base + HOME_PATH).text

    def courses(self) -> list[Course]:
        html = self.login()
        self.student = parse_student_name(html)
        found = parse_courses(html, self.base)
        if not found:  # some pages only list courses on a course page
            all_html = self._get(self.base + "/apps/student/ViewAllCourseStn.aspx").text
            found = parse_courses(all_html, self.base)
        return found

    def course_page(self, course: Course) -> str:
        url = f"{self.base}{COURSE_PATH}?id={course.cms_id}&sid={course.season_id}"
        return self._get(url).text

    def head_size(self, url: str) -> int | None:
        try:
            time.sleep(self.delay / 2)
            r = self.s.head(url, timeout=30, allow_redirects=True)
            if r.ok and r.headers.get("Content-Length"):
                return int(r.headers["Content-Length"])
        except requests.RequestException:
            pass
        return None

    def download(self, url: str, dest_path: str) -> None:
        time.sleep(self.delay)
        r = self.s.get(url, stream=True, timeout=300)
        if r.status_code == 401 and self.auth_mode == "auto" and self.active_auth == "ntlm":
            r.close()                          # a download can be a client's first request: same fallback
            self._apply_auth("basic")
            r = self.s.get(url, stream=True, timeout=300)
        with r:
            if r.status_code == 401:
                raise LoginError("The CMS rejected your login while downloading.")
            r.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
