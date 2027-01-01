# docs — 개발할 때 골라 읽기

**전부 읽지 않는다.** 할 일에 맞는 것만 읽는다. (글쓰기에는 이 폴더가 필요 없다)

| 할 일 | 읽을 문서 |
|---|---|
| 다음에 무엇을 할지, 무엇이 확인 안 됐는지 | [status.md](./status.md) |
| 동작이나 규칙을 바꾸기 전 | [decisions.md](./decisions.md) — 지금 유효한 결정만. 이유는 archive 에서 그 번호만 찾는다 |
| 어느 파일이 무슨 일을 하는지 | [architecture.md](./architecture.md) |
| 지침 구조(무엇이 누구에게 전달되는지) | [architecture.md](./architecture.md) 3번 + `tools/make_guide.py` |
| PC 앱 | [app/CLAUDE.md](../app/CLAUDE.md), [app/README.md](../app/README.md), 설계는 [app-design.md](./app-design.md) |
| 시트에 붙이는 스크립트 | `tools/sheet-tools.gs`, [.claude/guides/시트.md](../.claude/guides/시트.md), [.claude/guides/보관.md](../.claude/guides/보관.md) |
| 다른 PC 나 저장소로 옮기기 | [porting.md](./porting.md) |
| 지난 기록 | [archive/](./archive/) — 필요한 번호·날짜만 검색한다 |

사용자용 문서는 루트의 [사용법.md](../사용법.md), [수정가이드.md](../수정가이드.md).

## 고칠 때 지킬 것

- 글의 방향은 `prompts/`(사용자 것, 허락받고 고친다), 작업 방법은 `.claude/`(개발 영역)에 둔다. **같은 규칙을 두 곳에 적지 않는다.**
- CLAUDE.md 는 모든 대화에 들어간다. 안내판 역할만 두고, 할 일별 규칙은 `.claude/guides/` 나 명령 파일에 적는다.
- 서브 에이전트는 CLAUDE.md 를 받지 않는다. 에이전트가 지켜야 할 것은 `prompts/` 나 `.claude/agents/` 에 적는다.
- `prompts/` 에 새 섹션을 만들면 `tools/make_guide.py` 에서 어느 단계에 넣을지 정한다. (블로그 파일은 모르는 섹션도 자동으로 들어간다)
- 사용자가 할 일은 늘리지 않는다. 앱의 시트·드라이브 작업에는 AI 토큰을 쓰지 않는다.
- 결정을 바꾸면 decisions.md 를, 확인이 끝나면 status.md 를 고친다.
