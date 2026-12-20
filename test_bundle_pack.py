import copy, datetime as dt, tempfile, unittest
from pathlib import Path
from bundle_pack import FILES, pack, publish

class AtomicFeed(unittest.TestCase):
 def test_publish_and_keep_prior(self):
  root=Path(__file__).resolve().parent/'feed'
  b=pack(root,root,'9dfcf3f7d30d3bc672d6bfa95015b7518c35868e',dt.datetime.now(dt.timezone.utc))
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'bundle.json'
   self.assertTrue(publish(b,out)); prior=out.read_bytes()
   c=copy.deepcopy(b)
   for key in (*FILES,None):
    if key is None: c['generated_at']='2026-12-20T18:42:38Z'
    else: c[key]['generated_at']='2026-12-20T18:42:38Z'
   with self.assertRaisesRegex(ValueError,'interrupted'): publish(c,out,interrupted=True)
   self.assertEqual(out.read_bytes(),prior)
   self.assertTrue(publish(c,out))
   self.assertFalse(publish(b,out))
if __name__=='__main__':unittest.main()
