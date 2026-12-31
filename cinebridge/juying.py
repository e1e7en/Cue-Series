"""Opt-in Juying read API and per-file 115 shares for Cue-Series."""
import hashlib
import re
from urllib.parse import parse_qs, urlsplit

import httpx

from .connectors import _extract_resolution, normalize

BASE = "https://www.jying.top"


def parse_share(row):
    try:
        url = urlsplit(str(row.get("share_link") or "").strip())
        if url.scheme != "https" or url.netloc.lower() not in {
            "115.com", "www.115.com", "115cdn.com", "www.115cdn.com", "115vod.com"
        }:
            return None
        match = re.fullmatch(r"/s/([a-zA-Z0-9]{4,64})/?", url.path)
        code = str(row.get("extraction_code") or parse_qs(url.query).get("password", [""])[0]).strip()
        if match and re.fullmatch(r"[a-zA-Z0-9]{4}", code):
            return match[1], code
    except ValueError:
        pass
    return None


class JuyingSource:
    def __init__(self, config, drive_factory):
        self.http = httpx.Client(timeout=8, follow_redirects=False, headers={"X-API-Key": config["token"]})
        self.drive_factory = drive_factory

    def read(self, path, keys, **params):
        try:
            r = self.http.get(BASE + "/api/read/v1/" + path, params={"page": 1, "page_size": 50, **params})
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError):
            raise ValueError("聚影请求失败，请检查个人 API Key、调用额度和网络") from None
        if isinstance(data, dict) and data.get("status") not in ("error", "failed"):
            for key in keys:
                if isinstance(data.get(key), list):
                    return [row for row in data[key][:50] if isinstance(row, dict)]
        raise ValueError("聚影未返回有效列表，请检查 API 权限")

    def search(self, query):
        movies = self.read("movies/", ("results", "movies"), q=query)
        if not movies or query == "__cinebridge_connection_test__":
            return []
        drive = self.drive_factory()
        try:
            return self.files(query, movies, drive)
        finally:
            drive.close()

    def files(self, query, movies, drive):
        items, seen = [], set()
        failed = False
        movies.sort(key=lambda m: normalize(str(m.get("title") or m.get("name"))) != normalize(query))
        for movie in movies[:3]:
            mid = str(movie.get("id"))
            title = str(movie.get("title") or movie.get("name") or "")[:150]
            if not title or not re.fullmatch("[0-9]{1,16}", mid):
                continue
            year = str(movie.get("release_year") or movie.get("year") or "")
            try:
                rows = self.read(f"movie/{mid}/resources/", ("resources", "results"))
            except ValueError:
                failed = True
                break
            for row in rows:
                share = parse_share(row)
                if len(seen) >= 4:
                    break
                if not share or share in seen:
                    continue
                seen.add(share)
                try:
                    files = drive.share_files(*share)
                except Exception:
                    failed = True
                    continue
                for fid, path, size in files:
                    h = hashlib.sha256(f"115:{share[0]}:{fid}".encode()).hexdigest()
                    items.append({
                        "title": title, "name": path, "year": int(year) if re.fullmatch(r"20[0-9]{2}|19[0-9]{2}", year) else None,
                        "size": size, "resolution": _extract_resolution({"name": path}),
                        "format": "115share", "ref": h, "info_hash": h,
                        "_share": [*share, fid],
                    })
                    if len(items) >= 500:
                        return items
                if len(seen) >= 4:
                    break
            if len(seen) >= 4:
                break
        if failed and not items:
            raise ValueError("聚影或 115 分享读取失败，请检查授权和分享有效期")
        return items
