from __future__ import annotations

import unittest

from server.collectors.douyin.upstream.crawlers.douyin.web.utils import SecUserIdFetcher
from server.collectors.douyin.upstream.crawlers.utils.api_exceptions import APIResponseError


class DouyinUrlParserTests(unittest.TestCase):
    def test_extracts_user_id_from_direct_user_path(self):
        self.assertEqual(
            "MS4wLjABAAAATEST_user-id",
            SecUserIdFetcher._extract_sec_user_id_from_url(
                "https://www.douyin.com/user/MS4wLjABAAAATEST_user-id?from_tab_name=main"
            ),
        )

    def test_extracts_user_id_from_redirect_query(self):
        self.assertEqual(
            "MS4wLjABAAAATEST_user-id",
            SecUserIdFetcher._extract_sec_user_id_from_url(
                "https://www.douyin.com/share/user?sec_uid=MS4wLjABAAAATEST_user-id"
            ),
        )

    def test_upstream_error_preserves_message(self):
        error = APIResponseError("接口返回异常")
        self.assertEqual("接口返回异常", str(error))
        self.assertIn("接口返回异常", error.display_error())


if __name__ == "__main__":
    unittest.main()
