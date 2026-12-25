from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape
from math import isfinite

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from invest_bot.config.settings import AppSettings
from invest_bot.dashboard.data_status import WatchlistDataStatus, build_snapshot_data_statuses, format_status_dates
from invest_bot.dashboard.report_favorites import ReportFavoritesStore
from invest_bot.dashboard.service import DashboardDataService, DatasetPreview, TestReportPreview
from invest_bot.dashboard.streamlit_charts import (
    RANGE_PRESET_OPTIONS,
    build_chart,
    preferred_chart_library,
    range_dates_for_preset,
)
from invest_bot.dashboard.streamlit_formatters import (
    compact_datetime,
    format_number,
    format_symbol_display,
    localize_reason,
    localize_report_summary_from_row,
    state_label,
)
from invest_bot.dashboard.streamlit_reports import build_strategy_summary_items, conflicting_directional_signals
from invest_bot.db.frame_storage import _parse_snapshot_date


@dataclass(frozen=True, slots=True)
class OverviewDataStatus:
    label: str
    detail: str
    report_date: date | None
    signal_date: date | None
    symbol_statuses: tuple[WatchlistDataStatus, ...] = ()


@dataclass(frozen=True, slots=True)
class OverviewTrustStatus:
    label: str
    detail: str
    report_date: date | None
    signal_date: date | None
    data_status: OverviewDataStatus


def render_overview_tab(
    snapshot,
    service: DashboardDataService,
    test_report: TestReportPreview | None,
    schedule_status,
    *,
    read_preview_frame,
    settings: AppSettings | None = None,
) -> None:
    previews = (*snapshot.raw_previews, *snapshot.processed_previews)
    names: dict[str, str] = {}
    for preview in previews:
        if preview.symbol and preview.row_count > 0:
            if preview.symbol not in names or preview.symbol_name:
                names[preview.symbol] = preview.symbol_name

    with st.container(key="home_research"):
        favorites = set()
        if settings is not None and settings.database_url.strip():
            try:
                favorites = ReportFavoritesStore(settings=settings).load_symbols()
            except SQLAlchemyError:
                st.warning("관심종목을 불러오지 못했습니다. 저장된 종목을 표시합니다.")
        symbols = sorted(favorites) + sorted(names.keys() - favorites)
        if not symbols:
            st.info("아직 확인할 종목이 없습니다. 데이터 갱신에서 종목의 가격과 수급을 수집해 주세요.")
            st.button("데이터 갱신 열기", on_click=_select_tab, args=("데이터 갱신",))
            return

        with st.container(key="home_research_columns"):
            picker, chart, evidence = st.columns([1, 3, 1.65], gap="medium")
            with picker, st.container(border=True, key="home_symbol_panel"):
                st.markdown("### 종목 선택")
                st.caption("관심종목을 목록 위에 표시합니다." if favorites else "데이터가 저장된 종목입니다.")
                symbol = _select_home_symbol(symbols, names, favorites)

            selected = {preview.name: preview for preview in previews if preview.symbol == symbol}
            report_rows = collect_latest_rows(
                [selected["market_reports"]] if "market_reports" in selected else [],
                read_preview_frame=read_preview_frame,
            )
            signal_rows = collect_latest_rows(
                [selected["golden_cross_signals"]] if "golden_cross_signals" in selected else [],
                read_preview_frame=read_preview_frame,
            )
            status, = build_snapshot_data_statuses(
                service, snapshot, symbols={symbol}, read_preview_frame=read_preview_frame,
            )
            trust = build_overview_trust_status(report_rows, signal_rows, test_report, symbol_statuses=[status])
            row = report_rows[0][1] if report_rows else None
            display_name = names.get(symbol) or symbol

            with chart, st.container(border=True, key="home_price_panel"):
                st.markdown(
                    f'<div class="research-symbol-heading"><h2 class="research-symbol">{escape(display_name)}</h2>'
                    f'<span>{escape(symbol if display_name != symbol else "")}</span></div>',
                    unsafe_allow_html=True,
                )
                _render_home_price_chart(selected, read_preview_frame=read_preview_frame)

            with evidence, st.container(border=True, key="home_evidence_panel"):
                st.markdown("### 판단 근거")
                _render_home_evidence(service, row, trust)

        with st.container(border=True, key="home_report_panel"):
            _render_home_report(service, row, signal_rows, symbol)

        with st.expander("데이터 기준일 및 다음 행동"):
            render_overview_trust_status(
                trust, schedule_status=schedule_status, analysis_created_at=status.analysis_created_at,
            )
            render_next_action_panel(schedule_status, test_report, trust)


