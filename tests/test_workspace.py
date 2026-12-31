import copy
import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
import server
import workspace_store


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.draft = pathlib.Path(self.directory.name) / "draft"
        self.index = self.draft / ".workspace.json"
        self.project = self.draft / "学习计划" / "project.json"
        self.original_draft = server.app.config["DRAFT_DIR"]
        server.app.config["DRAFT_DIR"] = self.draft
        server.app.testing = True
        self.client = server.app.test_client()
        self.workspace = {
            "version": 1,
            "maps": [{"id": "map-1", "title": "学习计划", "updatedAt": 123,
                      "root": {"id": "root-1", "content": "主题", "children": [
                          {"id": "child-1", "content": "想法", "children": [], "collapsed": False}
                      ]}}],
            "activeId": "map-1",
            "model": {"baseUrl": "http://127.0.0.1:11434/v1", "model": "gemma4:e2b"},
        }

    def tearDown(self):
        server.app.config["DRAFT_DIR"] = self.original_draft
        self.directory.cleanup()

    def put(self, workspace, revision):
        return self.client.put('/api/workspace', json={"workspace": workspace, "revision": revision})

    def test_initial_read_and_round_trip_to_project_json(self):
        initial = self.client.get('/api/workspace')
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json['revision'], 'missing')
        self.assertEqual(initial.json['workspace']['maps'], [])
        self.assertFalse(self.draft.exists())

        saved = self.put(self.workspace, initial.json['revision'])
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json['folders'], {"map-1": "学习计划"})
        self.assertEqual(json.loads(self.project.read_text(encoding='utf-8')), self.workspace['maps'][0])
        index = json.loads(self.index.read_text(encoding='utf-8'))
        self.assertEqual(index['projects'], [{"id": "map-1", "folder": "学习计划"}])
        self.assertNotIn('maps', index)
        self.assertNotIn('主题', self.index.read_text(encoding='utf-8'))
        loaded = self.client.get('/api/workspace')
        self.assertEqual(loaded.json['workspace'], self.workspace)
        self.assertEqual(loaded.json['folders'], saved.json['folders'])
        self.assertIn('学习计划'.encode('utf-8'), loaded.data)
        self.assertEqual(loaded.json['revision'], saved.json['revision'])
        self.assertEqual(loaded.headers['Cache-Control'], 'no-store')

    def test_draft_is_the_only_source_when_index_is_missing(self):
        other = self.draft.parent / 'data' / 'workspace.json'
        other.parent.mkdir()
        other.write_text(json.dumps(self.workspace), encoding='utf-8')
        initial = self.client.get('/api/workspace').json
        self.assertEqual(initial['workspace'], workspace_store.empty_workspace())
        self.assertFalse(self.draft.exists())

    def test_rename_and_remove_last_project(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        self.workspace['maps'][0]['title'] = '新的计划'
        saved = self.put(self.workspace, revision)
        self.assertEqual(saved.status_code, 200)
        self.assertFalse(self.project.parent.exists())
        compact = (self.draft / '新的计划' / 'project.json').read_bytes()
        self.assertEqual(len(compact.splitlines()), 1)
        self.assertEqual(workspace_store.read_workspace(self.draft), (self.workspace, saved.json['revision']))
        removed = self.put(workspace_store.empty_workspace(), saved.json['revision'])
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.get('/api/workspace').json['workspace']['maps'], [])
        self.assertFalse((self.draft / '新的计划').exists())

    def test_layout_and_theme_round_trip_for_individual_projects(self):
        project = self.workspace['maps'][0]
        self.workspace['maps'] = [
            dict(project, id=f'map-{i}', title=f'计划 {i}', layout=layout, theme=theme)
            for i, (layout, theme) in enumerate([
                ('mindmap', 'iris'), ('right', 'ocean'), ('left', 'forest'), ('tree', 'sunset')
            ], 1)
        ]
        self.workspace['maps'].append(dict(project, id='layout-only', title='结构', layout='tree'))
        self.workspace['maps'].append(dict(project, id='theme-only', title='主题', theme='iris'))
        self.assertEqual(self.put(self.workspace, 'missing').status_code, 200)
        self.assertEqual(self.client.get('/api/workspace').json['workspace'], self.workspace)
        self.assertNotIn('layout', json.loads(self.index.read_bytes()))
        self.assertNotIn('theme', json.loads(self.index.read_bytes()))

    def test_template_and_roles_survive_save_reopen_and_cross_project_copy(self):
        for template, roles in [
            ('ideas', ('pool', 'shortlist')),
            ('plan', ('todo', 'doing', 'done')),
            ('notes', ('chapter', 'quote', 'reflection')),
        ]:
            children = [dict(id=role, content='已改名', children=[], role=role) for role in roles]
            self.workspace['maps'].append({
                'id': template, 'title': template, 'template': template, 'updatedAt': 1,
                'root': {'id': 'root', 'content': '主题', 'children': children},
            })
        copied = copy.deepcopy(self.workspace['maps'][-1]['root']['children'][-1])
        self.workspace['maps'][0]['root']['children'][0]['children'].append(copied)
        saved = self.put(self.workspace, 'missing')
        self.assertEqual(saved.status_code, 200)
        for project in self.workspace['maps']:
            path = self.draft / project['title'] / 'project.json'
            self.assertEqual(json.loads(path.read_bytes()), project)
        self.assertEqual(self.client.get('/api/workspace').json['workspace'], self.workspace)

    def test_invalid_template_or_nested_role_cannot_replace_a_saved_project(self):
        saved = self.put(self.workspace, 'missing')
        for key in ('template', 'role'):
            for value in ('blank', 'unknown', '', None, True, 1, [], {}):
                with self.subTest(field=key, value=value):
                    updated = copy.deepcopy(self.workspace)
                    project = updated['maps'][0]
                    target = project if key == 'template' else project['root']['children'][0]
                    target[key] = value
                    self.assertEqual(self.put(updated, saved.json['revision']).status_code, 400)
        self.assertEqual(self.client.get('/api/workspace').json['workspace'], self.workspace)

    def test_invalid_style_and_unknown_or_missing_fields_are_rejected(self):
        for key in ('theme', 'layout'):
            for value in ('unknown', '', None, True, [], {}):
                with self.subTest(field=key, value=value):
                    updated = copy.deepcopy(self.workspace)
                    updated['maps'][0][key] = value
                    self.assertEqual(self.put(updated, 'missing').status_code, 400)
        for key in ('id', 'title', 'updatedAt', 'root'):
            with self.subTest(missing=key):
                updated = copy.deepcopy(self.workspace)
                del updated['maps'][0][key]
                self.assertEqual(self.put(updated, 'missing').status_code, 400)
        self.workspace['maps'][0]['style'] = {}
        self.assertEqual(self.put(self.workspace, 'missing').status_code, 400)
        self.assertFalse(self.draft.exists())

    def test_size_limit_applies_to_utf8_bytes_including_final_newline(self):
        expected = (json.dumps(self.workspace, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        with patch.object(workspace_store, 'MAX_WORKSPACE_BYTES', len(expected) - 1):
            self.assertEqual(self.put(self.workspace, 'missing').status_code, 400)
            self.assertFalse(self.draft.exists())
        with patch.object(workspace_store, 'MAX_WORKSPACE_BYTES', len(expected)):
            self.assertEqual(self.put(self.workspace, 'missing').status_code, 200)
            self.assertEqual(workspace_store.read_workspace(self.draft)[0], self.workspace)

    def test_names_are_safe_and_stable_across_collisions_and_reordering(self):
        self.draft.mkdir()
        unrelated = self.draft / '报告'
        unrelated.mkdir()
        other = unrelated / 'project.json'
        other.write_text('unrelated', encoding='utf-8')
        titles = ['报告', '报告', 'COM1.txt', 'A:B?/C\\D', '..', '.workspace.json', 'Team', 'team']
        self.workspace['maps'] = [dict(self.workspace['maps'][0], id=f'map-{i}', title=title)
                                  for i, title in enumerate(titles, 1)]
        first = self.put(self.workspace, 'missing')
        self.assertEqual(first.status_code, 200)
        expected = ['报告 (2)', '报告 (3)', '_COM1.txt', 'A_B__C_D', '未命名项目',
                    '.workspace.json (2)', 'Team', 'team (2)']
        for i, folder in enumerate(expected, 1):
            self.assertEqual(first.json['folders'][f'map-{i}'], folder)
            self.assertTrue((self.draft / folder / 'project.json').is_file())
        self.workspace['maps'].reverse()
        second = self.put(self.workspace, first.json['revision'])
        self.assertEqual(second.json['folders'], first.json['folders'])
        self.assertEqual(self.client.get('/api/workspace').json['workspace'], self.workspace)
        self.assertEqual(other.read_text(encoding='utf-8'), 'unrelated')

    def test_only_the_changed_project_is_rewritten_and_deletion_spares_other_files(self):
        self.workspace['maps'].append(dict(self.workspace['maps'][0], id='other', title='旅行'))
        initial = self.put(self.workspace, 'missing')
        other = self.draft / '旅行' / 'project.json'
        with patch('workspace_store.os.replace', wraps=os.replace) as replace:
            self.workspace['maps'][1]['updatedAt'] += 1
            result = self.put(self.workspace, initial.json['revision'])
            self.assertEqual(result.status_code, 200)
            self.assertEqual([call.args[1] for call in replace.call_args_list], [other])
        notes = other.parent / 'notes.txt'
        notes.write_text('notes', encoding='utf-8')
        self.workspace['maps'].pop()
        self.assertEqual(self.put(self.workspace, result.json['revision']).status_code, 200)
        self.assertTrue(self.project.is_file())
        self.assertFalse(other.exists())
        self.assertEqual(notes.read_text(encoding='utf-8'), 'notes')

    def test_failed_index_commit_rolls_back_edits_and_new_folders(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        updated = copy.deepcopy(self.workspace)
        updated['maps'][0]['root']['content'] = '修改'
        updated['maps'].append(dict(updated['maps'][0], id='other', title='旅行'))
        replace = os.replace

        def fail_index(source, target):
            if target == self.index:
                raise OSError('cannot update index')
            replace(source, target)

        with patch('workspace_store.os.replace', side_effect=fail_index):
            self.assertEqual(self.put(updated, revision).status_code, 500)
        self.assertEqual(workspace_store.read_workspace(self.draft), (self.workspace, revision))
        self.assertFalse((self.draft / '旅行').exists())
        self.assertEqual(list(self.draft.rglob('*.tmp')), [])

    def test_manual_edits_trigger_a_conflict_and_corrupt_projects_cannot_be_overwritten(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        modified = dict(self.workspace['maps'][0], updatedAt=12345)
        self.project.write_text(json.dumps(modified), encoding='utf-8')
        self.assertEqual(self.put(self.workspace, revision).status_code, 409)
        self.project.write_text('{broken', encoding='utf-8')
        self.assertEqual(self.client.get('/api/workspace').status_code, 500)
        self.assertEqual(self.put(self.workspace, revision).status_code, 400)
        self.assertEqual(self.project.read_text(encoding='utf-8'), '{broken')

    def test_untrusted_index_cannot_escape_draft(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        external = self.draft.parent / 'project.json'
        external.write_bytes(self.project.read_bytes())
        index = json.loads(self.index.read_text(encoding='utf-8'))
        for name in ('..', '../outside', r'C:\outside', 'CON', '.workspace.json'):
            with self.subTest(name=name):
                index['projects'][0]['folder'] = name
                self.index.write_text(json.dumps(index), encoding='utf-8')
                self.assertEqual(self.client.get('/api/workspace').status_code, 500)
                self.assertEqual(self.put(workspace_store.empty_workspace(), revision).status_code, 400)
                self.assertTrue(external.exists())

    def test_linked_file_cannot_reference_a_project_outside_draft(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        # Model Windows junctions on all platforms without needing symlink privileges.
        lstat = pathlib.Path.lstat
        for target, mode, links, attributes in [
            (self.draft, stat.S_IFLNK, 1, 0),
            (self.project.parent, stat.S_IFDIR, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT),
            (self.project, stat.S_IFREG, 2, 0),
        ]:
            linked = SimpleNamespace(st_mode=mode, st_nlink=links, st_file_attributes=attributes)
            with patch.object(pathlib.Path, 'lstat', lambda path: linked if path == target else lstat(path)):
                self.assertEqual(self.client.get('/api/workspace').status_code, 500)
                self.assertEqual(self.put(workspace_store.empty_workspace(), revision).status_code, 400)
            self.assertTrue(self.project.exists())

    def test_case_only_change_and_full_length_chinese_folder_name(self):
        self.workspace['maps'][0]['title'] = 'Plan'
        self.workspace['maps'].append(dict(self.workspace['maps'][0], id='other', title='字' * 80))
        first = self.put(self.workspace, 'missing')
        self.assertEqual(first.json['folders'], {'map-1': 'Plan', 'other': '字' * 80})
        self.workspace['maps'][0]['title'] = 'plan'
        second = self.put(self.workspace, first.json['revision'])
        self.assertEqual(second.json['folders'], first.json['folders'])
        self.assertEqual(self.client.get('/api/workspace').json['workspace'], self.workspace)

    def test_stale_writes_are_rejected_and_identical_retry_is_safe(self):
        first = self.put(self.workspace, 'missing')
        original_bytes = self.project.read_bytes()
        retry = self.put(self.workspace, 'missing')
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json['revision'], first.json['revision'])
        stale = copy.deepcopy(self.workspace)
        stale['maps'][0]['title'] = '较旧的修改'
        response = self.put(stale, 'missing')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json['code'], 'conflict')
        self.assertEqual(self.project.read_bytes(), original_bytes)

    def test_deleted_workspace_is_not_mistaken_for_a_successful_retry(self):
        revision = self.put(self.workspace, 'missing').json['revision']
        self.index.unlink()
        response = self.put(workspace_store.empty_workspace(), revision)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.index.exists())
        self.assertTrue(self.project.exists())

    def test_concurrent_writers_cannot_overwrite_each_other(self):
        revision = workspace_store.write_workspace(self.draft, self.workspace, 'missing')
        first = copy.deepcopy(self.workspace)
        second = copy.deepcopy(self.workspace)
        first['maps'][0]['title'] = '修改 A'
        second['maps'][0]['title'] = '修改 B'

        def write(data):
            try:
                workspace_store.write_workspace(self.draft, data, revision)
                return 'saved'
            except workspace_store.WorkspaceConflict:
                return 'conflict'

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(write, [first, second]))
        self.assertCountEqual(outcomes, ['saved', 'conflict'])
        loaded = workspace_store.read_workspace(self.draft)[0]
        self.assertIn(loaded['maps'][0]['title'], ['修改 A', '修改 B'])
        self.assertEqual(len(list(self.draft.glob('*/project.json'))), 1)

    def test_invalid_file_and_failed_replace_preserve_existing_data(self):
        self.draft.mkdir()
        self.index.write_bytes(b'{broken')
        self.assertEqual(self.client.get('/api/workspace').status_code, 500)
        self.assertEqual(self.put(self.workspace, 'missing').status_code, 400)
        self.assertEqual(self.index.read_bytes(), b'{broken')

        self.index.unlink()
        revision = workspace_store.write_workspace(self.draft, self.workspace, 'missing')
        before = self.project.read_bytes()
        changed = copy.deepcopy(self.workspace)
        changed['maps'][0]['title'] = '新标题'
        with patch('workspace_store.os.replace', side_effect=OSError('disk error')):
            self.assertEqual(self.put(changed, revision).status_code, 500)
        self.assertEqual(self.project.read_bytes(), before)
        self.assertFalse((self.draft / '新标题').exists())
        self.assertEqual(list(self.draft.rglob('*.tmp')), [])

    def test_rejects_duplicate_ids_and_credentials_in_persisted_settings(self):
        duplicate = copy.deepcopy(self.workspace)
        duplicate['maps'][0]['root']['children'][0]['id'] = 'root-1'
        self.assertEqual(self.put(duplicate, 'missing').status_code, 400)
        secret = copy.deepcopy(self.workspace)
        secret['model']['apiKey'] = 'should-not-be-persisted'
        self.assertEqual(self.put(secret, 'missing').status_code, 400)
        self.assertFalse(self.draft.exists())

    def test_preferences_round_trip_and_existing_files_remain_compatible(self):
        self.assertEqual(self.put(self.workspace, 'missing').status_code, 200)
        previous = self.client.get('/api/workspace').json
        updated = copy.deepcopy(previous['workspace'])
        updated['preferences'] = {'defaultView': 'outline', 'showHints': False}
        self.assertEqual(self.put(updated, previous['revision']).status_code, 200)
        self.assertEqual(self.client.get('/api/workspace').json['workspace']['preferences'], updated['preferences'])
        updated['preferences']['defaultView'] = 'unknown'
        self.assertEqual(self.put(updated, self.client.get('/api/workspace').json['revision']).status_code, 400)

    def test_model_providers_round_trip_without_persisting_secrets(self):
        updated = copy.deepcopy(self.workspace)
        updated['model'].update({
            'provider': 'local', 'localModel': 'minicpm5-2b',
            'ollama': {'baseUrl': 'http://127.0.0.1:11434/v1', 'model': 'local-ollama'},
            'openai': {'baseUrl': 'https://api.openai.com/v1', 'model': 'remote-model'},
        })
        saved = self.put(updated, 'missing')
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.client.get('/api/workspace').json['workspace']['model'], updated['model'])
        bad = copy.deepcopy(updated)
        bad['model']['openai']['apiKey'] = 'must-not-be-saved'
        self.assertEqual(self.put(bad, saved.json['revision']).status_code, 400)
        bad = copy.deepcopy(updated)
        bad['model']['openai']['baseUrl'] = 'http://example.com/v1'
        self.assertEqual(self.put(bad, saved.json['revision']).status_code, 400)
        self.assertNotIn('must-not-be-saved', self.index.read_text(encoding='utf-8'))

    def test_download_proxy_round_trip_and_validation(self):
        saved = self.put(self.workspace, 'missing')
        self.assertEqual(saved.status_code, 200)
        self.assertNotIn('downloadProxy', self.client.get('/api/workspace').json['workspace'])
        updated = copy.deepcopy(self.workspace)
        updated['downloadProxy'] = {'enabled': True, 'httpProxy': '127.0.0.1:7890', 'httpsProxy': ''}
        result = self.put(updated, saved.json['revision'])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.get('/api/workspace').json['workspace']['downloadProxy'], updated['downloadProxy'])
        bad = copy.deepcopy(updated)
        bad['downloadProxy']['httpsProxy'] = 'http://user:secret@localhost:7890'
        self.assertEqual(self.put(bad, result.json['revision']).status_code, 400)
        self.assertNotIn('secret', self.index.read_text(encoding='utf-8'))
        self.assertEqual(self.client.get('/api/workspace').json['workspace']['downloadProxy'], updated['downloadProxy'])

    def test_bridge_rejects_browser_origins_including_localhost(self):
        for origin in ("http://localhost", "https://example.com"):
            response = self.client.put('/api/workspace', json={}, headers={'Origin': origin})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_no_web_interface_or_project_files_are_served(self):
        for url in ("/", "/assets/app.js", "/favicon.ico", "/draft/.workspace.json", "/draft/hello/project.json"):
            self.assertEqual(self.client.get(url).status_code, 404)


if __name__ == '__main__':
    unittest.main()
