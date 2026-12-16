import streamlit as st
import time
import json
import os
import re
import html as _html
from datetime import datetime, timedelta
from typing import List, Dict, Optional

# 腾讯云旧 SDK 已不再使用（混元已迁移到 TokenHub，改用 OpenAI 兼容 HTTP 调用）
# from tencentcloud.common import credential
# from tencentcloud.common.profile.client_profile import ClientProfile
# from tencentcloud.common.profile.http_profile import HttpProfile
# from tencentcloud.hunyuan.v20230901 import hunyuan_client, models

# 导入requests
import requests

# =====================================================================
# 演示登录配置（比赛部署用）
# ---------------------------------------------------------------------
# 登录账号密码固定；AI 凭证（API Key）从 Streamlit Secrets 读取，
# 不写死在本文件里——这样代码可以安全地提交到公开仓库 / 部署到 Streamlit Cloud。
# 本地调试：在 .streamlit/secrets.toml 里配置 TOKENHUB_API_KEY（该文件已被 .gitignore 忽略）。
# 云端部署：在 Deploy 页 Advanced settings → Secrets 里填同样的内容。
# =====================================================================
DEMO_USERNAME = "adtion"
DEMO_PASSWORD = "123456"
TOKENHUB_MODEL = "hy4-flash"  # 可换为 hy4 / hy3 等 TokenHub 在售模型
TOKENHUB_CHAT_URL = "https://tokenhub.tencentmaas.com/v1/chat/completions"


def get_api_key():
    """从 Streamlit Secrets 读取 TokenHub API Key；读取不到返回空串。

    优先级：云端 Secrets > 本地 .streamlit/secrets.toml。
    代码本身不含任何真实密钥，避免在公开仓库泄露。
    """
    try:
        key = st.secrets.get("TOKENHUB_API_KEY", "")
    except Exception:
        key = ""
    return (key or "").strip()

# =====================================================================
# 资源与视觉系统
# ---------------------------------------------------------------------
# 图片位统一在这里登记。使用方式：把对应命名的图片放进 assets/ 目录，
# 界面会自动用真实图片替换占位框；没放图片时显示美观的占位提示。
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
os.makedirs(ASSETS_DIR, exist_ok=True)

# 未放置图片时是否显示占位框（图片放好后占位会自动消失，无需改这里）
SHOW_PLACEHOLDERS = True

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")

# 图片位注册表：slot -> (文件名, 中文说明, 建议尺寸, 占位图标)
ASSET_SLOTS = {
    "logo":        ("logo",        "顶部 / 侧边栏 Logo",   "建议 1:1，如 200×200 PNG",        "⚖️"),
    "hero_banner": ("hero_banner", "顶部横幅背景图",       "建议宽幅 1600×400，深色更佳",      "🏛️"),
    "login_bg":    ("login_bg",    "登录页全屏背景图",     "建议 1920×1080 横版大图",         "🌆"),
    "node_side":   ("node_side",   "节点提醒页插图",       "建议 600×600",                    "⏰"),
    "doc_side":    ("doc_side",    "文书生成页插图",       "建议 600×600",                    "📄"),
    "assistant":   ("assistant",   "AI 助手头像",          "建议 1:1，如 128×128",            "🤖"),
    "empty_chat":  ("empty_chat",  "空对话引导插图",       "建议 600×400",                    "💬"),
}


def find_asset(slot):
    """查找图片位对应的实际文件，返回绝对路径；未找到返回 None。"""
    if slot not in ASSET_SLOTS:
        return None
    basename = ASSET_SLOTS[slot][0]
    for ext in _IMAGE_EXTS:
        path = os.path.join(ASSETS_DIR, basename + ext)
        if os.path.exists(path):
            return path
    return None


def image_data_url(slot):
    """把图片位读成 base64 data URL，供 CSS background 使用；无图返回 None。"""
    import base64
    path = find_asset(slot)
    if not path:
        return None
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = "image/svg+xml" if ext == "svg" else "image/jpeg" if ext in ("jpg", "jpeg") else "image/" + ext
    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode()
    return "data:{};base64,{}".format(mime, encoded)


def placeholder_html(slot, height=120, icon=None):
    """生成美观的图片占位框 HTML。"""
    name, desc, size, default_icon = ASSET_SLOTS.get(slot, (slot, "可选图片位", "", "🖼️"))
    icon = icon or default_icon
    hint = "assets/{}.png".format(name)
    tip = " · ".join(x for x in (desc, size) if x)
    return (
        '<div class="asset-placeholder" style="min-height:{h}px">'
        '  <div class="ap-icon">{icon}</div>'
        '  <div class="ap-title">图片位 · {tip}</div>'
        '  <div class="ap-path">将图片放入 <code>{hint}</code> 即可自动显示</div>'
        '</div>'
    ).format(h=height, icon=icon, tip=tip, hint=hint)


def render_image(slot, width=None, use_container_width=True, caption=None,
                 placeholder=True, placeholder_height=120, icon=None):
    """在指定位置渲染图片；图片不存在时显示占位框。返回是否找到真实图片。"""
    path = find_asset(slot)
    if path:
        if width:
            st.image(path, width=width, caption=caption)
        else:
            st.image(path, use_container_width=use_container_width, caption=caption)
        return True
    if placeholder and SHOW_PLACEHOLDERS:
        st.markdown(placeholder_html(slot, placeholder_height, icon), unsafe_allow_html=True)
    return False


# ---------------------------------------------------------------------
# 全局主题样式（法律科技风：深蓝 + 金 + 玻璃拟态）
# ---------------------------------------------------------------------
GLOBAL_CSS = """
<style>
/* ===== 字体与背景 ===== */
html, body, [class*="css"]  {
    font-family: "PingFang SC", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #1c2738;
}
.stApp {
    background: linear-gradient(160deg, #f6f9fd 0%, #eaf0f8 55%, #f4f7fb 100%);
    background-attachment: fixed;
}
.block-container { padding: 2.0rem 3.2rem 3rem 3.2rem; max-width: 1280px; }

/* ===== 标题排版 ===== */
h1, h2, h3, h4 { color: #16243d; letter-spacing: .2px; }
h1 { font-weight: 800; }
h2 { font-weight: 700; }
a { color: #1f6f9c; }

/* ===== 顶部 Hero 横幅 ===== */
.hero-banner {
    position: relative; overflow: hidden;
    border-radius: 22px; padding: 34px 40px; margin-bottom: 26px;
    background: linear-gradient(120deg, #12233c 0%, #1b3a5f 52%, #24527d 100%);
    box-shadow: 0 18px 46px rgba(18, 35, 60, .28);
    color: #fff;
}
.hero-banner .hero-content { position: relative; z-index: 2; }
.hero-banner h1 {
    color: #fff !important; margin: 0 0 10px 0; font-size: 2.05rem; line-height: 1.25;
    text-shadow: 0 2px 12px rgba(0,0,0,.25);
}
.hero-banner p { margin: 0; color: #d7e4f2; font-size: 1.02rem; }
.hero-banner .hero-badge {
    display: inline-flex; align-items: center; gap: 7px;
    background: rgba(201,165,92,.18); border: 1px solid rgba(212,175,55,.5);
    color: #f3d98a; padding: 6px 14px; border-radius: 999px;
    font-size: .82rem; font-weight: 600; margin-bottom: 16px;
    backdrop-filter: blur(6px);
}
.hero-banner .hero-stats { display: flex; flex-wrap: wrap; gap: 26px; margin-top: 22px; }
.hero-banner .hero-stat b { display: block; font-size: 1.35rem; color: #f3d98a; }
.hero-banner .hero-stat span { font-size: .78rem; color: #b9cde2; }
.hero-banner .hero-logo { position: absolute; right: 34px; top: 50%; transform: translateY(-50%);
    width: 108px; height: 108px; object-fit: contain; z-index: 2;
    filter: drop-shadow(0 6px 16px rgba(0,0,0,.35)); }

/* ===== 通用卡片 ===== */
.soft-card {
    background: #fff; border: 1px solid #e4ebf4; border-radius: 18px;
    padding: 24px 26px; margin: 14px 0;
    box-shadow: 0 10px 30px rgba(28, 48, 79, .08);
}
.section-head {
    display: flex; align-items: center; gap: 12px; margin: 6px 0 18px 0;
}
.section-head .sh-icon {
    width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center;
    font-size: 1.25rem; background: linear-gradient(135deg, #1b3a5f, #2f6698); color: #fff;
    box-shadow: 0 6px 16px rgba(27,58,95,.28);
}
.section-head .sh-title { font-size: 1.2rem; font-weight: 700; color: #16243d; }
.section-head .sh-sub { font-size: .85rem; color: #7a889c; }

/* ===== 侧边栏 ===== */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #132944 0%, #1c3b5f 100%);
    width: 250px !important;
    min-width: 250px !important;
}
[data-testid="stSidebar"] > div:first-child { padding-top: 1.4rem; }
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] h4,
[data-testid="stSidebar"] strong,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] p { color: #e8f0f8 !important; }
[data-testid="stSidebar"] .markdown-text-container,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { color: #dbe6f2; }
[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,.15); }
[data-testid="stSidebar"] .stButton > button {
    background: rgba(255,255,255,.07); color: #fff; border: 1px solid rgba(255,255,255,.18);
    box-shadow: none; text-align: left;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: rgba(255,255,255,.16); border-color: rgba(243,217,138,.6);
}
[data-testid="stSidebar"] [data-testid="stExpander"] {
    background: rgba(255,255,255,.06); border-radius: 12px; border: 1px solid rgba(255,255,255,.12);
}
/* 使用帮助展开按钮：点击/展开/悬停时保持深色，不变白 */
[data-testid="stSidebar"] [data-testid="stExpander"] summary,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus,
[data-testid="stSidebar"] [data-testid="stExpander"][open] summary {
    background: rgba(255,255,255,.06) !important;
    color: #e8f0f8 !important; -webkit-text-fill-color: #e8f0f8 !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover {
    background: rgba(255,255,255,.13) !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stExpanderContent"],
[data-testid="stSidebar"] [data-testid="stExpander"] details > div:not(summary) {
    background: rgba(0,0,0,.18) !important;
}
[data-testid="stSidebar"] .stCaption { color: #a9bfd6 !important; }
.side-link {
    display: block; padding: 12px 14px; border-radius: 12px; text-decoration: none;
    background: linear-gradient(135deg, rgba(46,125,160,.35), rgba(27,80,120,.35));
    border: 1px solid rgba(120,190,220,.35); color: #fff !important; font-weight: 600;
}
.side-link small { display: block; color: #bcd6e8; font-weight: 400; margin-top: 4px; }
.side-brand { text-align: center; margin-bottom: 10px; }
.side-brand img { width: 84px; height: 84px; object-fit: contain; }

/* ===== 按钮 ===== */
.stButton > button {
    border-radius: 10px; border: 1px solid rgba(255,255,255,.16);
    background: linear-gradient(135deg, #1f3a5f, #2c5282); color: #fff;
    font-weight: 600; padding: .58rem 1rem;
    box-shadow: 0 4px 14px rgba(31,58,95,.24); transition: all .18s ease;
}
.stButton > button:hover {
    transform: translateY(-2px); box-shadow: 0 9px 22px rgba(31,58,95,.34);
    background: linear-gradient(135deg, #254673, #35659e);
}
.stButton > button:active { transform: translateY(0); }
.stForm [data-testid="stFormSubmitButton"] > button {
    background: linear-gradient(135deg, #b8892f, #d4af37); color: #1a1a1a;
    border: none; font-weight: 700;
}
.stForm [data-testid="stFormSubmitButton"] > button:hover {
    background: linear-gradient(135deg, #c99a38, #e6c04b);
}

/* ===== 表单控件 ===== */
[data-testid="stTextInput"] > div > input,
[data-testid="stTextArea"] textarea,
[data-testid="stNumberInput"] input,
[data-testid="stSelectbox"] > div > div {
    border-radius: 10px !important; border: 1px solid #d5dfec !important;
    background: #fff !important; padding: .55rem .75rem !important;
    transition: border-color .18s ease, box-shadow .18s ease;
}
[data-testid="stTextInput"] > div > input:focus,
[data-testid="stTextArea"] textarea:focus {
    border-color: #c9a55c !important; box-shadow: 0 0 0 3px rgba(201,165,92,.18) !important;
}
.stForm {
    background: #fff; border: 1px solid #e4ebf4; border-radius: 18px; padding: 26px 28px;
    box-shadow: 0 10px 30px rgba(28,48,79,.08);
}

/* ===== 聊天区域 ===== */
[data-testid="stChatMessage"] {
    border-radius: 14px; padding: .5rem .3rem;
}
[data-testid="stChatInput"] textarea {
    border-radius: 14px !important; border: 1px solid #cfdce9 !important;
    box-shadow: 0 6px 20px rgba(28,48,79,.08) !important;
}

/* ===== 模式徽章 ===== */
.mode-indicator {
    display: inline-block; padding: 5px 14px; border-radius: 999px;
    font-size: .9rem; font-weight: 700; color: #fff;
    box-shadow: 0 4px 12px rgba(0,0,0,.14);
}
.mode-legal    { background: linear-gradient(135deg, #1b3a5f, #2f6698); }
.mode-chat     { background: linear-gradient(135deg, #6b46c1, #a855a8); }
.mode-reminder { background: linear-gradient(135deg, #1f7a8c, #2bb3c0); }
.mode-document { background: linear-gradient(135deg, #2f8f5b, #43c98a); }

/* ===== 高亮图例（与主题协调） ===== */
.highlight-legend {
    background: linear-gradient(135deg, #f5f8fc, #e9eff7);
    border: 1px solid #dce5f0; box-shadow: 0 4px 14px rgba(28,48,79,.05);
}

/* ===== 登录页 / 双栏布局 ===== */
.auth-grid { display: grid; grid-template-columns: 1.05fr .95fr; gap: 28px; align-items: center; }
.auth-visual { text-align: center; }

/* ===== 图片占位框 ===== */
.asset-placeholder {
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 8px; text-align: center; padding: 18px; border-radius: 16px;
    border: 2px dashed #c3d2e4;
    background: linear-gradient(135deg, rgba(255,255,255,.75), rgba(233,240,248,.6));
    color: #6b7c92;
}
.asset-placeholder .ap-icon { font-size: 2.1rem; opacity: .85; }
.asset-placeholder .ap-title { font-weight: 700; color: #465b75; font-size: .95rem; }
.asset-placeholder .ap-path { font-size: .8rem; }
.asset-placeholder code {
    background: rgba(31,111,156,.1); color: #1f6f9c; padding: 2px 7px; border-radius: 6px;
    font-family: Consolas, Monaco, monospace;
}

/* ===== 页脚 ===== */
.app-footer {
    text-align: center; color: #8494a8; padding: 22px 0 8px 0; font-size: .82rem;
    border-top: 1px solid #dfe7f0; margin-top: 30px;
}
.app-footer b { color: #4a5f7a; }

/* ===== 徽标 / 信息条 ===== */
.official-badge {
    background: linear-gradient(135deg, #e8f5e9, #dff0e2); color: #2e7d32;
    padding: 3px 10px; border-radius: 999px; font-size: .78rem; font-weight: 600;
    border: 1px solid #c8e6c9;
}

/* ===== 滚动条 ===== */
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: #c3d2e4; border-radius: 8px; border: 2px solid transparent; background-clip: padding-box; }
::-webkit-scrollbar-thumb:hover { background: #9fb4cd; background-clip: padding-box; }

/* ===== 响应式 ===== */
@media (max-width: 900px) {
    .block-container { padding: 1.2rem 1.2rem 2rem 1.2rem; }
    .hero-banner { padding: 24px 22px; }
    .hero-banner h1 { font-size: 1.5rem; }
    .hero-banner .hero-logo { display: none; }
    .auth-grid { grid-template-columns: 1fr; }
}
</style>
"""


