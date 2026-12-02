from datetime import datetime, date
from typing import Optional, Dict, Type
from sqlalchemy import String, Integer, Text, DateTime, Date, func
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base
from core.config import settings

PREFIX = settings.DB_TABLE_PREFIX


# 1. 기본 환경설정 테이블 (gs_config)
class Config(Base):
    __tablename__ = f"{PREFIX}config"

    cf_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cf_title: Mapped[str] = mapped_column(String(255), default="GS-Board")
    cf_logo_light: Mapped[str] = mapped_column(String(255), default="")
    cf_logo_dark: Mapped[str] = mapped_column(String(255), default="")
    cf_favicon: Mapped[str] = mapped_column(String(255), default="")
    cf_main_banners: Mapped[str] = mapped_column(Text, default="[]")
    cf_theme: Mapped[str] = mapped_column(String(100), default="gs-modern")
    cf_admin: Mapped[str] = mapped_column(String(100), default="admin")
    cf_admin_email: Mapped[str] = mapped_column(String(100), default="")
    cf_admin_email_name: Mapped[str] = mapped_column(String(100), default="GS-Board")
    cf_use_point: Mapped[int] = mapped_column(Integer, default=1)
    cf_login_point: Mapped[int] = mapped_column(Integer, default=100)
    cf_cut_name: Mapped[int] = mapped_column(Integer, default=15)
    cf_nick_modify: Mapped[int] = mapped_column(Integer, default=60)
    cf_open_modify: Mapped[int] = mapped_column(Integer, default=0)
    cf_new_del: Mapped[int] = mapped_column(Integer, default=30)
    cf_memo_del: Mapped[int] = mapped_column(Integer, default=180)
    cf_visit_del: Mapped[int] = mapped_column(Integer, default=180)
    cf_popular_del: Mapped[int] = mapped_column(Integer, default=180)
    cf_optimize_date: Mapped[date] = mapped_column(Date, default=func.current_date())
    cf_write_pages: Mapped[int] = mapped_column(Integer, default=10)
    cf_mobile_pages: Mapped[int] = mapped_column(Integer, default=5)
    cf_possible_ip: Mapped[str] = mapped_column(Text, default="")
    cf_intercept_ip: Mapped[str] = mapped_column(Text, default="")
    cf_analytics: Mapped[str] = mapped_column(Text, default="")
    cf_add_meta: Mapped[str] = mapped_column(Text, default="")


