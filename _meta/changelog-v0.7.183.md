# Raven Changelog — v0.7.183

## 1. 개요

내부망 동료에게 대시보드 링크를 주면 "커넥션 리퓨즈"였다. 데스크톱 Core는 기본이 loopback이고, 내부망에 열어도 모든 요청이 전체 권한 토큰(`raven mcp token add`)을 요구해 평문을 손으로 넘겨야 했다. 이번 버전은 그 사이에 **손님 입장**을 둔다 — 동료가 입장을 요청하고, 운영자가 승인하면 그 기기·IP에 묶인 vault별 권한 토큰이 자동으로 전달된다.

결정: `_meta/decisions/adr-2026-10-16-guest-access-pairing.md`. 설계: `docs/superpowers/specs/2026-10-16-guest-access-design.md`.

진입점 변경 없음(기존 HTTP API·Dashboard 안의 접근 제어). vault 데이터 write 없음. 의존성 추가: 데스크톱 셸 `tauri-plugin-notification` (사용자 승인, 2026-10-16).

## 2. 흐름

1. 동료가 링크를 연다 → 토큰이 없어 401 → 대시보드가 "입장 요청" 화면(같은 호스트일 때. 원격 호스트는 기존 토큰 입력부터).
2. 이름을 적어 요청 → 확인 코드(예: `K7-3F`). 데스크톱 앱에 macOS 알림, 관리 탭·더보기에 대기 건수 배지.
3. 운영자가 관리 → 손님 입장에서 코드를 대조하고 vault별 읽기/작성/수정 + 기간(7일·30일·무기한)을 골라 승인.
4. 동료 화면이 2초 폴링으로 토큰을 한 번 받아 저장하고 원래 URL로 들어간다.

## 3. 권한 판정

| 손님 토큰 `rvg_` | |
|---|---|
| 묶이는 것 | 기기 ID(`X-Raven-Device`, 브라우저가 만든 값) + 출처 IP + 만료 |
| 거부 이유 (401 `reason`) | `revoked` / `expired` / `device_mismatch` / `ip_changed` → 대시보드가 이유를 보여 주고 다시 요청 |
| 권한 | vault별 `read` / `create` / `update`. 작성·수정은 읽기를 포함 |
| 운영자 전용 | 모든 `DELETE`, vault·백업·빌드·git·policy/raw/log 쓰기·초안 생성·발행 등 관리 작업, 운영자용 `/api/guest/*` |
| MCP | 받지 않는다 (MCP 게이트에 손님 훅 없음) |

- `raven/api/guest_routes.py::ROUTES`가 Core API의 모든 라우트를 분류한다. 표에 없으면 운영자 전용이고, 분류가 빠진 라우트는 테스트가 잡는다. **새 API를 추가하면 여기에 분류할 것** (AGENTS.md §2).
- FastAPI 0.139의 `include_router`는 라우트를 묶음 하나로 넣어 경로 템플릿을 감춘다 → 손님 API는 `add_api_route`로 직접 등록(`guest_api.install`).
- `GET /api/vaults`는 손님에게 허용된 vault만 돌려준다.
- 손님 쓰기는 `log.md`에 `actor=guest:<이름>` (`contracts.write_page`의 로그 전용 `log_actor`). 피드백 줄·관계 추가의 작성자도 서버가 `guest:<이름>`으로 덮어쓴다.

## 4. 저장

- 승인된 기기: `<VAULTS_ROOT>/.guest-grants.json` (0600, 토큰 해시만, 매 요청 재로드 — 내보내기가 재시작 없이 반영). 깨지면 모든 손님 거부.
- 입장 요청: 메모리만 (10분 만료, IP당 1분 3건, 대기 20건). 승인 후 10분 안에 안 가져가면 grant 삭제.
- 브라우저: 손님 토큰은 localStorage(창을 닫아도 다시 입장), 운영자 토큰은 지금처럼 sessionStorage.

## 5. 알림의 한계

`tauri-plugin-notification`은 데스크톱에서 클릭 액션을 지원하지 않는다. 알림 문구가 "관리 탭의 손님 입장에서 승인하세요"라고 안내하고, 보던 화면을 강제로 옮기지 않는다.

