import asyncio
from typing import Any
from urllib.parse import urlsplit

import httpx2
from bs4 import BeautifulSoup
from sqlalchemy import select

from core.config import logger, stg
from core.db.db import async_session
from core.db.models import RSSFeed
from parser.apinews.hackernews import fetch_top_news_with_content
from parser.feeds import (
    REDDIT_SOURCES,
    RSS_SOURCES,
    TELEGRAM_SOURCES,
)
from utils.rss import parse_rss


async def collect_news() -> list[dict[str, Any]]:
    """Run all configured parsers and normalize their output keys."""
    async with async_session() as session:
        custom_sources = list(
            (await session.scalars(
                select(RSSFeed).where(RSSFeed.enabled.is_(True))
            )).all()
        )
    async with httpx2.AsyncClient(
        follow_redirects=True,
        trust_env=False,
        timeout=stg.TIMEOUT_FETCH,
    ) as client:
        rss_sources = [
            source
            for source in RSS_SOURCES
            if not (
                stg.EXCLUDE_HABR
                and source["name"].casefold().startswith("habr")
            )
        ]
        rss_sources.extend(
            {"name": item.name, "url": item.url}
            for item in custom_sources
            if not (
                stg.EXCLUDE_HABR
                and (
                    "habr" in item.name.casefold()
                    or "habr.com" in urlsplit(item.url).hostname.casefold()
                )
            )
        )
        rss_tasks = [
            parse_rss(
                feed_url=source["url"],
                source=source["name"],
                client=client,
            )
            for source in rss_sources
        ]
        reddit_task = _parse_all_reddit(client)
        telegram_tasks = [
            _parse_telegram(client, source)
            for source in TELEGRAM_SOURCES
        ]
        github_task = _parse_github_trending(client)
        (
            rss_results,
            reddit_result,
            telegram_results,
            github_result,
            hacker_news_result,
        ) = await asyncio.gather(
            asyncio.gather(*rss_tasks, return_exceptions=True),
            reddit_task,
            asyncio.gather(*telegram_tasks, return_exceptions=True),
            github_task,
            fetch_top_news_with_content(
                limit=stg.LIMIT_RSS_NEWS,
                client=client,
            ),
            return_exceptions=True,
        )

    news: list[dict[str, Any]] = []
    for result in rss_results:
        if isinstance(result, Exception):
            logger.error("RSS parser failed: %s", result)
        else:
            news.extend(result)

    for result in telegram_results:
        if isinstance(result, Exception):
            logger.warning("Telegram parser failed: %s", result)
        else:
            news.extend(result)

    if isinstance(reddit_result, Exception):
        logger.warning("Reddit collection failed: %s", reddit_result)
    else:
        news.extend(reddit_result)

    if isinstance(github_result, Exception):
        logger.warning("GitHub Trending parser failed: %s", github_result)
    else:
        news.extend(github_result)

    if isinstance(hacker_news_result, Exception):
        logger.error("Hacker News parser failed: %s", hacker_news_result)
    else:
        news.extend(
            {
                "title": item["title"],
                "url": item["url"],
                "source": item["source"],
                "img_links": [],
                "desc": item["content"],
                "published_at": item["published_at"],
            }
            for item in hacker_news_result
        )

    # Preserve parser order while removing duplicates from overlapping feeds.
    unique: dict[str, dict[str, Any]] = {}
    for item in news:
        url = str(item.get("url") or "").strip()
        if url and url not in unique:
            unique[url] = item
    return list(unique.values())


