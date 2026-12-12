# AGENTS.md

이 레포에서 작업하는 모든 AI 에이전트(Claude Code, Codex 등)가 따라야 하는 규칙입니다.

## 프로젝트 개요

국내·해외 경제 뉴스와 블로그를 참고해 **매일 시황/이슈 정리 글 초안과 차트**를 자동으로 만드는 파이프라인입니다.
발행처는 **네이버 블로그 한 곳**이며(2026-12-09 소유자 결정: 티스토리·인스타그램은 중단하고 코드도 지웠다), **최종 게시는 사람이 검토 후 직접** 합니다.
초안은 메일 한 통으로 온다. 메일 본문(또는 첨부 `naver.html`)을 그대로 복사해 스마트에디터에 붙여넣는다.

**글은 API 를 부르지 않고 에이전트가 대화에서 직접 쓴다** (2026-11-24 소유자 결정, `write.provider: hand`).
워크플로 `mode=prepare`(시황)·`guide-prepare`(경제 공부)로 차트와 재료(`context.json`)만 만들고,
`python -m econblog hand-prompts`로 뽑은 프롬프트대로 글 JSON 을 쓴 뒤 `mode=run`(또는 `guide`)에
`source_run`·`answers`를 넣어 마무리한다. 자세한 흐름은 `src/econblog/write/hand.py` 머리말.

```
수집(RSS) → 분류·중복제거(Laya) → 시장 데이터 수집 → 차트 생성 → 초안 작성(Claude) → 저작권 검사 → HTML 렌더링 → 메일 발송
```

## Git 규칙

### 커밋·푸시
- 의미 있는 작업 단위가 끝나면 **묻지 말고 바로 커밋하고 `origin main`에 푸시**한다.
- 커밋 전 `pytest`가 통과해야 한다. 실패하면 고친 뒤 커밋한다.

### 작성자
- 커밋 작성자(author)와 커미터(committer)는 레포 소유자(`seoloo`) 한 명뿐이다. 로컬 `git config` 값을 그대로 쓰고 바꾸지 않는다.
- **에이전트를 기여자로 남기지 않는다.**
  - `Co-Authored-By:` 트레일러를 넣지 않는다.
  - "Generated with Claude Code" 같은 문구, 🤖 이모지, 에이전트 이름을 커밋 메시지와 PR 본문에 넣지 않는다.
  - 이 규칙은 에이전트 도구의 기본 attribution 설정보다 우선한다.

### 커밋 제목
현업 개발자가 실제로 쓰는 형태로 쓴다.
- 한국어 한 줄로, 50자 안팎으로 쓴다.
- `feat:`, `fix:`, `chore:` 같은 **영어 접두어를 붙이지 않는다.**
- 좋은 예:
  - `해외 뉴스 RSS 소스 추가`
  - `주말에 환율 데이터가 비면 차트 생성이 실패하던 문제 수정`
  - `의존성 버전 고정`
- 나쁜 예:
  - `feat: 해외 뉴스 RSS 소스 추가` (영어 접두어)
  - `Implement comprehensive news collection pipeline with robust error handling` (과장되고 장황함)
  - `✨ Add feature` (이모지)
  - `Update files` (내용 없음)
- 본문은 필요할 때만, 무엇을 왜 바꿨는지 2~3줄로 쓴다.
- 한 커밋에는 한 가지 목적만 담는다.

## 코드 구조: 스켈레톤을 지킬 것

구조는 처음부터 확장을 전제로 설계했다. **디렉터리와 모듈 경계를 바꾸는 리팩터링은 하지 않는다.** 기능은 아래 위치에 끼워 넣는다.

