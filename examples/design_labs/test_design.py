from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from incident import investigate
from recall_review import review
from replenish import draft


class DesignTests(TestCase):
    def test_branch_uses_only_required_probes(self):
        tools = {'traffic': lambda: 'global', 'upstream': lambda: 'down',
                 'rollout': lambda: self.fail('wrong branch')}
        self.assertEqual(investigate(tools), ('page provider liaison',
                                             {'traffic': 'global', 'upstream': 'down'}))
        self.assertEqual(investigate(tools, budget=1)[0], 'escalate')

    def test_untrusted_proposals(self):
        for proposal in ('restart', [], 'traffic'):
            with self.subTest(proposal=proposal):
                result, trace = investigate({'traffic': lambda: 'global'}, lambda _: proposal)
                self.assertEqual(result, 'escalate')
                self.assertLessEqual(len(trace), 1)

    def test_timeout_not_success(self):
        def unavailable():
            raise TimeoutError
        self.assertEqual(investigate({'traffic': unavailable}), ('escalate', {}))

    def test_approval_and_replay_across_connections(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'test.db'
            for units in (0, 51, True, 1.5):
                self.assertEqual(draft(db, 'tea', units, ('tea', units)), 'reject')
            self.assertEqual(draft(db, 'tea', 12, ('milk', 12)), 'review')
            self.assertFalse(db.exists())
            self.assertEqual(draft(db, 'tea', 12, ('tea', 12)), 'created')
            self.assertEqual(draft(db, 'tea', 20, ('tea', 12)), 'review')
            self.assertEqual(draft(db, 'tea', 20, ('tea', 20)), 'conflict')
            self.assertEqual(draft(db, 'tea', 12, ('tea', 12)), 'replayed')

    def test_cycle_shared_child_and_cutoff(self):
        graph = {'kit': (False, ['a', 'b']), 'a': (True, ['kit', 'b']), 'b': (True, [])}
        self.assertEqual(review('kit', graph.__getitem__, 2), (['a'], ['b']))
        self.assertEqual(review('kit', graph.__getitem__), (['a', 'b'], []))
        self.assertEqual(review('kit', graph.__getitem__, 0), ([], ['kit']))

    def test_missing_is_not_clear(self):
        self.assertEqual(review('unknown', {}.__getitem__), ([], ['unknown']))
