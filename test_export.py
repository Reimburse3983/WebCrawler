import csv
import io
import unittest

from crawler import write_csv


class ExportTest(unittest.TestCase):
    def rows(self, pages):
        output = io.StringIO(newline="")
        write_csv(pages, output)
        return list(csv.reader(io.StringIO(output.getvalue(), newline="")))

    def test_header_even_without_results(self):
        self.assertEqual(self.rows([]), [["url", "title", "content_type", "text"]])

    def test_html_and_file_round_trip(self):
        url = "https://example.org/"
        title = 'Café, "東京"'
        text = "one\ntwo\r\nthree"
        rows = self.rows([dict(url=url, title=title, text=text),
                          dict(url=url+"a.pdf", title="a.pdf", content_type="application/pdf", text="")])
        self.assertEqual(rows[1:], [[url, title, "text/html", text],
                                    [url+"a.pdf", "a.pdf", "application/pdf", ""]])

    def test_formula_prefixes_in_every_column(self):
        values = ["=1+1", " +2", "-3", "\t@SUM(A1)"]
        page = dict(zip(["url", "title", "content_type", "text"], values))
        self.assertEqual(self.rows([page])[1], ["'" + value for value in values])
