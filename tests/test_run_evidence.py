import unittest
from lab.pages import REPO
from lab.verify_refresh import require_run


class CompletedRefreshTests(unittest.TestCase):
    def test_bind_trigger_repository_workflow_and_completion(self):
        run = {'repository': {'full_name': REPO}, 'head_branch': 'main', 'path': '.github/workflows/research.yml',
               'status': 'completed', 'conclusion': 'success', 'event': 'workflow_dispatch'}
        require_run(run)
        require_run(run | {'event': 'schedule'})
        for change in ({'repository': {'full_name': 'other/project'}}, {'head_branch': 'preview'},
                       {'path': '.github/workflows/verify-refresh.yml'}, {'event': 'push'},
                       {'status': 'in_progress'}, {'conclusion': 'cancelled'}):
            with self.assertRaises(ValueError):
                require_run(run | change)