def inject_global_css():
    """注入全局主题样式。"""
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)


# =====================================================================
# 主界面专用样式（豆包式布局）——仅登录后注入，登录页不受影响
# 作用域：body 上加 类； specificity 用 !important 压过 GLOBAL_CSS
# =====================================================================
MAIN_CSS = """
<style>
/* ---- 隐藏 Streamlit 默认部署/菜单/顶部白条 ----
   注意：不能整体 display:none stHeader/stToolbar，否则侧栏折叠后的展开按钮
   [data-testid="stExpandSidebarButton"] 会一并被压成 0×0 无法点击。改为只隐藏其中的默认元素。 */
#MainMenu, footer, [data-testid="stStatusWidget"], [data-testid="stDecoration"],
[data-testid="stAppDeployButton"], [data-testid="stToolbarActions"],
[data-testid="stMainMenu"] { display: none !important; }
[data-testid="stHeader"], [data-testid="stToolbar"] {
    background: transparent !important; height: 0 !important; min-height: 0 !important;
}
/* 侧栏折叠后的展开入口：科技蓝圆角按钮，尺寸适中便于点击 */
[data-testid="stExpandSidebarButton"] {
    display: flex !important; align-items: center !important; justify-content: center !important;
    position: fixed !important; top: 12px !important; left: 12px !important; z-index: 100 !important;
    width: 42px !important; height: 42px !important;
    margin: 0 !important; padding: 0 !important;
    background: linear-gradient(135deg, #2f6fa3, #1b3a5f) !important;
    border: 1px solid rgba(120,190,220,.5) !important; border-radius: 11px !important;
    box-shadow: 0 4px 14px rgba(27,58,95,.28) !important; color: #fff !important;
}
[data-testid="stExpandSidebarButton"]:hover { background: linear-gradient(135deg, #3a80ba, #24507d) !important; }
[data-testid="stExpandSidebarButton"] svg { fill: #fff !important; color: #fff !important; }
.stApp { background: #eef2f7 !important; }
.block-container {
    padding: 0 !important; max-width: 100% !important;
}

/* ---- 主区居中限宽 ---- */
.chat-main { max-width: 860px; margin: 0 auto; padding: 8px 20px 0 20px; }
.chat-scroll { min-height: 40vh; }
/* 主区内容高度：铺满视口，欢迎语与底部工作区自然衔接，无断层 */
[data-testid="stAppViewContainer"] .main { min-height: 100vh; }
.mode-page-head { max-width: 860px; margin: 10px auto 18px; padding: 0 20px; }
.mode-page-head h2 { font-size: 1.4rem; color: #16243d; margin: 0 0 5px; font-weight: 800; }
.mode-page-head p { font-size: .9rem; color: #7a889c; margin: 0; }

/* ---- 空状态：居中欢迎语（垂直节奏紧凑，整体略偏上） ---- */
.empty-hero { text-align: center; padding: 14vh 10px 2vh 10px; }
.empty-hero .eh-logo {
    width: 52px; height: 52px; border-radius: 15px; margin: 0 auto 12px;
    display: flex; align-items: center; justify-content: center; font-size: 1.55rem;
    background: linear-gradient(135deg, #1b3a5f, #2f6698); color: #fff;
    box-shadow: 0 10px 28px rgba(27,58,95,.28);
}
/* 真实 Logo 图片版：透明底白色图形，放在深蓝圆角底上 */
.empty-hero .eh-logo.eh-logo-img {
    padding: 6px; box-sizing: border-box; overflow: hidden;
    background: linear-gradient(135deg, #12325c, #2f6698); color: transparent;
}
.eh-logo-img img { width: 100%; height: 100%; object-fit: contain; display: block; border-radius: inherit; }
.empty-hero .eh-title { font-size: 1.6rem; font-weight: 800; color: #16243d; margin: 0 0 6px; letter-spacing: .3px; }
.empty-hero .eh-sub { font-size: .9rem; color: #7a889c; margin: 0; }

/* ---- 胶囊统一：推荐问题 + 底部模式栏 ---- */
/* 胶囊容器所在 element-container 需撑满，内部再限宽居中 */
[data-testid="stElementContainer"]:has([data-testid="stButtonGroup"]) { width: 100% !important; }
[data-testid="stButtonGroup"] {
    width: 100% !important; max-width: 860px !important; margin: 0 auto 6px auto !important;
    justify-content: center;
}
/* radiogroup 默认 max-width:fit-content 按内容宽度靠左；需同时解除并撑满，justify-content 才能让胶囊在聊天区居中 */
[data-testid="stButtonGroup"] [role="radiogroup"] {
    width: 100% !important; max-width: none !important;
    flex-wrap: wrap; justify-content: center; gap: 8px;
}
[data-testid="stButtonGroup"] [role="radio"] {
    background: #fff !important; border: 1px solid #d7e3f0 !important; border-radius: 999px !important;
    color: #48607a !important; -webkit-text-fill-color: #48607a !important;
    padding: 7px 15px !important; font-size: .84rem !important; font-weight: 600 !important;
    box-shadow: 0 1px 3px rgba(28,48,79,.05) !important; transition: all .16s ease !important;
}
/* 选中态：浅蓝底 + 科技蓝描边，覆盖 Streamlit 默认主题色 */
[data-testid="stButtonGroup"] [role="radio"][aria-checked="true"],
[data-testid="stApp"] [data-testid="stButtonGroup"] [role="radio"][aria-checked="true"] {
    background: linear-gradient(180deg, #f0f7fd 0%, #e4f0fa 100%) !important;
    color: #1b3a5f !important; -webkit-text-fill-color: #1b3a5f !important;
    border: 1px solid #2f6698 !important;
    box-shadow: 0 3px 10px rgba(47,102,152,.16), inset 0 1px 0 rgba(255,255,255,.9) !important;
}
[data-testid="stButtonGroup"] [role="radio"]:hover {
    border-color: #9dbfdd !important; color: #1b3a5f !important; -webkit-text-fill-color: #1b3a5f !important;
    box-shadow: 0 3px 10px rgba(28,48,79,.09) !important;
}
/* 模式栏（4 项）：左对齐输入框，圆角矩形更像工具条 */
[data-testid="stButtonGroup"]:has([role="radiogroup"] > [role="radio"]:nth-child(4)) {
    max-width: 820px !important;
}
[data-testid="stButtonGroup"]:has([role="radiogroup"] > [role="radio"]:nth-child(4)) [role="radiogroup"] { justify-content: flex-start !important; }
[data-testid="stButtonGroup"]:has([role="radiogroup"] > [role="radio"]:nth-child(4)) [role="radio"] {
    border-radius: 10px !important; padding: 7px 14px !important;
}
.mt-badge {
    display: inline-block; min-width: 17px; padding: 0 5px; margin-left: 5px;
    background: #c9a55c; color: #fff; border-radius: 999px; font-size: .68rem;
    line-height: 17px; text-align: center; vertical-align: 1px;
}
.rec-label { text-align: center; color: #8496ad; font-size: .8rem; margin: 12px 0 6px; letter-spacing: 1px; }

/* ---- 法律解释：紧凑高亮图例（单行） ---- */
.legend-inline {
    display: flex; flex-wrap: wrap; gap: 16px; align-items: center;
    padding: 8px 14px; margin: 0 auto 10px; max-width: 860px;
    background: #fff; border: 1px solid #e3eaf4; border-radius: 10px;
    font-size: .8rem; color: #5a6b82;
}
.legend-inline .li-title { font-weight: 700; color: #2c5282; }
.legend-inline .li-item { display: inline-flex; align-items: center; gap: 5px; }
.legend-inline .li-dot { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }

/* ---- 对话气泡 ---- */
[data-testid="stChatMessage"] { background: transparent !important; padding: 4px 0 !important; }
/* 用户：右对齐，蓝底白字 */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { flex-direction: row-reverse !important; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
    background: linear-gradient(135deg, #235889, #2f6fa3) !important; color: #fff !important;
    border-radius: 16px 16px 4px 16px !important; padding: 12px 16px !important;
    box-shadow: 0 4px 14px rgba(35,88,137,.18) !important; max-width: 78%;
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stMarkdownContainer"] { color: #fff !important; }
/* AI：左对齐，白底卡片浅边框 */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) [data-testid="stChatMessageContent"] {
    background: #fff !important; color: #26384f !important;
    border: 1px solid #e3eaf4 !important; border-radius: 16px 16px 16px 4px !important;
    padding: 12px 16px !important; box-shadow: 0 3px 14px rgba(28,48,79,.06) !important; max-width: 86%;
}
[data-testid="stChatMessage"] [data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessage"] [data-testid="stChatMessageAvatarAssistant"] { display: none !important; }
/* 隐藏旧版大图例（用紧凑版替代） */
.highlight-legend { display: none !important; }

/* ---- 引用胶囊（可点击法条） ---- */
.cite-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.cite-chip {
    display: inline-flex; align-items: center; gap: 5px; padding: 5px 11px;
    background: #eaf2fa; border: 1px solid #cfe0f0; border-radius: 999px;
    color: #1f6f9c; font-size: .78rem; text-decoration: none; font-weight: 600;
    transition: all .16s ease;
}
.cite-chip:hover { background: #dcebf8; border-color: #2f6698; text-decoration: none; }
.cite-chip .cc-ext { font-size: .72rem; opacity: .7; }

/* ---- 底部工作区：模式栏紧贴输入框，整体居中限宽 ---- */
[data-testid="stMainBlockContainer"]:has(.dock-toolbar) {
    display: flex !important; flex-direction: column !important;
    box-sizing: border-box !important; min-height: calc(100vh - 2px) !important;
    padding-bottom: 10px !important;
}
/* stVerticalBlock 是 flex 容器：让占位元素所在的 element-container 伸展，把底部工作区推到最下方 */
[data-testid="stElementContainer"]:has(.dock-spacer) { flex: 1 1 auto !important; min-height: 14px !important; }
.dock-spacer { height: 100% !important; min-height: 14px !important; }
.dock-toolbar { max-width: 860px; width: 100%; box-sizing: border-box; margin: 0 auto; padding: 0 20px; }
.mode-toolbar { margin: 0; }
/* —— 固定输入区：模式栏 fixed 到输入框正上方，与 sticky 的输入框组成一体 —— */
/* 关键1：真正要固定的是承载 pills 的 stElementContainer，不是 .dock-toolbar 那个空 markdown 容器(高度0)。
   关键2：定位必须用 Streamlit 按 widget key 生成的稳定 class `.st-key-mode_pills`；
   不要用 :has(> ...:nth-child(4)) —— 真实浏览器 DOM 层级略有差异就会匹配失败，导致 fixed 完全不生效。 */
/* 输入框白框顶部距视口底部恒为 111px；模式栏高约 32px；间距 5px => bottom = 111+5 = 116px。 */
[data-testid="stElementContainer"].st-key-mode_pills {
    position: fixed !important;
    bottom: 116px !important;
    left: 250px !important; right: 0 !important;
    width: auto !important; margin: 0 !important; padding: 0 !important;
    background: #e3ebf5 !important;
    z-index: 99999 !important;
}
/* 模式栏紧贴输入框：隐藏关闭标记/尾部空容器，并收紧按钮组下边距 */
[data-testid="stElementContainer"]:has(.dock-toolbar),
[data-testid="stElementContainer"]:has(.dock-toolbar-close),
[data-testid="stElementContainer"]:has(.chat-tail) { display: none !important; }
.st-key-mode_pills [data-testid="stButtonGroup"] { margin-bottom: 0 !important; }
/* 固定输入区面板：真正 fixed 钉在整个窗口最底部（sticky 在自定义 flex 布局下会失效，
   导致输入框浮在消息中间）。左侧 250px 避开侧边栏，与模式栏共用同一基准。 */
[data-testid="stBottom"] {
    position: fixed !important;
    bottom: 0 !important;
    left: 250px !important;
    right: 0 !important;
    width: auto !important;
    z-index: 99998 !important;
    background: linear-gradient(180deg, rgba(227,235,245,0) 0%, #e3ebf5 42px, #e3ebf5 100%) !important;
    box-shadow: none !important; border: none !important;
    padding-top: 52px !important;
}
[data-testid="stBottom"] > div { background: transparent !important; box-shadow: none !important; }
#Bottom > div:first-child { display: none !important; }
/* 输入框白框顶部距视口底约 111px，与模式栏 bottom:116px 配合（间距 5px）。
   输入框高约 52px，故 padding-bottom = 111 - 52 = 59px。 */
[data-testid="stBottomBlockContainer"] { max-width: 860px !important; padding: 0 20px 59px !important; }
/* stBottom 脱离文档流后，给消息区留出底部空间，避免最后一条回复被固定输入区遮挡 */
[data-testid="stMainBlockContainer"]:has(.dock-toolbar) { padding-bottom: 170px !important; }
/* 文档流内的实体留白块：固定输入区 + 模式栏约占底部 163px，
   前面只靠 padding-bottom 在部分场景不生效，这里再放一个真实高度的占位元素兜底 */
.chat-bottom-space { height: 180px !important; }
[data-testid="stElementContainer"]:has(.chat-bottom-space) {
    flex: 0 0 auto !important; height: 180px !important; min-height: 180px !important;
}
[data-testid="stChatInput"] { max-width: 860px !important; margin: 0 auto !important; padding: 0 !important; }
/* 去掉 Streamlit 输入框外层浅白卡片，让浅灰蓝主背景自然铺满到底 */
[data-testid="stChatInput"] div {
    background: transparent !important; box-shadow: none !important;
    border: none !important; outline: none !important;
}
[data-testid="stChatInput"] [data-testid="stChatInputTextArea"], [data-testid="stChatInput"] textarea {
    border-radius: 16px !important; border: 1px solid #cfdcec !important;
    box-shadow: 0 8px 26px rgba(28,48,79,.10) !important; background: #fff !important;
    padding: 14px 16px !important; transition: border-color .16s ease, box-shadow .16s ease !important;
}
/* 聚焦：科技蓝描边高亮 */
[data-testid="stChatInput"] [data-testid="stChatInputTextArea"]:focus, [data-testid="stChatInput"] textarea:focus {
    border-color: #2f6698 !important; outline: none !important;
    box-shadow: 0 0 0 3px rgba(47,102,152,.16), 0 8px 26px rgba(28,48,79,.12) !important;
}
/* 未输入时发送按钮保持浅灰禁用态 */
[data-testid="stChatInputSubmitButton"]:disabled {
    background: #e6ecf3 !important; color: #9aa8bb !important; -webkit-text-fill-color: #9aa8bb !important;
    box-shadow: none !important; cursor: not-allowed !important;
}

/* ---- 豆包式侧边栏（深海军蓝底 + 浅色字，和登录页同款） ---- */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #132944 0%, #1c3b5f 100%) !important;
    border-right: 1px solid rgba(255,255,255,.08) !important;
    width: 250px !important; min-width: 250px !important;
}
[data-testid="stSidebar"] * { color: #e8f0f8 !important; -webkit-text-fill-color: #e8f0f8 !important; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { color: #dbe6f2 !important; }
[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,.14) !important; }
.side-brand-dou { display: flex; align-items: center; gap: 10px; padding: 6px 4px 14px 4px; }
.side-brand-dou .sbd-logo {
    width: 36px; height: 36px; border-radius: 10px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center; font-size: 1.15rem;
    background: linear-gradient(135deg, #2f6fa3, #1b3a5f); color: #fff !important;
    border: 1px solid rgba(120,190,220,.5);
}
/* 真实 Logo 图片版：透明底白色图形，放在深蓝圆角底上 */
.side-brand-dou .sbd-logo.sbd-logo-img {
    padding: 3px; box-sizing: border-box; overflow: hidden;
    background: linear-gradient(135deg, #1b3a5f, #2f6698);
}
.sbd-logo-img img { width: 100%; height: 100%; object-fit: contain; display: block; border-radius: inherit; }
.side-brand-dou .sbd-name { font-weight: 800; font-size: 1.02rem; color: #fff !important; line-height: 1.2; }
.side-brand-dou .sbd-sub { font-size: .7rem; color: #a9bfd6 !important; }
.side-sec-title { font-size: .72rem; font-weight: 700; letter-spacing: 1px; color: #8fa8c4 !important; margin: 14px 4px 8px 4px; }
/* 侧栏通用按钮：浅色描边、透明底、左对齐 */
[data-testid="stSidebar"] .stButton > button {
    background: rgba(255,255,255,.06) !important; color: #dbe6f2 !important;
    -webkit-text-fill-color: #dbe6f2 !important; border: 1px solid rgba(255,255,255,.14) !important;
    box-shadow: none !important; text-align: left !important; border-radius: 10px !important;
}
[data-testid="stSidebar"] .stButton > button:hover { background: rgba(255,255,255,.14) !important; border-color: rgba(243,217,138,.55) !important; }
/* ＋新建对话：primary 主按钮，科技蓝渐变（覆盖通用灰底规则） */
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
    background: linear-gradient(135deg, #2f6fa3, #1b3a5f) !important; color: #fff !important;
    -webkit-text-fill-color: #fff !important; font-weight: 700 !important; text-align: center !important;
    border: 1px solid rgba(120,190,220,.5) !important; box-shadow: 0 6px 18px rgba(0,0,0,.28) !important;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"]:hover { background: linear-gradient(135deg, #3a80ba, #24507d) !important; }
/* 历史搜索框（深底浅字）——侧栏内 stTextInput 专属 */
[data-testid="stSidebar"] [data-testid="stTextInput"] > div > div {
    background: rgba(255,255,255,.08) !important; border: 1px solid rgba(255,255,255,.16) !important; border-radius: 9px !important;
}
[data-testid="stSidebar"] [data-testid="stTextInput"] input { color: #fff !important; -webkit-text-fill-color: #fff !important; }
[data-testid="stSidebar"] [data-testid="stTextInput"] input::placeholder { color: rgba(220,232,244,.55) !important; -webkit-text-fill-color: rgba(220,232,244,.55) !important; }
/* 法条库卡片：深底 + 线性图标 */
.sb-link {
    display: flex; align-items: center; gap: 9px; padding: 9px 11px; border-radius: 10px;
    text-decoration: none !important; color: #e8f0f8 !important; -webkit-text-fill-color: #e8f0f8 !important;
    font-size: .88rem; font-weight: 600;
    border: 1px solid rgba(120,190,220,.28); background: rgba(46,125,160,.22); margin-bottom: 6px; transition: all .16s ease;
}
.sb-link:hover { background: rgba(46,125,160,.36); border-color: rgba(120,190,220,.5); text-decoration: none !important; }
.sb-link .sbl-ico { width: 24px; height: 24px; flex-shrink: 0; display: flex; align-items: center; justify-content: center;
    background: rgba(255,255,255,.1); border-radius: 6px; }
.sb-link .sbl-ico svg { width: 15px; height: 15px; stroke: #f0d89a; fill: none; stroke-width: 1.8; }
.sb-link small { display: block; font-size: .68rem; color: #9fb6cd !important; -webkit-text-fill-color: #9fb6cd !important; font-weight: 400; }
.sb-link .sbl-ext { margin-left: auto; color: #c9d8e8 !important; -webkit-text-fill-color: #c9d8e8 !important; font-size: .9rem; }
/* 历史列表 */
.history-item {
    display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 9px;
    color: #c9d8e8 !important; -webkit-text-fill-color: #c9d8e8 !important; font-size: .85rem; cursor: pointer; margin-bottom: 2px;
}
.history-item:hover { background: rgba(255,255,255,.08); }
.history-item.hi-active { background: rgba(47,111,163,.32); color: #fff !important; -webkit-text-fill-color: #fff !important; font-weight: 600; }
.history-item .hi-ico { opacity: .7; }
.history-item .hi-title { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* 底部状态/帮助/设置/退出 */
.sb-status { display: flex; align-items: center; gap: 7px; font-size: .8rem; color: #b9cee2 !important; -webkit-text-fill-color: #b9cee2 !important; padding: 4px 6px; }
.sb-status .dot-online { width: 8px; height: 8px; border-radius: 50%; background: #4ad08a; box-shadow: 0 0 0 3px rgba(74,208,138,.18); }
[data-testid="stSidebar"] [data-testid="stExpander"] { background: rgba(255,255,255,.05) !important; border: 1px solid rgba(255,255,255,.1) !important; border-radius: 10px !important; }
[data-testid="stSidebar"] [data-testid="stExpander"] summary,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus,
[data-testid="stSidebar"] [data-testid="stExpander"][open] summary {
    background: transparent !important; color: #c9d8e8 !important; -webkit-text-fill-color: #c9d8e8 !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stExpanderContent"] { background: rgba(0,0,0,.2) !important; }
/* 底部轻量系统操作：设置 + 退出登录（一行文字按钮） */
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"] {
    background: transparent !important; border: 1px solid transparent !important;
    color: #a9bfd6 !important; -webkit-text-fill-color: #a9bfd6 !important;
    font-size: .78rem !important; padding: 4px 8px !important; min-height: 0 !important;
    box-shadow: none !important;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"]:hover {
    background: rgba(255,255,255,.10) !important; border-color: rgba(255,255,255,.14) !important;
    color: #dbe6f2 !important; -webkit-text-fill-color: #dbe6f2 !important;
}
.sb-quit-link {
    display: block; text-align: center; padding: 4px 8px; font-size: .78rem;
    color: #d99a9a !important; -webkit-text-fill-color: #d99a9a !important;
    text-decoration: none; border: 1px solid transparent; border-radius: 8px; line-height: 1.6;
}
.sb-quit-link:hover {
    color: #ffb4b4 !important; -webkit-text-fill-color: #ffb4b4 !important; text-decoration: none;
    background: rgba(220,90,90,.12) !important; border-color: rgba(220,90,90,.35) !important;
}
/* 侧栏底部免责声明：小号、低对比浅色字，链接保持可点击 */
.sb-disclaimer {
    font-size: .66rem !important; line-height: 1.5 !important; letter-spacing: 0;
    color: #8fa6bf !important; -webkit-text-fill-color: #8fa6bf !important;
    padding: 2px 4px 6px 4px; margin-top: 6px; word-break: break-all;
}
.sb-disclaimer a {
    color: #a9c2da !important; -webkit-text-fill-color: #a9c2da !important;
    text-decoration: underline !important; text-underline-offset: 2px;
}
.sb-disclaimer a:hover { color: #dbe6f2 !important; -webkit-text-fill-color: #dbe6f2 !important; }

/* ================= 手机端适配（≤768px）—— 桌面端不受影响 ================= */
@media (max-width: 768px) {
    /* 关键：窄屏下侧栏由 Streamlit 折叠为抽屉、主区占满屏宽，
       输入区与模式栏必须把 left 从 250px 归零，否则右侧溢出屏幕。 */
    [data-testid="stBottom"],
    [data-testid="stElementContainer"].st-key-mode_pills { left: 0 !important; }
    /* 横向留白收紧，给窄屏更多内容空间 */
    .chat-main { padding: 8px 12px 0 12px !important; }
    .mode-page-head { padding: 0 12px !important; }
    .dock-toolbar { padding: 0 8px !important; }
    [data-testid="stBottomBlockContainer"] { padding: 0 10px 59px !important; }
    [data-testid="stButtonGroup"],
    [data-testid="stButtonGroup"]:has([role="radiogroup"] > [role="radio"]:nth-child(4)) { max-width: 100% !important; }
    [data-testid="stChatInput"] { max-width: 100% !important; }
    .legend-inline { padding: 7px 10px !important; gap: 6px 12px !important; }
    /* 模式按钮更紧凑，尽量单行放下 4 项 */
    .st-key-mode_pills [role="radio"] { padding: 6px 9px !important; font-size: .74rem !important; }
    /* 对话气泡加宽，窄屏更充分利用宽度 */
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] { max-width: 90% !important; }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) [data-testid="stChatMessageContent"] { max-width: 96% !important; }
    /* 标题与空状态字号收敛 */
    .empty-hero { padding: 10vh 8px 2vh 8px !important; }
    .empty-hero .eh-title { font-size: 1.25rem !important; }
    .empty-hero .eh-sub { font-size: .8rem !important; }
    .mode-page-head h2 { font-size: 1.2rem !important; }
    .rec-label { font-size: .74rem !important; }
    /* 引用胶囊在窄屏允许换行 */
    .cite-row { gap: 6px !important; }
}
</style>
"""