# 2. 회원 테이블 (gs_member - 기존 그누보드6 NOT NULL 제약조건 100% 호환)
class Member(Base):
    __tablename__ = f"{PREFIX}member"

    mb_no: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mb_id: Mapped[str] = mapped_column(String(20), unique=True, index=True, default="")
    mb_password: Mapped[str] = mapped_column(String(255), default="")
    mb_name: Mapped[str] = mapped_column(String(255), default="")
    mb_nick: Mapped[str] = mapped_column(String(255), index=True, default="")
    mb_nick_date: Mapped[date] = mapped_column(Date, default=func.current_date())
    mb_email: Mapped[str] = mapped_column(String(255), index=True, default="")
    mb_homepage: Mapped[str] = mapped_column(String(255), default="")
    mb_level: Mapped[int] = mapped_column(Integer, default=2)
    mb_sex: Mapped[str] = mapped_column(String(1), default="")
    mb_birth: Mapped[str] = mapped_column(String(255), default="")
    mb_tel: Mapped[str] = mapped_column(String(255), default="")
    mb_hp: Mapped[str] = mapped_column(String(255), default="")
    mb_certify: Mapped[str] = mapped_column(String(20), default="")
    mb_adult: Mapped[int] = mapped_column(Integer, default=0)
    mb_dupinfo: Mapped[str] = mapped_column(String(255), default="")
    mb_zip1: Mapped[str] = mapped_column(String(3), default="")
    mb_zip2: Mapped[str] = mapped_column(String(3), default="")
    mb_addr1: Mapped[str] = mapped_column(String(255), default="")
    mb_addr2: Mapped[str] = mapped_column(String(255), default="")
    mb_addr3: Mapped[str] = mapped_column(String(255), default="")
    mb_addr_jibeon: Mapped[str] = mapped_column(String(255), default="")
    mb_signature: Mapped[str] = mapped_column(Text, default="")
    mb_recommend: Mapped[str] = mapped_column(String(255), default="")
    mb_point: Mapped[int] = mapped_column(Integer, default=0)
    mb_today_login: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    mb_login_ip: Mapped[str] = mapped_column(String(255), default="")
    mb_datetime: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    mb_ip: Mapped[str] = mapped_column(String(255), default="")
    mb_leave_date: Mapped[str] = mapped_column(String(8), default="")
    mb_intercept_date: Mapped[str] = mapped_column(String(8), default="")
    mb_email_certify: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    mb_email_certify2: Mapped[str] = mapped_column(String(255), default="")
    mb_memo: Mapped[str] = mapped_column(Text, default="")
    mb_lost_certify: Mapped[str] = mapped_column(String(255), default="")
    mb_mailling: Mapped[int] = mapped_column(Integer, default=0)
    mb_sms: Mapped[int] = mapped_column(Integer, default=0)
    mb_open: Mapped[int] = mapped_column(Integer, default=0)
    mb_open_date: Mapped[date] = mapped_column(Date, default=func.current_date())
    mb_profile: Mapped[str] = mapped_column(Text, default="")
    mb_memo_call: Mapped[str] = mapped_column(String(255), default="")
    mb_memo_cnt: Mapped[int] = mapped_column(Integer, default=0)
    mb_scrap_cnt: Mapped[int] = mapped_column(Integer, default=0)
    mb_1: Mapped[str] = mapped_column(String(255), default="")
    mb_2: Mapped[str] = mapped_column(String(255), default="")
    mb_3: Mapped[str] = mapped_column(String(255), default="")
    mb_4: Mapped[str] = mapped_column(String(255), default="")
    mb_5: Mapped[str] = mapped_column(String(255), default="")
    mb_6: Mapped[str] = mapped_column(String(255), default="")
    mb_7: Mapped[str] = mapped_column(String(255), default="")
    mb_8: Mapped[str] = mapped_column(String(255), default="")
    mb_9: Mapped[str] = mapped_column(String(255), default="")
    mb_10: Mapped[str] = mapped_column(String(255), default="")


# 3. 게시판 그룹 테이블 (gs_group)
class BoardGroup(Base):
    __tablename__ = f"{PREFIX}group"

    gr_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    gr_subject: Mapped[str] = mapped_column(String(255), default="")
    gr_device: Mapped[str] = mapped_column(String(10), default="both")
    gr_admin: Mapped[str] = mapped_column(String(255), default="")
    gr_use_access: Mapped[int] = mapped_column(Integer, default=0)
    gr_order: Mapped[int] = mapped_column(Integer, default=0)


