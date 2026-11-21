import re
from datetime import date, timedelta
from sqlalchemy import text


def parse_user_agent(ua: str) -> tuple[str, str, str]:
    """User-Agent 문자열에서 (브라우저, OS, 접속기기)를 정확히 추출합니다."""
    if not ua:
        return ("Unknown", "Unknown", "unknown")
    ua_l = ua.lower()

    # 1) 봇 / 크롤러 판별
    bots = [
        ("Bytespider", "bytespider"),
        ("Googlebot", "googlebot"),
        ("Bingbot", "bingbot"),
        ("Yeti (Naver)", "yeti"),
        ("Daum", "daum"),
        ("AhrefsBot", "ahrefsbot"),
        ("SemrushBot", "semrushbot"),
        ("GPTBot", "gptbot"),
        ("ClaudeBot", "claudebot"),
        ("Python-requests", "python"),
        ("Curl", "curl"),
    ]
    for label, key in bots:
        if key in ua_l:
            os_name = "Android" if "android" in ua_l else ("Linux" if "linux" in ua_l else "Bot")
            dev = "mobile" if "mobile" in ua_l else "bot"
            return (label, os_name, dev)

    # 2) OS 판별
    if "iphone" in ua_l or "ipad" in ua_l or "ipod" in ua_l:
        os_name = "iOS"
    elif "android" in ua_l:
        os_name = "Android"
    elif "windows" in ua_l:
        os_name = "Windows"
    elif "mac os x" in ua_l or "macintosh" in ua_l:
        os_name = "Mac OS X"
    elif "linux" in ua_l:
        os_name = "Linux"
    else:
        os_name = "Other"

    # 3) 브라우저 판별
    if "edg/" in ua_l:
        browser = "Edge"
    elif "whale/" in ua_l:
        browser = "Naver Whale"
    elif "samsungbrowser" in ua_l:
        browser = "Samsung Internet"
    elif "opr/" in ua_l or "opera" in ua_l:
        browser = "Opera"
    elif "chrome/" in ua_l and "mobile" in ua_l:
        browser = "Chrome Mobile"
    elif "chrome/" in ua_l:
        browser = "Chrome"
    elif "firefox/" in ua_l:
        browser = "Firefox"
    elif "safari/" in ua_l and "mobile" in ua_l:
        browser = "Mobile Safari"
    elif "safari/" in ua_l:
        browser = "Safari"
    else:
        browser = "Other"

    # 4) 기기 판별
    if any(k in ua_l for k in ("mobile", "iphone", "ipod", "android")):
        device = "mobile"
    elif "ipad" in ua_l or "tablet" in ua_l:
        device = "tablet"
    elif os_name in ("Windows", "Mac OS X", "Linux"):
        device = "pc"
    else:
        device = "unknown"

    return (browser, os_name, device)


async def track_and_get_visit_stats(request, session) -> dict:
    """방문자 IP/날짜 기준 중복 방지 카운트 및 오늘/어제/최대/전체 방문자 집계 반환"""
    today = date.today()
    yesterday = today - timedelta(days=1)
    today_str = today.isoformat()
    yesterday_str = yesterday.isoformat()

    path = request.url.path
    if not path.startswith(("/static", "/data", "/favicon")):
        visited_day = request.session.get("visited_date")
        if visited_day != today_str:
            client_ip = (
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else "127.0.0.1")
            )
            user_agent = (request.headers.get("user-agent") or "")[:255]
            referer = (request.headers.get("referer") or "")[:255]
            browser, os_name, device = parse_user_agent(user_agent)

            try:
                exists = (
                    await session.execute(
                        text("SELECT vi_id FROM gs_visit WHERE vi_ip = :ip AND vi_date = :dt LIMIT 1"),
                        {"ip": client_ip, "dt": today_str},
                    )
                ).scalar()

                if not exists:
                    next_vi_id = (
                        await session.execute(text("SELECT COALESCE(MAX(vi_id), 0) + 1 FROM gs_visit"))
                    ).scalar()
                    await session.execute(
                        text(
                            "INSERT INTO gs_visit (vi_id, vi_ip, vi_date, vi_time, vi_referer, vi_agent, vi_browser, vi_os, vi_device) "
                            "VALUES (:id, :ip, :dt, CURTIME(), :ref, :ua, :br, :os, :dev)"
                        ),
                        {
                            "id": next_vi_id,
                            "ip": client_ip,
                            "dt": today_str,
                            "ref": referer,
                            "ua": user_agent,
                            "br": browser,
                            "os": os_name,
                            "dev": device,
                        },
                    )
                    await session.execute(
                        text(
                            "INSERT INTO gs_visit_sum (vs_date, vs_count) VALUES (:dt, 1) "
                            "ON DUPLICATE KEY UPDATE vs_count = vs_count + 1"
                        ),
                        {"dt": today_str},
                    )
                    await session.commit()

                request.session["visited_date"] = today_str
            except Exception:
                await session.rollback()

    today_cnt = (
        await session.execute(text("SELECT COALESCE(vs_count, 0) FROM gs_visit_sum WHERE vs_date = :dt"), {"dt": today_str})
    ).scalar() or 0
    yesterday_cnt = (
        await session.execute(text("SELECT COALESCE(vs_count, 0) FROM gs_visit_sum WHERE vs_date = :dt"), {"dt": yesterday_str})
    ).scalar() or 0
    max_cnt = (
        await session.execute(text("SELECT COALESCE(MAX(vs_count), 0) FROM gs_visit_sum"))
    ).scalar() or 0
    total_cnt = (
        await session.execute(text("SELECT COALESCE(SUM(vs_count), 0) FROM gs_visit_sum"))
    ).scalar() or 0

    return {
        "today": int(today_cnt),
        "yesterday": int(yesterday_cnt),
        "max": int(max_cnt),
        "total": int(total_cnt),
    }
