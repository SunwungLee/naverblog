# 프로젝트 구조와 흐름

## 1. 폴더 구조

```
(프로젝트 루트)
├── README.md                 ← 새 PC 시작 안내, 폴더 안내
├── .gitignore                ← .env, settings.local.json 제외
├── CLAUDE.md                 ← 메인 Claude 지침: 자동 진행, 요청 해석, 단계·파일 규칙
├── 사용법.md                 ← 사용자용 1페이지 사용법
├── 수정가이드.md             ← 사용자용 프롬프트 수정 방법
├── docs/                     ← 개발·이식용 문서 (이 폴더)
├── prompts/                  ← ★ 사용자가 고치는 유일한 곳
│   ├── 01-공통지침.md        ← 모든 단계 공통 지침
│   ├── 02-블로그/            ← 블로그별 지침 (파일 이름 = 블로그 이름)
│   ├── 03-글형식/            ← 형식별 지침 (정보형·리뷰형·체험형, 단계 섹션)
│   ├── 04-조사지침.md        ← 🔎 조사 모드: ## 소재추천(0) 조사(1)
│   ├── 05-글쓰기지침.md      ← ✍️ 글쓰기 모드: ## 제목(2) 목차(3) 본문·수정(4) 검토(5, 합격 기준)
│   └── 06-좋은글예시/        ← 사용자가 통과시킨 글 (블로그이름-형식.md). 말투 기준
├── tools/                    ← fetch_source.py (공식 원문 읽기), check_post.py (실측·최종본 비교)
├── templates/
│   ├── naver-post.html       ← 06-final.html 템플릿 (복사 도우미 버튼 + 본문 부품)
│   └── naver-post.md         ← 템플릿 채우는 규칙
├── output/                   ← 글 하나당 폴더 하나 (YYYY-MM-DD-주제/)
├── research/                 ← (GUI 조사 모드) research-library.xlsx (블로그별 시트, 앱만 씀) + <시트>/<조사 ID>/ 조사 파일
├── app/                      ← GUI 채팅 앱 (PyQt6). Claude Code CLI 를 이 폴더 기준으로 실행 → app/README.md
└── .claude/
    ├── settings.json         ← 권한 (.env 읽기 차단, output/ 쓰기 허용) + 단계 모델 강제 hook
    ├── hooks/                ← force_agent_model.py (에이전트 호출 시 model 값 제거)
    ├── commands/             ← /blog 주제 (자동), /blog-step 주제 (단계별), GUI 전용 /research·/topics·/blog-write
    ├── rules/                ← 공통 규칙 4개 (글쓰기·품질·SEO·자동화)
    ├── agents/               ← 서브 에이전트 5개 (각 파일 model: 로 단계별 모델 지정)
    └── skills/               ← 작업 방법 4개 + 보조 기준표
        ├── keyword-research/ (SKILL.md, keyword-scorecard.md)
        ├── title-generation/ (SKILL.md, hook-types.md)
        ├── blog-writing/     (SKILL.md)
        └── seo-review/       (SKILL.md, checklist.md)
```

## 2. 역할 구분

| 구분 | 위치 | 역할 | 사용자 수정 |
|---|---|---|---|
| 진행 규칙 | `CLAUDE.md` | 순서, 파일 위치, 요청 해석 | ❌ |
| Rules | `.claude/rules/` | 무엇을 지켜야 하나 | ❌ |
| Agents | `.claude/agents/` | 누가 하나 | ❌ (`## 추가 지시` 칸만 선택) |
| Skills | `.claude/skills/` | 어떻게 하나 | ❌ (기준표 3개만 선택) |
| Prompts | `prompts/` | 사용자가 원하는 방향 | ✅ |

우선순위: **블로그 파일 > 형식 파일 > 단계별 지침(04-조사지침.md·05-글쓰기지침.md) > prompts/01-공통지침.md > 에이전트·스킬·규칙**
예외: 사실·경험 지어내기 금지, 발행 금지는 어떤 지침으로도 풀리지 않는다.

## 3. 전체 흐름