## 6. 검증

- pytest: 신규 `test_guest_access_store.py` 37 · `test_guest_gate.py` 16. 전체 3248 passed / 3 failed — 실패 3건(`test_only_get_healthz_exactly_is_public`)은 이번 변경 이전 master에서도 동일(로컬 `dashboard/dist`가 있으면 비-API GET이 정적 공개 경로로 열린다).
- vitest: 신규 `GuestAccess.test.tsx` 13, 전체 646 passed. 같은 호스트의 인증 요구가 입장 요청 화면부터 뜨도록 바뀌어 기존 3개 테스트를 그 흐름에 맞췄다.
- cargo test: 105 passed (`guest_request` 이벤트 파싱·알림 문구).
- 실서버 E2E (`10.20.30.38:18799`, 임시 vault): 요청 → 승인 → 1회 수령, 손님 vault 목록 필터, 권한 밖 403, 다른 기기·IP 401.

## 7. 데스크톱 앱의 내부망 공개 스위치

손님 입장을 쓰려면 API가 내부망에 열려 있어야 하는데, 그 방법이 `launchctl setenv RAVEN_DESKTOP_HOST=0.0.0.0` + `RAVEN_ALLOW_REMOTE=1`뿐이었다(Finder로 연 앱은 셸 환경변수를 못 받고, 재부팅하면 사라진다). 관리 화면에 **내부망 공개** 스위치를 둔다. 설계: `docs/superpowers/specs/2026-10-16-desktop-lan-toggle-design.md`.

- 셸이 `<app_config_dir>/desktop-settings.json`의 `lan_access`를 기억한다. 없거나 깨지면 꺼짐(이 PC 전용).
- 켜면 Core를 `0.0.0.0` + `RAVEN_ALLOW_REMOTE=1`로 재시작한다. **MCP는 loopback 유지**(`RAVEN_MCP_HOST=127.0.0.1`) — 스위치는 대시보드 공유용이다. 사용자가 정한 `RAVEN_MCP_HOST`는 그대로 따른다.
- `RAVEN_DESKTOP_HOST`·`RAVEN_HOST`가 있으면 그 값이 이기고 스위치는 "환경변수로 고정됨"으로 비활성.
- 켜져 있으면 동료에게 줄 주소(`lan_api`)를 복사 버튼과 함께 보여 준다.
- 셸 명령 `lan_access_status` / `set_lan_access` (권한 2종 추가). 저장에 실패하면 재시작하지 않는다.
- 검증: cargo test 110 (바인딩 결정·설정 파일 왕복·명령 등록), vitest `LanAccessPanel.test.tsx` 5, 전체 664 통과.

## 8. 핫픽스 — 내부망 공개 패널의 무한 루프 (데스크톱 메모리 36GB)

데스크톱 v0.3.9에서 관리 화면을 열면 내부망 공개 패널이 셸 IPC(`lan_access_status`)와 `/api/system/info` 요청을 끝없이 반복했다. 실측(2026-10-19, 앱 가동 23분): WebKit Networking 28GB + WebContent 8GB. 두 프로세스의 heap에 대기 중인 fetch와 CORS 프리플라이트가 약 65만 5천 건씩 남아 있었다. 통합 로그로 보면 관리 화면에 들어간 직후 "IPC 1번 + HTTP 1번" 짝이 초당 약 1,000회씩 나갔다. WebKit의 요청 타임아웃이 7일이라 멈춘 요청이 해제되지 않았고, 창을 닫아도(숨기기) 계속 돌았다.

- 원인: `tauriInvoke()`가 부를 때마다 새 함수를 만든다. 그래서 `call` → `refresh`(useCallback) → `useEffect([refresh])`가 렌더마다 다시 실행됐다. IPC 결과는 매번 새 객체라 `setStatus`가 렌더를 일으키고, 이것이 끝없이 반복됐다. 기존 테스트는 모두 `invoke`를 prop(고정된 함수)으로 주입해서 실제 경로를 타지 않았다.
- 수정: `call`을 `useMemo(() => invoke ?? tauriInvoke(), [invoke])`로 고정 (`dashboard/src/components/LanAccessPanel.tsx`).
- 회귀 가드: invoke prop 없이 `__TAURI_INTERNALS__`로 렌더해 IPC와 fetch가 각 1회인지 확인한다. 수정 전에는 100ms 동안 IPC 322회로 실패했다.
- 검증: vitest 전체 664 passed / 1 skipped, `make typecheck` 통과.
- 이미 v0.3.9를 쓰는 사용자: 앱을 완전히 종료(트레이 → 종료)하면 메모리가 회수된다. 수정본은 데스크톱 v0.3.10으로 배포한다.

