from build import *
from copy import deepcopy
import unittest

class ArchiveTest(unittest.TestCase):
    def test_records(self):
        for file in (ROOT/'archive').glob('*.json'):
            e=json.loads(file.read_bytes())
            validate(e)
            for change in [
                lambda x:x['categories'][0]['stories'].pop(),
                lambda x:x['categories'][0]['stories'][0].update(url='http://invalid.local/'),
            ]+([lambda x:x['categories'][0]['stories'][0].update(score=101),
                lambda x:x['categories'][0]['stories'][0].update(evidenceHash='')] if e['schemaVersion']==3 else [
                lambda x:x['kpis'][1].update(date='2099-01-01'),
                lambda x:x['kpis'][0].update(previousUrl=''),
                lambda x:x['kpis'][2].update(value=None,note=''),
                lambda x:x['kpis'][1].update(id=x['kpis'][0]['id'])
            ]):
                bad=deepcopy(e)
                change(bad)
                with self.assertRaises(ValueError):validate(bad)
    def test_build(self):
        build()
        page=(ROOT/'index.html').read_text(encoding='utf8')
        data=json.loads(page.split('type="application/json">')[1].split('</script>')[0])
        self.assertEqual(data,[json.loads(f.read_bytes()) for f in sorted((ROOT/'archive').glob('*.json'),reverse=True)])
if __name__=='__main__':unittest.main()