# 4. 게시판 메타 설정 테이블 (gs_board)
class Board(Base):
    __tablename__ = f"{PREFIX}board"

    bo_table: Mapped[str] = mapped_column(String(20), primary_key=True)
    gr_id: Mapped[str] = mapped_column(String(255), index=True, default="")
    bo_subject: Mapped[str] = mapped_column(String(255), default="")
    bo_mobile_subject: Mapped[str] = mapped_column(String(255), default="")
    bo_device: Mapped[str] = mapped_column(String(10), default="both")
    bo_admin: Mapped[str] = mapped_column(String(255), default="")
    bo_list_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_read_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_write_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_reply_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_comment_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_upload_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_download_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_html_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_link_level: Mapped[int] = mapped_column(Integer, default=1)
    bo_count_delete: Mapped[int] = mapped_column(Integer, default=1)
    bo_count_modify: Mapped[int] = mapped_column(Integer, default=1)
    bo_read_point: Mapped[int] = mapped_column(Integer, default=0)
    bo_write_point: Mapped[int] = mapped_column(Integer, default=0)
    bo_comment_point: Mapped[int] = mapped_column(Integer, default=0)
    bo_download_point: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_category: Mapped[int] = mapped_column(Integer, default=0)
    bo_category_list: Mapped[str] = mapped_column(Text, default="")
    bo_use_sideview: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_file_content: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_secret: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_dhtml_editor: Mapped[int] = mapped_column(Integer, default=1)
    bo_select_editor: Mapped[str] = mapped_column(String(50), default="")
    bo_use_rss_view: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_good: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_nogood: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_name: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_signature: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_ip_view: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_list_view: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_list_file: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_list_content: Mapped[int] = mapped_column(Integer, default=0)
    bo_table_width: Mapped[int] = mapped_column(Integer, default=100)
    bo_subject_len: Mapped[int] = mapped_column(Integer, default=60)
    bo_mobile_subject_len: Mapped[int] = mapped_column(Integer, default=30)
    bo_page_rows: Mapped[int] = mapped_column(Integer, default=15)
    bo_mobile_page_rows: Mapped[int] = mapped_column(Integer, default=15)
    bo_new: Mapped[int] = mapped_column(Integer, default=24)
    bo_hot: Mapped[int] = mapped_column(Integer, default=100)
    bo_image_width: Mapped[int] = mapped_column(Integer, default=835)
    bo_skin: Mapped[str] = mapped_column(String(255), default="basic")
    bo_mobile_skin: Mapped[str] = mapped_column(String(255), default="basic")
    bo_include_head: Mapped[str] = mapped_column(String(255), default="")
    bo_include_tail: Mapped[str] = mapped_column(String(255), default="")
    bo_content_head: Mapped[str] = mapped_column(Text, default="")
    bo_mobile_content_head: Mapped[str] = mapped_column(Text, default="")
    bo_content_tail: Mapped[str] = mapped_column(Text, default="")
    bo_mobile_content_tail: Mapped[str] = mapped_column(Text, default="")
    bo_insert_content: Mapped[str] = mapped_column(Text, default="")
    bo_gallery_cols: Mapped[int] = mapped_column(Integer, default=4)
    bo_gallery_width: Mapped[int] = mapped_column(Integer, default=202)
    bo_gallery_height: Mapped[int] = mapped_column(Integer, default=150)
    bo_mobile_gallery_width: Mapped[int] = mapped_column(Integer, default=125)
    bo_mobile_gallery_height: Mapped[int] = mapped_column(Integer, default=100)
    bo_upload_size: Mapped[int] = mapped_column(Integer, default=1048576)
    bo_reply_order: Mapped[int] = mapped_column(Integer, default=1)
    bo_use_search: Mapped[int] = mapped_column(Integer, default=1)
    bo_order: Mapped[int] = mapped_column(Integer, default=0)
    bo_count_write: Mapped[int] = mapped_column(Integer, default=0)
    bo_count_comment: Mapped[int] = mapped_column(Integer, default=0)
    bo_write_min: Mapped[int] = mapped_column(Integer, default=0)
    bo_write_max: Mapped[int] = mapped_column(Integer, default=0)
    bo_comment_min: Mapped[int] = mapped_column(Integer, default=0)
    bo_comment_max: Mapped[int] = mapped_column(Integer, default=0)
    bo_notice: Mapped[str] = mapped_column(Text, default="")
    bo_upload_count: Mapped[int] = mapped_column(Integer, default=2)
    bo_use_email: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_cert: Mapped[str] = mapped_column(String(10), default="")
    bo_use_sns: Mapped[int] = mapped_column(Integer, default=0)
    bo_use_captcha: Mapped[int] = mapped_column(Integer, default=0)
    bo_sort_field: Mapped[str] = mapped_column(String(255), default="")


