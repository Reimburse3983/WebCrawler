# WebCrawler

Collect articles from a site you have permission to crawl. Requires Python 3.10+ and uses only the standard library.

```sh
python3 crawler.py https://example.org/ --limit 25 --depth 2 --delay 1 > pages.jsonl
python3 -m unittest -v
```

Replace the example with the final URL after any redirects. Each output line is a JSON object with url, title and text. The shell overwrites an existing pages.jsonl.

The defaults above allow 25 page requests, starting at depth zero and following links two levels deep in breadth-first order. The crawler waits one second between requests or longer if Python's robotparser finds a higher Crawl-delay. It checks robots.txt first, treats 404 and 410 as missing rules and stops on other robots fetch errors. HTTP 429 and 503 stop the crawl.

Only same-origin HTML pages up to 2 MB are indexed. Redirects, failed pages, non-HTML responses and nofollow links are skipped. Fragments are removed and query strings preserved. The discovery list holds up to 20 times the request limit. No JavaScript runs. Text may include navigation and footers.

## Set the request rate

```sh
python3 crawler.py https://example.org/ --rps 5 > pages.jsonl
```

Use `--rps` or `--requests-per-second` instead of `--delay`. The default is one request per second. The supported range matches the existing delay limits, from one request per hour to 10 per second.

At 5 requests per second the crawler waits at least 0.2 seconds after each response, including robots.txt. Use `--rps 0.5` for one request every two seconds. Requests run sequentially, so response time and a longer site Crawl-delay can reduce throughput.