def _select_home_symbol(symbols: list[str], names: dict[str, str], favorites: set[str]) -> str:
    key = "home_symbol_picker"
    previous = st.session_state.get("home_selected_symbol")
    if st.session_state.get(key) not in symbols:
        st.session_state[key] = previous if previous in symbols else symbols[0]

    def label(symbol: str) -> str:
        display = format_symbol_display(symbol, names.get(symbol, ""))
        return f"★ {display}" if symbol in favorites else display

    picker = st.radio if len(symbols) <= 7 else st.selectbox
    symbol = picker("리서치 종목", symbols, key=key, format_func=label, label_visibility="collapsed")
    st.session_state["home_selected_symbol"] = symbol
    return symbol


def _render_home_price_chart(previews: dict[str, DatasetPreview], *, read_preview_frame) -> None:
    for dataset, source in (("daily_prices", "가격 원본"), ("daily_prices_indicators", "저장된 분석 지표")):
        preview = previews.get(dataset)
        if preview is None:
            continue
        frame = read_preview_frame(preview)
        if frame is None or frame.empty:
            continue
        dates = next((frame[key] for key in ("date", "trade_date", "stck_bsop_date") if key in frame), None)
        closes = next((frame[key] for key in ("close", "stck_clpr") if key in frame), None)
        if dates is None or closes is None:
            continue
        price = pd.DataFrame({"date": dates.map(_parse_snapshot_date), "close": pd.to_numeric(closes, errors="coerce")})
        price = price.dropna().loc[lambda data: data["close"].map(isfinite)].sort_values("date")
        if not price.empty:
            break
    else:
        st.info("저장된 종가가 없습니다.")
        return

    latest = price.iloc[-1]
    st.markdown(
        f'<div class="research-price"><span>저장 종가</span><strong>{format_number(latest["close"])}원</strong></div>',
        unsafe_allow_html=True,
    )
    st.caption(f'{source} · {latest["date"].isoformat()} 기준')
    presets = {item.key: item.label for item in RANGE_PRESET_OPTIONS[:2]}
    period = st.radio("가격 조회 기간", list(presets), horizontal=True, format_func=presets.__getitem__,
                      label_visibility="collapsed", key="home_price_period")
    start, _ = range_dates_for_preset(period, min_date=price["date"].iloc[0], max_date=latest["date"])
    chart = build_chart(price[price["date"] >= start], "close_only", height=300)
    if chart is None:
        return
    if preferred_chart_library() == "plotly":
        chart.update_layout(
            template="plotly_white", font=dict(color="#344f4d"), showlegend=False,
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(l=12, r=12, t=12, b=24),
        )
        chart.update_xaxes(title=None, gridcolor="#ebe7dd", nticks=5, tickformat="%m/%d")
        chart.update_yaxes(title=None, gridcolor="#ebe7dd", nticks=5)
        st.plotly_chart(chart, width="stretch", theme=None, config={"responsive": True, "displayModeBar": False})
    else:
        st.altair_chart(chart.configure(background="white", title={"color": "#213d39"}).configure_axis(
            labelColor="#344f4d", titleColor="#344f4d", gridColor="#ebe7dd",
        ), width="stretch", theme=None)


def _render_home_evidence(service: DashboardDataService, row: pd.Series | None, trust: OverviewTrustStatus) -> None:
    if row is None:
        st.info("이 종목의 저장 리포트가 없습니다.")
    else:
        opinion = state_label(service, str(row.get("final_opinion", "unknown")))
        st.markdown(f'<div class="research-opinion">{escape(opinion)}</div>', unsafe_allow_html=True)
        st.caption(f"판단 기준일 {format_row_date(row) or '정보 없음'}")
        facts = (("추세", "trend_state"), ("수급", "investor_flow"), ("골든크로스", "golden_cross_signal"))
        for label, key in facts:
            value = state_label(service, str(row.get(key, "unknown")))
            st.markdown(f"**{label}** · {value}")
        has_conflict, _ = conflicting_directional_signals(row)
        if has_conflict:
            st.warning("저장된 전략 신호가 서로 엇갈립니다.")
    if trust.label == "기준일 확인됨":
        st.caption("원본과 판단 기준일이 확인되었습니다.")
    else:
        st.warning(trust.label)


