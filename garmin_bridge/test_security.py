import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import app
from security import claim_owner, bind_account, read_binding, RateLimit, minimize_export
from bootstrap import secure


class Security(unittest.TestCase):
    def test_account_binding_and_mismatch_preserves_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            auth=root/'auth.json'
            tokens=root/'tokens'
            tokens.mkdir()
            ledger=root/'imports.json'
            ledger.write_text('{"existing":true}')
            claim_owner(auth,'owner')
            bind_account(auth,Mock(profile_id=42),tokens)
            previous=auth.read_text()
            bind_account(auth,Mock(profile_id=42),tokens)
            token=tokens/'garmin_tokens.json'
            token.write_text('synthetic')
            with self.assertRaises(ValueError):
                bind_account(auth,Mock(profile_id=99),tokens)
            self.assertFalse(token.exists())
            self.assertEqual(auth.read_text(),previous)
            self.assertEqual(ledger.read_text(),'{"existing":true}')
            self.assertEqual(auth.stat().st_mode & 0o777,0o600)
            self.assertEqual(read_binding(auth)['owner'],'owner')

    def test_rate_limit(self):
        clock=Mock(return_value=10)
        limit=RateLimit(clock=clock)
        self.assertTrue(all(limit.allow() for _ in range(5)))
        self.assertFalse(limit.allow())
        clock.return_value=611
        self.assertTrue(limit.allow())

    def test_cache_automatic_cleanup(self):
        with patch.object(app,'downloads',{'expired':('x',b'x',0)}), patch.object(app,'preview',('n',[],0,'import')), patch.object(app,'mfa_pending',(None,None,0)):
            with patch.object(app.time,'monotonic',return_value=1000):
                app.BridgeServer.service_actions(None)
            self.assertFalse(app.downloads)
            self.assertIsNone(app.preview)
            self.assertIsNone(app.mfa_pending)

    def test_minimize_preserves_training_ids(self):
        self.assertEqual(minimize_export({'userId':1,'nested':[{'userProfilePk':2,'activityId':4,'deviceId':7,'workoutId':9}]}),
                         {'nested':[{'activityId':4,'deviceId':7,'workoutId':9}]})

    def test_migration_rejects_symlink_and_hardlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            file=path/'original'
            file.write_text('synthetic')
            link=path/'link'
            link.symlink_to(file)
            with self.assertRaises(RuntimeError):
                secure(link)
            link.unlink()
            link.hardlink_to(file)
            with self.assertRaises(RuntimeError):
                secure(link)