# 5. 동적 게시글 추상 베이스 모델 (gs_write_{bo_table} 공통 규격)
class WriteBaseModel(Base):
    __abstract__ = True

    wr_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    wr_num: Mapped[int] = mapped_column(Integer, index=True, default=0)
    wr_reply: Mapped[str] = mapped_column(String(10), default="")
    wr_parent: Mapped[int] = mapped_column(Integer, index=True, default=0)
    wr_is_comment: Mapped[int] = mapped_column(Integer, index=True, default=0)
    wr_comment: Mapped[int] = mapped_column(Integer, default=0)
    wr_comment_reply: Mapped[str] = mapped_column(String(5), default="")
    ca_name: Mapped[str] = mapped_column(String(255), default="")
    wr_option: Mapped[str] = mapped_column(String(40), default="")
    wr_subject: Mapped[str] = mapped_column(String(255), default="")
    wr_content: Mapped[str] = mapped_column(Text, default="")
    wr_seo_title: Mapped[str] = mapped_column(String(255), index=True, default="")
    wr_link1: Mapped[str] = mapped_column(Text, default="")
    wr_link2: Mapped[str] = mapped_column(Text, default="")
    wr_link1_hit: Mapped[int] = mapped_column(Integer, default=0)
    wr_link2_hit: Mapped[int] = mapped_column(Integer, default=0)
    wr_hit: Mapped[int] = mapped_column(Integer, default=0)
    wr_good: Mapped[int] = mapped_column(Integer, default=0)
    wr_nogood: Mapped[int] = mapped_column(Integer, default=0)
    mb_id: Mapped[str] = mapped_column(String(20), index=True, default="")
    wr_password: Mapped[str] = mapped_column(String(255), default="")
    wr_name: Mapped[str] = mapped_column(String(255), default="")
    wr_email: Mapped[str] = mapped_column(String(255), default="")
    wr_homepage: Mapped[str] = mapped_column(String(255), default="")
    wr_datetime: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    wr_file: Mapped[int] = mapped_column(Integer, default=0)
    wr_last: Mapped[str] = mapped_column(String(19), default="")
    wr_ip: Mapped[str] = mapped_column(String(255), default="")
    wr_facebook_user: Mapped[str] = mapped_column(String(255), default="")
    wr_twitter_user: Mapped[str] = mapped_column(String(255), default="")
    wr_1: Mapped[str] = mapped_column(String(255), default="")
    wr_2: Mapped[str] = mapped_column(String(255), default="")
    wr_3: Mapped[str] = mapped_column(String(255), default="")
    wr_4: Mapped[str] = mapped_column(String(255), default="")
    wr_5: Mapped[str] = mapped_column(String(255), default="")
    wr_6: Mapped[str] = mapped_column(String(255), default="")
    wr_7: Mapped[str] = mapped_column(String(255), default="")
    wr_8: Mapped[str] = mapped_column(String(255), default="")
    wr_9: Mapped[str] = mapped_column(String(255), default="")
    wr_10: Mapped[str] = mapped_column(String(255), default="")


_DYNAMIC_WRITE_MODELS: Dict[str, Type[WriteBaseModel]] = {}

def get_dynamic_write_model(bo_table: str) -> Type[WriteBaseModel]:
    table_name = f"{PREFIX}write_{bo_table}"
    if table_name in _DYNAMIC_WRITE_MODELS:
        return _DYNAMIC_WRITE_MODELS[table_name]

    model_class = type(
        f"Write_{bo_table.capitalize()}",
        (WriteBaseModel,),
        {
            "__tablename__": table_name,
            "__table_args__": {
                "extend_existing": True,
                "mysql_charset": "utf8mb4",
                "mysql_collate": "utf8mb4_unicode_ci",
            },
        },
    )
    _DYNAMIC_WRITE_MODELS[table_name] = model_class
    return model_class