def _render_home_report(service, row: pd.Series | None, signal_rows, symbol: str) -> None:
    report_tab, strategy_tab = st.tabs(["리포트", "전략 비교"])
    with report_tab:
        if row is None:
            st.caption("표시할 시장 리포트가 없습니다.")
        else:
            st.markdown("### 최신 시장 리포트")
            st.caption(f"판단 기준일 {format_row_date(row) or '정보 없음'}")
            summary = escape(localize_report_summary_from_row(service, row))
            st.markdown(f'<p class="research-summary">{summary}</p>', unsafe_allow_html=True)
    with strategy_tab:
        if signal_rows:
            signal = signal_rows[0][1]
            st.caption(
                f"저장 골든크로스 · {state_label(service, str(signal.get('signal', 'unknown')))} · "
                f"{format_row_date(signal) or '기준일 없음'}"
            )
        if row is not None:
            st.caption(f"리포트의 전략별 판단 · {format_row_date(row) or '기준일 없음'}")
            for item in build_strategy_summary_items(service, row):
                st.markdown(f"**{item['label']}** · {item['signal_label']}")
                st.caption(item["reason"])
        elif not signal_rows:
            st.caption("저장된 전략 신호가 없습니다.")
        st.button("이 종목의 저장 연구 열기", on_click=_open_strategy_research, args=(symbol,))


def _select_tab(tab_name: str) -> None:
    st.session_state["selected_tab"] = tab_name


def _open_strategy_research(symbol: str) -> None:
    st.session_state["report_view_kind"] = "전략 연구"
    st.session_state["report_view_kind_widget"] = "전략 연구"
    st.session_state["research_requested_symbol"] = symbol
    _select_tab("투자 리포트")


def collect_latest_rows(
    previews: list[DatasetPreview],
    *,
    read_preview_frame,
    limit: int = 8,
) -> list[tuple[DatasetPreview, pd.Series]]:
    rows: list[tuple[DatasetPreview, pd.Series]] = []
    for preview in previews[:limit]:
        frame = read_preview_frame(preview)
        if frame is None or frame.empty:
            continue
        rows.append((preview, latest_row(frame)))
    return rows


def latest_row(frame: pd.DataFrame) -> pd.Series:
    for column in ("date", "trade_date", "stck_bsop_date"):
        if column not in frame.columns:
            continue
        parsed_dates = pd.to_datetime(frame[column], errors="coerce")
        if parsed_dates.notna().any():
            return frame.loc[parsed_dates.idxmax()]
    return frame.iloc[-1]


def build_overview_trust_status(
    report_rows: list[tuple[DatasetPreview, pd.Series]],
    signal_rows: list[tuple[DatasetPreview, pd.Series]],
    test_report: TestReportPreview | None,
    *,
    today: date | None = None,
    symbol_statuses: list[WatchlistDataStatus] | None = None,
) -> OverviewTrustStatus:
    report_date = latest_row_date(report_rows)
    signal_date = latest_row_date(signal_rows)
    reference_today = today or date.today()
    latest_expected_date = latest_weekday(reference_today)
    data_status = build_overview_data_status(report_date, signal_date, latest_expected_date=latest_expected_date)
    if symbol_statuses:
        attention = [status for status in symbol_statuses if status.needs_update]
        if attention:
            priority = {"데이터 갱신 필요": 0, "기준일 불일치": 1, "분석 갱신 필요": 2}
            primary = min(attention, key=lambda status: priority.get(status.label, 3))
            detail = primary.detail + " 대상 종목: " + ", ".join(
                f"{status.symbol}({status.label})" for status in attention
            )
            data_status = OverviewDataStatus(
                primary.label, detail, report_date, signal_date, tuple(symbol_statuses),
            )
        else:
            data_status = OverviewDataStatus(
                "기준일 확인됨", "가격·수급 원본과 종목별 분석·신호·리포트 기준일이 확인되었습니다.",
                report_date, signal_date, tuple(symbol_statuses),
            )

    if test_report and test_report.failed:
        detail = "저장된 테스트 결과에 실패 항목이 있습니다. 투자 판단 전에 시스템 검증을 확인해 주세요."
        if data_status.label != "기준일 확인됨":
            detail = f"{detail} 또한 {data_status.detail}"
        return OverviewTrustStatus(
            label=f"테스트 실패 {test_report.failed}건",
            detail=detail,
            report_date=report_date,
            signal_date=signal_date,
            data_status=data_status,
        )
    return OverviewTrustStatus(
        label=data_status.label,
        detail=data_status.detail,
        report_date=report_date,
        signal_date=signal_date,
        data_status=data_status,
    )


