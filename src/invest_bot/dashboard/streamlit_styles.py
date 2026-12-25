from __future__ import annotations

import streamlit as st


def apply_custom_style() -> None:
    st.markdown(
        """
        <style>
        html,
        body,
        [data-testid="stAppViewContainer"] {
            --app-bg: #050816;
            --app-panel: #111827;
            --app-panel-elevated: #1e293b;
            --app-panel-soft: #0f172a;
            --app-border: rgba(203, 213, 225, 0.32);
            --app-border-strong: rgba(203, 213, 225, 0.48);
            --app-text: #f8fafc;
            --app-text-muted: #cbd5e1;
            --app-text-soft: #e2e8f0;
            --app-accent: #38bdf8;
            --app-accent-strong: #0ea5e9;
            --app-success-bg: rgba(34, 197, 94, 0.28);
            --app-success-text: #f8fafc;
            --app-danger-bg: rgba(248, 113, 113, 0.30);
            --app-danger-text: #fff7f7;
            --app-neutral-bg: rgba(148, 163, 184, 0.28);
            --app-neutral-text: #f8fafc;
            --font-ui: "Pretendard", "Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", "Apple Gothic", "Nanum Gothic", "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
            --font-label: "Pretendard", "Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", "Segoe UI", "Inter", "IBM Plex Sans", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
            background:
                radial-gradient(circle at top left, rgba(56, 189, 248, 0.14), transparent 26%),
                radial-gradient(circle at top right, rgba(14, 165, 233, 0.12), transparent 22%),
                linear-gradient(180deg, #020617 0%, #050816 48%, #0f172a 100%);
        }

        [data-testid="stAppViewContainer"],
        [data-testid="stAppViewContainer"] p,
        [data-testid="stAppViewContainer"] div,
        [data-testid="stAppViewContainer"] span,
        [data-testid="stAppViewContainer"] label,
        [data-testid="stAppViewContainer"] h1,
        [data-testid="stAppViewContainer"] h2,
        [data-testid="stAppViewContainer"] h3,
        [data-testid="stAppViewContainer"] h4,
        [data-testid="stAppViewContainer"] h5,
        [data-testid="stAppViewContainer"] h6,
        [data-testid="stAppViewContainer"] button,
        [data-testid="stSidebar"],
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] div,
        [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] h4,
        [data-testid="stSidebar"] h5,
        [data-testid="stSidebar"] h6,
        [data-testid="stSidebar"] button {
            font-family: var(--font-ui);
            color: var(--app-text);
        }

        /* Match the app's auxiliary label floor without styling plot data or icons. */
        [data-testid="stPlotlyChart"] text.legendtext,
        [data-testid="stPlotlyChart"] g[class$="tick"] > text {
            font-size: 0.8rem !important;
        }

        .material-symbols-rounded,
        .material-symbols-outlined,
        .material-icons,
        [class*="material-symbols"],
        [data-testid="stIconMaterial"],
        [data-testid="stExpandSidebarButton"],
        [data-testid="stExpandSidebarButton"] *,
        [data-testid="stSidebarCollapseButton"] span,
        [data-testid="stSidebarNavCollapseButton"] span,
        [data-testid="stStatusWidget"] [data-testid="stIconMaterial"],
        [data-testid="stExpanderIconCheck"],
        [data-testid="stExpanderIconError"] {
            font-family: "Material Symbols Rounded", "Material Symbols Outlined", "Material Icons" !important;
            font-weight: normal !important;
            font-style: normal !important;
            font-size: 1.25rem !important;
            line-height: 1 !important;
            letter-spacing: normal !important;
            text-transform: none !important;
            display: inline-block !important;
            white-space: nowrap !important;
            word-wrap: normal !important;
            direction: ltr !important;
            -webkit-font-smoothing: antialiased !important;
            font-feature-settings: "liga" !important;
            -webkit-font-feature-settings: "liga" !important;
            font-variation-settings:
                "FILL" 0,
                "wght" 400,
                "GRAD" 0,
                "opsz" 24;
        }

        /* Older Streamlit builds can expose the icon test-id/ligature as text. */
        [data-testid="stStatusWidget"] [data-testid="stIconMaterial"],
        [data-testid="stExpanderIconError"] {
            font-size: 0 !important;
            width: 1.25rem;
            overflow: hidden;
        }

        /*
         * Streamlit status/expander chevrons are Material ligature text internally.
         * Keep this explicit selector after app-wide typography rules so icon names
         * such as keyboard_arrow_down never become visible text.
         */
        [data-testid="stExpander"] [data-testid="stIconMaterial"] {
            font-family: "Material Symbols Rounded", "Material Symbols Outlined", "Material Icons" !important;
            font-feature-settings: "liga" !important;
            -webkit-font-feature-settings: "liga" !important;
        }

        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f172a 0%, #111827 100%);
            border-right: 1px solid var(--app-border-strong);
        }

        [data-testid="stSidebar"] * {
            color: var(--app-text);
        }

        [data-testid="stSidebar"] .stButton > button {
            width: 100%;
            justify-content: flex-start;
            padding: 0.34rem 0.1rem 0.34rem 0.72rem;
            border-radius: 0;
            border: 0;
            border-left: 2px solid transparent;
            background: transparent;
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-weight: 700;
            box-shadow: none;
            transition: border-color 0.16s ease, color 0.16s ease, padding-left 0.16s ease;
        }

        [data-testid="stSidebar"] .stButton > button:hover {
            border-left-color: rgba(56, 189, 248, 0.52);
            background: transparent;
            color: #f8fafc;
            padding-left: 0.86rem;
        }

        [data-testid="stSidebar"] .stButton > button:focus-visible,
        [data-testid="stAppViewContainer"] .stButton > button:focus-visible,
        button[data-baseweb="tab"]:focus-visible {
            outline: 2px solid var(--app-accent);
            outline-offset: 2px;
            box-shadow: 0 0 0 4px rgba(56, 189, 248, 0.24);
        }

        /* Keep primary labels readable without changing the dark sidebar buttons. */
        [data-testid="stMain"] .stButton > button[kind="primary"]:enabled,
        [data-testid="stMain"] .stButton > button[kind="primary"]:enabled p,
        [data-testid="stMain"] .stButton > button[kind="primary"]:enabled span {
            color: var(--app-bg);
        }

        [data-testid="stSidebar"] .stButton > button[kind="primary"] {
            background: transparent;
            border-left-color: rgba(56, 189, 248, 0.92);
            color: #f8fafc;
        }

        [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
            background: transparent;
            color: #ffffff;
        }

        [data-testid="stMain"]:has(.st-key-home_research) {
            --app-bg: #f6f4ed;
            --app-panel: #fffefb;
            --app-panel-elevated: #ebeee7;
            --app-panel-soft: #f0f1e9;
            --app-border: #d6dbd2;
            --app-border-strong: #a6b4a6;
            --app-text: #182f2c;
            --app-text-muted: #4d645f;
            --app-text-soft: #344f4d;
            --app-accent: #076455;
            background: var(--app-bg);
        }

        [data-testid="stApp"]:has(.st-key-home_research) [data-testid="stHeader"] {
            background: #f6f4ed;
        }

        [data-testid="stApp"]:has(.st-key-home_research) [data-testid="stHeader"] button,
        [data-testid="stApp"]:has(.st-key-home_research) [data-testid="stHeader"] button span {
            color: #182f2c;
        }

        [data-testid="stMain"]:has(.st-key-home_research, .st-key-refresh_overview) [data-testid="stMainBlockContainer"] {
            padding-top: 4.6rem;
        }

        .st-key-home_symbol_panel,
        .st-key-home_price_panel,
        .st-key-home_evidence_panel,
        .st-key-home_report_panel {
            background: var(--app-panel);
            border-color: var(--app-border);
        }

        .st-key-home_research [data-baseweb="select"] > div,
        .st-key-home_research .stButton > button,
        .st-key-home_research details {
            color: var(--app-text);
            background: var(--app-panel);
            border-color: var(--app-border-strong);
        }

        [data-testid="stMain"]:has(.st-key-home_research) [data-testid="stCaptionContainer"] {
            opacity: 1;
        }

        [data-testid="stMain"]:has(.st-key-home_research) [data-testid="stCaptionContainer"] p {
            color: var(--app-text-muted);
        }

        .st-key-home_research [data-testid="stAlert"] p {
            color: var(--app-text);
        }

        .st-key-home_research [data-baseweb="tab-list"] {
            padding: 0;
            background: var(--app-panel);
            border: 0;
            border-bottom: 1px solid var(--app-border);
            border-radius: 0;
        }

        .st-key-home_research [data-baseweb="tab"] {
            height: 2.6rem;
            background: transparent;
            box-shadow: none;
            border: 1px solid transparent;
            border-radius: 0.4rem;
        }

        .st-key-home_research [data-baseweb="tab"]:hover,
        .st-key-home_research [data-baseweb="tab"][aria-selected="true"] {
            background: #e8f2eb;
            border-color: #a6b4a6;
        }

        .st-key-home_research [data-baseweb="tab"][aria-selected="true"] p,
        .st-key-home_research .research-opinion {
            color: var(--app-accent);
            font-weight: 750;
        }

        .st-key-home_research label[data-baseweb="radio"] {
            padding: 0.25rem;
            border-radius: 0.35rem;
        }

        .st-key-home_research label[data-baseweb="radio"]:has(input:checked) {
            background: #e8f2eb;
        }

        .research-symbol-heading,
        .research-price {
            display: flex;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 0.35rem 0.7rem;
        }

        .st-key-home_research .research-symbol-heading > span,
        .st-key-home_research .research-price > span {
            color: var(--app-text-muted);
            font-size: 0.85rem;
        }

        .st-key-home_research .research-symbol {
            margin: 0;
            padding: 0;
            font-size: clamp(1.4rem, 3vw, 2.2rem);
            overflow-wrap: anywhere;
        }

        .st-key-home_research .research-price strong {
            font-size: clamp(1.65rem, 3vw, 2.35rem);
            font-weight: 760;
            font-variant-numeric: tabular-nums;
            letter-spacing: -0.04em;
            line-height: 1.1;
        }

        .st-key-home_research .next-action-item {
            background: var(--app-panel-soft);
            border-color: var(--app-border);
        }

        @media (max-width: 1100px) {
            .st-key-home_research_columns [data-testid="stHorizontalBlock"] {
                flex-direction: column;
                align-items: stretch;
            }
            .st-key-home_research_columns [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                width: 100%;
                flex: 1 1 auto;
            }
        }

        .refresh-stage-list {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.75rem;
            padding: 0;
            margin: 0 0 0.85rem;
            list-style: none;
        }

        .refresh-stage {
            min-width: 0;
            padding: 0.85rem 1rem;
            border: 1px solid var(--app-border);
            border-top: 3px solid #64748b;
            border-radius: 0.65rem;
            background: var(--app-panel);
            overflow-wrap: anywhere;
        }

        .refresh-stage.is-ready {
            border-top-color: #2dd4bf;
        }

        .refresh-stage.needs-review {
            border-top-color: #fbbf24;
        }

        .refresh-stage-list h4 {
            margin: 0 0 0.25rem;
            padding: 0;
            font-size: 1rem;
        }

        .refresh-stage-list .is-ready strong {
            color: #99f6e4;
        }

        .refresh-stage-list .needs-review strong {
            color: #fde68a;
        }

        .refresh-stage-list p {
            margin: 0.25rem 0 0;
            font-size: 0.85rem;
            color: var(--app-text-muted);
        }

        .hero-shell {
            padding: 1.4rem 1.6rem;
            border-radius: 1.4rem;
            background: linear-gradient(180deg, rgba(17, 24, 39, 0.98), rgba(15, 23, 42, 0.96));
            border: 1px solid var(--app-border-strong);
            box-shadow: 0 18px 36px rgba(2, 6, 23, 0.34);
            margin-bottom: 1rem;
        }

        .eyebrow {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            padding: 0.28rem 0.7rem;
            border-radius: 999px;
            font-family: var(--font-label);
            font-size: 0.82rem;
            font-weight: 700;
            color: #f8fafc;
            background: rgba(14, 165, 233, 0.24);
            border: 1px solid rgba(56, 189, 248, 0.42);
            margin-bottom: 0.75rem;
        }

        .hero-title {
            font-family: var(--font-ui);
            font-size: 2.2rem;
            line-height: 1.05;
            margin: 0;
            color: #f8fafc;
            letter-spacing: -0.035em;
        }

        .hero-copy {
            margin-top: 0.75rem;
            color: var(--app-text-soft);
            font-size: 0.98rem;
        }

        .compact-hero {
            padding: 0.75rem 1rem;
            margin-bottom: 0.65rem;
            box-shadow: none;
        }

        .compact-hero .eyebrow {
            margin-bottom: 0.35rem;
        }

        .compact-hero .hero-title {
            font-size: clamp(1.4rem, 2.6vw, 1.75rem);
        }

        .compact-hero .hero-copy {
            max-width: 54rem;
            margin-top: 0.4rem;
            font-size: 0.94rem;
        }

        .quick-start-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.9rem;
        }

        .quick-start-card {
            padding: 0.8rem 0.85rem;
            border-radius: 0.9rem;
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(203, 213, 225, 0.22);
        }

        .quick-start-card strong {
            display: block;
            margin-top: 0.45rem;
            color: #f8fafc;
            font-size: 0.95rem;
        }

        .quick-start-card p {
            margin: 0.35rem 0 0 0;
            color: var(--app-text-muted);
            font-size: 0.9rem;
            line-height: 1.48;
        }

        .quick-start-step {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.55rem;
            height: 1.55rem;
            border-radius: 0.55rem;
            background: rgba(56, 189, 248, 0.18);
            border: 1px solid rgba(56, 189, 248, 0.34);
            color: #e0f2fe;
            font-family: var(--font-label);
            font-size: 0.82rem;
            font-weight: 800;
        }

        .inline-eyebrow {
            margin-bottom: 0.65rem;
        }

        .briefing-lead-card {
            margin-top: 0.95rem;
            padding: 1rem;
            border-radius: 1rem;
            background: rgba(2, 6, 23, 0.38);
            border: 1px solid rgba(203, 213, 225, 0.22);
        }

        .briefing-symbol {
            color: #f8fafc;
            font-family: var(--font-ui);
            font-size: 1.25rem;
            font-weight: 800;
            letter-spacing: -0.025em;
        }

        .briefing-summary {
            margin-top: 0.45rem;
            color: var(--app-text-soft);
            font-size: 0.94rem;
            line-height: 1.58;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        .briefing-meta-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.55rem;
            margin-top: 0.85rem;
        }

        .briefing-meta-grid div,
        .next-action-item,
        .watch-target-card {
            border-radius: 0.8rem;
            background: rgba(15, 23, 42, 0.76);
            border: 1px solid rgba(203, 213, 225, 0.20);
        }

        .briefing-meta-grid div {
            padding: 0.65rem;
        }

        .briefing-meta-grid span,
        .watch-target-reason {
            display: block;
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 700;
        }

        .briefing-meta-grid strong {
            display: block;
            margin-top: 0.22rem;
            color: #f8fafc;
            font-size: 0.92rem;
        }

        .watch-target-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.9rem;
        }

        .watch-target-card {
            padding: 0.82rem;
        }

        .watch-target-card strong {
            display: block;
            margin-top: 0.32rem;
            color: #f8fafc;
            font-size: 0.98rem;
        }

        .watch-target-card span {
            display: inline-block;
            margin-top: 0.35rem;
            border-radius: 999px;
            padding: 0.18rem 0.48rem;
            color: #e0f2fe;
            background: rgba(56, 189, 248, 0.16);
            border: 1px solid rgba(56, 189, 248, 0.26);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .watch-target-card p,
        .next-action-item p {
            margin: 0.45rem 0 0 0;
            color: var(--app-text-muted);
            font-size: 0.84rem;
            line-height: 1.5;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        .next-action-item {
            padding: 0.78rem 0.85rem;
        }

        .next-action-item strong {
            color: #f8fafc;
            font-size: 0.92rem;
        }

        .readiness-card-grid,
        .backtest-result-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.9rem;
        }

        .symbol-focus-card,
        .readiness-card,
        .backtest-result-card,
        .selection-summary-card div,
        .backtest-step-grid div {
            border-radius: 0.9rem;
            background: rgba(15, 23, 42, 0.78);
            border: 1px solid rgba(203, 213, 225, 0.22);
            padding: 0.82rem;
        }

        .symbol-focus-topline,
        .readiness-symbol,
        .selection-summary-card span,
        .backtest-step-grid span {
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .symbol-focus-card strong,
        .readiness-card strong,
        .backtest-result-card strong,
        .selection-summary-card strong,
        .backtest-step-grid strong {
            display: block;
            margin-top: 0.3rem;
            color: #f8fafc;
            font-size: 0.95rem;
            line-height: 1.35;
        }

        .symbol-focus-badges {
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem;
            margin-top: 0.45rem;
        }

        .symbol-focus-badges span,
        .readiness-card span {
            display: inline-flex;
            width: fit-content;
            border-radius: 999px;
            padding: 0.18rem 0.48rem;
            color: #e0f2fe;
            background: rgba(56, 189, 248, 0.16);
            border: 1px solid rgba(56, 189, 248, 0.26);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .symbol-focus-card p,
        .readiness-card p,
        .backtest-result-card p,
        .backtest-step-grid p {
            margin: 0.45rem 0 0 0;
            color: var(--app-text-muted);
            font-size: 0.82rem;
            line-height: 1.48;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        .backtest-result-card .backtest-result-interpretation {
            margin-top: 0.65rem;
            padding-top: 0.6rem;
            border-top: 1px solid rgba(203, 213, 225, 0.16);
            color: var(--app-text-soft);
        }

        .report-focus-card {
            padding: 1rem;
            border-radius: 1rem;
            background:
                radial-gradient(circle at top right, rgba(56, 189, 248, 0.13), transparent 32%),
                rgba(15, 23, 42, 0.80);
            border: 1px solid rgba(56, 189, 248, 0.28);
        }

        .report-focus-header {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 1rem;
        }

        .report-focus-summary {
            margin-top: 0.65rem;
            color: var(--app-text-soft);
            font-size: 0.94rem;
            line-height: 1.58;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        .report-decision-grid,
        .report-evidence-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.85rem;
        }

        .report-decision-grid div,
        .report-evidence-grid div {
            min-width: 0;
            padding: 0.7rem;
            border-radius: 0.8rem;
            background: rgba(2, 6, 23, 0.34);
            border: 1px solid rgba(203, 213, 225, 0.20);
        }

        .report-decision-grid span,
        .report-evidence-grid span {
            display: block;
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .report-decision-grid strong {
            display: block;
            margin-top: 0.22rem;
            color: #f8fafc;
            font-size: 0.92rem;
        }

        .report-decision-grid p,
        .report-evidence-grid p {
            margin: 0.35rem 0 0;
            color: var(--app-text-soft);
            font-size: 0.88rem;
            line-height: 1.5;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        .report-focus-meta {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.85rem;
        }

        .selection-summary-card,
        .backtest-step-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.65rem;
            margin-top: 0.85rem;
        }

        .report-focus-meta div {
            border-radius: 0.75rem;
            background: rgba(2, 6, 23, 0.28);
            border: 1px solid rgba(203, 213, 225, 0.18);
            padding: 0.65rem;
        }

        .report-focus-meta span {
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .report-focus-meta strong {
            display: block;
            margin-top: 0.22rem;
            color: #f8fafc;
            font-size: 0.9rem;
        }

        .watchlist-symbol-card {
            min-height: 7.4rem;
            margin-top: 0.65rem;
            padding: 0.85rem;
            border-radius: 0.9rem;
            background:
                radial-gradient(circle at top right, rgba(34, 197, 94, 0.10), transparent 38%),
                rgba(15, 23, 42, 0.82);
            border: 1px solid rgba(203, 213, 225, 0.22);
        }

        .watchlist-symbol-card.is-selected {
            border-color: rgba(56, 189, 248, 0.72);
            box-shadow: inset 3px 0 0 rgba(56, 189, 248, 0.92);
        }

        .watchlist-symbol-card__topline {
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
        }

        .watchlist-symbol-card strong {
            display: block;
            margin-top: 0.3rem;
            color: #f8fafc;
            font-size: 1rem;
            line-height: 1.35;
            overflow-wrap: anywhere;
        }

        .watchlist-status-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr));
            gap: 0.65rem;
            margin: 0.85rem 0;
        }

        .watchlist-status-card {
            padding: 0.8rem;
            border-radius: 0.85rem;
            background: rgba(15, 23, 42, 0.82);
            border: 1px solid rgba(203, 213, 225, 0.22);
        }

        .watchlist-status-card.is-current {
            border-color: rgba(34, 197, 94, 0.42);
        }

        .watchlist-status-card.is-action-needed {
            border-color: rgba(251, 191, 36, 0.56);
        }

        .watchlist-status-card__heading {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.65rem;
        }

        .watchlist-status-card__heading > strong {
            color: #f8fafc;
            font-family: var(--font-label);
            font-size: 0.95rem;
        }

        .watchlist-status-card__heading > span {
            flex: 0 0 auto;
            padding: 0.2rem 0.48rem;
            border-radius: 999px;
            color: #f8fafc;
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 800;
            background: rgba(34, 197, 94, 0.16);
            border: 1px solid rgba(34, 197, 94, 0.34);
        }

        .watchlist-status-card.is-action-needed .watchlist-status-card__heading > span {
            color: #fef3c7;
            background: rgba(245, 158, 11, 0.16);
            border-color: rgba(251, 191, 36, 0.42);
        }

        .watchlist-status-card p {
            min-height: 2.8rem;
            margin: 0.55rem 0 0;
            color: var(--app-text-soft);
            font-size: 0.88rem;
            line-height: 1.45;
            overflow-wrap: anywhere;
        }

        .watchlist-status-card__dates {
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem 0.55rem;
            margin-top: 0.65rem;
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
        }

        .watchlist-status-card__dates strong {
            color: var(--app-text-soft);
            font-family: "Inter", "IBM Plex Sans", var(--font-ui);
            font-variant-numeric: tabular-nums;
        }

        .watchlist-status-card__times {
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem 0.7rem;
            margin-top: 0.55rem;
            padding-top: 0.55rem;
            border-top: 1px solid rgba(203, 213, 225, 0.16);
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.8rem;
        }

        .watchlist-status-card__times strong {
            color: var(--app-text-soft);
            font-family: "Inter", "IBM Plex Sans", var(--font-ui);
            font-variant-numeric: tabular-nums;
        }

        .backtest-flow-card {
            margin-bottom: 0.85rem;
        }

        .backtest-step-grid {
            grid-template-columns: repeat(4, minmax(0, 1fr));
        }

        .backtest-step-grid span {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.5rem;
            height: 1.5rem;
            border-radius: 0.52rem;
            color: #e0f2fe;
            background: rgba(56, 189, 248, 0.18);
            border: 1px solid rgba(56, 189, 248, 0.32);
        }

        .selection-summary-card {
            margin: 0.85rem 0;
        }

        .readiness-card-ready {
            border-color: rgba(34, 197, 94, 0.32);
        }

        .readiness-card-blocked {
            border-color: rgba(248, 113, 113, 0.34);
        }

        .backtest-result-value {
            margin-top: 0.4rem;
            color: #f8fafc;
            font-family: var(--font-ui);
            font-size: 1.35rem;
            font-weight: 850;
            letter-spacing: -0.03em;
        }

        .streamlit-card {
            padding: 1rem 1rem 0.85rem 1rem;
            border-radius: 1.1rem;
            background: rgba(17, 24, 39, 0.94);
            border: 1px solid var(--app-border);
            box-shadow: 0 12px 28px rgba(2, 6, 23, 0.24);
        }

        .section-title {
            margin: 0;
            font-family: var(--font-ui);
            font-size: 1.15rem;
            color: #f8fafc;
            letter-spacing: -0.02em;
        }

        .section-copy {
            margin-top: 0.35rem;
            color: var(--app-text-muted);
            font-size: 0.93rem;
        }

        .badge {
            display: inline-flex;
            align-items: center;
            border-radius: 999px;
            padding: 0.34rem 0.7rem;
            font-family: var(--font-label);
            font-size: 0.8rem;
            font-weight: 700;
            margin-right: 0.35rem;
            margin-bottom: 0.35rem;
            border: 1px solid transparent;
        }

        .badge-buy, .badge-bullish, .badge-supportive, .badge-active, .badge-strong {
            background: var(--app-success-bg);
            color: var(--app-success-text);
            border-color: rgba(34, 197, 94, 0.38);
        }

        .badge-sell, .badge-bearish, .badge-weak, .badge-overbought {
            background: var(--app-danger-bg);
            color: var(--app-danger-text);
            border-color: rgba(248, 113, 113, 0.42);
        }

        .badge-hold, .badge-watch, .badge-neutral, .badge-normal, .badge-quiet, .badge-oversold, .badge-mixed, .badge-unknown {
            background: var(--app-neutral-bg);
            color: var(--app-neutral-text);
            border-color: rgba(203, 213, 225, 0.40);
        }

        .summary-box {
            padding: 0.95rem 1rem;
            border-radius: 1rem;
            background: rgba(15, 23, 42, 0.90);
            border: 1px solid var(--app-border);
        }

        .muted-label {
            color: var(--app-text-muted);
            font-family: var(--font-label);
            font-size: 0.82rem;
        }

        .sidebar-nav-title {
            margin-top: 0.4rem;
            margin-bottom: 0.6rem;
            font-family: var(--font-label);
            font-size: 0.92rem;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            color: var(--app-text-muted);
        }

        .sidebar-info-card {
            margin-top: 0.35rem;
            padding: 0.95rem 1rem;
            border-radius: 1rem;
            background: rgba(17, 24, 39, 0.88);
            border: 1px solid var(--app-border);
        }

        .sidebar-info-title {
            margin: 0 0 0.6rem 0;
            font-family: var(--font-ui);
            font-size: 0.95rem;
            font-weight: 700;
            color: #f8fafc;
        }

        .sidebar-info-label {
            margin-top: 0.45rem;
            font-family: var(--font-label);
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: var(--app-text-muted);
        }

        .sidebar-info-value {
            margin-top: 0.18rem;
            padding: 0.42rem 0.55rem;
            border-radius: 0.7rem;
            background: rgba(2, 6, 23, 0.88);
            color: var(--app-text);
            font-family: var(--font-label);
            font-size: 0.82rem;
            word-break: break-all;
            border: 1px solid var(--app-border);
        }

        div[data-baseweb="tab-list"] {
            gap: 0.45rem;
            padding: 0.3rem;
            border-radius: 1rem;
            background: rgba(15, 23, 42, 0.94);
            border: 1px solid var(--app-border-strong);
        }

        button[data-baseweb="tab"] {
            height: 2.8rem;
            padding: 0 1rem;
            border-radius: 0.85rem;
            font-family: var(--font-label);
            color: var(--app-text-soft);
            background: rgba(15, 23, 42, 0.18);
            border: 1px solid transparent;
            font-weight: 600;
        }

        button[data-baseweb="tab"]:hover {
            color: #f8fafc;
            background: rgba(30, 41, 59, 0.78);
            border-color: rgba(56, 189, 248, 0.36);
        }

        button[data-baseweb="tab"][aria-selected="true"] {
            background: linear-gradient(180deg, rgba(30, 41, 59, 0.98), rgba(17, 24, 39, 0.98));
            color: #f8fafc;
            border: 1px solid rgba(56, 189, 248, 0.60);
            box-shadow: 0 8px 20px rgba(2, 6, 23, 0.24);
        }

        button[data-baseweb="tab"]::after {
            background: transparent !important;
        }

        .interpretation-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr));
            gap: 0.9rem;
            align-items: stretch;
            margin-top: 0.75rem;
        }

        .interpretation-card,
        .interpretation-reason-card {
            min-width: 0;
            padding: 1rem;
            border-radius: 1rem;
            background: rgba(15, 23, 42, 0.92);
            border: 1px solid var(--app-border);
            box-shadow: 0 10px 24px rgba(2, 6, 23, 0.20);
            overflow-wrap: anywhere;
            word-break: keep-all;
            line-height: 1.5;
        }

        .interpretation-card-header {
            display: flex;
            justify-content: space-between;
            gap: 0.75rem;
            align-items: flex-start;
            margin-bottom: 0.75rem;
        }

        .interpretation-card h4 {
            margin: 0.18rem 0 0 0;
            font-size: 1rem;
            line-height: 1.35;
            color: var(--app-text);
            overflow-wrap: anywhere;
        }

        .interpretation-pill {
            flex: 0 0 auto;
            max-width: 8rem;
            padding: 0.28rem 0.55rem;
            border-radius: 999px;
            background: rgba(56, 189, 248, 0.18);
            border: 1px solid rgba(56, 189, 248, 0.38);
            color: var(--app-text);
            font-size: 0.8rem;
            font-weight: 800;
            line-height: 1.35;
            text-align: center;
            white-space: normal;
        }

        .interpretation-signal-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.45rem;
        }

        .interpretation-signal-cell {
            min-width: 0;
            padding: 0.58rem 0.62rem;
            border-radius: 0.75rem;
            background: rgba(2, 6, 23, 0.52);
            border: 1px solid rgba(203, 213, 225, 0.20);
        }

        .interpretation-signal-cell span {
            display: block;
            color: var(--app-text-muted);
            font-size: 0.8rem;
            line-height: 1.3;
        }

        .interpretation-signal-cell strong {
            display: block;
            margin-top: 0.14rem;
            color: var(--app-text);
            font-size: 0.86rem;
            line-height: 1.35;
            white-space: normal;
            overflow-wrap: anywhere;
        }

        .interpretation-summary,
        .interpretation-reason-card p {
            margin: 0.75rem 0 0 0;
            color: var(--app-text-soft);
            font-size: 0.9rem;
            line-height: 1.55;
            white-space: normal;
            overflow-wrap: anywhere;
            word-break: keep-all;
        }

        .interpretation-reason-list {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(20rem, 1fr));
            gap: 0.7rem;
        }

        .interpretation-reason-title {
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem 0.55rem;
            align-items: baseline;
            line-height: 1.4;
        }

        .interpretation-reason-title strong {
            color: var(--app-text);
        }

        .interpretation-reason-title span {
            color: var(--app-text-muted);
            font-size: 0.85rem;
        }

        .glossary-guide-box {
            margin-top: 0.9rem;
        }

        .glossary-guide-box ol {
            margin: 0.55rem 0 0 1.15rem;
            padding: 0;
        }

        .glossary-guide-box li {
            margin: 0.38rem 0;
            color: var(--app-text-soft);
            line-height: 1.55;
            word-break: keep-all;
            overflow-wrap: anywhere;
        }

        [data-testid="stMetricValue"],
        .report-focus-meta strong,
        .report-decision-grid strong,
        .briefing-meta-grid strong,
        .watchlist-symbol-card__topline {
            font-family: "Inter", "IBM Plex Sans", var(--font-ui);
            font-variant-numeric: tabular-nums;
        }

        @media (max-width: 760px) {
            .refresh-stage-list {
                grid-template-columns: minmax(0, 1fr);
                gap: 0.5rem;
            }

            .report-decision-grid,
            .report-evidence-grid,
            .readiness-card-grid,
            .backtest-result-grid {
                grid-template-columns: 1fr;
            }
        }


        </style>
        """,
        unsafe_allow_html=True,
    )