```mermaid
flowchart LR
    U["사용자: 주제 입력<br/>또는 /blog 주제"] --> R1["1 researcher<br/>조사"]
    R1 --> T2["2 title-writer<br/>제목 후보"]
    T2 --> P3["3 planner<br/>목차"]
    P3 --> W4["4 blog-writer<br/>본문"]
    W4 --> V5{"5 reviewer<br/>80점 이상 +<br/>사실 오류 0?"}
    V5 -- 불합격 --> W4
    V5 -- "합격" --> F["06-final.html<br/>완료 보고"]
    V5 -- "2회 수정 후에도 불합격" --> H["사용자 판단 요청"]
    F --> M["사람이 경험·사진 채우고<br/>직접 발행"]
```

## 4. 단계별 흐름

### 0 (선택) 소재 제안
```mermaid
flowchart LR
    A["재테크 소재 추천해줘"] --> B["prompts/01-공통지침.md<br/>prompts/04-조사지침.md ## 소재추천"] --> C["화면에 후보 표시<br/>(파일 저장 없음)"] --> D["사용자가 고르면<br/>1단계부터 자동 진행"]
```

### 1 researcher (조사)
```mermaid
flowchart LR
    A["주제"] --> B["01-공통지침.md<br/>keyword-research 스킬<br/>keyword-scorecard.md"] --> C["후보 키워드 채점<br/>웹 검색·공식 출처"] --> D["01-research.md"]
```

### 2 title-writer (제목)
```mermaid
flowchart LR
    A["01-research.md"] --> B["01-공통지침.md<br/>05-글쓰기지침.md ## 제목<br/>hook-types.md"] --> C["후보 채점<br/>추천 TOP 3"] --> D["02-titles.md"]
```

### 3 planner (목차)
```mermaid
flowchart LR
    A["01, 02<br/>(사용자 선택 제목 또는 추천 1위)"] --> B["01-공통지침.md<br/>05-글쓰기지침.md ## 목차"] --> C["제목이 약속한 내용 포함<br/>타겟 독자·핵심 메시지<br/>목차·경험담 자리"] --> D["03-plan.md"]
```

> 단계별 모드는 4번 멈춘다: ① 1·2 (조사·제목) → ② 3 목차 → ③ 4 본문 → ④ 5 검토

### 4 blog-writer (본문)
```mermaid
flowchart LR
    A["01, 02, 03<br/>(+ 사용자 수정 요청<br/>또는 05 수정 항목)"] --> B["01-공통지침.md<br/>05-글쓰기지침.md ## 본문 (항상)<br/>+ ## 수정 (수정 시)<br/>blog-writing 스킬"] --> C["본문 작성<br/>경험·이미지 빈칸 표시"] --> D["04-draft.md"]
```

### 5 reviewer (검토)
```mermaid
flowchart LR
    A["01~04"] --> B["01-공통지침.md + 05-글쓰기지침.md<br/>seo-review 스킬<br/>checklist.md"] --> C{"합격?"}
    C -- 예 --> D["05-review.md<br/>최종 제목 확정<br/>06-final.html<br/>(templates/naver-post.md)"]
    C -- 아니오 --> E["05-review.md<br/>수정 요청 → 4단계<br/>기존 06 에 ⚠️ 경고 줄"]
```

### 수정 요청 (평소 말투)
```mermaid
flowchart LR
    A["제목 더 짧게<br/>도입부 줄여줘<br/>내용이 얕아"] --> B{"메인 Claude가<br/>원인 단계 판단"}
    B -- "말투·문장" --> S4["4 → 5"]
    B -- 제목 --> S3["2 → 3 → 4 → 5"]
    B -- "목차·빠진 내용" --> S2["3 → 4 → 5"]
    B -- "근거 부족" --> S1["1 → 2 → 3 → 4 → 5"]
    S1 & S2 & S3 & S4 --> Z["요청 문장을 그대로 전달<br/>06-final.html 갱신"]
    Z --> P["같은 요청 2회 이상이면<br/>prompts 수정 제안만"]
```

## 5. 메인 Claude 의 책임 (서브 에이전트에 맡기지 않는 것)