def build_overview_data_status(
    report_date: date | None,
    signal_date: date | None,
    *,
    latest_expected_date: date,
) -> OverviewDataStatus:
    if report_date is None:
        return OverviewDataStatus(
            label="리포트 없음",
            detail="표시할 투자 리포트가 없습니다. 데이터 갱신에서 전체 파이프라인을 실행해 주세요.",
            report_date=None,
            signal_date=signal_date,
        )
    if report_date < latest_expected_date - timedelta(days=3):
        return OverviewDataStatus(
            label="기준일 확인 필요",
            detail=(
                f"최신 리포트 기준일은 {format_reference_date(report_date)}입니다. "
                "투자 판단 전에 데이터 갱신에서 최신 수집과 리포트 생성을 확인해 주세요."
            ),
            report_date=report_date,
            signal_date=signal_date,
        )
    if signal_date is None or signal_date != report_date:
        signal_detail = "전략 신호가 없습니다." if signal_date is None else f"전략 신호 기준일은 {format_reference_date(signal_date)}입니다."
        return OverviewDataStatus(
            label="기준일 불일치",
            detail=f"리포트 기준일은 {format_reference_date(report_date)}이고, {signal_detail} 두 결과를 함께 확인해 주세요.",
            report_date=report_date,
            signal_date=signal_date,
        )
    return OverviewDataStatus(
        label="기준일 확인됨",
        detail=f"리포트와 전략 신호의 기준일은 {format_reference_date(report_date)}입니다.",
        report_date=report_date,
        signal_date=signal_date,
    )


def latest_row_date(rows: list[tuple[DatasetPreview, pd.Series]]) -> date | None:
    dates: list[date] = []
    for _, row in rows:
        for column in ("date", "trade_date", "stck_bsop_date"):
            parsed = pd.to_datetime(row.get(column), errors="coerce")
            if not pd.isna(parsed):
                dates.append(parsed.date())
                break
    return max(dates) if dates else None


def latest_weekday(reference_date: date) -> date:
    while reference_date.weekday() >= 5:
        reference_date -= timedelta(days=1)
    return reference_date


