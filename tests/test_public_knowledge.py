import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bot'))
import config, knowledge
from public_config import load_knowledge_dirs

class PublicKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.a=self.base/'Manuals';self.b=self.base/'中文 Recipes'
        self.a.mkdir();self.b.mkdir()
        (self.a/'same.md').write_text('ALPHA product installation manual',encoding='utf-8')
        (self.b/'same.md').write_text('BETA recipe cooking instructions',encoding='utf-8')
        (self.a/'hidden.md').write_text('NEVER_INDEX_THIS',encoding='utf-8')
        self.ctx=patch.multiple(config,KNOWLEDGE_DIRS=[str(self.a),str(self.b)],KNOWLEDGE_EXCLUDE_FILES=['hidden*'],KNOWLEDGE_EXCLUDE=[])
        self.ctx.start();self.addCleanup(self.ctx.stop)

    def test_default_off_and_prompt_honesty(self):
        with patch.object(config,'KNOWLEDGE_ENABLED',False):
            self.assertNotIn('kb_read',config.compose_system_prompt())
        with patch.object(config,'KNOWLEDGE_ENABLED',True):
            self.assertIn('kb_read',config.compose_system_prompt())

    def test_user_paths_and_legacy_support(self):
        with patch.dict(os.environ,{'KNOWLEDGE_DIRS':json.dumps([str(self.a),str(self.b)])},clear=True):
            self.assertEqual(load_knowledge_dirs(),[str(self.a.resolve()),str(self.b.resolve())])
        with patch.dict(os.environ,{'KNOWLEDGE_DIR_1':str(self.b)},clear=True):
            self.assertEqual(load_knowledge_dirs(),[str(self.b.resolve())])
        with patch.dict(os.environ,{},clear=True):self.assertEqual(load_knowledge_dirs(),[])

    def test_qualified_same_filename(self):
        self.assertIn('BETA',knowledge.kb_read_tool('中文 Recipes/same.md'))
        self.assertNotIn('ALPHA',knowledge.kb_read_tool('中文 Recipes/same.md'))
        self.assertIn('ALPHA',knowledge.kb_read_tool('Manuals/same.md'))
        self.assertIn('中文 Recipes/same.md',knowledge.kb_list_tool('中文 Recipes'))

    def test_traversal_and_exclusions(self):
        self.assertIsNone(knowledge._safe_resolve('../outside.md'))
        self.assertIsNone(knowledge._safe_resolve('Manuals/hidden.md'))
        self.assertNotIn('hidden.md',knowledge.kb_list_tool())
        self.assertIn('未找到匹配',knowledge.kb_grep_tool('NEVER_INDEX_THIS'))
        self.assertNotIn('hidden.md',knowledge.kb_grep_tool('NEVER_INDEX_THIS'))

    def test_index_preserved(self):
        index=knowledge.KnowledgeIndex(config.KNOWLEDGE_DIRS)
        self.assertTrue(index.build_if_stale())
        self.assertIn('ALPHA',' '.join(index.search('installation',3,1000)))
        self.assertIn('BETA',' '.join(index.search('cooking',3,1000)))

    def test_root_name_collision_rejected(self):
        other=self.base/'other'/'Manuals';other.mkdir(parents=True)
        with patch.dict(os.environ,{'KNOWLEDGE_DIRS':json.dumps([str(self.a),str(other)])},clear=True):
            with self.assertRaises(ValueError):load_knowledge_dirs()

    def test_symlink_outside_root(self):
        outside=self.base/'outside.md';outside.write_text('OUTSIDE_CONTENT',encoding='utf-8')
        link=self.a/'escape.md'
        try:link.symlink_to(outside)
        except OSError:self.skipTest('Symlink privilege unavailable')
        self.assertIsNone(knowledge._safe_resolve('Manuals/escape.md'))
        self.assertNotIn('escape.md',knowledge.kb_list_tool())
        index=knowledge.KnowledgeIndex(config.KNOWLEDGE_DIRS);index.build_if_stale()
        self.assertNotIn('OUTSIDE_CONTENT',' '.join(index.search('OUTSIDE_CONTENT',3,1000)))

if __name__=='__main__':unittest.main()