- 작업 폴더 결정 → 매 호출 때 경로 전달 (지정 없으면 이번 대화의 작업 폴더 → 없으면 수정 시각이 가장 최근인 폴더 → 애매하면 질문)
- 폴더 이름 정리: 공백 → `-`, `\ / : * ? " < > |` 제거, 중복이면 `-2`
- 자동 진행: 제목·키워드·독자는 이전 단계 파일에서 가져옴. 2단계(제목)는 01 조사 기준, 3단계(목차)는 고른 제목 기준. 가져올 수 없는 값은 "미정"으로 두고 멈추지 않음
- 사용자 수정 요청 문장을 그대로 전달
- 불합격 2회 후 중단 및 보고

## 6. 표시(마커) 규칙

| 표시 | 의미 | 누가 지우나 |
|---|---|---|
| `[확인 필요]` | 근거는 있지만 출처로 확인 못 함 | 사람이 확인 후 |
| `[자료 필요]` | AI가 모르거나 자료를 못 찾음 | 사람이 채운 후 |
| `[✍️ 직접 경험 추가: ...]` | 경험담 자리 (AI는 경험이 없음) | 사람이 채운 후 |
| `[🖼️ 이미지: ...]` | 사진 자리 | 사람이 넣은 후 |

다른 표시(`[추정]`, `[모른다]` 등)는 쓰지 않기로 결정했다. → [decisions.md](./decisions.md)

## 7. GUI 앱 (app/)

```mermaid
flowchart LR
    U["사용자"] --> G["GUI (PyQt6)<br/>app/main.py"]
    G -- "질문(stdin)<br/>claude -p stream-json" --> C["Claude Code CLI<br/>(프로젝트 루트에서 실행)"]
    C --> A["Claude 구독 계정"]
    C -- "실시간 응답·단계·실제 모델" --> G
    C --> O["output/날짜-주제/"]
    G -- "최종본 열기" --> O
```

### 실행 한 번의 흐름
```mermaid
flowchart LR
    A["전송 / ▶ 자동 진행"] --> B{"claude auth status<br/>claude.ai + API 키 없음?"}
    B -- 아니오 --> X["실행 안 함<br/>로그인 안내"]
    B -- 예 --> C["API 키 환경변수 제거 후<br/>QProcess 실행"]
    C --> D{"init 이벤트<br/>apiKeySource = none?"}
    D -- 아니오 --> Y["즉시 종료"]
    D -- 예 --> E["응답 스트리밍 표시<br/>단계·실제 모델 표시"]
    E --> F["대화 JSON 자동 저장<br/>session_id 로 이어서 대화"]
```

### 단계별 모델
```mermaid
flowchart LR
    S["설정 → 단계별 모델"] --> M[".claude/agents/*.md<br/>model: 줄 수정"]
    T["메인 Claude 가<br/>에이전트 호출"] --> H["PreToolUse hook<br/>model 값 제거"] --> R["에이전트 파일의 model 로 실행"]
    R --> V["앱: 실제 모델 표시<br/>다르면 경고"]
```

## 8. GUI 두 모드 (조사·키워드 / 제목·글쓰기)

시간이 오래 걸리는 조사를 몰아서 하고, 글쓰기는 쌓아 둔 조사 자료를 골라 따로 한다. 두 모드를 잇는 것은 조사 저장소뿐이다.

### 큰 청사진
```mermaid
flowchart LR
    S["블로그도우미.exe<br/>(로그인)"] --> M{"모드 선택<br/>Ctrl+1 / Ctrl+2"}
    M -- "조사·키워드" --> R["조사 모드<br/>주제 여러 개 → 조사만"]
    M -- "제목·글쓰기" --> W["글쓰기 모드<br/>조사 자료 골라 글 작성"]
    R -- "검사 통과한 결과만 저장" --> ST[("조사 저장소 (ResearchStore)<br/>지금: 로컬 Excel, 블로그별 시트<br/>나중: Google Sheets")]
    ST -- "읽기 전용 참조" --> W
    W -- "글 칸만 기록<br/>(글 상태·선택 제목·결과 폴더)" --> ST
    W --> O["output/날짜-주제/<br/>00·01 복사본 + 02~06"]
    O --> P["사람이 직접 발행"]
    W -. "재조사 요청 → 대기열" .-> R
```

