# Folio — 내 AI로 돌리는 논문 리더 + 정확한 BibTeX 라이브러리

Moonlight처럼 읽기 편한 논문 리더예요. AI는 내가 가진 걸 연결해서 써요(ChatGPT 요금제 로그인, Claude Code CLI, Anthropic API, OpenRouter, 로컬 모델). 참고문헌은 **검증된 출처(DBLP·Crossref·arXiv)의 정보로, 항상 같은 형식의 BibTeX**를 만들어요.

```
folio/
  backend/     Python 서버 (FastAPI). 빌드된 웹 UI가 backend/folio/web 에 들어 있음
  frontend/    웹 UI 소스 (React + PDF.js). 고칠 때만 필요
  extension/   Chrome 확장 프로그램
```

## 1. 설치와 실행 (macOS 기준)

```bash
git clone https://github.com/jaein4722/folio-reader.git
cd folio-reader/backend
python3 -m venv .venv && source .venv/bin/activate
pip install .
folio                      # → http://localhost:8765 을 브라우저로 열기
```

- Python 3가 필요해요(3.15에서 확인했어요). 화면은 빌드된 상태로 들어 있어서 Node.js는 필요 없어요.
- 처음 열면 시작 안내가 나와요: **AI 연결하기**로 ChatGPT에 로그인하고, 위 칸에 arXiv 주소나 DOI를 붙여 넣으면 돼요.

- 라이브러리 폴더 기본값은 `~/FolioLibrary`예요. 다른 곳을 쓰려면 `folio --library ~/경로`로 실행하세요.
- 설정(API 키 포함)은 `~/.config/folio/config.json`에 저장돼요. 이 파일은 **라이브러리 폴더와 따로 있어서 동기화되지 않아요.**

## 2. AI 연결 (오른쪽 아래 **설정** → AI 연결)

기능마다(요약 / 설명 / 번역 / 질문 / 하이라이트) 다른 AI를 고를 수 있어요. 기본값은 `codex`예요.

| 이름 | 준비할 것 |
|---|---|
| `codex` | **ChatGPT로 계속하기**를 눌러 로그인해요. ChatGPT Plus·Pro 요금제 사용량으로 Codex 모델을 써요. CLI 설치나 API 키는 필요 없어요. 모델은 계정에서 쓸 수 있는 목록에서 고르고, 추론 강도도 정할 수 있어요. |
| `claude` | Claude Code CLI(`claude`)가 설치되어 로그인된 상태. 기본으로 **가볍게 실행**이 켜져 있어요(짧은 시스템 프롬프트, 도구·MCP 끔, 세션 저장 안 함). |
| `anthropic` | Claude Console의 API 키. Max 플랜에 딸린 월간 API 크레딧이 여기서 쓰여요. 설정에 붙여넣거나 `ANTHROPIC_API_KEY` 환경 변수로 넣어요. |
| `openrouter` | OpenRouter API 키(`OPENROUTER_API_KEY`). 기본 모델 `typesafe/jev-router`는 요청마다 모델과 추론 강도를 골라 줘요. 원하는 모델 ID로 바꿔도 돼요. |
| `openai` / 직접 추가 | OpenAI 호환 엔드포인트라면 무엇이든 돼요(vLLM, Ollama `http://127.0.0.1:11434/v1`, LM Studio 등). |

