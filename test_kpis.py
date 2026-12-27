from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy
from tempfile import TemporaryDirectory
from weekly import assemble,gate,publish
from indicators import *
from sources import fed, stoxx, nse, india, euro, manufacturing, rbi, acea
from collect import final_pmi
from lxml import html

END=date(2026,12,20)
def example():
    return assemble(END,reviewed(),"2026-12-21T06:08:00+01:00")

class Indicators(TestCase):
    def test_market_calendar(self):
        from weekly import close_day
        for k in ('stoxx','sp500'):
            self.assertTrue(close_day(k,day('2026-12-31')))
            self.assertFalse(close_day(k,day('2027-01-01')))
            self.assertFalse(close_day(k,day('2026-12-30')))
        self.assertTrue(close_day('nifty',day('2027-01-01')))
        self.assertFalse(close_day('nifty',day('2026-12-31')))
        for k in MARKETS:
            self.assertTrue(close_day(k,day('2027-03-25')))
            self.assertFalse(close_day(k,day('2027-01-07')))

    def test_calendar(self):
        for d,w in [("2026-12-27","2026-12-20"),("2026-12-28","2026-12-27"),
                    ("2026-03-30","2026-03-29"),("2026-10-26","2026-10-25"),("2027-01-01","2026-12-27")]:
            self.assertEqual(str(cutoff(day(d))),w)

    def test_baseline(self):
        s=example()
        verify_snapshot(s)
        self.assertEqual(len([r for r in s["rows"] if r["latest"] and r["previous"]]),21)
        self.assertEqual([r["change"] for r in s["rows"]],
            "0.00 25.00 0.10 -1.10 -0.30 25.00 0.10 0.30 0.08 50.00 0.10 1.00 3.33 -0.75 0.01 -6.70 2.70 0.70 0.10 5.10 0.90".split())
        for s in history(): verify_snapshot(s)

    def test_no_future(self):
        r=make_row("eu_reg",reviewed(),END)
        self.assertEqual(r["latest"]["period"],"2026-10")
        self.assertEqual(make_row("eu_reg",reviewed(),date(2026,12,27))["latest"]["period"],"2026-11")

    def test_final_only(self):
        with self.assertRaises(ValueError):
            record("de_pmi","2026-12","2026-12-16",52.1,"S&P Global","https://www.spglobal.com/pmis")
        with self.assertRaises(ValueError):
            manufacturing("Flash Germany Manufacturing PMI: 52.1 December","https://www.spglobal.com/pmis",date(2026,12,16))

    def test_no_forecast(self):
        page=html.fromstring("""<html><title>S&amp;P Global Manufacturing PMI from Germany</title>
          <div id="eventHistory"><div><div class="event-table-history__date" data-date="1796136300000"></div>
          <div class="event-table-history__period">Nov 2026</div>
          <div class="event-table-history__actual"><span>55.1</span></div>
          <div class="event-table-history__forecast">55.0</div></div></div></html>""")
        with patch("collect.doc",return_value=page),patch("collect.fetch",return_value=b"fixture"):
            self.assertEqual(final_pmi("de_pmi","germany")[0]["value"],"55.1")
            page.xpath('//div[@class="event-table-history__period"]')[0].text="Nov 2026 prelim."
            self.assertFalse(final_pmi("de_pmi","germany"))

    def test_market(self):
        u="https://stoxx.com/document/Indices/Current/HistoricalData/h_3msxxp.txt"
        self.assertEqual(stoxx("Date;Symbol;Indexvalue;\n24.12.2026;SXXP;658.61;",u)[0]["value"],"658.61")
        with self.assertRaises(ValueError): stoxx("Date;Symbol;Indexvalue;\n24.12.2026;SXXR;658.61;",u)
        self.assertIsNone(make_row("sp500",reviewed(),date(2027,1,3))["latest"])

    def test_fraction(self):
        t="The Committee decided to raise the target range for the federal funds rate by 1/4 percentage point to 4 to 4-1/4 percent"
        self.assertEqual(fed(t,"https://www.federalreserve.gov/fomc",day("2026-12-09"))[0]["value"],"4.25")

    def test_wrong_growth(self):
        with self.assertRaises(ValueError):
            euro("GDP increased by 0.4% compared with the previous quarter","https://ec.europa.eu/eurostat",END)

    def test_notices(self):
        for r in reviewed():
            for changes in (dict(value="NaN"),dict(url="https://example.org/fake"),dict(date="2000-01-01")):
                with self.assertRaises(ValueError): validate({**r,**changes})

    def test_conflict(self):
        s=example()
        a=s["rows"][0]["latest"]
        r=make_row(a["id"],[a,{**a,"value":"3.8"}],END)
        self.assertIsNone(r["change"])
        s["rows"][0]=r
        with self.assertRaises(ValueError): gate(s,None)

    def test_revision(self):
        s=example()
        a=s["rows"][0]["latest"]
        later={**a,"date":"2026-12-21","value":"3.8"}
        self.assertEqual(make_row(a["id"],[a,later],END)["latest"],a)
        self.assertEqual(make_row(a["id"],[a,later],day("2026-12-27"))["latest"],later)

    def test_failure_retention(self):
        s=example()
        with self.assertRaises(ValueError): gate(s,[])
        with TemporaryDirectory() as folder,patch("weekly.ROOT",Path(folder)),patch("weekly.build",side_effect=RuntimeError()):
            original=Path(folder)/"index.html"
            original.write_text("last good build")
            with self.assertRaises(RuntimeError): publish(s)
            self.assertEqual(original.read_text(),"last good build")
            self.assertEqual(list((Path(folder)/"kpi-history").glob("*.json")),[])

    def test_tampering(self):
        for key,value in [("change","999"),("previous",None)]:
            s=example()
            s["rows"][2][key]=value
            with self.assertRaises(ValueError):verify_snapshot(s)