def format_reference_date(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def render_overview_trust_status(
    status: OverviewTrustStatus,
    *,
    schedule_status,
    analysis_created_at: datetime | None,
) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">데이터 신뢰 상태</h3>', unsafe_allow_html=True)
        if status.label == "기준일 확인됨":
            st.info(f"데이터 상태 · {status.detail}")
        else:
            st.warning(f"데이터 확인 필요 · {status.detail}")

        if status.data_status.symbol_statuses:
            with st.expander("종목별 원본·판단 기준일"):
                for symbol_status in status.data_status.symbol_statuses:
                    st.caption(f"{symbol_status.symbol} · {symbol_status.label} · {format_status_dates(symbol_status)}")

        status_columns = st.columns(3)
        status_columns[0].metric("판단 기준일", format_market_reference_date(status.data_status))
        render_overview_timestamp_metric(
            status_columns[1], "마지막 수집 완료", format_collection_finished_at(schedule_status)
        )
        render_overview_timestamp_metric(
            status_columns[2], "마지막 분석 생성", format_processing_created_at(analysis_created_at)
        )

        if status.report_date != status.signal_date:
            st.caption(
                "리포트 기준일 "
                f"{format_reference_date(status.report_date) if status.report_date else '없음'} · "
                "전략 신호 기준일 "
                f"{format_reference_date(status.signal_date) if status.signal_date else '없음'}"
            )


def render_overview_timestamp_metric(column, label: str, timestamp: str) -> None:
    display_date, separator, display_time = timestamp.partition(" ")
    if separator and ":" in display_time:
        column.metric(label, display_date)
        column.caption(f"시각 {display_time}")
    else:
        column.metric(label, timestamp)


def format_market_reference_date(status: OverviewDataStatus) -> str:
    if status.report_date is not None and status.report_date == status.signal_date:
        return format_reference_date(status.report_date)
    if status.report_date is None and status.signal_date is None:
        return "정보 없음"
    return "기준일 불일치"


def format_collection_finished_at(schedule_status) -> str:
    if schedule_status is None:
        return "정보 없음"
    return compact_datetime(str(getattr(schedule_status, "last_finished_at", "")))


def format_processing_created_at(value: datetime | None) -> str:
    return compact_datetime(value.isoformat() if value is not None else "")


def latest_preview_created_at(previews: list[DatasetPreview]) -> datetime | None:
    values = [preview.created_at for preview in previews if preview.created_at is not None]
    return max(values) if values else None


def render_investor_briefing_metrics(snapshot, report_rows, signal_rows, trust_status: OverviewTrustStatus) -> None:
    buy_report_count = sum(1 for _, row in report_rows if str(row.get("final_opinion", "")).lower() == "buy")
    buy_signal_count = sum(1 for _, row in signal_rows if str(row.get("signal", "")).lower() == "buy")

    metric_columns = st.columns(4)
    metric_columns[0].metric("추적 데이터셋", len(snapshot.raw_previews) + len(snapshot.processed_previews))
    metric_columns[1].metric("리포트 종목", len(report_rows))
    metric_columns[2].metric("매수/관심 신호", buy_report_count + buy_signal_count)
    metric_columns[3].metric("데이터 상태", compact_trust_label(trust_status.label))


def compact_trust_label(label: str) -> str:
    return {
        "기준일 확인 필요": "확인 필요",
        "기준일 불일치": "불일치",
        "기준일 확인됨": "확인됨",
    }.get(label, label)


def render_today_briefing(report_rows, signal_rows, *, service: DashboardDataService, data_status=None) -> None:
    with st.container(border=True):
        st.markdown('<div class="eyebrow inline-eyebrow">오늘의 투자 브리핑</div>', unsafe_allow_html=True)
        st.markdown('<h3 class="section-title">먼저 확인할 종목과 판단 근거</h3>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-copy">최신 리포트와 신호에서 투자자가 바로 볼 만한 판단을 앞쪽에 모았습니다.</div>',
            unsafe_allow_html=True,
        )

        if not report_rows:
            st.info(data_status.detail if data_status and data_status.symbol_statuses else "아직 투자 리포트가 없습니다. 데이터 갱신에서 필요한 원본과 분석 단계를 확인해 주세요.")
            return

        primary_preview, primary_row = report_rows[0]
        symbol_label = format_symbol_display(str(primary_row.get("symbol", primary_preview.symbol)), str(primary_row.get("symbol_name", primary_preview.symbol_name)))
        opinion = state_label(service, str(primary_row.get("final_opinion", "hold")))
        trend = state_label(service, str(primary_row.get("trend_state", "neutral")))
        summary = localize_report_summary_from_row(service, primary_row)
        date_text = format_row_date(primary_row) or "날짜 정보 없음"

        st.markdown(
            f"""
            <div class="briefing-lead-card">
              <div class="briefing-symbol">{escape(symbol_label)}</div>
              <div class="briefing-summary">{escape(summary)}</div>
              <div class="briefing-meta-grid">
                <div><span>최종 의견</span><strong>{escape(opinion)}</strong></div>
                <div><span>추세</span><strong>{escape(trend)}</strong></div>
                <div><span>기준일</span><strong>{escape(date_text)}</strong></div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if signal_rows:
            _, signal_row = signal_rows[0]
            signal = state_label(service, str(signal_row.get("signal", "hold")))
            reason = localize_reason(str(signal_row.get("signal_reason", "")))
            st.caption(f"최신 전략 신호: {signal} · {reason}")


def render_watch_targets(report_rows, signal_rows, *, service: DashboardDataService) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">오늘 볼 만한 종목</h3>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-copy">매수 관점, 관심 관찰, 강한 신호가 있는 종목을 먼저 보여줍니다.</div>',
            unsafe_allow_html=True,
        )

        candidate_rows = select_watch_targets(report_rows, signal_rows)
        if not candidate_rows:
            st.caption("아직 우선 확인할 종목이 없습니다. 최신 리포트나 신호를 생성해 보세요.")
            return

        cards = []
        for preview, row, reason_key in candidate_rows[:4]:
            symbol_label = format_symbol_display(str(row.get("symbol", preview.symbol)), str(row.get("symbol_name", preview.symbol_name)))
            opinion = state_label(service, str(row.get("final_opinion", row.get("signal", "hold"))))
            reason = localize_report_summary_from_row(service, row) if "final_opinion" in row else localize_reason(str(row.get("signal_reason", "")))
            cards.append(
                f"""
                <div class="watch-target-card">
                  <div class="watch-target-reason">{escape(reason_key)}</div>
                  <strong>{escape(symbol_label)}</strong>
                  <span>{escape(opinion)}</span>
                  <p>{escape(reason)}</p>
                </div>
                """
            )
        st.markdown(f'<div class="watch-target-grid">{"".join(" ".join(card.splitlines()).strip() for card in cards)}</div>', unsafe_allow_html=True)
        if st.button("투자 리포트에서 후보 자세히 보기", key="overview_open_reports", width="stretch"):
            navigate_to_tab("투자 리포트")


def select_watch_targets(report_rows, signal_rows) -> list[tuple[DatasetPreview, pd.Series, str]]:
    candidates: list[tuple[DatasetPreview, pd.Series, str]] = []
    seen: set[str] = set()

    for preview, row in report_rows:
        symbol = str(row.get("symbol", preview.symbol))
        opinion = str(row.get("final_opinion", "")).lower()
        trend = str(row.get("trend_state", "")).lower()
        if opinion in {"buy", "watch"} or trend == "bullish":
            label = "매수 관점" if opinion == "buy" else "추세 관심"
            candidates.append((preview, row, label))
            seen.add(symbol)

    for preview, row in signal_rows:
        symbol = str(row.get("symbol", preview.symbol))
        if symbol in seen:
            continue
        signal = str(row.get("signal", "")).lower()
        if signal == "buy":
            candidates.append((preview, row, "전략 신호"))
            seen.add(symbol)

    return candidates


def render_next_action_panel(
    schedule_status,
    test_report: TestReportPreview | None,
    trust_status: OverviewTrustStatus,
) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">다음 행동</h3>', unsafe_allow_html=True)
        st.markdown('<div class="section-copy">신뢰 상태를 기준으로 우선순위가 높은 작업부터 안내합니다.</div>', unsafe_allow_html=True)

        actions = build_overview_next_actions(schedule_status, test_report, trust_status)

        for index, (title, copy, target_tab) in enumerate(actions):
            st.markdown(
                f"""
                <div class="next-action-item">
                  <strong>{escape(title)}</strong>
                  <p>{escape(copy)}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(f"{title} 열기", key=f"overview_next_action_{index}", width="stretch"):
                navigate_to_tab(target_tab)


def build_overview_next_actions(
    schedule_status,
    test_report: TestReportPreview | None,
    trust_status: OverviewTrustStatus,
) -> list[tuple[str, str, str]]:
    actions: list[tuple[str, str, str]] = []
    tests_failed = bool(test_report and test_report.failed)
    data_needs_attention = trust_status.data_status.label != "기준일 확인됨"
    schedule_needs_attention = schedule_status is None or not getattr(schedule_status, "log_exists", False)
    schedule_failed = schedule_collection_failed(schedule_status)

    if tests_failed:
        actions.append(("시스템 검증", "테스트 실패가 있으니 시스템 검증에서 실패 항목을 먼저 확인하세요.", "시스템 검증"))

    if data_needs_attention:
        labels = {status.label for status in trust_status.data_status.symbol_statuses if status.needs_update}
        title = "분석 갱신" if labels == {"분석 갱신 필요"} else "기준일 확인" if labels == {"기준일 불일치"} else "데이터 갱신"
        actions.append((title, trust_status.data_status.detail, "데이터 갱신"))
    elif schedule_needs_attention:
        actions.append(("데이터 갱신", "정기 수집 로그가 없습니다. 데이터 갱신에서 정기 수집 설정과 로그 경로를 확인하세요.", "데이터 갱신"))
    elif schedule_failed:
        actions.append(("수집 실패 확인", "최근 정기 수집에 실패가 있어 데이터 갱신에서 실패 종목을 다시 실행하세요.", "데이터 갱신"))
    elif not tests_failed:
        actions.append(("투자 리포트 확인", "데이터와 전략 신호의 기준일이 확인되었습니다. 투자 리포트에서 종목별 판단을 읽어보세요.", "투자 리포트"))

    if not tests_failed and not data_needs_attention and not schedule_needs_attention and not schedule_failed:
        actions.append(("백테스트", "관심 있는 전략은 백테스트에서 과거 성과를 확인하세요.", "백테스트"))

    return actions


def schedule_run_failed(schedule_status) -> bool:
    """Keep the latest run outcome across waiting/started log events."""
    if schedule_status is None:
        return False
    for entry in reversed(getattr(schedule_status, "recent_entries", ())):
        if entry.get("event") in {"collection_finished", "collection_failed"}:
            return entry["event"] == "collection_failed"
    if getattr(schedule_status, "last_event", "") == "collection_failed":
        return True
    failed_at = pd.to_datetime(getattr(schedule_status, "last_failed_at", ""), errors="coerce", utc=True)
    finished_at = pd.to_datetime(getattr(schedule_status, "last_finished_at", ""), errors="coerce", utc=True)
    return bool(pd.notna(failed_at) and (pd.isna(finished_at) or failed_at > finished_at))


def schedule_collection_failed(schedule_status) -> bool:
    return schedule_status is not None and (
        schedule_run_failed(schedule_status) or bool(getattr(schedule_status, "last_failed_count", 0))
    )


def schedule_failure_detail(schedule_status) -> str:
    if not schedule_run_failed(schedule_status):
        finished_at = compact_datetime(str(getattr(schedule_status, "last_finished_at", "")))
        return f"{finished_at} · 실패 종목 {schedule_status.last_failed_count}개 · 최근 수집 로그에서 상세를 확인하세요."
    failed_at = compact_datetime(str(getattr(schedule_status, "last_failed_at", "")))
    error = str(getattr(schedule_status, "last_error", "")).strip()
    details = [detail for detail in (failed_at, error) if detail]
    return " · ".join(details) or "최근 실패 상세가 기록되지 않았습니다."


def navigate_to_tab(tab_name: str) -> None:
    st.session_state.selected_tab = tab_name
    st.rerun()


def render_quick_start_panel() -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">처음 보는 순서</h3>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-copy">상태 확인부터 실행, 판단, 검증까지 한 흐름으로 이어집니다.</div>',
            unsafe_allow_html=True,
        )
        render_quick_start_cards()


def render_quick_start_cards() -> None:
    st.markdown(
        """
        <div class="quick-start-grid">
          <div class="quick-start-card">
            <span class="quick-start-step">1</span>
            <strong>상태 확인</strong>
            <p>홈에서 최신 리포트, 신호, 정기 수집 상태를 먼저 확인합니다.</p>
          </div>
          <div class="quick-start-card">
            <span class="quick-start-step">2</span>
            <strong>데이터 갱신</strong>
            <p>데이터 갱신에서 종목과 조회 기간을 고르고 필요한 작업만 실행합니다.</p>
          </div>
          <div class="quick-start-card">
            <span class="quick-start-step">3</span>
            <strong>판단 읽기</strong>
            <p>투자 리포트에서 한 종목씩 의견, 전략, 차트, 해석 모아보기를 봅니다.</p>
          </div>
          <div class="quick-start-card">
            <span class="quick-start-step">4</span>
            <strong>검증하기</strong>
            <p>백테스트와 시스템 검증에서 전략 결과와 테스트 실패 여부를 확인합니다.</p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_latest_signal_summary(
    signal_previews: list[DatasetPreview],
    service: DashboardDataService,
    *,
    read_preview_frame,
) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">최신 신호 요약</h3>', unsafe_allow_html=True)
        if not signal_previews:
            st.caption("생성된 골든크로스 신호가 없습니다.")
            return

        latest = signal_previews[0]
        frame = read_preview_frame(latest)
        if frame.empty:
            st.caption("신호 데이터가 비어 있습니다.")
            return

        row = latest_row(frame)
        symbol_label = format_symbol_display(latest.symbol, latest.symbol_name or str(row.get("symbol_name", "")))
        if symbol_label:
            st.caption(symbol_label)
        st.metric("대표 신호", state_label(service, str(row.get("signal", "hold"))))
        st.caption(localize_reason(str(row.get("signal_reason", ""))))


def render_latest_report_summary(
    report_previews: list[DatasetPreview],
    service: DashboardDataService,
    *,
    read_preview_frame,
) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">최신 리포트 카드</h3>', unsafe_allow_html=True)
        if not report_previews:
            st.caption("생성된 시장 리포트가 없습니다.")
            return

        latest = report_previews[0]
        frame = read_preview_frame(latest)
        if frame.empty:
            st.caption("리포트 데이터가 비어 있습니다.")
            return

        row = latest_row(frame)
        symbol_label = format_symbol_display(str(row.get("symbol", latest.symbol)), str(row.get("symbol_name", latest.symbol_name)))
        st.markdown(f"#### {symbol_label}")
        st.caption(localize_report_summary_from_row(service, row))
        badge_columns = st.columns(2)
        badge_columns[0].metric("최종 의견", state_label(service, str(row.get("final_opinion", "hold"))))
        badge_columns[1].metric("추세", state_label(service, str(row.get("trend_state", "neutral"))))


def format_row_date(row: pd.Series) -> str:
    for column in ("date", "trade_date", "stck_bsop_date"):
        parsed = pd.to_datetime(row.get(column), errors="coerce")
        if not pd.isna(parsed):
            return parsed.strftime("%Y-%m-%d")
    return ""


def render_schedule_status_summary(schedule_status) -> None:
    with st.container(border=True):
        st.markdown('<h3 class="section-title">정기 수집 요약</h3>', unsafe_allow_html=True)
        if not schedule_status.log_exists:
            st.caption("아직 정기 수집 로그가 없습니다. `run_scheduled_collection.py --once`로 첫 실행을 남겨보세요.")
            return

        cols = st.columns(2)
        run_failed = schedule_run_failed(schedule_status)
        last_run_at = getattr(schedule_status, "last_failed_at", "") if run_failed else schedule_status.last_finished_at
        cols[0].metric("마지막 실행", compact_datetime(last_run_at))
        cols[1].metric("다음 예정 시각", compact_datetime(schedule_status.next_run_at))
        failed = schedule_collection_failed(schedule_status)
        if run_failed:
            st.caption("최근 결과: 실패 · 실행 중단으로 완료 집계 없음")
        elif failed:
            st.caption(f"최근 결과: 일부 실패 · 성공 {schedule_status.last_success_count} · 실패 {schedule_status.last_failed_count}")
        elif not schedule_status.last_finished_at:
            st.caption("최근 결과: 완료 기록 없음")
        else:
            st.caption(f"최근 결과: 성공 · 성공 {schedule_status.last_success_count} · 실패 {schedule_status.last_failed_count}")
        if failed:
            st.warning(f"최근 정기 수집 실패 · {schedule_failure_detail(schedule_status)}")


def render_schedule_status_panel(schedule_status) -> None:
    with st.container(border=True):
        st.markdown("#### 정기 수집 상태")
        config_left, config_right, config_tail = st.columns(3)
        config_left.metric("대상 종목 수", len(schedule_status.schedule.symbols))
        config_right.metric("수집 주기(분)", schedule_status.schedule.interval_minutes)
        config_tail.metric("누적 로그 실행 수", schedule_status.total_logged_runs)

        st.caption(
            f"수집 일수 {schedule_status.schedule.days}일 · 시작 즉시 실행 {'예' if schedule_status.schedule.run_on_startup else '아니오'}"
        )

        latest_left, latest_right = st.columns(2)
        latest_left.markdown(f"**마지막 시작 시각**  \n{compact_datetime(schedule_status.last_started_at)}")
        latest_right.markdown(f"**마지막 종료 시각**  \n{compact_datetime(schedule_status.last_finished_at)}")

        if schedule_collection_failed(schedule_status):
            st.warning(f"최근 정기 수집 실패 · {schedule_failure_detail(schedule_status)}")

        next_run = compact_datetime(schedule_status.next_run_at)
        if schedule_status.next_run_at:
            st.info(f"다음 실행 예정 시각: {next_run}")
        elif not schedule_status.log_exists:
            st.warning("아직 정기 수집 실행 이력이 없습니다.")

        if schedule_status.recent_entries:
            recent_frame = pd.DataFrame(schedule_status.recent_entries)
            if st.toggle("최근 수집 로그 보기", key="toggle_schedule_logs"):
                st.dataframe(recent_frame, width="stretch", hide_index=True)