```
config/
  settings.yaml        # 실행 설정 (모델명, 발송 방식, 차트 목록 등)
  sources.yaml         # 뉴스/블로그 RSS 목록 — 소스 추가는 여기만 수정
  series.yaml          # 시장 데이터 시리즈 정의 (provider + id)
  guides.yaml          # 경제 공부 글 주제 목록 (순서대로 자동 작성)
prompts/               # LLM 프롬프트 (코드에 프롬프트 하드코딩 금지)
templates/             # 네이버 블로그용 HTML Jinja 템플릿
src/econblog/
  models.py            # 단계 간 주고받는 데이터 클래스 (계약)
  config.py            # YAML + 환경변수 로딩
  pipeline.py          # 단계 조립(오케스트레이션)만 담당
  cli.py               # 진입점: python -m econblog ...
  collect/             # 뉴스 수집기   (base.Collector 구현)
  classify/            # 기사 분류기   (base.Classifier 구현)
  market/              # 시장 데이터   (base.MarketDataProvider 구현)
  charts/              # 차트 생성     (base.ChartBuilder 구현)
  write/               # 초안 작성기   (base.Writer 구현)
  guard/               # 저작권(원문 복사) 검사
  render/              # Draft → 네이버 블로그 HTML (naver.html)
  deliver/             # 결과 전달     (base.Deliverer 구현)
tests/
.github/workflows/daily.yml
```

확장 규칙:
- **새 뉴스 소스**는 `config/sources.yaml`에 한 줄만 추가한다. RSS가 없는 사이트만 `collect/`에 새 Collector를 만든다.
- **새 데이터 시리즈**는 `config/series.yaml`에 추가한다. 새 데이터 출처가 필요할 때만 `market/`에 Provider를 만든다.
- **새 경제 공부 주제**는 `config/guides.yaml` 맨 아래에 추가한다. 기존 항목 순서를 바꾸면 자동 실행 순서가 바뀐다.
- **글 HTML**은 `templates/_blog.html.j2`의 공통 부품만 쓴다. 스마트에디터에 붙여넣으면 여백(margin)이 사라지므로 문단 간격은 빈 문단(`gap`)으로 만들고, 표는 `thead/th` 없이 tbody 첫 줄을 머리줄로 쓴다.
- **대표 이미지(썸네일)**는 카테고리별 고정 그림(`assets/brand/thumb_*.jpg`)을 쓴다. 새 카테고리나 그림 교체는 `assets/brand/make_thumbnails.py`로 만들고, 글 종류와의 연결은 `settings.yaml`의 `thumbnails`에 둔다.
- **새 차트**는 `charts/`에 ChartBuilder를 만들고 `charts/__init__.py`의 레지스트리에 등록한 뒤 `settings.yaml`에서 켠다.
- **경제 공부 글 그림**: 모든 주제에 자동으로 들어가는 차트(범위 위치·비교선·사분면)는 `settings.yaml`의 `guide.auto_charts`, 구성 비중처럼 고정 숫자 차트는 `guides.yaml` 주제의 `charts`(`share_bar`)에 둔다. 개념도는 글 JSON의 `sections[].diagram`을 `charts/diagram.py`가 그리고, 차트를 어느 소제목 아래 둘지는 `sections[].charts`로 정한다.
- **새 발송 방식**(예: 슬랙)은 `deliver/`에 Deliverer를 추가한다.
- 단계 간 데이터는 반드시 `models.py`의 데이터 클래스로 주고받는다. dict를 그대로 넘기지 않는다.
- 외부 API 키가 없으면 각 단계는 **오프라인 대체 구현으로 동작**해야 한다. 예: Laya가 없으면 키워드 분류기, 메일 설정이 없으면 로컬 파일 저장. 그래야 테스트와 dry run이 가능하다.

## 글 말투 규칙

글은 매일 워크플로가 `prompts/`를 읽고 새로 쓴다. 에이전트와의 대화에서만 정한 말투는 글에 반영되지 않고, 대화가 길어져 요약되면 사라진다. 그래서 말투는 아래 세 곳에만 둔다.

- `prompts/_human.md`: 말투 규칙 (시황·경제 공부 공통)
- `prompts/_voice.md`: 블로그 말투 견본 (좋다고 한 문단, 지적받은 문장과 고친 방향)
- `config/settings.yaml`의 `guard.ai_phrases`: 쓰지 않는 표현과 허용 횟수

