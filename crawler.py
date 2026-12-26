"""Create a searchable JSON Lines or CSV collection of articles from one website."""
import argparse
import csv
import json
import sys
import re
import time
from collections import deque
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

AGENT = "ArticleReader"


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = []
        self.body = []
        self.links = []
        self.base = None
        self.hidden = None
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript", "template"):
            self.hidden = tag
        elif tag == "title":
            self.in_title = True
        elif tag == "base" and self.base is None:
            self.base = attrs.get("href")
        elif tag == "a" and attrs.get("href"):
            if "nofollow" not in (attrs.get("rel") or "").lower().split():
                self.links.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden:
            (self.title if self.in_title else self.body).append(data)


def normalize(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise ValueError("Expected an HTTP(S) URL without credentials")
    host = parts.hostname
    if ":" in host:
        host = f"[{host}]"
    if parts.port is not None and parts.port != (443 if parts.scheme == "https" else 80):
        host += f":{parts.port}"
    return parts._replace(netloc=host, path=parts.path or "/", fragment="").geturl()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def parse_extensions(value):
    if not isinstance(value, str):
        raise ValueError("Expected a comma-separated list of file extensions")
    if not value.strip():
        return ()
    parts = re.split(r"[,\s]+", value.strip())
    if not all(re.fullmatch(r"\.?[\w+-]+(?:\.[\w+-]+)*", part) for part in parts):
        raise ValueError("Enter file extensions such as html, pdf or tar.gz")
    return tuple("." + part.lower().lstrip(".") for part in parts)


def starting_urls(start, priority_paths):
    if not isinstance(priority_paths, str):
        raise ValueError("Priority paths must be comma-separated text")
    urls = {}
    for item in priority_paths.split(","):
        path = item.strip()
        if not path:
            continue
        if not re.fullmatch(r"/(?!/)[^\s\\?#]*", path):
            raise ValueError("Use site paths like /about, /docs/ without queries or fragments")
        url = normalize(urljoin(start, path))
        if urlsplit(url)[:2] != urlsplit(start)[:2]:
            raise ValueError("Priority paths must stay on the starting site")
        urls[url] = None
    urls[start] = None
    return list(urls)


def crawl(start, limit=25, depth=2, delay=None, *, requests_per_second=None,
          extensions="", priority_paths="", wait=None, report=None):
    suffixes = parse_extensions(extensions)
    if requests_per_second is not None:
        if delay is not None:
            raise ValueError("Choose either delay or requests_per_second")
        if not 1 / 3600 <= requests_per_second <= 10:
            raise ValueError("Choose a rate between one request per hour and 10 per second")
        delay = 1 / requests_per_second
    elif delay is None:
        delay = 1.0

    start = normalize(start)
    origin = urlsplit(start)[:2]
    seeds = starting_urls(start, priority_paths)
    client = build_opener(NoRedirect())

    def fetch(url):
        return client.open(Request(url, headers={"User-Agent": AGENT + "/1.0"}), timeout=10)

    rules = RobotFileParser()
    #try:
    #    with fetch(urljoin(start, "/robots.txt")) as response:
    #        data = response.read(1024001)
    #        if len(data) > 1024000:
    #            raise ValueError("robots.txt too large")
    #        rules.parse(data.decode("utf-8-sig", "replace").splitlines())
    #except HTTPError as error:
    #    error.close()
    #    if error.code not in (404, 410):
    #        raise
    #    rules.parse([])
    rules.parse([])
    delay = max(delay, rules.crawl_delay(AGENT) or 0)
    queue = deque((url, 0) for url in seeds)
    seen = set(seeds)
    remaining = limit
    while queue and remaining > 0:
        url, level = queue.popleft()
        if not rules.can_fetch(AGENT, url):
            continue
        remaining -= 1
        filename = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
        keep = not suffixes or filename.lower().endswith(suffixes)
        if wait is None:
            time.sleep(delay)
        elif not wait(delay):
            return
        if report:
            report("visited")
        try:
            with fetch(url) as response:
                content_type = response.headers.get_content_type()
                if content_type != "text/html":
                    if suffixes and keep:
                        response.close()
                        yield {"url": url, "title": filename, "text": "", "content_type": content_type}
                    continue
                raw = response.read(2000001)
                if len(raw) > 2000000:
                    continue
                charset = response.headers.get_content_charset() or "utf-8"
                doc = Document()
                doc.feed(raw.decode(charset, "replace"))
                doc.close()
        except HTTPError as error:
            error.close()
            if report and error.code >= 400:
                report("errors")
            if error.code in (429, 503):
                raise
            continue
        except (OSError, HTTPException, ValueError, LookupError):
            if report:
                report("errors")
            continue

        if keep:
            yield {"url": url, "title": " ".join("".join(doc.title).split()),
                   "text": " ".join(" ".join(doc.body).split())}
        if level >= depth:
            continue
        for href in doc.links:
            if len(seen) >= limit * 20:
                break
            try:
                link = normalize(urljoin(urljoin(url, doc.base or ""), href))
            except ValueError:
                continue
            if urlsplit(link)[:2] == origin and link not in seen:
                seen.add(link)
                queue.append((link, level + 1))


def csv_cell(value):
    # Quoting alone does not stop a spreadsheet from evaluating a formula.
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(pages, output):
    writer = csv.writer(output)
    writer.writerow(["url", "title", "content_type", "text"])
    for page in pages:
        writer.writerow(csv_cell(value) for value in (
            page["url"], page["title"], page.get("content_type", "text/html"), page["text"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--priority-paths", default="",
                        help="Comma-separated site paths to visit first, e.g. /about,/docs/")
    parser.add_argument("--extensions", help="Keep URL suffixes such as html,pdf,tar.gz", default="")
    pacing = parser.add_mutually_exclusive_group()
    pacing.add_argument("--delay", type=float, help="Seconds between requests (default 1)")
    pacing.add_argument("--requests-per-second", "--rps", type=float, metavar="RATE",
                        help="Maximum requests per second, e.g. 0.5 or 5 (max 10)")
    parser.add_argument("--format", choices=("jsonl", "csv"), default="jsonl")
    args = parser.parse_args()
    if args.limit < 1 or args.depth < 0 or (args.delay is not None and not 0.1 <= args.delay <= 3600):
        parser.error("Use a positive limit, nonnegative depth and delay of 0.1–3600 seconds")
    try:
        pages = crawl(args.url, args.limit, args.depth, args.delay,
                      requests_per_second=args.requests_per_second, extensions=args.extensions,
                      priority_paths=args.priority_paths)
        if args.format == "csv":
            sys.stdout.reconfigure(encoding="utf-8", newline="")
            write_csv(pages, sys.stdout)
        else:
            for page in pages:
                print(json.dumps(page), flush=True)
    except (OSError, HTTPException, ValueError) as exc:
        parser.exit(1, f"Crawl stopped: {exc}\n")