## 9. 데스크톱 Core 헬스체크·자동 복구·원인 로그

"며칠 지나면 Claude가 Raven MCP가 꺼져 있다는데 관리 화면은 정상"의 바탕에는 세 가지가 있었다. 관리 화면은 Python 프로세스가 살아 있는지만 봤다. MCP는 포트 충돌이나 시작 실패 때 stderr 한 줄만 남기고 조용히 빠졌다(Finder로 연 앱의 stderr는 어디에도 남지 않음). 셸은 Core가 죽어도 다시 띄우지 않았다. 여기에 Claude Code는 원격 MCP가 끊기면 5번만 재시도하고(약 30초) 그 세션에서 포기한다. 설계: `docs/superpowers/specs/2026-10-19-desktop-core-health-design.md`, 계획: `docs/superpowers/plans/2026-10-19-desktop-core-health.md`.

- **헬스체크**: 셸 스레드 `raven-core-health`가 10초마다 Core 프로세스와 API·MCP `/healthz`를 확인한다(타임아웃 3초, 루프백 `TcpStream`, 의존성 추가 없음). 프로세스 종료와 MCP 미기동은 즉시, 응답 없음은 2번 연속일 때 장애로 본다. 새 Core는 15초 동안 실패를 세지 않는다. `RAVEN_DESKTOP_MCP=0`이면 MCP는 감시하지 않는다.
- **자동 복구**: Core 전체를 재시작한다(#44 경로, 엔드포인트가 바뀌면 웹뷰 새로고침). 간격은 즉시·30초·60초로 최대 3회다. 그래도 안 되면 경고 다이얼로그([로그 열기] [닫기])를 장애 한 건당 한 번 띄우고 자동 재시작을 멈춘다. 다이얼로그에는 증상, Core의 마지막 `⚠️` 경고, 로그 경로가 들어간다. 10분 연속 정상이거나 사람이 재시작하면(트레이·관리 화면·내부망 스위치) 횟수가 초기화된다.
- **원인 로그**: `~/Library/Logs/com.raven.local/core.log` (5MB × 3, UTC 시각). Core stderr 전부, Core 시작·준비·종료(종료 코드나 시그널), 이벤트 요약, 헬스 상태 변화, 재시작, 다이얼로그를 남긴다. 토큰과 손님 이벤트 본문(이름·IP·코드)은 남기지 않는다. 기록 실패는 무시한다.
- **관리 화면**: `CoreHealthPanel`이 API와 MCP를 따로 보여 준다(정상 / 복구 중 n/3 / 복구 실패 / 미기동 / 꺼짐(설정) / 확인 중). 마지막 확인 시각, 최근 오류, [로그 폴더 열기]도 있다. `core_status`에 `health`·`log_path`가 추가됐다. 셸 명령 `reveal_core_log`(인자 없음, 셸 자신의 경로만 보여 줌)와 권한 `allow-reveal-core-log`가 추가됐다. 상태 점은 `ui/StatusDot`(CSS 변수)으로 뽑았다.
- 검증:
  - cargo test 138 passed (신규 28: 로그 6, 탐침 5, 판정 10, Core 수명 주기 2, 셸 연결 5).
  - vitest 668 passed / 1 skipped (신규 `CoreHealthPanel.test.tsx` 4). `make typecheck` 통과.
  - 실제 앱(`tauri dev`), Core `kill -9`: 6초 뒤 감지, 7초 만에 재시작 완료(MCP 그대로).
  - 실제 앱, 설치본이 8766을 쥔 상태로 기동: MCP 미기동을 판정해 재시작 #1(즉시)·#2(+31초)·#3(+61초) 후 다이얼로그를 띄웠다. 다이얼로그에 포트 충돌 경고와 로그 경로가 표시되는 것을 확인했다.
- 테스트 중 발견: 탐침 테스트 서버가 요청을 다 읽기 전에 응답하고 닫으면 RST로 클라이언트가 응답을 못 읽는다(병렬 실행 때 간헐 실패). 서버가 헤더 끝까지 읽도록 고쳤다. 실제 uvicorn은 요청을 다 읽으므로 탐침 쪽 문제는 아니다.

## 10. 공유 창에서 바로 내부망 공개 켜고 끄기

내부망·Tailscale 공유 링크가 "무한 로딩 → 서버에 연결할 수 없음"으로 끝났다. 원인은 내부망 공개가 꺼져 있던 것이다(기본값, Core가 `127.0.0.1`에만 열림. 두 주소 모두 연결 거부를 확인했다). 그런데 공유 팝오버는 이 상태에서도 링크를 복사할 수 있게 보여 줬고, 경고는 "서버를 0.0.0.0으로 바인딩해야"뿐이었다. 스위치는 관리 화면 안쪽에만 있었다.

- **공유 팝오버(데스크톱)**:
  - 이 PC 전용이면 쓸 수 없는 링크를 숨기고 "🔒 지금은 이 PC에서만 열립니다" + [내부망에 공개하기]를 보여 준다. 누르면 확인 후 셸이 저장하고 Core를 재시작하며, 링크가 바로 나타난다.
  - 공개 중이면 링크마다 누가 열 수 있는지 알려 준다(내부망: 입장 요청 → 관리 화면에서 승인, Tailscale: 같은 tailnet 기기만). [공개 끄기]도 있다.
  - 환경변수(`RAVEN_DESKTOP_HOST`·`RAVEN_HOST`)로 고정돼 있으면 버튼 없이 이유만 보여 준다.
  - 셸 상태는 팝오버를 열 때 한 번만 묻는다(페이지마다 붙는 버튼).
  - 브라우저 모드는 예전 그대로다.
- **`lib/useLanAccess`**: 관리 화면 `LanAccessPanel`과 공유 팝오버가 같은 훅을 쓴다(셸 상태 조회, 확인창, `set_lan_access`, 엔드포인트 이동 시 새로고침). §8의 `invoke` 고정(`useMemo`)도 이 훅으로 옮겼다.
- 검증:
  - vitest 674 passed / 1 skipped. 신규 `ShareButton.lan-switch.test.tsx` 6개이고, 기존 `LanAccessPanel`·`ShareButton`·`PageExport` 테스트도 그대로 통과한다. `make typecheck` 통과.
  - 실제 앱(`tauri dev`): 공유 창에서 [내부망에 공개하기]를 누르자 Core가 `0.0.0.0`으로 재시작했다. `10.20.30.38`과 `100.99.99.33`에서 `/healthz` 200, `/page/…` 200(HTML), `/api/vaults`는 토큰 없이 401 `Bearer`(입장 요청 화면으로 이어짐)를 확인했다.

## 11. 상단 "🌐 내부망 공개 중" 표시

내부망 공개는 문서 단위가 아니라 Raven 전체 단위다. 문은 스위치로 열고, 열쇠는 손님 승인으로 준다(vault 단위의 읽기·작성·수정, 기기·IP에 묶임). 켜 둔 채 다른 문서를 보다 보면 열려 있다는 걸 잊는데, 다시 확인하고 끄려면 공유 창이나 관리 화면을 찾아 들어가야 했다.

- **`LanAccessIndicator`**: 데스크톱 앱에서 실제 바인딩이 loopback이 아닐 때만(환경변수로 연 경우 포함) 헤더 오른쪽 테마 버튼 옆에 보인다.
  - 누르면 "문서 하나가 아니라 Raven 전체가 열려 있다"는 설명, 내부망·Tailscale 주소, 승인된 손님(이름 — vault(권한)), [손님 관리 →], [공개 끄기]를 보여 준다.
  - 손님 목록은 열 때마다 새로 받는다.
  - 환경변수로 고정된 공개는 끌 수 없다고 말한다.
  - 색은 경고 토큰(`--color-warning-*`, 라이트·다크)을 쓴다.
- **화면 간 동기화**: `useLanAccess`가 바꾼 뒤 `raven:lan-access-changed`를 쏘고, 모든 훅 인스턴스가 다시 묻는다. 관리 스위치, 공유 창, 상단 표시 중 어디서 바꿔도 나머지가 따라 바뀐다.
- 검증:
  - vitest 680 passed / 1 skipped. 신규 `LanAccessIndicator.test.tsx` 6개: 브라우저·이 PC 전용이면 숨김, 주소·손님·권한 표시 후 끄기, 환경변수 고정, 관리 스위치로 켜면 즉시 표시, 셸 IPC 1회. `make typecheck` 통과.
  - 실제 앱(`tauri dev`, 내부망 공개 켠 상태): 헤더에 표시가 뜨는 것을 창 캡처로 확인했다.

## 12. 초안 검토 대기열

에이전트가 MCP로 쓴 문서는 frontmatter `status: draft`로 들어오고, 운영자가 승인해야 `current`가 된다(vault에 주입되는 `SCHEMA.md`의 전이 규칙). 그런데 대시보드는 `status`를 읽지 않았다. 문서 상단 경고(SCHEMA가 약속한 "헤더 경고")도, 사이드바 표시도, 모아 보기도 없었고, 승인하려면 에디터에서 frontmatter를 직접 고쳐야 했다. field-notes은 27개 중 17개가 draft로 쌓여 있었다. 이름이 같은 `drafts/` 폴더 기능(`wiki_generate_draft` → `wiki_commit_draft`)은 별개이고 그대로 둔다.

- **승인 = `status: current` + tags에서 `draft`만 제거.** 본문과 나머지 frontmatter(다른 태그, `agents`, `relations` 등)는 그대로다. 쓰기는 `contracts.write_page`를 타고(대시보드 문서 수정과 같은 조건), `log.md`에 `update` 레코드와 "검토 승인: draft → current"를 남긴다. 읽는 시점의 precondition 토큰을 쓰기에 넘겨, 읽기와 쓰기 사이에 바뀐 문서는 덮어쓰지 않는다.
- **API (운영자 전용, `guest_routes`에서 `owner`)**: `GET /api/vaults/{name}/review`(draft 목록 + 마지막 작성 에이전트), `POST /api/vaults/{name}/review/approve`(`{items: [{slug, precondition?}]}`, 1~200건, 건별 결과 `approved / not_found / not_draft / stale_precondition / error`). 손님 토큰은 `update` 권한이 있어도 403. MCP 도구는 두지 않는다(에이전트가 스스로 승인하지 않는다). 트리 API의 page 노드에 `status`를 더했다.
- **대시보드**:
  - 사이드바: vault 섹션 맨 위 "검토 대기 N"(누르면 `/review/<vault>`, 손님 탭이면 숨김), draft 문서 행에 점, type 그룹 행에 하위 draft 개수. 트리 응답만으로 센다.
  - `/review/<vault>`: 체크박스 목록(제목·타입·에이전트·수정일), 전체 선택, "선택 승인 (k)", 결과 토스트("✅ 2건 승인 · 1건 건너뜀(이미 승인됨 1)").
  - 문서 상단 배너 "에이전트가 쓴 초안입니다 · 검토 대기" + [승인](운영자만). 읽을 때 받은 precondition을 실어 보내, 그 뒤 바뀌었으면 승인하지 않고 다시 확인하라고 말한다.
  - 홈 "손볼 문서"에 draft를 포함했다.
  - 색은 경고 토큰(`--color-warning-*`, 라이트·다크).
- README HTTP API 목록과 개수(78 → 80)를 갱신했다(`test_v0_7_178_doc_count_guards`).
- 설계·계획: `docs/superpowers/specs/2026-10-20-draft-review-queue-design.md`, `docs/superpowers/plans/2026-10-20-draft-review-queue.md`.
- 검증:
  - pytest: 신규 `test_review.py` 14개, `test_review_api.py` 7개, `test_guest_gate.py`에 손님 403 1개. 전체 3273 passed / 1 skipped.
  - vitest 697 passed / 1 skipped(신규 17개: `review.lib`·`Sidebar.review-queue`·`ReviewPage`·`DraftReviewBanner`, `HomePage.workbench` 1개 수정). `tsc -b --noEmit` 통과. 전체 실행에서 `PageExport`·`App.route-error-boundary`가 한 번씩 실패했다가 단독·재실행에서 통과했다(부하 시 간헐 실패, 이번 변경과 무관한 파일).
  - 실제 화면(스크래치 vault + 임시 Core가 빌드본을 서빙, headless Chrome CDP, 다크·라이트): 사이드바 "검토 대기 3건"과 그룹 개수 → 검토 화면에서 2건 선택 승인 → 문서 배너에서 나머지 승인 → 배너·draft 태그·검토 대기 줄이 사라지는 것을 확인했다. API로는 낡은 precondition 거절과 `not_draft` 건너뜀도 확인했다. 사용자 vault는 건드리지 않았다.

## 13. raw/ HTML 파일 미리보기

`raw/`의 `.html`/`.htm` 파일을 열면 소스 텍스트만 보였다. 이제 기본으로 그려진 화면을 보여 준다 (커밋 `0fcd948`).

- `dashboard/src/routes/RawPanel.tsx`: HTML 파일은 `srcdoc` iframe으로 그린다. `sandbox="allow-scripts"`만 켜고 `allow-same-origin`은 뺐다. 문서 안 스크립트는 돌지만 opaque origin이라 대시보드의 토큰·API·저장소에 닿지 못한다.
- 상단 버튼으로 미리보기 ↔ 소스를 오간다. 편집은 지금처럼 텍스트 편집창. 다른 파일을 열면 보기 상태가 기본값으로 돌아간다. HTML이 아닌 파일은 그대로다.
- 미리보기 배경색은 토큰 `--color-html-preview-bg`(`globals.css`)로 뺐다(AGENTS.md §13.2).
- 검증: 신규 `dashboard/tests/RawPanel.html-preview.test.tsx` 4개 통과(기본 sandbox 미리보기, 소스 전환, 편집, 비HTML 파일). 대시보드 전체 vitest는 돌리지 않았다.

## 14. macOS 메뉴바 아이콘을 템플릿 이미지로

메뉴바(트레이) 아이콘이 컬러 앱 아이콘 그대로라 다른 앱의 단색 아이콘 사이에서 혼자 튀었다.

- `desktop/src-tauri/icons/tray-template.svg`(원본) + `tray-template.png`(36×36 = 18pt @2x): Dock 아이콘의 "달 원 안의 통통한 까마귀"를 단순화해 다시 그렸다. 달 원은 채우고 까마귀 몸·머리 깃털은 뚫고, 큰 눈과 부리는 다시 채웠다. 검정 + 알파만 쓴다.
  - Dock 아이콘(`icon.png`)에서 픽셀로 오려 내는 방법은 버렸다. 까마귀가 달을 거의 덮고 있어 18pt로 줄이면 얇은 고리만 남는다.
- `desktop/src-tauri/src/lib.rs`: macOS에서만 `tauri::include_image!("icons/tray-template.png")` + `.icon_as_template(true)`. 시스템이 라이트·다크·선택 상태에 맞춰 색을 입힌다. Windows/Linux는 템플릿 개념이 없어(검정은 어두운 작업표시줄에서 사라짐) 기존 앱 아이콘을 유지한다. 메뉴·동작은 그대로다.
- 의존성 추가 없음(`tauri`의 `tray-icon` 기능은 이미 켜져 있었다).
- 검증: `cargo check` 통과(기존 경고 1개 `core.rs` `launch_with_events` 미사용, 이번 변경과 무관). PNG가 36×36이고 색이 검정 하나뿐인 것을 확인. `make desktop-dev`로 실제 메뉴바에서 사용자가 확인했다.

## 15. 그래프 탭 문서 검색 → 걸린 문서 강조

그래프 탭 검색칸은 제목·slug·type에 그 글자가 들어간 문서와 1촌만 남기고 나머지 노드를 지웠다. 본문은 보지 않았다. 이제 사이드바와 같은 검색으로 본문까지 찾고, 노드를 지우지 않고 걸린 문서만 호버처럼 강조한다.

- `dashboard/src/routes/GraphPage.tsx`: 검색칸이 `useHybridSearch`(사이드바 SearchBar와 같은 훅, limit 50)를 쓴다. `filterGraphView`에는 빈 query를 넘겨 노드를 걸러내지 않는다. 결과 slug는 current-vault 그래프의 노드 id와 같아 그대로 매칭한다.
- `dashboard/src/components/GraphCanvas.tsx`: `externalHighlightNodeIds` prop을 추가했다. 이 노드들은 호버한 노드처럼 빛나고 나머지는 흐려진다. 이웃까지 넓히지 않는다. 기존 호버·선택 강조와 함께 동작한다.
- 이제 `lib/graph/derive.ts`의 `matchesGraphQuery`·query 분기는 그래프 페이지에서 쓰지 않는다(삭제는 하지 않았다). 전체화면 그래프 모달에는 강조를 연결하지 않았다.
- 검증: 신규 `dashboard/tests/GraphPage.search-highlight.test.tsx`(본문 검색 결과 강조, 노드 유지, 검색어 지우면 해제) 통과. 대시보드 vitest 전체 97파일 702 passed / 1 skipped, `tsc --noEmit` 통과. 실제 화면 확인은 하지 않았다.

## 16. 사이드바 문서 우클릭 메뉴 — 공유하기 / 삭제

사이드바 문서 줄에 우클릭 메뉴가 없어서, 공유하거나 지우려면 문서를 열고 상단 버튼을 눌러야 했다. 이제 우클릭으로 바로 할 수 있다.

- `dashboard/src/components/PageContextMenu.tsx` (신규): 커서 위치에 메뉴를 띄운다(바깥 클릭·Esc로 닫힘, 화면 가장자리에서는 안쪽으로 밀림).
  - **공유하기**: 문서 상단의 공유 팝오버를 메뉴 자리에서 연다.
  - **삭제**: 기존 `ConfirmDialog`로 한 번 확인한 뒤 `deletePage`(아카이브 이동)를 부르고 트리를 새로고침한다. 보고 있던 문서를 지우면 홈으로 간다(본문 편집기 삭제와 같은 동작).
  - 손님 탭에서는 삭제를 숨긴다. `DELETE pages`가 owner 전용이다(`raven/api/guest_routes.py`).
- `dashboard/src/components/ShareButton.tsx`: `anchorPoint`·`onClose` prop을 추가해 트리거 버튼 없이 지정 좌표에서 바로 열 수 있다. 기존 버튼 동작은 그대로다.
- `dashboard/src/components/Sidebar.tsx`: 일반 문서 줄에 `onContextMenu`를 붙였다. `raw/` 파일·폴더에는 없다.
- `dashboard/src/styles/globals.css`: `.page-context-menu*`. 더보기 드롭과 같은 표면 토큰을 쓴다(AGENTS.md §13.2).
- 이름 변경은 넣지 않았다. title만 바꾸면 파일명 규칙이 깨지고, 파일명 변경(`contracts.rename_page`)은 HTTP API가 아직 없다.
- 검증: 신규 `dashboard/tests/Sidebar.context-menu.test.tsx` 4개(메뉴 열기·Esc 닫기, 삭제 확인 → `deletePage` → 새로고침, 공유 팝오버, 손님 탭 삭제 숨김). 구현 전 4개 모두 실패 확인. 대시보드 vitest 전체 98파일 706 passed / 1 skipped, `tsc --noEmit` 통과. 실제 화면 확인은 하지 않았다.

## 17. 그래프 노드 겹침 방지 (충돌 힘)

그래프 탭에서 노드끼리 포개져 읽기 어려웠다. 물리에는 반발력·링크 장력·중력·무게중심 보정만 있고 노드 크기를 보는 힘이 없어서, 링크가 많이 당기는 허브 주변에서 평형점에 포개진 채 멈췄다.

- `dashboard/src/components/GraphCanvas.tsx`: `createCollideForce()`를 추가해 `d3Force("collide")`로 등록했다. 겹친 쌍을 반지름 합 + `COLLIDE_PADDING`(3)만큼 밀어낸다.
  - 반지름은 그려지는 크기와 같은 `nodeSize()`라서 큰 허브가 더 넓게 자리를 차지한다.
  - 드래그로 저장한 고정 노드(`fx`)는 움직이지 않고 상대가 비킨다.
  - `d3.forceCollide`와 같은 역할이지만 의존성을 늘리지 않으려고 격자(셀 = 최대 지름)로 이웃만 검사하는 단순 구현을 썼다.
- 검증: 신규 `dashboard/tests/GraphCanvas.collide.test.ts` 4개(겹침 해소, 고정 노드 유지, 같은 좌표 NaN 없음, 떨어진 노드 불변). 대시보드 vitest 전체 99파일 710 passed / 1 skipped, `tsc --noEmit` 통과. 실제 vault 그래프에서 겹침이 사라진 것을 사용자가 확인했다.

## 18. 다음

- 데스크톱 앱 릴리스(알림·스위치 포함). 관리 → 내부망 공개를 켜면 동료가 링크로 입장을 요청할 수 있다.
- 권한 수정 API, 손님별 마지막 활동 상세는 필요해지면.
- 초안 검토 후속 후보:
  - `stale`·`contested` 헤더 경고: Tier 2 SCHEMA가 약속하지만 아직 없다. `DraftReviewBanner`를 상태별로 넓히면 된다.
  - issue draft 7일 자동 승격: Tier 2 SCHEMA에 적혀 있지만 `_auto_promote_draft_issues`를 부르는 곳이 없다. 문서를 고칠지 코드를 살릴지 정해야 한다.
  - 정본 `_meta/SCHEMA.md`의 status 표는 4종(draft 없음)이라 Tier 2 템플릿(5종)과 어긋난다.
  - CLI `raven review list|approve`.

## 19. PyPI 패키지 `ravenwiki` 배포 준비

Node·소스 클론 없이 `uv tool install ravenwiki` 또는 설치 스크립트 한 줄로 설치할 수 있게 했다. PyPI 업로드는 아직 하지 않았다.

- 루트 `pyproject.toml`(버전은 `raven/__init__.py`, 의존성은 `requirements.txt`), 명령 `raven`·`raven-api`·`raven-mcp`, MIT `LICENSE`.
- `scripts/build-package.sh`: 대시보드를 레포 밖에서 새로 빌드해 `raven/_bundled/`에 담고, `scripts/check_package.py`(허용 목록 + 비밀값·홈 경로·이메일)를 통과한 wheel·sdist만 내놓는다. npm 라이선스 고지는 `scripts/build_notices.py`가 만든다.
- 설치본 대응: 대시보드 탐색, DB 증분 빌드, `export`(설치본은 `--out`/`out_dir` 필수, API는 400), `note gate`, `raven update`(uv tool 설치는 `uv tool upgrade`).
- `scripts/install.sh`: 클론·venv·대시보드 빌드 대신 `uv tool install`.
- `note gate`는 `content/` 아래 폴더 이름이면 받는다. `auto_log.py`는 `journal/`이 있는 폴더를 보고, `fix_broken_relative_links.py`는 vault 경로가 필수다.
- 환경 템플릿을 네트워크 공개 범위 기준으로 바꿨다: `.env.example.lan`, `.env.example.tailscale`(설정값은 그대로).
- 레포의 개인 값(IP·홈 경로·메일·vault 이름)을 예시값으로 바꿨다. Fastfile dev 레인의 기본 테스터를 없애 `RAVEN_FASTLANE_TESTERS`가 필요하다.
- 검사기 보강: 사설·Tailscale IP, `*.ts.net`, 모든 문자의 사용자 홈 경로(Windows·URL 인코딩 포함), Google OAuth secret·Slack 앱 토큰·JWT를 막고, 템플릿 문서는 이름을 나열하며 대시보드 자산은 8자 해시가 있어야 한다. 예외는 `/Users/username`, npm 고지의 이메일, 공개 상수 4개뿐이다.
- 빌드 입력: 빌드 스크립트는 git 저장소 루트에서만 돌고, `raven/`·`dashboard/`는 추적 파일만 담는다. 추적되지도 무시되지도 않은 파일이 있으면 멈춘다.
- 개인 값이 그려진 구조도 2장을 지웠고, Raven과 무관한 프로젝트 이름을 예시값으로 바꿨다.
