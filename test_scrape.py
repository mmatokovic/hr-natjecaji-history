import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scrape


def page(*ids, total=2):
    return {"TotalCount": total, "Records": [
        dict(ID=i, SifraNatjecaja=f"{i}/N/26/1", StatusID=scrape.OPEN,
             VrstaNatjecajaID=scrape.PUBLIC, RadnoMjestoNaziv="Referent",
             DrzavnoTijeloNaziv="Sud", MjestoRada="Zagreb", ZupanijaNaziv="Grad Zagreb",
             StrucnaSprema="SSS", VrstaRadnogOdnosa="Neodređeno", TrazeniBrojIzvrsitelja=1,
             DatumObjaveNatjecaja="/Date(1797548400000+0100)/",
             RokZaPrijavuISO8601="2027-01-02") for i in ids]}


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "natjecaji.json"

    @patch("scrape.notify")
    @patch("scrape.fetch")
    def test_history(self, fetch, notify):
        fetch.side_effect = [page("a"), page("b"), page("a", "c"), page("a", "b")]
        scrape.update(self.path)
        notify.assert_not_called()
        self.assertEqual(fetch.call_args.args, (1,))
        scrape.update(self.path)
        records = {j["id"]: j for j in json.loads(self.path.read_text())}
        self.assertFalse(records["b"]["active"])
        self.assertEqual(records["a"]["published"], "2026-12-18")
        self.assertTrue(records["c"]["link"].endswith("/c-N-26-1"))
        scrape.update(self.path)
        notify.assert_called_once()
        self.assertIn("/c-N-26-1", notify.call_args.args[1])

    @patch("scrape.notify")
    @patch("scrape.fetch")
    def test_city_scope_across_pages_and_existing_archive(self, fetch, notify):
        old = page("old", total=1)["Records"][0]
        old["MjestoRada"] = "Knin"
        self.path.write_text(json.dumps([scrape.normalize(old)]))
        first = page("a", "b", total=3)
        first["Records"][0]["MjestoRada"] = "Split"
        first["Records"][1]["MjestoRada"] = " ZAGREB "
        second = page("c", total=3)
        second["Records"][0]["MjestoRada"] = "Šibenik"
        fetch.side_effect = [first, second]
        scrape.update(self.path)
        self.assertEqual(fetch.call_args.args, (2,))
        self.assertEqual({j["id"] for j in json.loads(self.path.read_text())}, {"b", "c"})
        notify.assert_called_once()
        body = notify.call_args.args[1]
        self.assertIn("Šibenik", body)
        self.assertIn("ZAGREB", body)
        self.assertNotIn("Split", body)

    def test_locations(self):
        for value in ["Zagreb", "ŠIBENIK", "Sibenik", "Split / Šibenik", "Rijeka i Zagreb"]:
            self.assertTrue(scrape.matches_city(value))
        for value in [None, "", "Zagrebačka", "Knin", "Zagrebac", "Šibensko-kninska"]:
            self.assertFalse(scrape.matches_city(value))

    def test_invalid_snapshots_keep_history(self):
        self.path.write_text("[]")
        for pages in [[page(total=0)], [page("a"), page("a")],
                      [page("a"), page()], [page("a"), page("b", total=3)]]:
            with patch("scrape.fetch", side_effect=pages), self.assertRaises(ValueError):
                scrape.update(self.path)
            self.assertEqual(self.path.read_text(), "[]")

    @patch("scrape.time.sleep")
    @patch("scrape.urlopen")
    def test_bad_response_retries(self, urlopen, sleep):
        urlopen.return_value.__enter__.return_value.read.side_effect = [
            b"<html>", b"unavailable", json.dumps(page("a", "b")).encode()]
        self.assertEqual(len(scrape.collect()), 2)
        self.assertEqual(sleep.call_count, 2)
