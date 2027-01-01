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
│   ├── 04-조사지침.md        ← ## 소재추천(0) 조사(1)
│   ├── 05-글쓰기지침.md      ← ## 제목(2) 목차(3) 본문·수정(4) 검토(5, 합격 기준)
│   ├── 06-좋은글예시/        ← 사용자가 통과시킨 글 (블로그이름-형식.md). 말투 기준
│   └── 07-이미지지침.md      ← 정보형 이미지(images.json) 쓰는 법
├── tools/                    ← fetch_source.py(공식 원문), check_post.py(점검), build_post.py(최종본),
│                               make_images.py(정보형 PNG), pack_post.py(보관 zip), sheet-tools.gs(시트에 붙임)
├── templates/
│   ├── naver-post.html       ← 최종본 템플릿 (tools/build_post.py 가 채운다)
│   └── naver-post.md         ← 초안이 최종본으로 바뀌는 규칙
├── output/                   ← 글 하나당 폴더 하나 (YYYY-MM-DD-주제/)
├── app/                      ← PC 앱 (PyQt6). 구글 시트 + Claude Code → app/README.md
└── .claude/
    ├── settings.json         ← 권한 (.env 읽기 차단, output/ 쓰기 허용) + 단계 모델 강제 hook
    ├── hooks/                ← force_agent_model.py (에이전트 호출 시 model 값 제거)
    ├── commands/             ← /blog, /blog-step, /ideas, /sheet, PC 앱 전용 /app-title·/app-write·/app-score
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
    V5 -- "합격" --> F["글 제목.html<br/>+ 정보형 PNG·zip<br/>→ 드라이브·시트"]
    V5 -- "2회 수정 후에도 불합격" --> H["사용자 판단 요청"]
    F --> M["사람이 이미지·사진 넣고<br/>직접 발행"]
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
    A["01, 02<br/>(사용자 선택 제목 또는 추천 1위)"] --> B["01-공통지침.md<br/>05-글쓰기지침.md ## 목차"] --> C["제목이 약속한 내용 포함<br/>타겟 독자·핵심 메시지<br/>목차·경험 메모 자리"] --> D["03-plan.md"]
```

> 단계별 모드는 4번 멈춘다: ① 1·2 (조사·제목) → ② 3 목차 → ③ 4 본문 → ④ 5 검토

### 4 blog-writer (본문)
```mermaid
flowchart LR
    A["01, 02, 03<br/>(+ 사용자 수정 요청<br/>또는 05 수정 항목)"] --> B["01-공통지침.md<br/>05-글쓰기지침.md ## 본문 (항상)<br/>+ ## 수정 (수정 시)<br/>blog-writing 스킬"] --> C["본문 작성<br/>(경험 빈칸 없음)"] --> D["04-draft.md<br/>정보형은 images.json 도"]
```

### 5 reviewer (검토)
```mermaid
flowchart LR
    A["01~04"] --> B["01-공통지침.md + 05-글쓰기지침.md<br/>seo-review 스킬<br/>checklist.md"] --> C{"합격?"}
    C -- 예 --> D["05-review.md<br/>최종 제목 확정<br/>글 제목.html<br/>(check_post.py --finish)<br/>정보형은 PNG 도"]
    C -- 아니오 --> E["05-review.md<br/>수정 요청 → 4단계<br/>기존 최종본에 ⚠️ 경고 줄"]
```

### 수정 요청 (평소 말투)
```mermaid
flowchart LR
    A["제목 더 짧게<br/>도입부 줄여줘<br/>내용이 얕아"] --> B{"메인 Claude가<br/>원인 단계 판단"}
    B -- "말투·문장" --> S4["4 → 5"]
    B -- 제목 --> S3["2 → 3 → 4 → 5"]
    B -- "목차·빠진 내용" --> S2["3 → 4 → 5"]
    B -- "근거 부족" --> S1["1 → 2 → 3 → 4 → 5"]
    S1 & S2 & S3 & S4 --> Z["요청 문장을 그대로 전달<br/>최종본 갱신"]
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
| `[확인 필요]` | 근거는 있지만 출처로 확인 못 함 | 사람이 확인 후 (정보형은 남기면 불합격) |
| `[자료 필요]` | AI가 모르거나 자료를 못 찾음 | 사람이 채운 후 (정보형은 남기면 불합격) |
| `[✍️ 직접 경험 추가: ...]` | 경험담 빈칸. **지금은 남기지 않는다** (남으면 점검 도구가 막는다) | — |
| `[🖼️ 이미지: ...]` | 사람이 넣을 사진 자리 (리뷰형·체험형) | 사람이 넣은 후 |
| `[🔗 제휴 링크: ...]` | 제휴 링크 자리 | 사람이 링크를 넣은 후 |

다른 표시(`[추정]`, `[모른다]` 등)는 쓰지 않기로 결정했다. → [decisions.md](./decisions.md)

## 7. PC 앱 (app/) — 리뷰형·체험형

```mermaid
flowchart LR
    U["사용자"] --> G["PC 앱 (PyQt6)"]
    G -- "글감 읽기·저장<br/>완성본 저장 (HTTPS + 연결 키)" --> S["앱스 스크립트 웹 앱<br/>tools/sheet-tools.gs"]
    S --> T["네이버블로그 관리 시트"]
    S --> D["드라이브 네이버블로그/블로그 이름"]
    G -- "/app-title · /app-write · /app-score" --> C["Claude Code CLI<br/>(구독 로그인)"]
    C --> O["output/날짜-키워드/"]
    G -- "tools/ 로 최종본·zip (AI 없음)" --> O
```

```mermaid
flowchart LR
    A["키워드·메모"] --> B["/app-title<br/>제목 상의"] --> C["시트 저장<br/>대기"] --> D["글쓰기 시작<br/>작성 중"] --> E["/app-write<br/>질문 → 초안 → 고치기"]
    E --> F["/app-score<br/>마지막에 1번"] --> E
    E --> H["저장하기<br/>점검 → HTML → 드라이브 → 발행 대기"]
```

- 대화 하나 = 글감 하나 + 종류(title·write). `Conversation.ref` 에 블로그·글감·폴더를 적는다.
- 시트의 줄은 글감(검색어)으로 찾고, 그 글감이 없거나 두 줄이면 스크립트가 거절한다. (한 탭 안에서 글감은 겹치지 않는다)
- 스크립트가 고칠 수 있는 열은 형식·글감·내 메모·글 제목·상태, 저장할 때만 글 파일·검토 점수·완성일이다. 지우는 기능은 없다. (형식을 바꾸면 그 줄을 다른 형식의 탭으로 옮긴다)
- 구독 요금 보호(환경변수 제거 → `auth status` → `apiKeySource` 확인)는 app/README.md 참고.
