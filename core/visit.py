from datetime import date, timedelta
from sqlalchemy import text


async def track_and_get_visit_stats(request, session) -> dict:
    """방문자 IP/날짜 기준 중복 방지 카운트 및 오늘/어제/최대/전체 방문자 집계 반환"""
    today = date.today()
    yesterday = today - timedelta(days=1)
    today_str = today.isoformat()
    yesterday_str = yesterday.isoformat()

    # 정적 파일(/static, /data)이나 favicon 요청은 카운트에서 제외
    path = request.url.path
    if not path.startswith(("/static", "/data", "/favicon")):
        # 브라우저 세션 당 하루 1회 방문 집계 (DB 부하 최소화 및 정확한 순방문자 집계)
        visited_day = request.session.get("visited_date")
        if visited_day != today_str:
            client_ip = (
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else "127.0.0.1")
            )
            user_agent = (request.headers.get("user-agent") or "")[:255]
            referer = (request.headers.get("referer") or "")[:255]

            try:
                # gs_visit 에 동일 날짜/IP 기록이 없는지 확인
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
                            "VALUES (:id, :ip, :dt, CURTIME(), :ref, :ua, '', '', '')"
                        ),
                        {"id": next_vi_id, "ip": client_ip, "dt": today_str, "ref": referer, "ua": user_agent},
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

    # 오늘 / 어제 / 최대 / 전체 통계 조회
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