async def _parse_telegram(
    client: httpx2.AsyncClient,
    source: dict[str, str],
) -> list[dict[str, Any]]:
    username = source["username"].lstrip("@")
    routes = (
        f"https://rsshub.app/telegram/channel/{username}",
    )
    for feed_url in routes:
        items = await parse_rss(
            feed_url=feed_url,
            source=f"Telegram / {source['name']}",
            limit=stg.LIMIT_RSS_NEWS,
            client=client,
        )
        if items:
            return items
        logger.info("Telegram RSS route returned no posts: %s", feed_url)
    try:
        response = await client.get(
            f"https://t.me/s/{username}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; MyNewsBot/1.0)"},
            timeout=stg.TIMEOUT_FETCH,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        items = []
        for post in soup.select(".tgme_widget_message_wrap")[-stg.LIMIT_RSS_NEWS:]:
            body = post.select_one(".tgme_widget_message_text")
            post_marker = post.select_one("[data-post]")
            post_path = str(post_marker.get("data-post") or "") if post_marker else ""
            if body is None or not post_path:
                continue
            content = " ".join(body.get_text(" ", strip=True).split())
            if not content:
                continue
            date_node = post.select_one("time[datetime]")
            published = date_node.get("datetime") if date_node else None
            items.append(
                {
                    "title": content[:160],
                    "url": f"https://t.me/{post_path}",
                    "source": f"Telegram / {source['name']}",
                    "img_links": [],
                    "desc": content[:2_500],
                    "published_at": published,
                }
            )
        if items:
            return items
    except Exception:
        logger.exception("Direct Telegram preview failed for @%s", username)
    logger.warning("RSSHub and public Telegram preview failed for @%s", username)
    return []


async def _parse_reddit(
    client: httpx2.AsyncClient,
    source: dict[str, str],
) -> list[dict[str, Any]]:
    subreddit = source["subreddit"]
    response = await client.get(
        f"https://www.reddit.com/r/{subreddit}/hot.json",
        params={"limit": stg.LIMIT_RSS_NEWS},
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; MyNewsBot/1.0; "
                "+https://github.com/KLERZ/MyNews)"
            ),
            "Accept": "application/json",
        },
        timeout=stg.TIMEOUT_FETCH,
    )
    response.raise_for_status()
    posts = response.json().get("data", {}).get("children", [])
    result: list[dict[str, Any]] = []
    for post in posts:
        data = post.get("data", {})
        if data.get("is_video") or data.get("post_hint") == "image":
            continue
        title = str(data.get("title") or "").strip()
        permalink = str(data.get("permalink") or "").strip()
        if not title or not permalink:
            continue
        body = str(data.get("selftext") or "").strip()
        result.append(
            {
                "title": title,
                "url": f"https://www.reddit.com{permalink}",
                "source": source["name"],
                "img_links": [],
                "desc": body[:2_500] or title,
                "published_at": None,
            }
        )
    return result


async def _parse_all_reddit(
    client: httpx2.AsyncClient,
) -> list[dict[str, Any]]:
    """Fetch Reddit communities serially to avoid burst rate limiting."""
    all_posts: list[dict[str, Any]] = []
    for index, source in enumerate(REDDIT_SOURCES):
        try:
            all_posts.extend(await _parse_reddit(client, source))
        except Exception as error:
            logger.warning("Reddit parser failed for %s: %s", source["name"], error)
            response = getattr(error, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code in {403, 429}:
                logger.warning(
                    "Stopping Reddit collection for this cycle after HTTP %s",
                    status_code,
                )
                break
        if index + 1 < len(REDDIT_SOURCES):
            await asyncio.sleep(max(0.0, stg.REDDIT_REQUEST_DELAY_SECONDS))
    return all_posts


async def _parse_github_trending(
    client: httpx2.AsyncClient,
) -> list[dict[str, Any]]:
    response = await client.get(
        "https://github.com/trending",
        headers={"Accept": "text/html"},
        timeout=stg.TIMEOUT_FETCH,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    result: list[dict[str, Any]] = []
    for row in soup.select("article.Box-row")[:stg.LIMIT_RSS_NEWS]:
        link = row.select_one("h2 a")
        if link is None:
            continue
        path = str(link.get("href") or "").strip()
        title = " ".join(link.get_text(" ", strip=True).split())
        if not path or not title:
            continue
        description = row.select_one("p")
        result.append(
            {
                "title": title,
                "url": f"https://github.com{path}",
                "source": "GitHub Trending",
                "img_links": [],
                "desc": (
                    description.get_text(" ", strip=True)
                    if description
                    else title
                ),
                "published_at": None,
            }
        )
    return result
