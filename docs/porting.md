# 이식(다른 곳으로 옮기기) 체크리스트

## 0. 옮기는 방법
- 가장 쉬운 방법은 GitHub 저장소를 새 PC 에서 `git clone` 하는 것이다. 아래 1번이 모두 들어 있다. (`output/`, `app/data/` 는 없음)
- 2026-12-04 에 만든 `naver-blog-automation-2026-12-04.zip` 은 옛 버전이라 쓰지 않는다.

## 1. 복사할 것

```
README.md              ← 새 PC 시작 안내
CLAUDE.md
사용법.md
수정가이드.md
.gitignore, .gitattributes
run_app.bat            ← PC 앱 실행 (처음이면 설치까지)
docs/
prompts/               (01-공통지침.md, 02-블로그/, 03-글형식/, 04-조사지침.md, 05-글쓰기지침.md, 06-좋은글예시/, 07-이미지지침.md)
tools/                 (원문 읽기, 점검·최종본 만들기, 정보형 이미지, 보관용 압축, sheet-tools.gs)
templates/             (naver-post.html v6 + naver-post.md)
output/.gitkeep
.claude/               (settings.json, hooks, commands, rules, agents, skills 전부)
app/                   (PC 앱. .venv/ 와 data/ 는 빼고 복사. data/secrets.samples.json 만 함께 → 새 PC 에서 run_app.bat 이 설치)
```

> `.claude` 는 숨김 폴더처럼 보일 수 있다. 탐색기에서 빠뜨리지 않도록 주의.

## 2. 옮긴 뒤 확인

1. 새 위치에서 `claude` 실행 (반드시 프로젝트 루트에서)
2. `/memory` → CLAUDE.md 가 보이는지
3. `/agents` → researcher, title-writer, planner, blog-writer, reviewer 5개
4. `/` 입력 → `blog`, `blog-step`, `ideas`, `expand`, `sheet` 명령이 목록에 보이는지
5. `/permissions` → `.env` 차단 규칙이 보이는지
6. 짧은 주제로 1편 돌려 `output/날짜-주제/` 에 00~05 파일과 최종본이 생기는지. 정보형은 `00-대표.png` 같은 이미지도 생기는지 (Chrome 이나 Edge 필요) (최종본은 `글 제목.html`, 첫 줄 다음에 `<!-- naver-post-template v6 -->`)
7. `글 제목.html` 더블클릭 → 섹션별 [소제목 복사](네이버 소제목 서식)·[본문 복사] → 네이버 에디터에 붙여넣어 소제목·표가 유지되는지
8. `run_app.bat` 더블클릭 → 설정에 웹 앱 주소와 연결 키를 넣고 [연결 확인] (이미 배포한 주소와 키를 그대로 쓴다. 키를 새로 만들면 예전 PC 의 키는 막힌다)
9. `/ideas`·`/expand`·`/sheet` 를 쓰려면 Claude 에 구글 드라이브·시트가 연결되어 있는지

## 3. 환경에 따라 바꿀 수 있는 것

| 항목 | 위치 | 비고 |
|---|---|---|
| 블로그 정보·말투 | `prompts/02-블로그/이름.md` | 새 블로그에 맞게. 모든 블로그 공통은 `01-공통지침.md` |
| 후킹 유형 26개 | `.claude/skills/title-generation/hook-types.md` | 원본 목록으로 교체 권장 |
| 검토 배점·합격선 | 배점: `.claude/skills/seo-review/checklist.md` / 합격선: `prompts/05-글쓰기지침.md` 의 `## 검토` | 합격선은 이 한 곳에서만 관리 |
| 권한 | `.claude/settings.json` | 팀 공유 시 그대로, 개인 설정은 `settings.local.json` |

## 4. 주의

- 파일 안에 절대 경로가 없어야 한다. (현재 프로젝트 파일은 모두 상대 경로 기준)
- 파일 인코딩은 UTF-8 유지 (한글 깨짐 방지)