소유자가 말투를 지적하면 **그 자리에서** 다음을 한다. 대화로만 답하고 넘어가지 않는다.
1. `prompts/_human.md`에 규칙으로 적는다.
2. 글자로 셀 수 있는 표현이면 `guard.ai_phrases`에 넣는다.
3. 지적받은 문장과 고친 방향을 `prompts/_voice.md`에 남긴다. 견본은 다섯 개 안팎으로 유지하고, 늘어나면 오래된 것을 뺀다.

알아 둘 것:
- 검사에 걸린 문장은 `write/polish.py`가 그 문장만 한 번 고쳐 쓴다(API 로 쓸 때만). 손으로 쓰는 지금은 돌지 않으니 에이전트가 직접 고친다. 고치지 못한 것은 메일에 경고로 남는다.
- 말투가 괜찮다고 말하기 전에 실제 초안을 지금까지의 지적과 대조한다.
- **「마치며」에 필자의 걱정을 밝히는 문장("~가 마음에 걸립니다", "~가 신경 쓰입니다")을 넣지 않는다** (2026-12-11 소유자 지적: 넣지 말라고 했는데 계속 들어감).
  예전 프롬프트가 맺음 ④번으로 이 문장을 요구해서 매번 들어갔다. `guard.ai_phrases`의 "마음에 걸"이 0회로 막는다.
- **"오늘 장에서는 ~을 가장 먼저 보려고 합니다", "제가 먼저 볼 건 ~입니다"처럼 필자가 앞으로 무엇을 보겠다고 밝히는 문장을 넣지 않는다** (2026-12-11 소유자 지적). 맺음만이 아니라 본문과 「앞으로 확인할 일정」에도 쓰지 않는다.
  시황 프롬프트가 맺음에 「오늘 장에서 먼저 볼 것」 한 문장을 요구해서 들어갔다. `guard.ai_phrases`의 "먼저 보려고"·"부터 보려고"·"지 보려고"·"먼저 볼 건"이 0회로 막는다(인사 도입의 "이야기를 해 보려고 합니다"는 괜찮다).
- **"이 차이는 이자에도 그대로 닿습니다", "시장은 그 숫자가 금리를 어느 쪽으로 미는지부터 읽습니다"처럼 숫자나 시장이 무언가를 하는 것처럼 쓰는 추상 동사(닿다·찍히다·밀다·읽다) 어투를 쓰지 않는다** (2026-12-12 소유자 지적). 무엇이 얼마나 바뀌는지 그대로 쓴다.
  맺음 지시문이 "독자의 돈에 어떻게 닿는지"라고 적혀 있어 이 말투가 따라 들어갔다. 지시문을 "어떤 영향을 주는지"로 바꾸고 `guard.ai_phrases`에 "그대로 닿"·"에 닿습니다"·"그대로 찍"·"부터 읽습니다"·"신호로 읽"·"쪽으로 미는"을 0회로 넣었다.
- 그래서 지금 맺음 순서는 경제 공부·시황 모두 핵심 → 지금 숫자의 특징 → 독자 계좌에 주는 영향의 숫자 예시 → 「읽어 주셔서 감사합니다.」다.
- 지금까지 정한 말투·글 구성(맺음 형식, "한국" 대신 "국내", 다음 글 예고 없음, 주제를 고른 이유로 시작하지 않기, 그림 문구 등)은 `prompts/_human.md`에 날짜와 함께 있다. 여기에 따로 옮기지 않는다.

## 글을 만들 때 (운영 방식과 보내기 전 확인)

- 자동 실행은 모두 꺼 두었다(`daily.yml`의 cron 주석 처리, 2026-11-28). 소유자가 요청할 때만 **경제 공부 글**을 만든다. 시황 글은 따로 요청할 때만 만든다.
- 유료 API(Anthropic 등)는 쓰지 않는다(2026-11-24). 글은 에이전트가 대화에서 쓴다.
- 순서: `mode=guide-prepare` 실행 → 아티팩트의 `context.json` 받기 → 글 JSON 쓰기 →
  `HAND_ANSWERS=<답 파일> python -m econblog guide --topic <id> --context <context.json> --deliver local`로 로컬 확인 →
  `mode=guide` + `source_run`(prepare 실행 번호) + `answers`로 메일 발송.
  시황 글은 `mode=prepare` → `python -m econblog hand-prompts --context <context.json>` →
  `HAND_ANSWERS=<답 파일> python -m econblog run --context <context.json> --deliver local` → `mode=run` + `source_run` + `answers`.