# 6. 최신글 모아보기 테이블 (gs_board_new)
class BoardNew(Base):
    __tablename__ = f"{PREFIX}board_new"

    bn_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bo_table: Mapped[str] = mapped_column(String(20), index=True, default="")
    wr_id: Mapped[int] = mapped_column(Integer, default=0)
    wr_parent: Mapped[int] = mapped_column(Integer, default=0)
    bn_datetime: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    mb_id: Mapped[str] = mapped_column(String(20), index=True, default="")


# 7. 인기검색어 테이블 (gs_popular)
class Popular(Base):
    __tablename__ = f"{PREFIX}popular"

    pp_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pp_word: Mapped[str] = mapped_column(String(50), index=True, default="")
    pp_date: Mapped[date] = mapped_column(Date, index=True, default=func.current_date())
    pp_ip: Mapped[str] = mapped_column(String(50), default="")


# 8. 기존 그누보드6 첨부파일 호환 테이블 (gs_board_file)
class BoardFile(Base):
    __tablename__ = f"{PREFIX}board_file"

    bo_table: Mapped[str] = mapped_column(String(20), primary_key=True, default="")
    wr_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=0)
    bf_no: Mapped[int] = mapped_column(Integer, primary_key=True, default=0)
    bf_source: Mapped[str] = mapped_column(String(255), default="")
    bf_file: Mapped[str] = mapped_column(String(255), default="")
    bf_download: Mapped[int] = mapped_column(Integer, default=0)
    bf_content: Mapped[str] = mapped_column(Text, default="")
    bf_fileurl: Mapped[str] = mapped_column(String(255), default="")
    bf_thumburl: Mapped[str] = mapped_column(String(255), default="")
    bf_storage: Mapped[str] = mapped_column(String(50), default="")
    bf_filesize: Mapped[int] = mapped_column(Integer, default=0)
    bf_width: Mapped[int] = mapped_column(Integer, default=0)
    bf_height: Mapped[int] = mapped_column(Integer, default=0)
    bf_type: Mapped[int] = mapped_column(Integer, default=0)
    bf_datetime: Mapped[datetime] = mapped_column(DateTime, default=func.now())


# 9. 사용자 정의 메뉴 테이블 (gs_menu - 1차/2차 계층형 메뉴)
class Menu(Base):
    __tablename__ = f"{PREFIX}menu"

    me_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    me_code: Mapped[str] = mapped_column(String(255), index=True, default="")
    me_name: Mapped[str] = mapped_column(String(255), default="")
    me_link: Mapped[str] = mapped_column(String(255), default="")
    me_target: Mapped[str] = mapped_column(String(255), default="self")
    me_order: Mapped[int] = mapped_column(Integer, default=0)
    me_use: Mapped[int] = mapped_column(Integer, default=1)
    me_mobile_use: Mapped[int] = mapped_column(Integer, default=1)


# 10. 정적 페이지 내용관리 테이블 (gs_content - 교회소개, 찾아오시는 길 등)
class Content(Base):
    __tablename__ = f"{PREFIX}content"

    co_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    co_html: Mapped[int] = mapped_column(Integer, default=1)
    co_subject: Mapped[str] = mapped_column(String(255), default="")
    co_content: Mapped[str] = mapped_column(Text, default="")
    co_seo_title: Mapped[str] = mapped_column(String(255), default="")
    co_mobile_content: Mapped[str] = mapped_column(Text, default="")
    co_skin: Mapped[str] = mapped_column(String(255), default="basic")
    co_mobile_skin: Mapped[str] = mapped_column(String(255), default="basic")
    co_tag_filter_use: Mapped[int] = mapped_column(Integer, default=0)
    co_hit: Mapped[int] = mapped_column(Integer, default=0)
    co_include_head: Mapped[str] = mapped_column(String(255), default="")
    co_include_tail: Mapped[str] = mapped_column(String(255), default="")
