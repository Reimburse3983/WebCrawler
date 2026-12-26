# WebCrawler

Collect articles from a site you have permission to crawl. Requires Python 3.10+ and uses only the standard library.

## Browser interface

Run `python3 ui.py` and open [the local interface](http://127.0.0.1:8765). Enter a starting URL, choose the page limit, depth and requests per second, then select **Start crawl**.

Each successfully collected HTML page appears in crawl order with its title, full clickable URL and the first 240 characters of text. The count excludes skipped and failed requests. **Export JSONL** saves the full collected text and URLs. Export before refreshing or starting another crawl because both clear the list. Stop the server with Ctrl+C.

## Command line

```sh
python3 crawler.py https://example.org/ --limit 25 --depth 2 --delay 1 > pages.jsonl
python3 -m unittest -v
```

Replace the example with the final URL after any redirects. Each output line is a JSON object with url, title and text. The shell overwrites an existing pages.jsonl.

The defaults above allow 25 page requests, starting at depth zero and following links two levels deep in breadth-first order. The crawler waits one second between requests or longer if Python's robotparser finds a higher Crawl-delay. It checks robots.txt first, treats 404 and 410 as missing rules and stops on other robots fetch errors. HTTP 429 and 503 stop the crawl.

By default, only same-origin HTML pages up to 2 MB are indexed. Redirects, failed pages, non-HTML responses and nofollow links are skipped. Fragments are removed and query strings preserved. The discovery list holds up to 20 times the request limit. No JavaScript runs. Text may include navigation and footers.

## Visit specific paths first

Enter `/about, /docs/` in **Priority paths** or run

```sh
python3 crawler.py https://example.org/blog/ --priority-paths /about,/docs/
```

After checking robots.txt, the crawler visits `/about`, `/docs/`, then `/blog/` before following discovered links. All three start at depth zero and share the same request budget, rate and result filters. A small page limit may leave no requests for the starting URL. Duplicate URLs are visited once.

Use paths beginning with a single slash and omit queries and fragments. Include trailing slashes where required because redirects are skipped. Leave the field blank for normal crawling.

### Import paths from a text file

Select **Import paths from .txt** and choose a UTF-8 file up to 64 KB. Put one site path per line, for example

```text
/about
/docs/
/contact
```

The browser appends new paths in file order after any typed paths. It skips blank lines, lines beginning with # and duplicate paths. Review or edit the list before selecting **Start crawl**. The file stays in your browser. Only the reviewed paths are submitted. Invalid files or combined lists over 4,096 characters leave the field unchanged.

## Keep specific file extensions

Enter `html, pdf, tar.gz` under **Keep extensions** or run

```sh
python3 crawler.py https://example.org/ --extensions html,pdf,tar.gz > matches.jsonl
```

Matching ignores case, optional leading dots, query strings and fragments. For example, `pdf` keeps `/Guide.PDF?v=1` and excludes `/download?name=guide.pdf`. Blank restores the default HTML crawl.

The crawler still visits nonmatching pages to discover links. These requests count toward the page limit, but only matches appear in results and exports. Matching non-HTML files have a URL, filename, content type and empty text. The crawler does not save file contents for those entries.

## Set the request rate

```sh
python3 crawler.py https://example.org/ --rps 5 > pages.jsonl
```

Use `--rps` or `--requests-per-second` instead of `--delay`. The default is one request per second. The supported range matches the existing delay limits, from one request per hour to 10 per second.

At 5 requests per second the crawler waits at least 0.2 seconds after each response, including robots.txt. Use `--rps 0.5` for one request every two seconds. Requests run sequentially, so response time and a longer site Crawl-delay can reduce throughput.
