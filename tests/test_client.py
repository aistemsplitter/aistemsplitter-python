import json
import unittest

from aistemsplitter import AIStemSplitter, AIStemSplitterError


class ClientTest(unittest.TestCase):
    def test_get_credits_sends_bearer_auth_and_unwraps_data(self):
        requests = []

        def transport(method, url, headers, body):
            requests.append((method, url, headers, body))
            self.assertEqual(url, "https://api.aistemsplitter.org/v1/credits")
            self.assertEqual(method, "GET")
            self.assertEqual(headers["Authorization"], "Bearer ast_test_123")
            return 200, {"Content-Type": "application/json"}, {
                "success": True,
                "data": {"balance": 6200, "unit": "seconds"},
            }

        client = AIStemSplitter("ast_test_123", transport=transport)
        credits = client.get_credits()

        self.assertEqual(len(requests), 1)
        self.assertEqual(credits["balance"], 6200)
        self.assertEqual(credits["unit"], "seconds")

    def test_create_split_sends_body_and_idempotency_key(self):
        captured = {}

        def transport(method, url, headers, body):
            captured["body"] = json.loads(body.decode("utf-8"))
            self.assertEqual(url, "https://api.example.test/v1/audio/splits")
            self.assertEqual(headers["Idempotency-Key"], "retry-001")
            return 200, {"Content-Type": "application/json"}, {
                "success": True,
                "data": {
                    "id": "split_123",
                    "status": "queued",
                    "creditsUsed": 214,
                    "createdAt": "2026-05-03T10:20:30.000Z",
                },
            }

        client = AIStemSplitter(
            "ast_test_123",
            base_url="https://api.example.test/v1/",
            transport=transport,
        )
        split = client.create_split(
            {
                "input": {
                    "type": "direct_url",
                    "url": "https://example.com/song.mp3",
                },
                "stemModel": "6s",
            },
            idempotency_key="retry-001",
        )

        self.assertEqual(split["id"], "split_123")
        self.assertEqual(captured["body"]["stemModel"], "6s")
        self.assertEqual(captured["body"]["input"]["type"], "direct_url")

    def test_upload_audio_creates_reservation_and_returns_split_input(self):
        calls = []

        def transport(method, url, headers, body):
            calls.append((method, url, headers, body))
            if url == "https://api.aistemsplitter.org/v1/audio/uploads":
                payload = json.loads(body.decode("utf-8"))
                self.assertEqual(payload["filename"], "song.mp3")
                self.assertEqual(payload["contentType"], "audio/mpeg")
                self.assertEqual(payload["contentLength"], 5)
                return 200, {"Content-Type": "application/json"}, {
                    "success": True,
                    "data": {
                        "uploadId": "upl_123",
                        "uploadUrl": "https://upload.example.com",
                        "uploadHeaders": {"X-Upload-Token": "token_123"},
                        "expiresAt": "2026-05-03T10:25:30.000Z",
                    },
                }

            self.assertEqual(url, "https://upload.example.com")
            self.assertEqual(method, "POST")
            self.assertEqual(headers["X-Upload-Token"], "token_123")
            self.assertEqual(headers["Content-Type"], "audio/mpeg")
            self.assertEqual(body, b"12345")
            return 200, {"Content-Type": "application/json"}, {
                "success": True,
                "data": {
                    "url": "https://cdn.example.com/audio/api/key_123/upl_123/song.mp3",
                    "key": "audio/api/key_123/upl_123/song.mp3",
                },
            }

        client = AIStemSplitter("ast_test_123", transport=transport)
        upload = client.upload_audio(
            b"12345",
            filename="song.mp3",
            content_type="audio/mpeg",
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(upload["input"]["uploadId"], "upl_123")
        self.assertEqual(
            upload["input"]["fileUrl"],
            "https://cdn.example.com/audio/api/key_123/upl_123/song.mp3",
        )

    def test_get_split_fetches_split_by_id(self):
        def transport(method, url, headers, body):
            self.assertEqual(
                url,
                "https://api.aistemsplitter.org/v1/audio/splits/split_123",
            )
            return 200, {"Content-Type": "application/json"}, {
                "success": True,
                "data": {
                    "id": "split_123",
                    "status": "succeeded",
                    "stemModel": "6s",
                    "filename": "song.mp3",
                    "durationSeconds": 214,
                    "creditsUsed": 214,
                    "createdAt": "2026-05-03T10:20:30.000Z",
                    "updatedAt": "2026-05-03T10:22:01.000Z",
                    "stems": {"vocals": "https://cdn.example.com/vocals.mp3"},
                    "error": None,
                },
            }

        split = AIStemSplitter("ast_test_123", transport=transport).get_split(
            "split_123"
        )

        self.assertEqual(split["status"], "succeeded")
        self.assertEqual(split["stems"]["vocals"], "https://cdn.example.com/vocals.mp3")

    def test_wait_for_split_polls_until_terminal_status(self):
        attempts = {"count": 0}

        def transport(method, url, headers, body):
            attempts["count"] += 1
            return 200, {"Content-Type": "application/json"}, {
                "success": True,
                "data": {
                    "id": "split_123",
                    "status": "processing" if attempts["count"] == 1 else "succeeded",
                    "stemModel": "6s",
                    "filename": "song.mp3",
                    "durationSeconds": 214,
                    "creditsUsed": 214,
                    "createdAt": "2026-05-03T10:20:30.000Z",
                    "updatedAt": "2026-05-03T10:22:01.000Z",
                    "error": None,
                },
            }

        split = AIStemSplitter(
            "ast_test_123",
            transport=transport,
            sleep=lambda _seconds: None,
        ).wait_for_split("split_123", timeout=1, interval=0.001)

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(split["status"], "succeeded")

    def test_api_errors_raise_typed_error(self):
        def transport(method, url, headers, body):
            return 401, {"Content-Type": "application/json"}, {
                "success": False,
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "Missing or invalid API key",
                },
            }

        client = AIStemSplitter("ast_test_123", transport=transport)

        with self.assertRaises(AIStemSplitterError) as raised:
            client.get_credits()

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.code, "UNAUTHORIZED")


if __name__ == "__main__":
    unittest.main()
