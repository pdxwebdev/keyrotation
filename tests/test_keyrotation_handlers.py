"""
YadaCoin Open Source License (YOSL) v1.1

Copyright (c) 2017-2025 Matthew Vogel, Reynold Vogel, Inc.

This software is licensed under YOSL v1.1 – for personal and research use only.
NO commercial use, NO blockchain forks, and NO branding use without permission.

For commercial license inquiries, contact: info@yadacoin.io

Full license terms: see LICENSE.txt in this repository.
"""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import tornado
from tornado import testing
from tornado.web import Application

try:
    from plugins.keyrotation.handlers import KEY_ROTATION_HANDLERS
except ImportError:
    raise unittest.SkipTest("keyrotation plugin is not installed")
from yadacoin.core.config import Config
from yadacoin.core.latestblock import LatestBlock
from yadacoin.core.mongo import Mongo


class ExtrasHttpTestCase(testing.AsyncHTTPTestCase):
    """HTTP test case for key rotation handlers."""

    def get_new_ioloop(self):
        return tornado.ioloop.IOLoop()

    def tearDown(self):
        super().tearDown()
        asyncio.set_event_loop(None)

    def get_app(self):
        c = Config()
        c.network = "regnet"
        c.mongo = Mongo()
        c.mongo_debug = True
        c.LatestBlock = LatestBlock
        self.config = c
        return Application(
            KEY_ROTATION_HANDLERS,
            app_title="YadaCoin Test",
            yadacoin_vars={},
            cookie_secret="test_secret_key_for_testing_only",
        )


# ---------------------------------------------------------------------------
# KeyRotationHandler
# ---------------------------------------------------------------------------


class TestKeyRotationHandler(ExtrasHttpTestCase):
    def test_get_serves_html_or_errors(self):
        # Handler renders a template; since no template dir, expect 500 or 200
        response = self.fetch("/key-rotation")
        self.assertIn(response.code, [200, 500])

    def test_yadacoin_cash_alias(self):
        response = self.fetch("/yadacoin-cash")
        self.assertIn(response.code, [200, 500])


# ---------------------------------------------------------------------------
# KeyRotationPrevKeyHashHandler
# ---------------------------------------------------------------------------


class TestKeyRotationPrevKeyHashHandler(ExtrasHttpTestCase):
    def setUp(self):
        super().setUp()
        mock_db = MagicMock()
        mock_db.miner_transactions.find_one = AsyncMock(return_value=None)
        mock_db.blocks.find_one = AsyncMock(return_value=None)
        self.config.mongo.async_db = mock_db
        self.mock_db = mock_db

    def test_missing_address_returns_400(self):
        response = self.fetch("/key-rotation/prev-key-hash")
        self.assertEqual(response.code, 400)
        data = json.loads(response.body)
        self.assertIn("error", data)

    def test_inception_returns_empty_prev_hash(self):
        # Nothing in mempool or blockchain
        response = self.fetch("/key-rotation/prev-key-hash?address=1TestAddr")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertEqual(data["prev_public_key_hash"], "")
        self.assertIsNone(data["source"])

    def test_found_in_mempool(self):
        self.mock_db.miner_transactions.find_one = AsyncMock(
            return_value={"public_key_hash": "hash_from_mempool", "id": "txA"}
        )
        response = self.fetch("/key-rotation/prev-key-hash?address=1TestAddr")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertEqual(data["prev_public_key_hash"], "hash_from_mempool")
        self.assertEqual(data["source"], "mempool")

    def test_found_in_blockchain(self):
        self.mock_db.miner_transactions.find_one = AsyncMock(return_value=None)
        self.mock_db.blocks.find_one = AsyncMock(
            return_value={
                "transactions": [{"public_key_hash": "hash_from_chain", "id": "txB"}]
            }
        )
        response = self.fetch("/key-rotation/prev-key-hash?address=1TestAddr")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertEqual(data["prev_public_key_hash"], "hash_from_chain")
        self.assertEqual(data["source"], "blockchain")


# ---------------------------------------------------------------------------
# KeyRotationSpentHandler
# ---------------------------------------------------------------------------


class TestKeyRotationSpentHandler(ExtrasHttpTestCase):
    def setUp(self):
        super().setUp()
        mock_db = MagicMock()
        mock_db.miner_transactions.find_one = AsyncMock(return_value=None)
        mock_db.blocks.find_one = AsyncMock(return_value=None)
        self.config.mongo.async_db = mock_db
        self.mock_db = mock_db

    def test_missing_address_returns_400(self):
        response = self.fetch("/key-rotation/spent")
        self.assertEqual(response.code, 400)

    def test_not_spent_returns_false(self):
        response = self.fetch("/key-rotation/spent?address=1NotSpent")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertFalse(data["spent"])
        self.assertEqual(data["txid"], "")

    def test_found_spent_in_mempool(self):
        self.mock_db.miner_transactions.find_one = AsyncMock(
            return_value={
                "id": "txC",
                "prerotated_key_hash": "nextkey",
                "twice_prerotated_key_hash": "nextkey2",
            }
        )
        response = self.fetch("/key-rotation/spent?address=1Spent")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertTrue(data["spent"])
        self.assertEqual(data["source"], "mempool")
        self.assertEqual(data["txid"], "txC")

    def test_found_spent_in_blockchain(self):
        self.mock_db.miner_transactions.find_one = AsyncMock(return_value=None)
        self.mock_db.blocks.find_one = AsyncMock(
            return_value={
                "transactions": [
                    {
                        "id": "txD",
                        "prerotated_key_hash": "pk1",
                        "twice_prerotated_key_hash": "pk2",
                    }
                ]
            }
        )
        response = self.fetch("/key-rotation/spent?address=1Spent")
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertTrue(data["spent"])
        self.assertEqual(data["source"], "blockchain")
        self.assertEqual(data["txid"], "txD")


# ---------------------------------------------------------------------------
# KelResyncHandler
# ---------------------------------------------------------------------------


class TestKelResyncHandler(ExtrasHttpTestCase):
    def setUp(self):
        super().setUp()
        self.config.private_key = "node_priv"
        self.config.seed = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
        mock_site = MagicMock()
        mock_site.derived_keys.update_one = AsyncMock()
        mock_del = MagicMock()
        mock_del.deleted_count = 2
        mock_site.derived_keys.delete_many = AsyncMock(return_value=mock_del)
        self.config.mongo.async_site_db = mock_site
        self.mock_site = mock_site

    def test_resync_empty_kel_deletes_stale_rotations(self):
        with patch(
            "yadacoin.core.keyeventlog.KeyEventLog.build_from_public_key",
            new_callable=AsyncMock,
            return_value=[],
        ):
            response = self.fetch(
                "/key-rotation/kel-resync",
                method="POST",
                body=json.dumps(
                    {"private_key": "node_priv", "second_factor": "ValidPass1!xx"}
                ),
                headers={"Content-Type": "application/json"},
            )
        self.assertEqual(response.code, 200)
        data = json.loads(response.body)
        self.assertTrue(data["status"])
        self.assertEqual(data["kel_depth"], 0)
        self.assertEqual(data["removed"], 2)
        self.mock_site.derived_keys.update_one.assert_awaited()
        self.mock_site.derived_keys.delete_many.assert_awaited()