def inject_main_css():
    """注入登录后主界面样式（仅登录后调用，不影响登录页）。"""
    css = MAIN_CSS
    # 无输入框的表单页（节点提醒 / 文书生成）：模式按钮回到页面顶部，
    # 不再 fixed 吸底，避免背景条压住滚动条或留下空白色带。
    if st.session_state.get("mode") in ("节点提醒", "文书生成"):
        css += """
<style>
[data-testid="stElementContainer"].st-key-mode_pills {
    position: static !important;
    bottom: auto !important;
    left: auto !important;
    right: auto !important;
    width: auto !important;
    margin: 2px 0 12px !important;
    padding: 0 !important;
    background: transparent !important;
    z-index: auto !important;
}
[data-testid="stBottom"] {
    position: static !important;
    background: transparent !important;
    padding-top: 0 !important;
}
[data-testid="stBottomBlockContainer"] { padding: 0 20px 10px !important; }
[data-testid="stMainBlockContainer"]:has(.dock-toolbar) { padding-bottom: 10px !important; }
@media (max-width: 768px) {
    [data-testid="stBottomBlockContainer"] { padding: 0 12px 10px !important; }
    .mode-page-head h2 { font-size: 1.2rem !important; }
}
</style>
"""
    st.markdown(css, unsafe_allow_html=True)