- **시황 글도 경제 공부 글과 같은 말투·형식으로 쓴다** (2026-12-10 소유자 결정): 인사 도입 → 질문형 소제목마다 2~3문장 문단과 그 소제목의 차트 →
  「지금 수치로 보면?」 표 → 앞으로 확인할 일정 → 마치며(「읽어 주셔서 감사합니다.」로 끝). 시황 전용 상자·번호 소제목(「오늘 시장 한눈에」, 「1. 해외 시장」, 「이슈 1」)은 없앴다.
  미국 지수처럼 장 마감 뒤에도 움직이는 값(환율·금·유가 선물)이 있으니 prepare 는 미국 장 마감 뒤에 돌리고, 전날과 똑같은 값(등락 0.00%)이 보이면 한 번 더 받는다.
- 보내기 전에 반드시 한다.
  1. **숫자 대조**: 글의 모든 숫자(값·등락률·날짜·최고·최저·예시 계산)를 마무리에 쓸 `source_run`의 `context.json`으로 다시 계산해 맞춘다. prepare 를 다시 돌리면 값이 바뀌므로 마지막 context 가 기준이다. 데이터로 확인되지 않는 원인(예: "외국인 매수 때문에 원화가 강했다")은 쓰지 않는다.
  2. **말투 대조**: 본문만이 아니라 그림 제목·부제·그림 아래 설명·표 칸·개념도 상자, 코드가 만드는 문구(차트 제목·출처 줄)까지 `_human.md`·`_voice.md`의 지적과 한 줄씩 대조한다. 로컬 실행에서 `guard` 경고 0건도 확인하지만, 검사는 정해진 글자만 세므로 경고가 없다고 끝난 게 아니다.
  3. **분량·그림**: 본문은 공백 빼고 3,000~3,500자, 차트·개념도는 관련 소제목 아래에 둔다(`prompts/guide.md.j2` 2026-12-09, 시황은 `prompts/daily_post.md.j2` 2026-12-10).
  4. **인코딩**: 답 JSON(`{"guide": {...}}`, 시황은 `{"post": {...}}`)과 워크플로 입력 JSON은 `ensure_ascii=True`로 만들고 `gh workflow run daily.yml --json < inputs.json`으로 넘긴다. 윈도우 콘솔 출력(cp949)으로 만든 파일은 한글이 깨진 채 메일까지 간다(2026-12-09).
  5. 소유자에게 확인받을 때는 렌더한 HTML 미리보기를 데스크톱 앱에서 바로 보이게 보낸다.

## 저작권 규칙 (반드시 지킬 것)

- 기사 **원문 전체를 저장하거나 커밋하지 않는다.** RSS의 제목, 요약, 링크만 메모리에서 쓴다.
- `output/`, `data/cache/`는 `.gitignore` 대상이다. 수집물과 초안은 레포에 올리지 않는다.
- 이미지나 차트를 외부에서 가져오지 않는다. **차트는 공개 데이터로 직접 그린다.** 출처는 차트 하단에 표기한다.
- LLM 프롬프트는 "출처 문장을 그대로 옮기지 말고 사실을 종합해 직접 분석하라"는 원칙을 유지한다.
- `guard/copyright.py` 검사를 통과하지 못한 초안은 경고를 붙여서 발송한다.
- 모든 글 하단에 참고 출처 링크와 "투자 권유 아님" 면책 문구를 넣는다.

## 비밀값

- API 키와 비밀번호는 GitHub Secrets 또는 로컬 `.env`에만 둔다. `.env`는 커밋하지 않는다. 필요한 키 목록은 `.env.example`에 있다.
- 로그에 키나 메일 주소를 출력하지 않는다.

## 개발 환경

- Python 3.11 이상 (GitHub Actions는 3.12)
- 설치: `pip install -e ".[dev]"`
- 테스트: `pytest`
- 오프라인 실행: `python -m econblog run --dry-run` (외부 API 호출 없이 샘플 데이터로 전체 흐름 확인)
