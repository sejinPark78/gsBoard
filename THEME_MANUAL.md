# 🎨 GS-Board 테마(Theme) 개발자 공식 매뉴얼

GS-Board는 파이썬 백엔드 코드를 수정하지 않고도 Bootstrap 5, Tailwind CSS, 순수 CSS 등 원하는 프론트엔드 프레임워크로 홈페이지 디자인을 완전히 바꿀 수 있는 멀티 테마 엔진(Smart Fallback Theme Engine)을 지원합니다.

## 1. 테마 폴더 구조
모든 테마는 프로젝트 루트의 `themes/` 디렉토리 아래에 폴더 단위로 위치합니다.

- `themes/gs-modern/` : 기본 테마 (Tailwind CSS 기반 - 모든 원본 템플릿 보유)
- `themes/bootstrap-clean/` : 부트스트랩 5.3 기반 클래식 테마 샘플

### 💡 스마트 폴백 (Smart Fallback 상속)
새로운 테마를 만들 때 모든 HTML 파일을 다 만들 필요가 없습니다!
- 새 테마 폴더(`themes/my-theme/`) 안에 `base.html`과 `index.html` 2개만 넣어도 작동합니다.
- 없는 파일(`board_list.html`, `login.html` 등)은 자동으로 기본 테마(`gs-modern`)에서 가져오되, 상단 메뉴와 레이아웃은 새 테마의 `base.html`로 감싸서 렌더링합니다.

## 2. 새 테마 만들고 적용하는 3단계
1. 폴더 생성: `mkdir -p ~/gs-board/themes/my-theme`
2. 샘플 복사 및 수정: `cp -r ~/gs-board/themes/bootstrap-clean/* ~/gs-board/themes/my-theme/`
3. 관리자 페이지(`/admin`) 접속 -> [🎨 홈페이지 디자인 테마 선택] 드롭다운에서 `my-theme` 선택 후 [환경설정 저장] 클릭!

## 3. 공통 템플릿 변수 (Jinja2 Context API)
- `{{ request.state.site_title }}` : 사이트 제목
- `{{ request.state.active_theme }}` : 현재 활성화된 테마 이름
- `{{ request.state.nav_groups }}` : 상단 메뉴 그룹 및 소속 게시판 리스트 (`group.gr_subject`, `group.boards`)
- `{{ board_widgets }}` : 메인 화면 최신글 위젯 리스트 (`widget.board`, `widget.posts`)
- `{{ gallery_posts }}` : 메인 화면 최신 포토/유튜브 썸네일 리스트