### ChatGPT 로그인
- OpenAI가 공개한 **Sign in with ChatGPT** 방식이에요(로컬에서 돌리는 개인·오픈소스 앱용). 요청은 공개 Responses API(`api.openai.com/v1/responses`)로 가요.
- 로그인 정보는 `~/.config/folio/auth/chatgpt.json`에 소유자만 읽을 수 있게 저장돼요. 라이브러리 폴더로는 가지 않아요.
- 사용량은 ChatGPT 요금제에서 차감돼요. Plus의 5시간 한도는 다른 앱과 함께 써요. [ChatGPT 설정 → 사용량](https://chatgpt.com/settings/usage)에서 확인하고 앱별 한도를 정할 수 있어요.
- 브라우저와 Folio 서버가 다른 컴퓨터라면(홈서버 등), 허용한 뒤 뜨는 "연결할 수 없음" 페이지의 주소를 통째로 복사해 설정에 붙여 넣으면 로그인이 끝나요.
- OpenAI는 이 사용 방식을 오픈소스 앱과 로컬에서 돌리는 개인 앱에 열어 두었어요. 원격으로 호스팅하는 앱은 별도 신청 대상이에요.

### 연결 다듬기 (설정 → AI 연결)
- 연결마다 준비 상태가 보여요(로그인 필요, 환경 변수 없음, 명령 없음 등). 줄을 누르면 세부 설정이 열려요.
- **＋ 연결 추가**로 종류를 골라 추가해요. 같은 종류를 여러 개 두고 설정만 다르게 할 수 있어요(예: 빠른 번역용 `codex-fast`). 이름을 바꾸면 기능별 배정도 같이 바뀌어요.
- **프리셋**: ChatGPT는 빠르게(추론 low) / 기본 / 깊게(high), Claude는 가볍게 / 기본 에이전트.
- **추가 인자**(Claude CLI): 명령 뒤에 그대로 붙어요(예: `--effort low`). `--bare`는 API 키 인증만 써서 구독 로그인과 함께 쓸 수 없어요.
- **사용자 정의 명령**: 프롬프트를 표준입력으로 받아 답을 표준출력으로 내는 명령이면 무엇이든 돼요(예: `ollama run {model}`).
- **실행될 명령** 미리보기와 **테스트** 버튼이 있어요. 테스트는 저장하지 않은 설정으로도 짧은 요청을 보내서, 첫 글자가 나오기까지와 전체 응답 시간을 보여 줘요.
- 모든 답변은 **스트리밍**으로 나오는 대로 보여요.

### Jev (선택 기능, 설정 → Jev)
OpenRouter의 결정 모델이에요. 글을 쓰지 않고 확률만 돌려줘서 싸고 빨라요.
- **서지 매칭 검증**: DBLP 후보의 제목이 애매하게 비슷할 때(유사도 75~93%) "같은 논문인가?"를 물어요. 확률이 기준값(기본 0.9) 이상일 때만 자동으로 받아들이고, 나머지는 서지 탭에 "비슷한 후보"로 띄워서 직접 확인하게 해요.
- **채팅 자동 배정**: 질문마다 쉬운 질문인지 어려운 질문인지 판단해서, 쉬우면 가벼운 모델로, 어려우면 강한 모델로 보내요.

## 3. 서지 정보가 정확한 이유

1. 찾는 순서는 **DBLP(학회·저널판) → Crossref(DOI) → DBLP의 arXiv판 → arXiv**예요. 제목이 93% 이상 일치해야만 자동으로 받아들여요. DBLP는 공식 SPARQL 서비스로 찾아요(dblp.org 웹 페이지는 프로그램 접근을 막아요).
2. 찾은 정보(저자 순서, 학회, 쪽수, DOI 등)로 **항상 같은 형식의 BibTeX**를 만들어요. 어느 출처에서 왔는지도 함께 저장해요. LLM은 쓰지 않아요.
   - 형식은 프리셋으로 골라요: **Compact**(필수 + 쪽수·권호) / **Standard**(기본, + DOI·시리즈) / **Extended**(확인된 필드 전부) / **Custom**(필드 직접 선택). 바꾸면 자동으로 만든 항목이 모두 다시 만들어져요. 규칙은 `docs/CITATION_ENGINE.md`에 있어요.
   - 읽기 화면 위쪽의 **BibTeX 복사** 버튼으로 바로 복사해요. 옆 메뉴에서 이번 복사에만 쓸 프리셋을 고를 수 있어요(브라우저가 기억해요).
   - `Rädle` 같은 악센트 문자는 Classic BibTeX 표기(`R{\"a}dle`)로 바꿔서 pdfLaTeX에서도 깨지지 않아요(설정에서 끌 수 있어요).
   - 같은 제목이라도 저자 목록(첫 저자 + 절반 이상 일치)이 맞아야 자동으로 골라요.
   - 인용 키: 규칙에 맞게 바꿔요(기본 `{auth}{year}{title}` → `kirillov2023segment`). 겹치면 `…b`, `…c`가 붙어요. 한 번 정해지면 다시 찾아도 바뀌지 않아요.
   - 제목 속 약어: `{SAM}`, `{ViT}`, `{Gaussian}`처럼 중괄호로 보호해요. 설정에서 끌 수 있어요.
   - 직접 붙여 넣은 BibTeX는 붙여 넣은 그대로 둬요.
   - 학회·저널판이 여러 개면(예: 학회판과 저널 확장판) 학회판을 고르고, 나머지는 "다른 출판본"으로 보여 줘요.
   - 출처에 연결하지 못하면 그 이유를 서지 탭에 보여 줘요("못 찾음"과 구분해요).
3. 프리프린트는 **출판본 확인** 버튼으로 DBLP에 학회·저널판이 생겼는지 찾아보고, 있으면 한 번에 교체해요.
4. 목록마다 상태 배지가 붙어요: `DBLP 확인` / `DOI 확인` / `DBLP · 프리프린트` / `arXiv` / `직접 입력` / `서지 미확인`.
5. 폴더(하위 폴더 포함) 단위로 `.bib`을 내보내거나 복사할 수 있어요. 논문 하나를 여러 폴더에 넣을 수 있어요(Zotero 컬렉션과 같은 방식).

## 4. 읽기 기능

- **3줄 요약 / 상세 요약**: 한 번 만들면 저장돼요. 답변 속 `[p.3]`을 누르면 그 페이지로 이동해요.
- **본문 드래그** → 설명 · 번역 · 질문 · 하이라이트(4색) · 복사
- **⬚ 영역**: 그림·표·수식을 드래그로 캡처해서 설명을 받거나 채팅에 첨부해요.
- **질문(채팅)**: AI가 논문 전체를 읽은 상태로 답하고, 대화는 논문별로 저장돼요.
- **AI 하이라이트**: 기여·방법·결과·한계 문장을 골라 본문에 칠해요. 실제 본문에 없는 문장은 버려요(환각 방지).
- **페이지 번역**: 페이지 단위로 번역하고 저장해요.

### 읽기 화면의 인용·링크
- **본문 인용 클릭 → 인용 카드**: `[12]`나 `(Kirillov et al., 2023)` 같은 인용(링크가 없는 인쇄된 번호도)을 누르면 참고문헌 항목을 찾아 서지 엔진으로 확인한 카드가 떠요. BibTeX 복사, 라이브러리에 추가(같은 폴더로), 참고문헌 위치로 이동.
- **링크 미리보기**: 본문의 그림·표·절·참고문헌 링크에 마우스를 올리면 대상(그림은 캡션 위의 그림 전체)을 미리 보여 줘요.
- **수식 → LaTeX**: 본문의 수식에 마우스를 올리면 왼쪽에 **fx** 버튼이 떠요. 누르면 그 수식을 이미지 인식 모델이 LaTeX로 옮기고, 미리보기로 대조하고 고쳐서 복사해요. 수식 위치는 PDF의 수식 글꼴로 찾아서(AI 없이, 한 번만) 저장해 둬요. 자동으로 못 찾은 수식은 ⬚ 영역으로 감싸고 **LaTeX**를 눌러요. 같은 영역은 다시 요청하지 않아요(설정 → 기능별 AI → 수식).
- **목차와 위치 기억**: PDF에 목차가 있으면 **목차** 버튼으로 열어요. 논문마다 마지막으로 읽던 페이지와 확대 비율을 기억해요.
- 긴 논문은 앞에서 잘라 보내지 않고, 요약은 모든 페이지를 고르게, 질문은 관련된 페이지를 골라 AI에 보내요.

## 5. Chrome 확장 프로그램

1. `chrome://extensions` → 오른쪽 위 **개발자 모드** 켜기 → **압축해제된 확장 프로그램 로드** → `folio/extension` 폴더 선택
2. 확장 아이콘을 눌러 폴더를 고르고 **가져와서 열기**를 눌러요. 단축키는 `Alt+Shift+F`, 링크 우클릭 메뉴는 **Folio로 가져오기**예요.
3. arXiv와 DOI 링크는 서버가 처리해요. PDF 주소로 가져올 때 서버는 공인 주소만 받아요(내부망 주소, 리디렉션으로 내부망을 가리키는 주소는 거부, 100MB 상한). 그 밖의 PDF(IEEE 등 학교 인증이 필요한 곳)는 **브라우저에서 내 로그인 상태로 받아서** 서버로 올려요.
4. 서버 주소와 토큰은 확장 프로그램의 **서버 설정**에서 바꿔요.

## 6. AI 에이전트에서 쓰기 (MCP)

Claude Code·Codex 같은 에이전트가 Folio 라이브러리를 직접 쓰게 할 수 있어요. 논문 검색과 가져오기, 본문 읽기, BibTeX 복사, 요약·하이라이트·질문, 참고문헌 확인, 논문 카드(메타데이터 + BibTeX + 3줄 요약 + 상세 요약 + 하이라이트)를 도구로 제공해요.

```bash
cd backend && pip install -e ".[mcp]"
```

Folio 서버를 켠 상태에서 에이전트에 등록해요(예: Claude Code). `folio`의 전체 경로는 `which folio`로 확인하세요.

```bash
claude mcp add folio -- /전체/경로/folio mcp
```

- 서버 주소가 기본값(`http://127.0.0.1:8765`)과 다르면 `folio mcp --url http://127.0.0.1:포트`, 토큰을 쓰면 `--token`을 붙여요.
- MCP는 실행 중인 Folio에 요청만 보내요. 서버가 꺼져 있으면 "먼저 `folio`를 켜세요"라고 답해요.
- 서지 정보를 고치거나 논문을 지우는 도구는 없어요. AI를 쓰는 도구(요약, 하이라이트, 질문, 카드 만들기)는 요청할 때만 내 AI 연결로 실행돼요.

## 7. 여러 기기에서 동기화 (선택)

**A. Google Drive / Dropbox / iCloud 폴더 (가장 간단)**
```bash
folio --library "~/Library/CloudStorage/GoogleDrive-내계정/My Drive/Folio"
```
라이브러리는 논문마다 폴더 하나(`meta.json` + `paper.pdf` + AI 결과)로 저장돼서, 기기끼리 서로 다른 논문을 고치면 충돌하지 않아요. 다만 **같은 논문을 두 기기에서 동시에 고치면** 나중에 저장한 쪽이 이겨요.

**B. 자체 서버 (홈서버 등)**
```bash
folio --host 0.0.0.0 --token 긴-임의-문자열
# 또는 Docker:  cd backend && docker build -t folio . && docker run -d -p 8765:8765 -e FOLIO_TOKEN=... -v ~/folio-library:/data -v ~/folio-config:/config folio
```
- 다른 기기에서는 브라우저로 `http://서버주소:8765`를 열고 토큰을 입력해요. 확장 프로그램에도 같은 주소와 토큰을 넣어요.
- 인터넷에 직접 노출하지 말고 Tailscale 같은 VPN이나 HTTPS 리버스 프록시 뒤에 두세요.
- 서버에서 Claude CLI를 쓰려면 그 서버에서도 `claude`가 로그인되어 있어야 해요. ChatGPT는 위의 주소 붙여 넣기로 로그인해요.
- 토큰 없이 실행하면 서버는 `localhost`에서만 응답해요.

## 8. 개발

코딩 에이전트(Claude Code 등)로 개발을 이어 간다면 `AGENTS.md`(원칙·규칙·불변 조건), `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`를 먼저 읽게 하세요. `CLAUDE.md`는 `AGENTS.md`를 불러오고 Claude 전용 메모만 담아요. Claude Code를 쓴다면 로컬 `.claude/settings.json`에서 커밋·PR의 AI 표시를 꺼 두세요(`.claude/`는 저장소에 넣지 않아요).

```bash
cd backend && pip install -e ".[dev]" && pytest          # 서지·저장·API 테스트
cd frontend && npm install && npm run dev                 # UI 개발 서버 (5173, /api는 8765로 프록시)
npm run build                                             # backend/folio/web 으로 빌드
```

- 테스트(GitHub Actions)는 PR과 릴리스 때 돌아요(`main`에 push할 때는 돌지 않아요). Ubuntu·macOS에서 Python 3.10/3.15 테스트, 화면 빌드, 버전 일치를 확인하고, 빌드한 화면(`backend/folio/web`)을 커밋하지 않으면 실패해요.
- 태그가 곧 릴리스예요. 세 곳의 버전(`backend/pyproject.toml`, `frontend/package.json`, `extension/manifest.json`)을 올리고 `CHANGELOG.md`에 `## 0.1.0 - 날짜` 절을 쓴 뒤 `v0.1.0` 태그를 올리면, 테스트를 거쳐 패키지(wheel·sdist)와 확장 프로그램 zip이 붙은 GitHub 릴리스가 만들어져요. Release 워크플로를 수동 실행하면 아무것도 게시하지 않는 시험 빌드예요.

## 알려진 한계 (v0.1)
- 하이라이트 위치가 일부 PDF 글꼴에서 몇 글자 밀려 보일 수 있어요. pdf.js 텍스트 레이어의 글꼴 폭 차이 때문이에요.
- 데스크톱 앱 래퍼(Tauri 등)는 아직 없어요. 브라우저에서 `localhost`로 열어 써요.
- Google Drive는 API로 직접 연결하지 않고, 동기화 폴더 방식을 써요.
- Word용 인용(CSL)은 지원하지 않아요. BibTeX와 LaTeX 중심이에요.

## 라이선스

[GNU AGPL v3.0 이상](LICENSE) (`AGPL-3.0-or-later`). 고쳐서 배포하거나 서버로 서비스할 때도 소스를 같은 라이선스로 공개해야 해요.