### 조사 모드 — 입력 받기
```mermaid
flowchart LR
    A["블로그 선택<br/>(= 시트)"] --> B{"입력 방법"}
    B --> B1["여러 줄 입력<br/>주제 | 형식 | 메모"]
    B --> B2["엑셀 붙여넣기(탭)<br/>txt·csv·xlsx 파일"]
    B --> B3["소재 추천 (/topics)<br/>→ 체크해서 추가"]
    B1 & B2 & B3 --> C["정리<br/>빈 줄·머리글·# 줄 제거"]
    C --> D{"중복 검사<br/>입력 안 · 대기열 · 시트"}
    D -- "이미 조사함" --> D1["기본 제외<br/>체크하면 재조사(같은 행)"]
    D -- "새 주제" --> E["미리보기 표<br/>형식·메모 수정, 제외"]
    D1 --> E
    E --> F["대기열 등록<br/>app/data/research_queue.json"]
```

### 조사 모드 — 여러 주제 실행
```mermaid
flowchart LR
    Q[("대기열")] --> N{"빈 자리?<br/>조사 최대 2 · 앱 전체 3"}
    N -- 없음 --> Q
    N -- 있음 --> RUN["주제 1개 = Claude 1회<br/>/research [블로그][폴더][ID] 주제"]
    RUN --> FILE["research/시트/ID/<br/>00-blog.md · 01-research.md · summary.json"]
    FILE --> V{"앱 검사<br/>키워드·검색 의도·기준일<br/>URL 출처 · 변동 정보 기준 시점"}
    V -- 통과 --> X{"엑셀 저장"}
    X -- 성공 --> OK["✅ 완료 (행 추가/재조사면 덮어쓰기)"]
    X -- "엑셀 열림" --> SF["💾 저장 실패<br/>→ 닫고 저장만 재시도"]
    V -- 실패 --> RT{"재시도 1회 했나?"}
    RT -- 아니오 --> Q
    RT -- 예 --> FAIL["❌ 실패 + error-log.md"]
```

### 글쓰기 모드
```mermaid
flowchart LR
    A["블로그 선택 (= 시트)"] --> B["조사 자료 목록<br/>검색·필터"]
    B --> C["선택 → 읽기 전용 보기"]
    C --> D{"변동성 높음 90일 · 중간 180일<br/>지났나?"}
    D -- 예 --> D1{"사용자 선택"}
    D1 -- "재조사 요청" --> RQ["조사 모드 대기열<br/>엑셀 상태 = 재조사 요청"]
    D1 -- "그대로 쓰기" --> E
    D -- 아니오 --> E["앱이 글 폴더 생성<br/>00-blog.md(+조사 자료 줄) · 01-research.md 복사"]
    E --> F["/blog-write [폴더] [진행]<br/>2단계 제목부터 (조사 안 함)"]
    F --> G["제목 TOP 3 → 번호 골라 다음/끝까지"]
    G --> H["목차 → 본문 → 검토<br/>03 ~ 06"]
    H --> I["대화 끝날 때마다<br/>엑셀 글 상태·선택 제목 갱신"]
```

### 엑셀 칸 소유
| 칸 | 쓰는 쪽 |
|---|---|
| ID · 주제 · 핵심/연관 키워드 · 검색 의도 · 타겟 독자 · 형식 · 핵심 사실·수치 · 변동 정보 · 조사 기준일 · 변동성 · 재확인 메모 · 출처 · 확인 필요 · 조사 폴더 · 메모 · 조사 시각 | 조사 모드 (재조사 때 이 칸만 덮어씀) |
| 상태 | 조사 모드(조사 완료) · 글쓰기 모드(재조사 요청) |
| 글 상태 · 선택 제목 · 결과 폴더 · 글 작성일 | 글쓰기 모드 |

- 열은 머리글 이름으로 찾으므로 사용자가 엑셀에서 열 순서를 바꾸거나 열을 추가해도 된다. 빠진 머리글은 저장할 때 맨 뒤에 다시 만든다.
- 저장은 임시 파일에 쓴 뒤 교체한다. (저장 중 실패해도 기존 파일 보존)
