from pathlib import Path

from codex_telegram_notifier.usage import JsonUsageSource, UsageSnapshot


def test_json_usage_source_parses_codex_usage_aliases_when_file_exists(
    tmp_path: Path,
) -> None:
    # Given
    usage_file = tmp_path / "usage.json"
    usage_file.write_text(
        """
        {
          "used_tokens": 1200,
          "context_remaining": 8800,
          "context_window_size": 10000,
          "initialized_at": "2026-06-05T09:00:00+09:00",
          "reset_at": "2026-06-05T14:00:00+09:00"
        }
        """,
        encoding="utf-8",
    )
    source = JsonUsageSource(usage_file)

    # When
    snapshot = source.read()

    # Then
    assert snapshot == UsageSnapshot(
        used_tokens=1200,
        remaining_tokens=8800,
        token_limit=10000,
        initialized_at="2026-06-05T09:00:00+09:00",
        reset_at="2026-06-05T14:00:00+09:00",
        source=str(usage_file),
    )


def test_usage_snapshot_formats_human_readable_report_when_complete() -> None:
    # Given
    snapshot = UsageSnapshot(
        used_tokens=1200,
        remaining_tokens=8800,
        token_limit=10000,
        initialized_at="2026-06-05T09:00:00+09:00",
        reset_at="2026-06-05T14:00:00+09:00",
        source="fixture",
    )

    # When
    report = snapshot.format_report()

    # Then
    assert "📊 코덱스 사용량 알림" in report
    assert "🧮 사용 토큰: 1,200 / 10,000" in report
    assert "🧠 잔여 토큰: 8,800" in report
    assert "🕘 시작 시간: 2026-06-05T09:00:00+09:00" in report
    assert "🔄 초기화 시간: 2026-06-05T14:00:00+09:00" in report