def render_hero():
    """渲染顶部渐变横幅，预留 Logo 与横幅背景图。"""
    bg = image_data_url("hero_banner")
    bg_css = (
        "background-image: linear-gradient(120deg, rgba(18,35,60,.94) 0%, rgba(27,58,95,.90) 100%), url('{}');"
        "background-size: cover; background-position: center;".format(bg)
    ) if bg else ""
    logo_html = ""
    logo_url = image_data_url("logo")
    if logo_url:
        logo_html = '<img class="hero-logo" src="{}" alt="logo">'.format(logo_url)
    st.markdown(
        '<div class="hero-banner" style="{}">'
        '  <div class="hero-content">'
        '    <div class="hero-badge">🏛️ 连接国家法律法规数据库 · 权威法律检索</div>'
        '    <h1>⚖️ 智法节点通</h1>'
        '    <p>司法流程辅助与节点提醒系统 &nbsp;·&nbsp; 智能法律咨询 · 多轮对话 · 文书生成 · 节点提醒</p>'
        '    <div class="hero-stats">'
        '      <div class="hero-stat"><b>7+</b><span>内置法条专题</span></div>'
        '      <div class="hero-stat"><b>4</b><span>核心功能模块</span></div>'
        '      <div class="hero-stat"><b>官方</b><span>法律法规数据源</span></div>'
        '    </div>'
        '  </div>{}'
        '</div>'.format(bg_css, logo_html),
        unsafe_allow_html=True,
    )


def section_head(icon, title, sub=""):
    """统一的区块标题组件。"""
    sub_html = '<div class="sh-sub">{}</div>'.format(sub) if sub else ""
    st.markdown(
        '<div class="section-head"><div class="sh-icon">{}</div>'
        '<div><div class="sh-title">{}</div>{}</div></div>'.format(icon, title, sub_html),
        unsafe_allow_html=True,
    )


def assistant_avatar():
    """返回 AI 助手头像（放入 assets/assistant.png 即生效），否则用默认 emoji。"""
    path = find_asset("assistant")
    return path if path else "⚖️"


# 旧版本热重载时，Streamlit 内部对象的 repr 曾被误存进消息。
# 这些特征串正常法律问答不会出现，用于过滤历史残留的坏消息。
_BAD_MSG_KEYS = (
    "DeltaGenerator", "BlockPath", "_transient_elements",
    "root_container:", "_form_data=", "LockedCursor",
)

def _clean_content(msg):
    """返回消息的可显示文本；若为异常残留则返回空串。"""
    c = msg.get("content", "") if isinstance(msg, dict) else ""
    if not isinstance(c, str):
        return ""
    if any(k in c for k in _BAD_MSG_KEYS):
        return ""
    return c


_LEGACY_SPAN_TAG_RE = re.compile(
    r'</?span[^>]*class="(?:law-article|time-limit|procedure)"[^>]*>|</span>'
)


def _strip_legacy_highlight(text):
    """还原旧版本写入历史消息的高亮文本。

    旧逻辑在保存消息前就把整段文本 HTML 转义并塞入 <span> 标签，
    切换到普通对话/重新渲染时会露出 <span class="law-article">、&gt;、** 等原始符号。
    这里去掉高亮标签并反转义，恢复为干净 markdown，再由渲染层按模式重新高亮。
    """
    if not isinstance(text, str):
        return text
    if any(c in text for c in ('class="law-article"', 'class="time-limit"', 'class="procedure"')):
        text = _LEGACY_SPAN_TAG_RE.sub("", text)
        text = _html.unescape(text)
    return text


# ---------------------------------------------------------------------
# 主界面配置与辅助（豆包式布局）
# ---------------------------------------------------------------------
FLK_BASE = "https://flk.npc.gov.cn/"

# 四个模式：key -> (短名, 图标, 输入框占位提示, 工具条badge)
MODE_CONFIG = {
    "智能对话": ("智能对话", "◇", "输入法律问题，智法节点通为你解答…", ""),
    "法律解释": ("法律解释", "§", "输入法条或问题，自动高亮关键信息…", ""),
    "节点提醒": ("节点提醒", "◷", "描述案件情况，分析流程节点与时效…", "2"),
    "文书生成": ("文书生成", "▤", "描述需求，生成标准法律文书…", ""),
}

# 各模式推荐问题（文案, 图标）——与模式栏统一使用线性符号
RECOMMENDED = {
    "智能对话": [
        ("解释《民法典》合同违约条款", "§"),
        ("劳动仲裁流程和关键节点", "◷"),
        ("起草民事起诉状需要哪些材料", "▤"),
    ],
    "法律解释": [
        ("解读《民法典》第563条法定解除权", "§"),
        ("诉讼时效中断的情形有哪些", "◷"),
        ("《劳动合同法》第38条解读", "§"),
    ],
    "节点提醒": [
        ("劳动仲裁的完整流程和时效", "◷"),
        ("交通事故索赔的关键节点", "◷"),
        ("合同纠纷诉讼流程与时间", "◷"),
    ],
    "文书生成": [
        ("起草一份民事起诉状", "▤"),
        ("生成劳动仲裁申请书", "▤"),
        ("起草一份答辩状", "▤"),
    ],
}

LEGEND_INLINE_HTML = (
    '<div class="legend-inline">'
    '<span class="li-title">高亮说明</span>'
    '<span class="li-item"><i class="li-dot" style="background:#fff3e0;border-left:3px solid #e65100"></i>时间期限</span>'
    '<span class="li-item"><i class="li-dot" style="background:#e3f2fd;border-left:3px solid #1565c0"></i>法律条文</span>'
    '<span class="li-item"><i class="li-dot" style="background:#e0f2f1;border-left:3px solid #00695c"></i>程序步骤</span>'
    '</div>'
)

# 线性图标（SVG，暖金描边）——用于侧栏，减少彩色 Emoji
ICO_SCALE = (
    '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
    '<path d="M12 3v10M8 3h8M6 21h12M9 13l-3 6M15 13l3 6M7 9h10"/>'
    '</svg>'
)
ICO_SEARCH = (
    '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" '
    'style="width:14px;height:14px;stroke:#8fa8c4;fill:none;stroke-width:2">'
    '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>'
)


def citation_chips(text: str) -> str:
    """从 AI 回复中提取法律名称/条文，生成可点击的引用胶囊（跳转国家法律法规数据库）。"""
    found = []
    # 《...》法律名称
    for m in re.findall(r"《[^》]{2,20}》", text or ""):
        if m not in found:
            found.append(m)
    # 第X条
    for m in re.findall(r"第[零一二三四五六七八九十百千万\d]{1,8}条", text or ""):
        full = m
        if full not in found:
            found.append(full)
    found = found[:6]  # 最多 6 个，避免杂乱
    if not found:
        return ""
    chips = []
    for item in found:
        import urllib.parse
        kw = urllib.parse.quote(item.strip("《》"))
        url = FLK_BASE + "?keyword=" + kw
        chips.append(
            '<a class="cite-chip" href="{}" target="_blank" rel="noopener noreferrer">'
            '§ {} <span class="cc-ext">↗</span></a>'.format(url, item)
        )
    return '<div class="cite-row">' + "".join(chips) + "</div>"


def render_mode_toolbar():
    """模式切换工具条（st.pills 自带选中态高亮），作为底部工作台的一部分。"""
    cur = st.session_state.mode
    st.markdown('<div class="dock-toolbar"><div class="mode-toolbar">', unsafe_allow_html=True)
    mode_keys = list(MODE_CONFIG.keys())

    def _fmt(k):
        badge = MODE_CONFIG[k][3]
        return MODE_CONFIG[k][1] + " " + MODE_CONFIG[k][0] + ("  ②" if badge else "")

    sel = st.pills(
        "模式", mode_keys, format_func=_fmt,
        default=cur, key="mode_pills", label_visibility="collapsed",
    )
    if sel and sel != cur:
        st.session_state.mode = sel
        st.rerun()
    # 关闭标记带专属 class，CSS 会隐藏它所在的空 element-container，避免模式栏与输入框之间多出约 32px 空白
    st.markdown('</div></div><div class="dock-toolbar-close"></div>', unsafe_allow_html=True)


def on_recommend_change():
    """点击推荐问题胶囊：把选中项作为待发送请求。"""
    val = st.session_state.get("rec_pills")
    if val:
        st.session_state.pending_prompt = val
        st.session_state.rec_pills = None


def on_chat_submit():
    """输入框回车：把内容存为待发送请求并清空输入框。"""
    val = st.session_state.get("chat_box", "")
    if val and val.strip():
        st.session_state.pending_prompt = val.strip()
        st.session_state.chat_box = ""


def new_chat():
    """新建对话：把当前会话归档，重置消息。"""
    st.session_state.rec_pills = None
    st.session_state.pending_prompt = ""
    msgs = st.session_state.get("messages", [])
    if msgs:
        st.session_state.setdefault("history", []).insert(0, {
            "title": next((m["content"][:24] for m in msgs if m["role"] == "user"), "未命名对话"),
            "messages": list(msgs),
            "mode": st.session_state.get("mode", "智能对话"),
        })
        st.session_state.history = st.session_state.history[:20]
    st.session_state.messages = []
    st.session_state.welcome_shown = False


