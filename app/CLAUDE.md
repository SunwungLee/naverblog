# PC 앱 (app/) 작업 안내

`app/` 파일을 고칠 때 자동으로 읽힌다. 설계는 `docs/app-design.md`, 설치와 사용법은 `app/README.md`.

글은 클라우드(`/sheet`)가 `발행 대기` 까지 쓴다. PC 앱은 그 글을 **보고, 고치고, 발행 완료로 바꾸는** 곳이고, 리뷰형·체험형 글감을 `쓰기` 로 추가한다.

- 앱이 보내는 명령은 `/app-fix` 하나다. (`.claude/commands/app-fix.md`) 서브 에이전트·채점 없이 `04-draft.md` 의 요청한 곳만 고친다. 앱은 명령을 보내기 전에 `지침/고치기.md` 를 만들어 둔다. (`post.make_guide` → `tools/make_guide.py`)
- **시트와 드라이브는 앱이 직접 읽고 쓴다.** (시트에 붙인 `tools/sheet-tools.gs` 웹 앱) `/app-fix` 에서 Claude 는 시트·드라이브를 건드리지 않는다.
- 다시 저장할 때의 최종본 HTML·이미지·보관용 zip 은 앱이 `tools/` 로 만든다. (AI 없음)
- 앱의 고치기 대화에서는 글쓴이에게 물어도 된다. "경험을 묻지 않는다"는 `/blog`·`/sheet` 처럼 자동으로 쓰는 글에만 적용한다.
- 시트 주소·연결 키·이메일은 `app/data/secrets.json` 에만 둔다. git 에 올리지 않고 Claude 는 읽지 않는다.
