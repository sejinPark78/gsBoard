import os
from jinja2 import ChoiceLoader, FileSystemLoader, Environment
from fastapi.templating import Jinja2Templates

THEMES_DIR = "themes"
DEFAULT_THEME = "gs-modern"


def get_available_themes() -> list[str]:
    if not os.path.isdir(THEMES_DIR):
        return [DEFAULT_THEME]
    themes = [
        d for d in sorted(os.listdir(THEMES_DIR))
        if os.path.isdir(os.path.join(THEMES_DIR, d)) and not d.startswith(".")
    ]
    return themes if themes else [DEFAULT_THEME]



def _calc_upcoming_bdays_sync():
    try:
        import pymysql
        from datetime import date
        conn = pymysql.connect(host="db", user="root", password="rootpassword", database="gnuboard", charset="utf8mb4")
        with conn.cursor() as cur:
            cur.execute("SELECT cm_name, cm_birth FROM gs_church_member WHERE cm_birth != ''")
            rows = cur.fetchall()
        conn.close()
        today = date.today()
        names = []
        for name, b_str in rows:
            if not b_str or len(b_str) < 10:
                continue
            parts = b_str.replace(".", "-").split("-")
            bm, bd = int(parts[1]), int(parts[2])
            try:
                ty = date(today.year, bm, bd)
            except ValueError:
                ty = date(today.year, 2, 28)
            nb = date(today.year + 1, bm, bd) if ty < today else ty
            diff = (nb - today).days
            if 0 <= diff <= 7:
                names.append(f"{name}({'오늘!' if diff == 0 else 'D-' + str(diff)})")
        return names
    except Exception:
        return []

def render_themed_template(request, name: str, context: dict, status_code: int = 200):
    from api.board import strip_html, render_media_content, extract_thumbnail_from_post, is_image_path, is_new_post, is_hot_post

    # 관리자 페이지(/admin)는 외부 테마 오류에 영향받지 않도록 항상 기본 테마(gs-modern)로 렌더링
    if name.startswith("admin"):
        active_theme = DEFAULT_THEME
    else:
        active_theme = getattr(request.state, "active_theme", DEFAULT_THEME) or DEFAULT_THEME

    search_paths = []
    theme_path = os.path.join(THEMES_DIR, active_theme)
    if os.path.isdir(theme_path):
        search_paths.append(theme_path)

    default_path = os.path.join(THEMES_DIR, DEFAULT_THEME)
    if default_path not in search_paths and os.path.isdir(default_path):
        search_paths.append(default_path)

    search_paths.append("templates")

    env = Environment(loader=ChoiceLoader([FileSystemLoader(p) for p in search_paths]), autoescape=True)
    env.filters["strip_html"] = strip_html
    env.filters["render_media"] = render_media_content
    env.filters["thumb"] = extract_thumbnail_from_post
    env.filters["is_image"] = is_image_path
    env.filters["is_new"] = is_new_post
    env.filters["is_hot"] = is_hot_post

    tpl = Jinja2Templates(env=env)
    return tpl.TemplateResponse(request=request, name=name, context=context, status_code=status_code)
