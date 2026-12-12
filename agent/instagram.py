"""Публикация в Instagram через официальный Instagram Graph API (Content Publishing)."""
from __future__ import annotations

import time
from pathlib import Path

import requests

from .config import env
from .hosting import upload


class IG:
    def __init__(self):
        self.user = env("IG_USER_ID", required=True)
        self.token = env("IG_ACCESS_TOKEN", required=True)
        host = env("IG_GRAPH_HOST", "graph.facebook.com")
        self.base = f"https://{host}/{env('IG_GRAPH_VERSION', 'v23.0')}"

    def _req(self, method: str, path: str, **params) -> dict:
        params["access_token"] = self.token
        r = requests.request(method, f"{self.base}/{path}", params=params if method == "GET" else None,
                             data=params if method == "POST" else None, timeout=120)
        data = r.json()
        if "error" in data:
            e = data["error"]
            raise SystemExit(f"Instagram API: {e.get('message')} (code {e.get('code')}, subcode {e.get('error_subcode')})")
        return data

    def _container(self, **params) -> str:
        return self._req("POST", f"{self.user}/media", **params)["id"]

    def _wait(self, cid: str, timeout: int = 600):
        t0 = time.time()
        while time.time() - t0 < timeout:
            st = self._req("GET", cid, fields="status_code,status").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise SystemExit(f"Instagram не смог обработать файл (статус {st}). Проверьте формат/размер.")
            time.sleep(5)
        raise SystemExit("Instagram слишком долго обрабатывает видео — попробуйте позже.")

    def _publish(self, cid: str) -> str:
        mid = self._req("POST", f"{self.user}/media_publish", creation_id=cid)["id"]
        return self._req("GET", mid, fields="permalink").get("permalink", mid)

    def quota(self) -> str:
        d = self._req("GET", f"{self.user}/content_publishing_limit", fields="quota_usage,config")
        item = (d.get("data") or [{}])[0]
        return f"{item.get('quota_usage', '?')} из {item.get('config', {}).get('quota_total', '?')} публикаций за 24 ч"

    # --- публичные методы ---
    def post_carousel(self, images: list[Path], caption: str) -> str:
        if not 2 <= len(images) <= 10:
            raise SystemExit("В карусели должно быть от 2 до 10 изображений")
        children = []
        for img in images:
            url = upload(img)
            cid = self._container(image_url=url, is_carousel_item="true")
            self._wait(cid)
            children.append(cid)
        cid = self._container(media_type="CAROUSEL", children=",".join(children), caption=caption)
        self._wait(cid)
        return self._publish(cid)

    def post_image(self, image: Path, caption: str) -> str:
        cid = self._container(image_url=upload(image), caption=caption)
        self._wait(cid)
        return self._publish(cid)

    def post_reel(self, video: Path, caption: str, cover: Path | None = None, share_to_feed: bool = True) -> str:
        params = dict(media_type="REELS", video_url=upload(video), caption=caption,
                      share_to_feed="true" if share_to_feed else "false")
        if cover and cover.exists():
            params["cover_url"] = upload(cover)
        cid = self._container(**params)
        self._wait(cid, timeout=900)
        return self._publish(cid)
