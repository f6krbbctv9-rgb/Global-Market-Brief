from unittest import TestCase
from unittest.mock import patch
from press import valid,stamp,article
from rank import score,relevance,classify,same
from editor import facts
import news
from pathlib import Path
import json
class News(TestCase):
    def test_scoring(self):
        points=score(dict(headline='China tariff on German high-voltage wiring harnesses',source='ECB'),True)
        self.assertEqual(sum(points.values()),100)
        self.assertEqual((points['personal'],points['longTerm']),(20,10))
        self.assertEqual(relevance('High-voltage wiring harness'),18)
        self.assertEqual(relevance('Cloud revenue'),15)
        self.assertEqual(relevance('Quantum computing'),10)
    def test_exclusions(self):
        for h in ['China delivery rider adopts lost dog and returns it','Rumour about a German battery plant','Could Volkswagen close a factory?']:
            self.assertIsNone(classify(dict(headline=h,cat='world')))
        self.assertEqual(classify(dict(cat='auto',headline='Germany opens factory for EV high-voltage wiring harnesses')),'electrification')
    def test_date(self):
        self.assertEqual(str(stamp('2026-12-27T23:10:00Z')),'2026-12-28')
        self.assertEqual(str(stamp('2026-06-28T22:10:00Z')),'2026-06-29')
    def test_direct(self):
        for u in ['http://www.ecb.europa.eu/news','https://www.cnbc.com.example.org/test','https://www.cnbc.com@localhost/test','https://127.0.0.1/']:
            self.assertFalse(valid(u))
    def test_mismatch(self):
        x=dict(headline='Global chip industry supply agreement',date='2026-12-21',url='https://www.cnbc.com/test')
        with patch('press.fetch',return_value=(b'<h1>Global chip industry supply agreement</h1><meta property="article:published_time" content="2026-12-01">',x['url'])):
            with self.assertRaisesRegex(ValueError,'Publication mismatch'):article(x)
    def test_duplicate(self):
        self.assertTrue(same(dict(headline='Germany approves electric bus fleet investment',url='1'),dict(headline='Electric bus fleet investment approved in Germany',url='2')))
    def test_numeric(self):
        with self.assertRaisesRegex(ValueError,'figure'):
            facts(['Investment reached 5 billion this year.','Revenue grew at the factory in Europe.','The company signed the deal last year.'],'Investment reached 5 million.')
    def test_shortfall(self):
        with self.assertRaisesRegex(ValueError,'Insufficient'):news.select([])
    def test_append_only(self):
        p=Path('archive/2026-12-21.json')
        raw=p.read_bytes()
        with self.assertRaises(FileExistsError):news.publish(json.loads(raw))
        self.assertEqual(p.read_bytes(),raw)