def load_chat(idx: int):
    """加载历史会话。"""
    try:
        item = st.session_state.history[idx]
        st.session_state.messages = list(item["messages"])
        st.session_state.mode = item.get("mode", "智能对话")
        st.session_state.welcome_shown = True
    except Exception:
        pass


# ---------------------------------------------------------------------
# 登录页专用视觉（全屏背景图 + 居中卡片 + 顶部品牌 + 底部版权）
# ---------------------------------------------------------------------
LOGIN_CSS = """
<style>
/* 全屏背景图（无图时用深蓝渐变兜底） */
.login-page-bg {
    position: fixed; inset: 0; z-index: -1;
    background: linear-gradient(135deg, #0d1e33 0%, #173a5e 55%, #24527d 100%);
    background-size: cover; background-position: center; background-repeat: no-repeat;
}
/* 登录页隐藏侧边栏与顶部横幅 */
section[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="stSidebar"] { display: none !important; }
.hero-banner { display: none !important; }
/* 登录页主区占满并垂直排布 */
.login-shell { max-width: 1000px; margin: 0 auto; padding: 1.5vh 24px 0 24px; }
/* 顶部品牌：样式直接作用于元素自身（Streamlit 每次 markdown 调用是独立容器，不能用后代选择器） */
.lb-logo {
    width: 62px; height: 62px; object-fit: contain; margin: 0 auto 6px;
    display: block; border-radius: 16px; filter: drop-shadow(0 6px 20px rgba(0,0,0,.45));
}
.lb-emoji {
    font-size: 2.4rem; line-height: 1; margin-bottom: 4px;
    text-align: center; width: 100%; display: block;
    filter: drop-shadow(0 6px 18px rgba(0,0,0,.45));
}
.lb-title {
    color: #fff !important; font-size: 2rem; font-weight: 800; letter-spacing: 6px;
    text-shadow: 0 3px 20px rgba(0,0,0,.55); margin: 0 auto 4px; width: 100%;
    text-align: center !important; display: block;
}
.lb-sub {
    color: #fff !important; font-size: .98rem; letter-spacing: 3px;
    text-shadow: 0 2px 10px rgba(0,0,0,.6); margin: 0 auto; width: 100%;
    text-align: center !important; display: block;
}
/* 登录页：压缩 block-container 内边距，确保一屏显示、无需滚动 */
[data-testid="stMain"] .block-container,
.block-container { padding-top: .8rem !important; padding-bottom: 0 !important; }
/* 居中登录卡片：深色毛玻璃 + 纯白文字（正确选择器：data-testid） */
.stForm,
[data-testid="stForm"] {
    background: rgba(9, 28, 51, .62) !important;
    border-radius: 18px !important; padding: 18px 30px 14px 30px !important;
    box-shadow: 0 24px 64px rgba(0,0,0,.46) !important;
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border: 1px solid rgba(255,255,255,.28) !important;
}
.lc-title { text-align: center; color: #fff !important; font-weight: 800; font-size: 1.25rem; margin-bottom: 3px; }
.lc-sub { text-align: center; color: rgba(255,255,255,.92) !important; font-size: .82rem; margin-bottom: 12px; }
[data-testid="stFormSubmitButton"] > button {
    background: linear-gradient(135deg, #1f6f9c, #2f8fc0) !important;
    color: #fff !important; font-size: 1.02rem; padding: .55rem 1rem !important;
    border-radius: 10px !important; box-shadow: 0 8px 20px rgba(31,111,156,.35) !important;
    margin-top: 6px !important;
}
[data-testid="stFormSubmitButton"] > button:hover {
    background: linear-gradient(135deg, #257fb0, #37a0d4) !important;
}
/* 登录页标题强制纯白（覆盖全局 h1 深色规则，!important + 高优先级） */
html body .stApp h1.lb-title,
.stApp h1.lb-title { color: #fff !important; -webkit-text-fill-color: #fff !important; }
/* 登录卡片：label（1.68 用 stWidgetLabel）/ 输入 / placeholder 全部白色，输入框改半透明深底 */
[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] *,
[data-testid="stTextInput"] [data-testid="stWidgetLabel"],
[data-testid="stTextInput"] label,
[data-testid="stTextInput"] label p { color: #fff !important; -webkit-text-fill-color: #fff !important; }
[data-testid="stTextInput"] > div > div,
[data-testid="stTextInput"] input {
    background: rgba(255,255,255,.12) !important;
    border-color: rgba(255,255,255,.32) !important;
    color: #fff !important; -webkit-text-fill-color: #fff !important;
}
[data-testid="stTextInput"] input::placeholder { color: rgba(255,255,255,.7) !important; -webkit-text-fill-color: rgba(255,255,255,.7) !important; }
/* 登录页输入框选中（focus）：背景加深而非变白 */
[data-testid="stTextInput"] input:focus,
[data-testid="stTextInput"] input:active,
[data-testid="stTextInput"] > div:focus-within > div {
    background: rgba(0, 0, 0, .32) !important;
    border-color: rgba(243,217,138,.7) !important;
    box-shadow: 0 0 0 3px rgba(201,165,92,.22) !important;
    color: #fff !important; -webkit-text-fill-color: #fff !important;
}
/* 隐藏 Streamlit 默认页脚「采用 Streamlit 制作」 */
footer, [data-testid="stFooter"] { visibility: hidden !important; }
/* 底部版权 */
.login-footer {
    text-align: center; color: rgba(255,255,255,.82); font-size: .8rem;
    padding: 1.5vh 20px 1vh 20px; text-shadow: 0 2px 8px rgba(0,0,0,.5);
}
.login-footer b { color: #fff; }
/* 背景图提示 */
.login-bg-tip {
    text-align: center; color: rgba(255,255,255,.95); font-size: .82rem;
    margin-bottom: 18px; padding: 8px 16px; display: inline-block;
    background: rgba(0,0,0,.32); border-radius: 999px; backdrop-filter: blur(6px);
}
.login-bg-tip code { background: rgba(255,255,255,.2); padding: 2px 8px; border-radius: 6px; }
/* ===== 登录页手机端适配（≤768px，不影响桌面） ===== */
@media (max-width: 768px) {
    .login-shell { padding: 1vh 12px 0 12px !important; }
    .lb-logo { width: 50px !important; height: 50px !important; }
    .lb-emoji { font-size: 2rem !important; }
    .lb-title { font-size: 1.45rem !important; letter-spacing: 3px !important; }
    .lb-sub { font-size: .8rem !important; letter-spacing: 1px !important; }
    [data-testid="stForm"] { padding: 16px 16px 12px 16px !important; }
    .lc-title { font-size: 1.1rem !important; }
    .lc-sub { font-size: .76rem !important; }
    .login-footer { font-size: .72rem !important; padding: 1vh 12px !important; }
    .login-bg-tip { font-size: .72rem !important; }
}
</style>
"""


