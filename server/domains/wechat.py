"""WeChat product-domain facade re-exported from the SmartDohub service."""
from __future__ import annotations

from server import service as _service

__all__ = [
    "safe_wechat_account_dir",
    "read_wechat_config",
    "update_wechat_config",
    "public_wechat_config",
    "unwrap_wechat_data",
    "normalize_wechat_account",
    "extract_wechat_list",
    "search_wechat_accounts",
    "normalize_wechat_article",
    "wechat_article_sort_value",
    "merge_wechat_articles",
    "write_wechat_account_files",
    "list_wechat_accounts",
    "list_wechat_metric_samples",
    "get_wechat_account",
    "public_wechat_run_state",
    "collect_wechat_articles",
    "get_wechat_article_record",
    "normalize_wechat_scene_rows",
    "normalize_wechat_dimension_rows",
    "normalize_wechat_jump_rows",
    "wechat_metric_msgid",
    "normalize_wechat_metric_article",
    "fetch_wechat_article_detail_metrics",
    "fetch_wechat_backend_metrics",
    "refresh_wechat_account_metrics",
    "fetch_wechat_article_content",
    "validate_wechat_article_url",
    "wechat_detail_field",
    "import_wechat_article_url",
    "wechat_article_lab_payload",
    "move_wechat_article_to_candidate",
    "move_wechat_article_to_script",
    "wechat_metric_actuals",
    "wechat_retro_paths_by_article_id",
    "annotate_wechat_retro_status",
    "create_wechat_article_retro_sample",
    "get_wechat_article_detail",
]


def __getattr__(name: str):
    if name in __all__:
        return getattr(_service, name)
    raise AttributeError(name)
