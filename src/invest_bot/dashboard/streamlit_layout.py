from __future__ import annotations

from html import escape

import streamlit as st

from invest_bot.dashboard.service import DashboardDataService
from invest_bot.db.frame_storage import DbFrameStorage
from invest_bot.dashboard.streamlit_preferences import render_dashboard_preferences_panel, sync_dashboard_preference_draft


TAB_META = {
    "홈": {
        "eyebrow": "",
        "title": "종목 리서치",
        "copy": "종목을 고르면 저장된 가격, 판단 근거, 전략 신호를 함께 볼 수 있습니다.",
    },
    "데이터 갱신": {
        "eyebrow": "",
        "title": "데이터 갱신",
        "copy": "저장 상태를 확인하고 필요한 단계만 실행합니다.",
    },
    "투자 리포트": {
        "eyebrow": "해석 · 근거 확인",
        "title": "시장 판단과 전략 연구를 확인합니다",
        "copy": "종목별 시장 리포트와 저장된 전략 비교 연구를 선택해 근거와 결과를 확인합니다.",
    },
    "관심종목": {
        "eyebrow": "저장한 종목",
        "title": "관심종목만 빠르게 다시 봅니다",
        "copy": "리포트에서 저장한 종목을 모아 최신 판단과 차트를 다시 확인합니다.",
    },
    "백테스트": {
        "eyebrow": "전략 검증",
        "title": "전략이 과거에 어떻게 움직였는지 검증합니다",
        "copy": "선택한 종목과 전략의 준비 상태를 확인하고 수익률, 거래 로그, 비교표를 봅니다.",
    },
    "데이터 보기": {
        "eyebrow": "원본 · 가공 데이터",
        "title": "숫자와 원본 데이터를 확인합니다",
        "copy": "종목별 데이터셋을 요약부터 보고 필요한 경우 차트, 표, 컬럼 설명까지 내려갑니다.",
    },
    "용어 해설": {
        "eyebrow": "쉬운 설명",
        "title": "낯선 용어를 바로 이해합니다",
        "copy": "리포트, 전략, 지표, 수급, 데이터 용어를 검색하고 읽는 법을 확인합니다.",
    },
    "시스템 검증": {
        "eyebrow": "테스트 상태",
        "title": "시스템이 정상인지 확인합니다",
        "copy": "저장된 테스트 결과와 실패 항목을 확인해 운영 화면의 신뢰도를 점검합니다.",
    },
}

TAB_NAMES = tuple(TAB_META.keys())
TAB_QUERY_PARAM = "tab"
TAB_ALIASES = {
    "상태판": "홈",
    "작업 실행": "데이터 갱신",
    "리포트 해석": "투자 리포트",
    "데이터 탐색": "데이터 보기",
    "검증": "시스템 검증",
}


def resolve_tab_name(tab_name: str | None) -> str:
    resolved = TAB_ALIASES.get(str(tab_name), str(tab_name))
    return resolved if resolved in TAB_META else "홈"


def read_tab_from_query_params() -> str:
    query_params = getattr(st, "query_params", None)
    if query_params is None:
        return "홈"
    try:
        raw_value = query_params.get(TAB_QUERY_PARAM)
    except (AttributeError, TypeError):
        return "홈"
    if isinstance(raw_value, list):
        raw_value = raw_value[0] if raw_value else None
    return resolve_tab_name(str(raw_value) if raw_value not in (None, "") else None)


def sync_tab_to_query_params(tab_name: str | None) -> None:
    query_params = getattr(st, "query_params", None)
    if query_params is None:
        return
    resolved_tab = resolve_tab_name(tab_name)
    try:
        if query_params.get(TAB_QUERY_PARAM) != resolved_tab:
            query_params[TAB_QUERY_PARAM] = resolved_tab
    except (AttributeError, TypeError):
        return


def render_sidebar(service: DashboardDataService, schedule_status) -> None:
    st.session_state.selected_tab = resolve_tab_name(st.session_state.get("selected_tab"))
    # This runs before a navigation button can call st.rerun(), preserving the active tab's widgets.
    sync_dashboard_preference_draft(st.session_state)
    with st.sidebar:
        st.markdown("## invest_bot")
        st.caption("데이터 갱신부터 투자 리포트, 백테스트까지 한 흐름으로 확인합니다.")
        for tab_name in TAB_NAMES:
            button_type = "primary" if st.session_state.selected_tab == tab_name else "secondary"
            if st.button(tab_name, width="stretch", type=button_type, key=f"nav_{tab_name}"):
                st.session_state.selected_tab = tab_name
                sync_tab_to_query_params(tab_name)
                st.rerun()

        st.divider()
        st.markdown(
            sidebar_storage_info_html(service),
            unsafe_allow_html=True,
        )

        if schedule_status is not None:
            st.markdown(
                f"""
                <div class="sidebar-info-card">
                  <div class="sidebar-info-title">정기 수집 상태</div>
                  <div class="sidebar-info-label">대상 종목 수</div>
                  <div class="sidebar-info-value">{len(schedule_status.schedule.symbols)}개</div>
                  <div class="sidebar-info-label">수집 주기</div>
                  <div class="sidebar-info-value">{schedule_status.schedule.interval_minutes}분</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.divider()
        render_dashboard_preferences_panel()


def sidebar_storage_info_html(service: DashboardDataService) -> str:
    storage = service.get_dataset_storage()
    if storage is None:
        details = (
            ("원본 데이터", str(service.raw_root)),
            ("분석 데이터", str(service.processed_root)),
        )
    else:
        description = "데이터베이스 스냅샷" if isinstance(storage, DbFrameStorage) else "연결된 저장소"
        details = (("원본·분석 데이터", description),)

    rows = "".join(
        f'<div class="sidebar-info-label">{escape(label)}</div>'
        f'<div class="sidebar-info-value">{escape(value)}</div>'
        for label, value in details
    )
    return f'<div class="sidebar-info-card"><div class="sidebar-info-title">데이터 저장 방식</div>{rows}</div>'


def render_header(selected_tab: str | None = None) -> None:
    tab_name = resolve_tab_name(selected_tab or st.session_state.get("selected_tab"))
    meta = TAB_META[tab_name]
    if tab_name in {"홈", "데이터 갱신"}:
        st.title(meta["title"])
        st.caption(meta["copy"])
        return
    st.markdown(
        f"""
        <div class="hero-shell compact-hero">
          <div class="eyebrow">{escape(meta["eyebrow"])}</div>
          <h1 class="hero-title">{escape(tab_name)}</h1>
          <div class="hero-copy">{escape(meta["copy"])}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_action_feedback() -> None:
    message = st.session_state.get("action_message")
    if not message:
        return

    message_type = st.session_state.get("action_message_type", "info")
    if message_type == "success":
        st.success(message)
    elif message_type == "warning":
        st.warning(message)
    elif message_type == "error":
        st.error(message)
    else:
        st.info(message)
