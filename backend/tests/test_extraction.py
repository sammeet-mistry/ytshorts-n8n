import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.news import extraction


def model_response(content):
    return SimpleNamespace(
        message=SimpleNamespace(content=content)
    )


def valid_result(confidence=0.82):
    return {
        "state": None,
        "city": None,
        "district": None,
        "event_date": None,
        "event_time": None,
        "event_timezone": None,
        "event_date_evidence": None,
        "event_time_evidence": None,
        "category": "Infrastructure/Transport",
        "event_description": "An infrastructure project was announced.",
        "location_reason": "The article identifies the event location.",
        "extraction_confidence": confidence,
    }


class ExtractionJsonTests(unittest.TestCase):
    def test_parses_json_with_markdown_fence(self):
        payload = valid_result()
        content = "Here is the result:\n```json\n" + json.dumps(payload) + "\n```"
        self.assertEqual(extraction.extract_json(content), payload)

    def test_rejects_empty_response(self):
        with self.assertRaisesRegex(ValueError, "empty response"):
            extraction.extract_json("  ")

    def test_confidence_must_be_numeric_and_in_range(self):
        self.assertTrue(extraction.has_valid_extraction_confidence(valid_result()))
        self.assertFalse(
            extraction.has_valid_extraction_confidence(
                {**valid_result(), "extraction_confidence": True}
            )
        )
        self.assertFalse(
            extraction.has_valid_extraction_confidence(
                {**valid_result(), "extraction_confidence": 1.2}
            )
        )
        self.assertFalse(
            extraction.has_valid_extraction_confidence(
                {key: value for key, value in valid_result().items()
                 if key != "extraction_confidence"}
            )
        )


class ExtractionRetryTests(unittest.TestCase):
    @patch("app.news.extraction.client.chat")
    def test_token_repeat_abort_uses_changed_settings_on_retry(self, mocked_chat):
        mocked_chat.side_effect = [
            RuntimeError("prediction aborted, token repeat limit reached"),
            RuntimeError("prediction aborted, token repeat limit reached"),
            model_response(json.dumps(valid_result())),
        ]

        result = extraction.call_extraction_model({
            "title": "Stalin writes to Centre to revoke wildlife clearance for Mekedatu project",
            "source": "Test source",
            "summary": "A short summary about the project.",
            "url": "https://example.com/story",
        })

        self.assertEqual(result["extraction_confidence"], 0.82)
        self.assertEqual(mocked_chat.call_count, 3)
        for call in mocked_chat.call_args_list:
            schema = call.kwargs["format"]
            self.assertIn("extraction_confidence", schema["required"])
            self.assertEqual(
                schema["properties"]["extraction_confidence"]["minimum"], 0
            )
            self.assertEqual(
                schema["properties"]["extraction_confidence"]["maximum"], 1
            )
        options = [call.kwargs["options"] for call in mocked_chat.call_args_list]
        self.assertEqual([item["num_predict"] for item in options], [256, 192, 160])
        self.assertEqual([item["temperature"] for item in options], [0, 0.1, 0.2])
        self.assertNotEqual(options[0], options[1])
        self.assertNotEqual(options[1], options[2])

    @patch("app.news.extraction.client.chat")
    def test_single_article_retries_malformed_json(self, mocked_chat):
        mocked_chat.side_effect = [
            model_response("not json"),
            model_response(json.dumps(valid_result())),
        ]

        result = extraction.call_extraction_model({
            "title": "A test infrastructure story",
            "source": "Test source",
            "summary": "A short summary.",
            "url": "https://example.com/story",
        })

        self.assertEqual(result["extraction_confidence"], 0.82)
        self.assertEqual(mocked_chat.call_count, 2)

    @patch("app.news.extraction.call_extraction_model")
    @patch("app.news.extraction.client.chat")
    def test_invalid_batch_item_retries_only_that_article(
        self, mocked_chat, mocked_single
    ):
        first = valid_result(0.91)
        second = valid_result()
        second.pop("extraction_confidence")

        mocked_chat.return_value = model_response(
            json.dumps({"results": [first, second]})
        )
        
        mocked_single.return_value = valid_result(0.77)

        articles = [
            {
                "title": "Rain disrupts transport in Mumbai",
                "summary": "Heavy rain in Maharashtra.",
            },
            {
                "title": "Infrastructure project announced in Bengaluru",
                "summary": "A project was announced in Karnataka.",
            },
        ]

        results = extraction.extract_article_batch(articles)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["extraction_confidence"], 0.91)
        self.assertEqual(results[1]["extraction_confidence"], 0.80)
        mocked_single.assert_called_once_with(articles[1])
        self.assertEqual(
            mocked_chat.call_args.kwargs["format"],
            extraction.EXTRACTION_BATCH_JSON_SCHEMA,
        )
        self.assertEqual(
            extraction.EXTRACTION_BATCH_JSON_SCHEMA["properties"]["results"]["items"],
            extraction.EXTRACTION_JSON_SCHEMA,
        )


if __name__ == "__main__":
    unittest.main()