def render_login_page():
    """渲染全屏背景风格的登录页（参考认证中心样式）。"""
    st.markdown(LOGIN_CSS, unsafe_allow_html=True)

    # 把背景直接设置到 .stApp 上，避免层级被自身渐变背景盖住
    bg = image_data_url("login_bg")
    if bg:
        st.markdown(
            '<style>.stApp {{ background: linear-gradient(rgba(8,20,38,.35), rgba(8,20,38,.5)), '
            "url('{}') center center / cover no-repeat fixed !important; }}</style>".format(bg),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<style>.stApp {{ background: linear-gradient(135deg, #0d1e33 0%, #173a5e 55%, '
            '#24527d 100%) !important; }}</style>',
            unsafe_allow_html=True,
        )

    st.markdown('<div class="login-shell">', unsafe_allow_html=True)

    # 顶部品牌：Logo + 两行标题，合并为一次渲染并用 inline style 保证居中
    logo_url = image_data_url("logo")
    if logo_url:
        brand_logo = '<img class="lb-logo" src="{}" alt="logo">'.format(logo_url)
    else:
        brand_logo = '<div class="lb-emoji">⚖️</div>'
    st.markdown(
        '<div style="width:100%;text-align:center;margin-bottom:2vh;">'
        + brand_logo +
        '<h1 class="lb-title" style="color:#fff!important;text-align:center!important;">智法节点通</h1>'
        '<div class="lb-sub" style="color:#fff!important;text-align:center!important;">司法流程辅助与节点提醒系统</div>'
        + (
            '<div class="login-bg-tip">🖼️ 背景图位：将图片放入 <code>assets/login_bg.png</code> '
            '即可铺满全屏（建议 1920×1080）</div>' if not bg else ''
        ) +
        '</div>',
        unsafe_allow_html=True,
    )

    # 居中登录卡片
    col_l, col_c, col_r = st.columns([1, 1.15, 1])
    with col_c:
        with st.form("login_form"):
            st.markdown(
                '<div class="lc-title" style="color:#fff!important;text-align:center!important;">🔑 账号登录</div>'
                '<div class="lc-sub" style="color:rgba(255,255,255,.92)!important;text-align:center!important;">请使用分配的账号密码登录以启用全部 AI 功能</div>',
                unsafe_allow_html=True,
            )
            username = st.text_input("账号", placeholder="请输入账号")
            password = st.text_input("密码", placeholder="请输入密码", type="password")
            submitted = st.form_submit_button("登 录", use_container_width=True)

            if submitted:
                if not username or not password:
                    st.error("❌ 账号和密码不能为空！")
                elif username != DEMO_USERNAME or password != DEMO_PASSWORD:
                    st.error("❌ 账号或密码错误，请重试！")
                else:
                    _key = get_api_key()
                    if not _key:
                        st.error("❌ 未配置 API Key！本地请在 .streamlit/secrets.toml 中配置 TOKENHUB_API_KEY；云端请在 Secrets 中配置。")
                    else:
                        with st.spinner("正在初始化系统..."):
                            try:
                                cli = HunyuanClient(_key, st.session_state.law_db)
                                st.session_state.hy_client = cli
                                st.success("✅ 登录成功！")
                                time.sleep(0.4)
                                st.rerun()
                            except Exception as e:
                                st.error(f"❌ 系统初始化失败：{str(e)}")

    st.markdown(
        '<div class="login-footer">'
        '⚖️ <b>智法节点通 · 司法流程辅助系统</b> &nbsp;|&nbsp; '
        '数据来源：<a href="https://flk.npc.gov.cn/" target="_blank" '
        'style="color:rgba(255,255,255,.9)">国家法律法规数据库</a>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.markdown('</div>', unsafe_allow_html=True)


# ===================== 国家法律法规数据库检索模块 =====================
class NationalLawDatabase:
    """国家法律法规数据库检索类"""
    
    def __init__(self):
        self.base_url = "https://flk.npc.gov.cn"
        self.search_url = "https://flk.npc.gov.cn/api/search"
        
        # 预设的法律知识库
        self.law_summaries = {
            "离婚": {
                "title": "中华人民共和国民法典·婚姻家庭编",
                "content": """**第一千零七十六条** 夫妻双方自愿离婚的，应当签订书面离婚协议，并亲自到婚姻登记机关申请离婚登记。
离婚协议应当载明双方自愿离婚的意思表示和对子女抚养、财产以及债务处理等事项协商一致的意见。

**第一千零七十九条** 夫妻一方要求离婚的，可以由有关组织进行调解或者直接向人民法院提起离婚诉讼。
人民法院审理离婚案件，应当进行调解；如果感情确已破裂，调解无效的，应当准予离婚。
有下列情形之一，调解无效的，应当准予离婚：
(一)重婚或者与他人同居；
(二)实施家庭暴力或者虐待、遗弃家庭成员；
(三)有赌博、吸毒等恶习屡教不改；
(四)因感情不和分居满二年；
(五)其他导致夫妻感情破裂的情形。""",
                "url": "https://flk.npc.gov.cn/detail/民法典"
            },
            "结婚": {
                "title": "中华人民共和国民法典·婚姻家庭编",
                "content": """**第一千零四十六条** 结婚应当男女双方完全自愿，禁止任何一方对另一方加以强迫，禁止任何组织或者个人加以干涉。

**第一千零四十七条** 结婚年龄，男不得早于二十二周岁，女不得早于二十周岁。

**第一千零四十八条** 直系血亲或者三代以内的旁系血亲禁止结婚。

**第一千零四十九条** 要求结婚的男女双方应当亲自到婚姻登记机关申请结婚登记。符合本法规定的，予以登记，发给结婚证。完成结婚登记，即确立婚姻关系。""",
                "url": "https://flk.npc.gov.cn/detail/民法典"
            },
            "合同": {
                "title": "中华人民共和国民法典·合同编",
                "content": """**第四百六十九条** 当事人订立合同，可以采用书面形式、口头形式或者其他形式。

**第五百七十七条** 当事人一方不履行合同义务或者履行合同义务不符合约定的，应当承担继续履行、采取补救措施或者赔偿损失等违约责任。

**第五百七十八条** 当事人一方明确表示或者以自己的行为表明不履行合同义务的，对方可以在履行期限届满前请求其承担违约责任。

**第五百八十四条** 当事人一方不履行合同义务或者履行合同义务不符合约定，造成对方损失的，损失赔偿额应当相当于因违约所造成的损失，包括合同履行后可以获得的利益。""",
                "url": "https://flk.npc.gov.cn/detail/民法典"
            },
            "劳动": {
                "title": "中华人民共和国劳动合同法",
                "content": """**第十条** 建立劳动关系，应当订立书面劳动合同。
已建立劳动关系，未同时订立书面劳动合同的，应当自用工之日起一个月内订立书面劳动合同。

**第十九条** 劳动合同期限三个月以上不满一年的，试用期不得超过一个月；劳动合同期限一年以上不满三年的，试用期不得超过二个月；三年以上固定期限和无固定期限的劳动合同，试用期不得超过六个月。

**第四十七条** 经济补偿按劳动者在本单位工作的年限，每满一年支付一个月工资。六个月以上不满一年的，按一年计算；不满六个月的，向劳动者支付半个月工资的经济补偿。

**第八十七条** 用人单位违反本法规定解除或者终止劳动合同的，应当依照本法第四十七条规定的经济补偿标准的二倍向劳动者支付赔偿金。""",
                "url": "https://flk.npc.gov.cn/detail/劳动合同法"
            },
            "侵权": {
                "title": "中华人民共和国民法典·侵权责任编",
                "content": """**第一千一百六十五条** 行为人因过错侵害他人民事权益造成损害的，应当承担侵权责任。
依照法律规定推定行为人有过错，其不能证明自己没有过错的，应当承担侵权责任。

**第一千一百七十九条** 侵害他人造成人身损害的，应当赔偿医疗费、护理费、交通费、营养费、住院伙食补助费等为治疗和康复支出的合理费用，以及因误工减少的收入。

**第一千一百八十三条** 侵害自然人人身权益造成严重精神损害的，被侵权人有权请求精神损害赔偿。""",
                "url": "https://flk.npc.gov.cn/detail/民法典"
            },
            "继承": {
                "title": "中华人民共和国民法典·继承编",
                "content": """**第一千一百二十七条** 遗产按照下列顺序继承：
(一)第一顺序：配偶、子女、父母；
(二)第二顺序：兄弟姐妹、祖父母、外祖父母。
继承开始后，由第一顺序继承人继承，第二顺序继承人不继承；没有第一顺序继承人继承的，由第二顺序继承人继承。

**第一千一百三十条** 同一顺序继承人继承遗产的份额，一般应当均等。
对生活有特殊困难又缺乏劳动能力的继承人，分配遗产时，应当予以照顾。""",
                "url": "https://flk.npc.gov.cn/detail/民法典"
            }
        }
    
    def search_laws(self, keyword: str, law_type: str = "all", page: int = 1, page_size: int = 10) -> Dict:
        """搜索法律法规"""
        matched_laws = self._search_from_preset(keyword)
        
        if matched_laws:  # 优先从预设知识库搜索
            return {
                "success": True,
                "total": len(matched_laws),
                "list": matched_laws,
                "keyword": keyword,
                "source": "法律知识库"
            }
        
        try:  # 从国家法律法规数据库搜索
            params = {
                "keyword": keyword,
                "page": page,
                "pageSize": page_size,
            }
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
            
            response = requests.get(self.search_url, params=params, headers=headers, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("list"):
                    return {
                        "success": True,
                        "total": data.get("total", 0),
                        "list": self._parse_search_results(data.get("list", [])),
                        "keyword": keyword,
                        "source": "国家法律法规数据库"
                    }
        except Exception:
            pass
        
        return self._get_empty_result(keyword)
    
    def _search_from_preset(self, keyword: str) -> List:  # 从预设知识库搜索
        """从预设知识库搜索"""
        results = []
        keyword_lower = keyword.lower()
        
        for key, law in self.law_summaries.items():
            if key in keyword_lower or keyword_lower in key:
                results.append({
                    "id": key,
                    "title": law["title"],
                    "content": law["content"],
                    "law_type": "法律",
                    "pub_date": "",
                    "pub_org": "全国人民代表大会",
                    "validity": "有效",
                    "summary": law["content"][:200],
                    "url": law.get("url", "https://flk.npc.gov.cn/")
                })
        
        return results
    
    def _parse_search_results(self, results: List) -> List:  # 解析国家法律法规数据库搜索结果
        """解析搜索结果"""
        parsed = []
        for item in results:
            parsed.append({
                "id": item.get("id", ""),
                "title": item.get("title", ""),
                "law_type": item.get("type", ""),
                "pub_date": item.get("pubDate", ""),
                "pub_org": item.get("pubOrg", ""),
                "validity": item.get("validity", ""),
                "summary": item.get("summary", "")[:200] if item.get("summary") else "",
                "url": f"https://flk.npc.gov.cn/detail/{item.get('id', '')}"
            })
        return parsed
    
    def _get_empty_result(self, keyword: str, error_msg: str = "") -> Dict:  # 返回空结果
        """返回空结果"""
        return {
            "success": False,
            "total": 0,
            "list": [],
            "keyword": keyword,
            "message": f"请访问国家法律法规数据库查询：https://flk.npc.gov.cn/"
        }
    
    def get_recommended_link(self, keyword: str) -> str:  # 获取推荐查询链接
        """获取推荐查询链接"""
        return f"https://flk.npc.gov.cn/?keyword={keyword}"

# ===================== 本地法律知识库 =====================
class LocalLawDatabase:
    """本地法律知识库"""
    
    def __init__(self, law_file="law_database.json"):
        self.law_file = law_file
        self.laws = {}
        self.load_laws()
    
    def load_laws(self):
        """从JSON文件加载法律知识"""
        if os.path.exists(self.law_file):
            try:
                with open(self.law_file, 'r', encoding='utf-8') as f:
                    self.laws = json.load(f)
            except Exception:
                self.create_default_laws()
        else:
            self.create_default_laws()
            self.save_laws()
    
    def create_default_laws(self):
        """创建默认法律库"""
        self.laws = {
            "民法典": {
                "keywords": ["离婚", "结婚", "合同", "侵权", "继承", "物权"],
                "content": "《中华人民共和国民法典》是新中国第一部以法典命名的法律，共7编、1260条。"
            },
            "劳动合同法": {
                "keywords": ["劳动", "工资", "加班", "辞职", "辞退", "试用期"],
                "content": "《中华人民共和国劳动合同法》是为了完善劳动合同制度，保护劳动者合法权益的法律。"
            }
        }
    
    def save_laws(self):
        """保存法律库到JSON文件"""
        try:
            with open(self.law_file, 'w', encoding='utf-8') as f:
                json.dump(self.laws, f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False

# ===================== 文本高亮处理器 =====================
class TextHighlighter:
    """文本高亮处理器 - 用于法律解释模块的关键信息变色"""
    
    def __init__(self):
        # 定义需要高亮的关键词模式（只保留三类）
        self.highlight_patterns = {
            # 时间期限 - 橙色高亮
            "time_limits": {
                "pattern": r"(\d+年|\d+个月|\d+日|\d+天|\d+小时|期间|期限|时效|起算|届满|延长|中断|中止|除斥期间|诉讼时效)",
                "color": "#e65100",
                "bg_color": "#fff3e0",
                "css_class": "time-limit"
            },
            # 法律条文 - 蓝色高亮
            "law_articles": {
                "pattern": r"(第[零一二三四五六七八九十百千万\d]+条|《[^》]+》|【[^】]+】)",
                "color": "#1565c0",
                "bg_color": "#e3f2fd",
                "css_class": "law-article"
            },
            # 程序步骤 - 青色高亮
            "procedures": {
                "pattern": r"(起诉|应诉|答辩|举证|质证|辩论|调解|和解|仲裁|复议|上诉|申诉|抗诉|再审|执行|查封|扣押|冻结|拍卖|变卖|立案|审理|判决|裁定|决定|送达|公告)",
                "color": "#00695c",
                "bg_color": "#e0f2f1",
                "css_class": "procedure"
            }
        }
        
        # 编译正则表达式
        self.compiled_patterns = {}
        for key, config in self.highlight_patterns.items():
            self.compiled_patterns[key] = {
                "regex": re.compile(config["pattern"]),
                "color": config["color"],
                "bg_color": config["bg_color"],
                "css_class": config["css_class"]
            }
    
    def highlight_text(self, text: str) -> str:
        """对文本进行高亮处理"""
        if not text:
            return text
        
        # 只转义 "<"，防止模型输出原生 HTML 被注入执行；
        # 不要转义 ">"、"&" 等符号，也不要整段 HTML 转义——
        # 整段转义会把 markdown 语法（加粗、标题、引用、链接）和 &gt; 弄坏，
        # 导致界面露出一堆 <span class="law-article"> 原始标签和 ** 符号。
        text = text.replace("<", "&lt;")
        
        # 使用集合记录已处理的位置，避免重复高亮
        processed_positions = set()
        
        # 收集所有匹配项
        all_matches = []
        for key, config in self.compiled_patterns.items():
            for match in config["regex"].finditer(text):
                start, end = match.span()
                # 检查是否与已有匹配重叠
                if not self._has_overlap(start, end, processed_positions):
                    all_matches.append({
                        "start": start,
                        "end": end,
                        "text": match.group(),
                        "css_class": config["css_class"]
                    })
        
        # 按起始位置排序
        all_matches.sort(key=lambda x: x["start"])
        
        # 应用高亮
        result = []
        last_end = 0
        for match in all_matches:
            start, end = match["start"], match["end"]
            # 跳过已处理的位置
            if start < last_end:
                continue
            # 添加前面的普通文本
            result.append(text[last_end:start])
            # 添加高亮文本
            highlighted = f'<span class="{match["css_class"]}">{text[start:end]}</span>'
            result.append(highlighted)
            last_end = end
            # 记录已处理位置
            for i in range(start, end):
                processed_positions.add(i)
        
        # 添加剩余文本
        result.append(text[last_end:])
        
        return "".join(result)
    
    def _has_overlap(self, start: int, end: int, positions: set) -> bool:
        """检查区间是否与已有位置重叠"""
        for i in range(start, end):
            if i in positions:
                return True
        return False
    
    def get_highlight_css(self) -> str:
        """获取高亮样式CSS"""
        css = """
        <style>
            /* 时间期限高亮 - 橙色 */
            .time-limit {
                background-color: #fff3e0;
                color: #e65100;
                font-weight: 600;
                padding: 2px 6px;
                border-radius: 4px;
                border-left: 3px solid #e65100;
                margin: 0 2px;
            }
            
            /* 法律条文高亮 - 蓝色 */
            .law-article {
                background-color: #e3f2fd;
                color: #1565c0;
                font-weight: 600;
                padding: 2px 6px;
                border-radius: 4px;
                border-left: 3px solid #1565c0;
                margin: 0 2px;
            }
            
            /* 程序步骤高亮 - 青色 */
            .procedure {
                background-color: #e0f2f1;
                color: #00695c;
                font-weight: 600;
                padding: 2px 6px;
                border-radius: 4px;
                border-left: 3px solid #00695c;
                margin: 0 2px;
            }
            
            /* 高亮图例 */
            .highlight-legend {
                display: flex;
                flex-wrap: wrap;
                gap: 16px;
                padding: 12px 16px;
                background: linear-gradient(135deg, #f5f7fa 0%, #e8ecf1 100%);
                border-radius: 12px;
                margin-bottom: 16px;
                border: 1px solid #d0d7de;
            }
            
            .legend-item {
                display: flex;
                align-items: center;
                gap: 8px;
                font-size: 13px;
            }
            
            .legend-color {
                width: 20px;
                height: 20px;
                border-radius: 4px;
                border-left: 3px solid;
            }
            
            .legend-label {
                color: #333;
                font-weight: 500;
            }
        </style>
        """
        return css
    
    def get_legend_html(self) -> str:
        """获取图例HTML"""
        legend_html = """
        <div class="highlight-legend">
            <div class="legend-item">
                <div class="legend-color" style="background-color: #fff3e0; border-left-color: #e65100;"></div>
                <span class="legend-label">🟠 时间期限</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #e3f2fd; border-left-color: #1565c0;"></div>
                <span class="legend-label">🔵 法律条文</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #e0f2f1; border-left-color: #00695c;"></div>
                <span class="legend-label">🔵 程序步骤</span>
            </div>
        </div>
        """
        return legend_html

# ===================== 混元AI客户端 =====================
class HunyuanClient:
    def __init__(self, api_key, law_db):  # 初始化 TokenHub AI 客户端
        self.api_key = api_key
        self.law_db = law_db
        self.national_law_db = NationalLawDatabase()
        self.highlighter = TextHighlighter()  # 初始化高亮处理器

    def _call(self, messages, temperature=0.7):
        """通过 TokenHub（OpenAI 兼容协议）发起一次对话请求。

        使用流式（SSE）接收：read 超时按"两次收到数据之间的间隔"计算，
        节点提醒 / 文书生成这类长输出不会再因为整体生成超过 90 秒而报 ReadTimeout。
        若服务端未按 SSE 返回，则退回普通 JSON 解析，行为与之前一致。
        """
        headers = {
            "Authorization": "Bearer " + self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "model": TOKENHUB_MODEL,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        resp = requests.post(
            TOKENHUB_CHAT_URL, headers=headers, json=payload,
            timeout=(15, 120), stream=True,
        )
        if resp.status_code != 200:
            raise RuntimeError("HTTP {} - {}".format(resp.status_code, resp.text[:300]))

        ctype = resp.headers.get("Content-Type", "")
        if "text/event-stream" not in ctype:
            data = resp.json()
            return data["choices"][0]["message"]["content"]

        parts = []
        for raw in resp.iter_lines(decode_unicode=False):
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                break
            try:
                obj = json.loads(chunk)
            except Exception:
                continue
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            piece = delta.get("content")
            if piece:
                parts.append(piece)
        return "".join(parts)

    def search_national_laws(self, keyword: str) -> Dict:  # 搜索国家法律法规数据库
        """搜索国家法律法规数据库"""
        return self.national_law_db.search_laws(keyword)

    def chat(self, prompt, system_prompt):
        """通用对话接口"""
        try:
            # 确保 prompt 不为空
            if not prompt or not prompt.strip():
                prompt = "你好"
            
            # 搜索国家法律法规数据库
            national_laws = self.national_law_db.search_laws(prompt)
            
            enhanced_system_prompt = system_prompt
            
            # 添加国家法律法规数据库结果
            if national_laws.get("success") and national_laws.get("list"):
                law_context = "\n\n**【国家法律法规数据库检索结果】**\n"
                law_context += f"🔍 搜索关键词：{prompt}\n"
                law_context += f"📊 共找到 {national_laws.get('total', 0)} 条相关法规\n\n"
                
                for law in national_laws.get("list", [])[:3]:
                    law_context += f"### 📜 {law.get('title', '未知标题')}\n"
                    law_context += f"{law.get('content', law.get('summary', ''))}\n"
                    if law.get('url'):
                        law_context += f"\n🔗 查看原文：{law.get('url')}\n"
                    law_context += "\n"
                
                enhanced_system_prompt += law_context + "\n请优先引用以上官方法律条文，给出专业、准确的回答。"
            else:
                search_url = self.national_law_db.get_recommended_link(prompt)
                enhanced_system_prompt += f"\n\n如需查询更多相关法律条文，请访问国家法律法规数据库：{search_url}"
            
            # 构建消息 - 只包含 system 和 user
            messages = [
                {"role": "system", "content": enhanced_system_prompt},
                {"role": "user", "content": prompt}
            ]
            return self._call(messages)
        except Exception as e:
            return f"❌ AI服务请求失败：{str(e)}\n\n您也可以直接访问国家法律法规数据库 https://flk.npc.gov.cn/ 查询"

    def chat_with_history(self, messages, system_prompt, current_prompt, mode="智能对话"):
        """支持多轮对话"""
        try:
            # 使用传入的 current_prompt 作为当前用户问题
            user_question = current_prompt if current_prompt and current_prompt.strip() else "你好"
            
            # 搜索国家法律法规数据库
            national_laws = self.national_law_db.search_laws(user_question)
            
            enhanced_system_prompt = system_prompt
            
            # 添加国家法律法规数据库结果
            if national_laws.get("success") and national_laws.get("list"):
                law_context = "\n\n**【国家法律法规数据库检索结果】**\n"
                law_context += f"🔍 搜索关键词：{user_question}\n"
                law_context += f"📊 共找到 {national_laws.get('total', 0)} 条相关法规\n\n"
                for law in national_laws.get("list", [])[:3]:
                    law_context += f"### 📜 {law.get('title', '未知标题')}\n"
                    law_context += f"{law.get('content', law.get('summary', ''))}\n"
                    if law.get('url'):
                        law_context += f"\n🔗 查看原文：{law.get('url')}\n"
                    law_context += "\n"
                enhanced_system_prompt += law_context + "\n请优先引用以上官方法律条文，给出专业、准确的回答。"
            else:
                search_url = self.national_law_db.get_recommended_link(user_question)
                enhanced_system_prompt += f"\n\n如需查询更多相关法律条文，请访问国家法律法规数据库：{search_url}"
            
            # 构建消息列表
            full_messages = [{"role": "system", "content": enhanced_system_prompt}]
            
            # 添加历史消息（过滤旧版本残留的异常消息，避免污染上下文）
            for msg in messages:
                role = msg.get("role", "")
                content = msg.get("content", "")

                # 只添加有效角色和非空内容的消息
                if role in ["user", "assistant"] and content and content.strip():
                    if any(k in content for k in _BAD_MSG_KEYS):
                        continue
                    full_messages.append({"role": role, "content": content.strip()})
            
            # 添加当前用户问题
            full_messages.append({"role": "user", "content": user_question})
            
            response_text = self._call(full_messages)

            # 这里始终返回原始 markdown 文本；高亮标签只在渲染时按当前模式统一生成，
            # 避免把 <span> 标签写进历史消息（切换模式后就会露出原始标签）。
            return response_text
            
        except Exception as e:
            error_msg = str(e)
            print(f"Error in chat_with_history: {error_msg}")
            
            # 如果是参数错误，尝试使用简化的chat方法
            if "InvalidParameter" in error_msg:
                try:
                    user_question = current_prompt if current_prompt and current_prompt.strip() else "你好"
                    return self.chat(user_question, system_prompt)
                except Exception as fallback_error:
                    return f"❌ 请求失败：{str(fallback_error)}"
            
            return f"❌ 请求失败：{error_msg}\n\n您也可以直接访问国家法律法规数据库 https://flk.npc.gov.cn/ 查询"

    def generate_document(self, doc_type: str, case_info: Dict) -> str:
        """生成法律文书"""
        try:
            doc_prompts = {
                "起诉状": f"""请根据以下信息生成一份标准的民事起诉状：

原告信息：{case_info.get('plaintiff', '未提供')}
被告信息：{case_info.get('defendant', '未提供')}
诉讼请求：{case_info.get('claims', '未提供')}
事实与理由：{case_info.get('facts', '未提供')}

请按照法律文书格式生成，包括：标题、当事人信息、诉讼请求、事实与理由、此致、落款等。""",

                "答辩状": f"""请根据以下信息生成一份标准的民事答辩状：

被告信息：{case_info.get('defendant', '未提供')}
原告信息：{case_info.get('plaintiff', '未提供')}
答辩意见：{case_info.get('defense', '未提供')}

请按照法律文书格式生成。""",

                "上诉状": f"""请根据以下信息生成一份标准的民事上诉状：

上诉人：{case_info.get('appellant', '未提供')}
被上诉人：{case_info.get('appellee', '未提供')}
上诉请求：{case_info.get('requests', '未提供')}
上诉理由：{case_info.get('reasons', '未提供')}

请按照法律文书格式生成。""",

                "劳动仲裁申请书": f"""请根据以下信息生成一份劳动仲裁申请书：

申请人：{case_info.get('applicant', '未提供')}
被申请人：{case_info.get('respondent', '未提供')}
仲裁请求：{case_info.get('claims', '未提供')}
事实与理由：{case_info.get('facts', '未提供')}

请按照劳动仲裁申请书格式生成。"""
            }
            
            prompt = doc_prompts.get(doc_type, doc_prompts["起诉状"])
            
            messages = [
                {"role": "system", "content": "你是专业的法律文书生成助手，请严格按照法律文书格式生成规范、严谨的法律文书。"},
                {"role": "user", "content": prompt}
            ]
            return self._call(messages)
        except Exception as e:
            return f"❌ 文书生成失败：{str(e)}"

    def process_node_reminder(self, case_type: str, case_details: str) -> str:
        """处理节点提醒功能"""
        try:
            prompt = f"""请根据以下案件信息，分析并输出完整的法律流程节点和具体时间提醒：

案件类型：{case_type}
案件详情：{case_details}

请按以下格式输出：
1. 案件流程节点（按时间顺序列出每个关键节点）
2. 每个节点的具体法律时效和时间限制
3. 重要提醒事项（如证据保存、诉讼时效等）
4. 建议的行动步骤

请确保信息准确、实用。"""
            
            messages = [
                {"role": "system", "content": "你是专业的法律流程助手，请结合国家法律法规，分析案件的关键节点、法律时效、流程提醒。回答要清晰易懂，标注重要时间节点。"},
                {"role": "user", "content": prompt}
            ]
            return self._call(messages)
        except Exception as e:
            return f"❌ 节点提醒服务请求失败：{str(e)}\n\n您也可以直接访问国家法律法规数据库 https://flk.npc.gov.cn/ 查询相关法律流程。"

# ===================== 页面配置 =====================
st.set_page_config(
    page_title="司法流程辅助系统", 
    page_icon="⚖️", 
    layout="wide",
    initial_sidebar_state="expanded"
)

# ===================== 会话状态初始化 =====================
def init_session_state():
    """初始化所有 session state 变量"""
    if "hy_client" not in st.session_state:
        st.session_state.hy_client = None
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "history" not in st.session_state:
        st.session_state.history = []
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = ""
    if "welcome_shown" not in st.session_state:  # 标记欢迎消息是否已显示
        st.session_state.welcome_shown = False
    if "mode" not in st.session_state:
        st.session_state.mode = "智能对话"
    if "law_db" not in st.session_state:
        st.session_state.law_db = LocalLawDatabase()
    if "highlighter" not in st.session_state:
        st.session_state.highlighter = TextHighlighter()

init_session_state()

# 注入高亮样式CSS + 全局主题样式
st.markdown(st.session_state.highlighter.get_highlight_css(), unsafe_allow_html=True)
inject_global_css()

# ===================== 登录区域 =====================
if st.session_state.hy_client is None:
    render_login_page()
    st.stop()

# 登录后：注入主界面专用样式（登录页不受影响）
inject_main_css()

# 退出登录：侧栏底部轻量链接触发（避免大号实心按钮占用纵向空间）
if st.query_params.get("logout"):
    st.session_state.hy_client = None
    st.session_state.messages = []
    st.session_state.welcome_shown = False
    st.query_params.clear()
    st.rerun()

# ===================== 豆包式侧边栏 =====================
with st.sidebar:
    # 顶部品牌（有 assets/logo.png 时用真实 Logo 图，否则退回 ⚖ 占位）
    _sb_logo_url = image_data_url("logo")
    _sb_logo_html = (
        '<div class="sbd-logo sbd-logo-img"><img src="{}" alt="logo"></div>'.format(_sb_logo_url)
        if _sb_logo_url else '<div class="sbd-logo">⚖</div>'
    )
    st.markdown(
        '<div class="side-brand-dou">'
        + _sb_logo_html +
        '<div><div class="sbd-name">智法节点通</div>'
        '<div class="sbd-sub">司法流程辅助 · 节点提醒</div></div></div>',
        unsafe_allow_html=True,
    )

    # 主操作：新建对话（primary 主按钮，主题色科技蓝）
    if st.button("＋  新建对话", key="sb_new_chat", use_container_width=True, type="primary"):
        new_chat()
        st.rerun()

    # 历史搜索框（紧凑）
    history_query = st.text_input(
        "搜索历史对话", key="sb_history_search",
        placeholder="搜索历史对话…", label_visibility="collapsed",
    )

    # 常驻导航：国家法律法规数据库（新标签页）
    st.markdown(
        '<a class="sb-link" href="https://flk.npc.gov.cn/" target="_blank" rel="noopener noreferrer">'
        '<span class="sbl-ico">' + ICO_SCALE + '</span>'
        '<span>国家法律法规数据库<small>全国人大官网 · 权威检索</small></span>'
        '<span class="sbl-ext">↗</span></a>',
        unsafe_allow_html=True,
    )

    # 中部：历史记录 / 案件分组（支持搜索过滤）
    st.markdown('<div class="side-sec-title">历史对话</div>', unsafe_allow_html=True)
    history = st.session_state.get("history", [])
    if history_query and history_query.strip():
        q = history_query.strip().lower()
        history = [h for h in history if q in h.get("title", "").lower()]
    if history:
        for i, item in enumerate(history[:12]):
            title = item.get("title", "未命名对话")
            if st.button("◷  " + title, key="hist_{}".format(i), use_container_width=True):
                # 搜索过滤后用原始索引定位
                orig_idx = st.session_state.get("history", []).index(item)
                load_chat(orig_idx)
                st.rerun()
    else:
        st.markdown(
            '<div class="history-item"><span class="hi-ico">◷</span>'
            '<span class="hi-title">暂无历史对话</span></div>',
            unsafe_allow_html=True,
        )

    # 底部：连接状态 / 使用帮助 / 轻量系统操作
    st.markdown('<div class="side-sec-title">系统</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sb-status"><i class="dot-online"></i>腾讯云 AI 已连接</div>',
        unsafe_allow_html=True,
    )
    with st.expander("使用帮助", expanded=False):
        st.markdown("""
**功能介绍**
- ◇ 智能对话：日常法律咨询，通俗解答
- § 法律解释：解读条文，关键信息自动高亮
- ◷ 节点提醒：分析案件流程节点与时效
- ▤ 文书生成：生成标准法律文书

**使用技巧**
- 支持多轮对话、自动检索法条
- 按 Enter 发送消息，Shift+Enter 换行

**数据来源**
- 国家法律法规数据库（全国人大官网）
""")
    # 免责声明（小号低对比浅色字，链接保留可点击）
    st.markdown(
        '<div class="sb-disclaimer">'
        '内容由 AI 生成，仅供参考 · 法律事务请咨询专业律师 · 数据来源 '
        '<a href="https://flk.npc.gov.cn/" target="_blank" rel="noopener noreferrer">国家法律法规数据库 ↗</a>'
        '</div>',
        unsafe_allow_html=True,
    )
    sb_col1, sb_col2 = st.columns([1, 1], gap="small")
    with sb_col1:
        if st.button("设置", key="sb_settings", type="tertiary", use_container_width=True):
            st.info("当前使用腾讯云混元大模型，密钥已在登录时配置。")
    with sb_col2:
        st.markdown(
            '<a class="sb-quit-link" href="?logout=1">退出登录</a>',
            unsafe_allow_html=True,
        )

# ===================== 模式工具条 =====================
# 节点提醒 / 文书生成是独立表单页（内部 st.stop），工具条放页面顶部保证可切回其他模式
if st.session_state.mode in ("节点提醒", "文书生成"):
    render_mode_toolbar()

# ===================== 节点提醒模式 =====================
if st.session_state.mode == "节点提醒":
    st.markdown('<div class="mode-page-head">'
                '<h2>◷ 法律流程节点提醒</h2>'
                '<p>填写案件情况，智能分析法律流程节点与关键时间提醒</p></div>',
                unsafe_allow_html=True)

    with st.form("node_reminder_form"):
        case_options = ["离婚纠纷", "合同纠纷", "劳动纠纷", "侵权纠纷", "继承纠纷", "房产纠纷", "消费者权益纠纷", "其他"]
        case_type = st.selectbox("案件类型", case_options)
        
        case_details = st.text_area(
            "案件详情", 
            placeholder="请详细描述您的情况，例如：\n- 事件发生时间\n- 涉及的主要问题\n- 当前进展状态\n- 您的具体需求等",
            height=200
        )
        
        submitted = st.form_submit_button("🔍 分析流程节点", use_container_width=True)
        
        if submitted:
            if not case_details:
                st.error("❌ 请填写案件详情")
            else:
                with st.spinner("正在分析法律流程节点..."):
                    try:
                        result = st.session_state.hy_client.process_node_reminder(case_type, case_details)
                        st.markdown("### 📋 法律流程节点分析")
                        st.markdown(result)
                    except Exception as e:
                        st.error(f"❌ 分析失败：{str(e)}")
    
    st.stop()

# ===================== 文书生成模式 =====================
if st.session_state.mode == "文书生成":
    st.markdown('<div class="mode-page-head">'
                '<h2>▤ 法律文书生成</h2>'
                '<p>填写以下信息，系统将自动生成标准法律文书</p></div>',
                unsafe_allow_html=True)

    doc_type = st.selectbox("文书类型", ["起诉状", "答辩状", "上诉状", "劳动仲裁申请书"])
    
    with st.form("document_form"):
        if doc_type == "起诉状":
            plaintiff = st.text_area("原告信息", placeholder="姓名、性别、身份证号、住址、联系方式等")
            defendant = st.text_area("被告信息", placeholder="姓名、性别、身份证号、住址、联系方式等")
            claims = st.text_area("诉讼请求", placeholder="请列出具体的诉讼请求，每项一行")
            facts = st.text_area("事实与理由", placeholder="请详细描述案件事实和法律依据")
            
            submitted = st.form_submit_button("生成起诉状", use_container_width=True)
            
            if submitted:
                with st.spinner("正在生成起诉状..."):
                    case_info = {
                        "plaintiff": plaintiff,
                        "defendant": defendant,
                        "claims": claims,
                        "facts": facts
                    }
                    result = st.session_state.hy_client.generate_document("起诉状", case_info)
                    st.markdown("### 📝 生成的起诉状")
                    st.markdown(result)
        
        elif doc_type == "答辩状":
            defendant = st.text_area("被告信息", placeholder="姓名、性别、身份证号、住址、联系方式等")
            plaintiff = st.text_area("原告信息", placeholder="原告姓名")
            defense = st.text_area("答辩意见", placeholder="请列出答辩意见和法律依据")
            
            submitted = st.form_submit_button("生成答辩状", use_container_width=True)
            
            if submitted:
                with st.spinner("正在生成答辩状..."):
                    case_info = {
                        "defendant": defendant,
                        "plaintiff": plaintiff,
                        "defense": defense
                    }
                    result = st.session_state.hy_client.generate_document("答辩状", case_info)
                    st.markdown("### 📝 生成的答辩状")
                    st.markdown(result)
        
        elif doc_type == "上诉状":
            appellant = st.text_area("上诉人信息", placeholder="姓名、性别、身份证号等")
            appellee = st.text_area("被上诉人信息", placeholder="姓名、性别、身份证号等")
            requests = st.text_area("上诉请求", placeholder="请列出上诉请求")
            reasons = st.text_area("上诉理由", placeholder="请详细说明上诉理由")
            
            submitted = st.form_submit_button("生成上诉状", use_container_width=True)
            
            if submitted:
                with st.spinner("正在生成上诉状..."):
                    case_info = {
                        "appellant": appellant,
                        "appellee": appellee,
                        "requests": requests,
                        "reasons": reasons
                    }
                    result = st.session_state.hy_client.generate_document("上诉状", case_info)
                    st.markdown("### 📝 生成的上诉状")
                    st.markdown(result)
        
        elif doc_type == "劳动仲裁申请书":
            applicant = st.text_area("申请人信息", placeholder="姓名、性别、身份证号、住址、联系方式等")
            respondent = st.text_area("被申请人信息", placeholder="公司名称、法定代表人、地址等")
            claims = st.text_area("仲裁请求", placeholder="请列出具体的仲裁请求")
            facts = st.text_area("事实与理由", placeholder="请详细描述事实经过")
            
            submitted = st.form_submit_button("生成仲裁申请书", use_container_width=True)
            
            if submitted:
                with st.spinner("正在生成劳动仲裁申请书..."):
                    case_info = {
                        "applicant": applicant,
                        "respondent": respondent,
                        "claims": claims,
                        "facts": facts
                    }
                    result = st.session_state.hy_client.generate_document("劳动仲裁申请书", case_info)
                    st.markdown("### 📝 生成的劳动仲裁申请书")
                    st.markdown(result)
    
    st.stop()

# ===================== 智能对话主聊天区域（豆包式） =====================
st.markdown('<div class="chat-main">', unsafe_allow_html=True)

# —— 先把待发送问题生成回复、写入 messages，再统一渲染 ——
# 关键：所有 chat_message 必须在 st.chat_input 之前渲染，
# 否则新消息会插到输入框下方，把输入框顶到消息中间（输入框应固定在窗口最底部）。
_pending = st.session_state.get("pending_prompt", "")
if _pending and _pending.strip():
    st.session_state.pending_prompt = ""
    _q = _pending.strip()
    st.session_state.messages.append({"role": "user", "content": _q})
    _system_prompts = {
        "法律解释": """你是专业法律科普助手。
请结合国家法律法规数据库的官方条文，提供针对性的法律解读。
回答中请注明法律条文来源，必要时提供官方链接。
回答要通俗易懂，直接回答用户的问题，不要反问用户。
回答要条理清晰，可以适当使用标题、列表等格式。""",

        "智能对话": """你是专业的法律顾问。
请结合国家法律法规，用通俗易懂的语言解答法律问题。
优先引用官方法律条文，给出切实可行的建议。
直接回答用户的问题，不要反问用户。"""
    }
    _sp = _system_prompts.get(st.session_state.mode, _system_prompts["智能对话"])
    with st.spinner("正在检索国家法律法规数据库…"):
        try:
            _history = st.session_state.messages[:-1]
            _response = st.session_state.hy_client.chat_with_history(
                _history, _sp, _q, st.session_state.mode
            )
        except Exception as _e:
            _response = f"请求失败：{str(_e)}"
    st.session_state.messages.append({"role": "assistant", "content": _response})

# —— 法律解释模式：紧凑高亮图例 ——
if st.session_state.mode == "法律解释":
    st.markdown(LEGEND_INLINE_HTML, unsafe_allow_html=True)

# —— 空状态：居中欢迎语 ——
if not st.session_state.messages:
    _hero_logo_url = image_data_url("logo")
    _hero_logo_html = (
        '<div class="eh-logo eh-logo-img"><img src="{}" alt="logo"></div>'.format(_hero_logo_url)
        if _hero_logo_url else '<div class="eh-logo">⚖</div>'
    )
    st.markdown(
        '<div class="empty-hero">'
        + _hero_logo_html +
        '<div class="eh-title">今天需要处理什么法律问题？</div>'
        '<div class="eh-sub">智法节点通 · 连接国家法律法规数据库，为你提供专业解答</div>'
        '</div>',
        unsafe_allow_html=True,
    )

# —— 显示对话历史（过滤旧版本残留的异常消息）——
for msg in st.session_state.messages:
    _text = _clean_content(msg)
    if not _text:
        continue
    with st.chat_message(msg["role"], avatar=assistant_avatar() if msg["role"] == "assistant" else None):
        if msg["role"] == "assistant":
            is_legal = st.session_state.mode == "法律解释"
            # 历史消息里可能残留旧版高亮标签，先还原为纯 markdown；
            # 只有"法律解释"模式才在渲染时套高亮 span，其他模式按普通 markdown 渲染，
            # 这样切换模式也不会露出 <span> 标签。
            _raw = _strip_legacy_highlight(_text)
            # 必须用 if/else 语句而不是单行条件表达式：
            # st.markdown 返回 DeltaGenerator 对象，独立成行的条件表达式会被
            # Streamlit 的 magic 机制自动渲染出整个对象的 repr/文档字符串，
            # 即在回复下面吐出一大段 "DeltaGenerator(...) root_container..." 乱码。
            if is_legal:
                _render_text = st.session_state.highlighter.highlight_text(_raw)
                st.markdown(_render_text, unsafe_allow_html=True)
            else:
                st.markdown(_raw)
            cites = citation_chips(_raw)
            if cites:
                st.markdown(cites, unsafe_allow_html=True)
        else:
            st.markdown(_text)

# —— 空状态：只保留推荐问题，与底部工作区分开 ——
if not st.session_state.messages:
    recs = RECOMMENDED.get(st.session_state.mode, RECOMMENDED["智能对话"])
    rec_texts = [r[0] for r in recs]
    st.markdown('<div class="rec-label">试试这样问</div>', unsafe_allow_html=True)
    st.pills(
        "推荐问题", rec_texts,
        format_func=lambda t: next((r[1] + "  " + t for r in recs if r[0] == t), t),
        key="rec_pills", label_visibility="collapsed",
        on_change=on_recommend_change,
    )

# —— 底部留白：固定输入区会盖住视口底部，这里用真实高度的占位块把最后一条回复顶上来 ——
st.markdown('<div class="chat-bottom-space"></div>', unsafe_allow_html=True)

# —— 底部工作区：弹性留白 + 模式栏，紧贴输入框 ——
st.markdown('<div class="dock-spacer"></div>', unsafe_allow_html=True)
render_mode_toolbar()

# —— 输入框：固定在窗口最底部；只负责收集输入，回复已在上方的待处理块生成 ——
st.markdown('</div><div class="chat-tail"></div>', unsafe_allow_html=True)  # 关闭 chat-main；尾部标记用于消除末尾 gap
st.chat_input(
    MODE_CONFIG.get(st.session_state.mode, MODE_CONFIG["智能对话"])[2],
    key="chat_box",
    on_submit=on_chat_submit,
)
