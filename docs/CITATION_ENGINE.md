# Folio — Citation Engine 조사 결과 및 개발 인계 문서

- 작성일: 2026-11-30
- 상태: 개발 전 설계 초안 (v0.1, 규격 후보)
- 대상: Folio 개발 에이전트
- 범위: PDF Reader 내부의 source-backed BibTeX 조회·정규화·복사 기능
- 표기: **확정 방향**은 제품 소유자의 요구사항, **제안**은 조사 후 도출한 구현 정책, **검증 필요**는 실제 테스트 또는 추가 확인이 필요한 항목이다.

## 구현 현황과 정정 (2026-11-30, 개발 중 확인)

이 문서는 제품 소유자의 설계 초안이며 본문은 그대로 둔다. 개발하면서 확인한 사실과 결정은 여기에 모은다.

**정정**
- §3.2의 `dblp.org/search/publ/api`, `dblp.org/rec/<key>.bib`는 프로그램 요청에 anti-bot 페이지(HTTP 202, HTML)를 돌려준다. dblp가 프로그램용으로 공개한 **SPARQL 서비스(`sparql.dblp.org`)**로 조회한다. bot check는 풀거나 우회하지 않는다.
- OpenReview API(`api.openreview.net`, `api2.openreview.net`)도 `403 ChallengeRequiredError`를 돌려준다. ICLR 정식 출판본은 dblp SPARQL로 판별한다.
- dblp SPARQL의 저자 이름은 성/이름이 나뉘지 않은 문자열이다(`signatureDblpName`). 구조화된 이름(given/family)은 Crossref에만 있다.
- arXiv 레코드는 `arxiv.org/bibtex`가 아니라 arXiv API로 만든다. 연도는 최초 공개일(§2.3의 2023 문제 없음).

**결정 (소유자)**
- 출력 프리셋: Compact / Standard(기본) / Extended **+ Custom**(필드 직접 선택).
- 표준이 있는 부분은 표준을 따르고, 없는 부분은 Folio 규칙으로 정하고 이 문서에 적는다.
  - arXiv: arXiv 공식 필드(`eprint`/`archivePrefix`/`primaryClass`) **+ `howpublished = {arXiv preprint arXiv:ID}`**. 컴파일 결과 고전 스타일은 `eprint`를 출력하지 않아 공식 형식만으로는 arXiv 번호가 참고문헌에 전혀 나오지 않았다(5개 스타일 모두 0회). `howpublished`를 함께 넣으면 정확히 1회 출력, 중복 없음(§7.3 제안이 맞았음).
  - 비ASCII 문자: Classic BibTeX 표준 표기(`{\"a}`, `{\'e}`, `{\ss}` 등)로 변환. 표현할 수 없는 문자는 그대로 두고 경고.
  - 필드 순서: §7.6 순서(title, author, booktitle/journal, year, pages, volume, number, doi, url, …).

**구현됨**
- 프리셋 Compact / Standard(기본) / Extended / Custom, §7.6 필드 순서, 모든 프리셋에서 같은 값. 규칙(Folio 정의):
  - Compact: title, author, booktitle/journal, year, pages, volume/number, arXiv 식별자. 학회명 + 쪽수/권으로 특정되지 않으면 DOI(없으면 URL) 추가.
  - Standard: Compact + DOI, DOI가 없으면 공식 URL, 시리즈(LNCS 등)가 있으면 series + volume, 책·챕터는 publisher.
  - Extended: 확인된 필드 전부(URL, publisher, series, editor, ISBN). 데이터가 없으면 Standard와 같아도 정상.
  - Custom: 필수 필드 + 사용자가 고른 그룹(쪽수, 권호, DOI, URL, 시리즈, 출판사, 편집자, ISBN).
- 비ASCII → Classic BibTeX 악센트(`{\"a}`, `{\'e}`, `{\c{c}}`, `{\ss}`…); 변환할 수 없는 문자는 그대로 두고 경고 목록에 남김. 식별자 필드(DOI/URL/eprint)는 변환·escape하지 않음.
- 읽기 화면 툴바의 **BibTeX 복사** + 프리셋 선택(브라우저별 기억). `bib.txt?preset=`로 저장 없이 렌더.
- 같은 논문 판정에 저자 목록 비교(첫 저자 일치 + 짧은 쪽 목록의 절반 이상 공통). 저자 정보가 없으면 동점 후보의 첫 저자가 모두 같을 때만 자동 선택.
- Provider: dblp(SPARQL: DOI → 정확한 제목 → 모든 단어 → prefix 검색), Crossref(DOI), arXiv API. 소스 실패는 `lookup_error`로 기록하고 "못 찾음"과 구분. 장애 중에는 출판본을 preprint로 낮추지 않음.
- 같은 논문 판정: 제목 유사도(0.93 / 회색 지대 0.75, 보정 필요) + 저자 목록 비교. 학회판 우선, 다른 출판본은 `alternates`.
- 레코드와 출처 저장(`bib.record`), 인용 키 고정, 직접 붙여 넣은 항목은 그대로.
- 실제 응답 녹화 테스트(`backend/tests/fixtures/bib_live.json`).

**검증 (2026-11-30)**
- 컴파일 매트릭스: 4 프리셋 × 5 스타일(plain, unsrt, plainnat, abbrvnat, IEEEtran; TeX Live 2026, pdfLaTeX + T1) = 20회, 9개 항목(NeurIPS, ICLR, CVPR, ECCV/LNCS, TPAMI, Crossref 저널, arXiv, 악센트·베트남어 이름, 깨진 중괄호 + 약어). 모두 컴파일 성공, BibTeX 경고 0·오류 0, PDF 텍스트·이미지로 악센트(베트남어 겹악센트 포함)·약어 보호·arXiv 번호 확인.
- 학회 전용 `.bst`(CVPR `ieee_fullname`, ACL `acl_natbib`, ICML)는 아직 미검증(템플릿 다운로드 필요).
- 독립 코드 리뷰 11건 반영: LaTeX 변환이 표시 이름·인용 키를 망가뜨리던 문제(García → garca, 재검색 시 저자 불일치), 같은 성(Kim, Lee) 반복 시 저자 비교 실패, 겹악센트·분해된 문자·아래 악센트 순서, 변환 불가 문자 경고, 악센트 대문자 약어 보호, LNCS volume/series 짝, Compact의 식별자·`@book` publisher, 깨진 중괄호, 설정 마이그레이션. 각 항목 회귀 테스트 있음.
- Folio 규칙 추가: 아래 악센트(`\d`, `\c`, `\b`, `\k`)는 가장 바깥에(`{\d{\u{a}}}`) — 반대 순서는 pdfLaTeX에서 위 악센트가 떨어져 나온다. Classic BibTeX 표기가 없는 문자(`Đ`, CJK 등)는 그대로 두고 서지 탭에 경고.

**남은 일 (이 문서의 §11과 대응)**
- Venue Registry(학회별 공식 명칭; 지금은 dblp의 프로시딩스 제목), 저자 "Last, First" 정책(dblp 이름이 나뉘지 않음), 같은 출판본 안의 필드 보완(DOI → Crossref), 철회 논문 표시, `.bst` 컴파일 테스트, 회귀 코퍼스와 임계값 보정, TheRightBibTeX 검토(라이선스 확인 후).

## 0. 핵심 요약

Folio는 서지정보 관리 프로그램이 아니라 **연구자용 local-first PDF Reader**다. Moonlight와 유사한 사용 경험/포크라는 발상에서 시작했으며, 제품 또는 개별 기능의 독창성 확보가 목적은 아니다. 개발자 자신이 논문을 읽고 쓰면서 겪는 불편을 해결하는 것이 우선이다. 실제 Moonlight 코드의 포크 여부나 라이선스는 이 문서에서 확인하지 않았다.

기존 PDF Reader와 Zotero를 사용하더라도 BibTeX마다 필드 순서, 저자 표기, 학회명, citation key 등이 달라 직접 수정하는 일이 잦고, 필요한 정보가 빠져 있거나 정식 출판본 대신 arXiv가 인용되는 경우가 있다. Folio는 이 불편을 해결한다.

**목표 UX: PDF 열기 → Copy BibTeX → Overleaf의 `.bib`에 그대로 붙여넣기.**

- AI/Computer Science 연구에 먼저 최적화하되, 타 분야를 배제하지 않는다.
- 여러 신뢰 가능한 학술 DB와 공식 Proceedings를 조회하고, 동일 논문 및 출판 버전을 검증한 뒤 누락된 필드를 보완한다.
- 정규화 및 BibTeX 출력은 결정론적 코드로 처리한다. LLM이 서지정보를 생성하거나 추측하지 않는다.
- Jev(TypeSafe AI)는 선택적 연결 기능으로, 규칙 기반 매칭이 모호할 때 기존 후보의 평가만 보조할 수 있다. 기본 기능은 Jev 없이 완전히 작동해야 한다.
- 출력 프리셋은 **Compact / Standard / Extended**. Standard를 기본값으로 제안한다. 세 프리셋의 정확성은 동일하고 포함 필드의 상세도만 달라진다.
- 단일 전 세계 표준 BibTeX 형식이 없는 부분은 Folio 자체 규칙으로 정의하고 문서화한다. 국제 표준이라고 주장하지 않는다.

제품 메시지 후보: `Read. Copy. Cite.` / `Consistent, source-backed, Overleaf-ready BibTeX.`

## 1. 제품 범위와 비목표

| 기능 | 역할 |
| --- | --- |
| PDF Reader | 제품의 본질. 빠르고 쾌적한 논문 열람 |
| Folder Management | 폴더 단위 논문 분류 및 관리 |
| AI Assistant | 읽는 과정의 이해 보조; Citation Engine과 독립 |
| Citation Engine | 정확한 BibTeX를 일관된 형식으로 즉시 출력 |

비목표: Zotero/Mendeley의 전 기능 대체, 자체 논문 검색 플랫폼, 인용 그래프, 모델·데이터셋 카탈로그, Overleaf 플러그인/계정 연동, 자동으로 관련 연구를 추천하는 LLM, 인용 문장이 논문의 주장을 지지하는지 검증하는 기능. 폴더 단위 `.bib` 내보내기는 후속 기능 후보이지 MVP 필수는 아니다.

AI/CS 특화는 데이터베이스 선택, 학회명 레지스트리, 출판 버전 판별, 공식 템플릿 호환성에 집중한다. 내부 데이터 모델 및 Provider 인터페이스는 분야 중립적으로 설계한다.

## 2. 조사 결과: 실제 학계의 BibTeX 관행

### 2.1 하나의 정답 BibTeX는 없다

BibTeX는 서지 데이터의 구조와 entry type을 제공하며, 최종 References의 정렬, 저자 축약, 인용 번호 및 구두점은 LaTeX의 bibliography style (`.bst`)이 결정한다. `.bib`에서 사용하는 필드의 순서와 citation key 형식은 일반적으로 학회가 강제하지 않는다.

같은 논문도 DBLP, Crossref, Google Scholar, 공식 출판사에서 서로 다른 형식으로 제공된다. 정식 출판본과 preprint는 서로 다른 서지 레코드로 취급해야 한다. 공식 BibTeX를 그대로 복사해도 일관성이 보장되지 않는다.

따라서 Folio는 **데이터의 사실 정확성, 동일 출판 버전 검증, 출력 형식의 일관성**을 분리하여 해결한다.

### 2.2 학회 지침과 공식 템플릿

| 학회/생태계 | 조사 결과 및 적용 방향 |
| --- | --- |
| CVPR/ICCV | CVPR 2026 지침은 arXiv 연구가 이후 동료 심사 venue에 출판되었는지 확인하고 해당 버전을 인용할 것을 권고. 공식 템플릿 사용. |
| NeurIPS | 공식 템플릿의 bibliography 스타일에 맞추되, Folio에서 최종 Reference 렌더링을 강제하지 않는다. |
| ICML | 공식 LaTeX 스타일 사용. PMLR Proceedings가 정식 출판 기록. 페이지 등 확인 가능한 출판정보를 유지한다. |
| ICLR | 공개 OpenReview의 공식 출판본과 단순 submission을 구분. 공식 템플릿으로 테스트. |
| ACL/EMNLP/ARR | 정확한 저자·제목·연도·식별자, 공식 출처 우선. 자동 추출 결과 확인 및 생성형 AI를 이용한 Reference 포맷 변환 회피 권고. 기존 preprint를 대체하는 refereed publication을 함께 또는 대신 인용. |

공식 지침은 연도별 변경될 수 있다. CVPR 2026 및 ARR의 관련 내용은 작성일에 재확인했다. ICML의 세부 camera-ready 요구, 모든 학회의 `.bst` 파일명/버전 및 스타일의 출력 동작은 구현 시 다시 확인한다. 학회별 출력 프리셋을 만들기보다 **공통 BibTeX 데이터 + 학회 공식 스타일**을 우선한다.

### 2.3 공식 arXiv BibTeX의 연도 차이 (실제 확인 사례)

`https://arxiv.org/bibtex/1706.03762`의 작성일 응답에는 `@misc`, `year={2023}`, `eprint={1706.03762}`가 포함된다. Attention Is All You Need는 최초 arXiv 등록이 2017년이고 NeurIPS 2017 정식 출판본도 존재한다. 따라서 공식 export의 연도를 최초 공개 연도나 학회 출판 연도로 무조건 해석하면 안 된다.

이 사례는 arXiv의 모든 export가 동일한 규칙으로 연도를 산정한다는 증명은 아니다. 버전별 등록 시각 및 공식 출판 기록을 별도로 사용한다.

## 3. 데이터 소스 및 접근 정책

### 3.1 Provider 우선순위 (제안)

| Provider | 우선순위 | 역할 / 제약 |
| --- | --- | --- |
| DBLP | P0 | CS 학회·저널 식별, BibTeX, 공식 venue 정보. 모든 논문을 포함하지 않음. |
| Crossref / DOI resolver | P0 | 전 분야 DOI 및 출판사 등록 메타데이터, 누락 필드 보완. |
| arXiv | P0 | 최신 preprint, 수정본, 제출 이력, journal_ref 및 DOI 링크. |
| OpenReview | P1 (ICLR 지원 시 사실상 핵심) | 공식 채택/출판 상태, 공개 submission 식별. 심사 중인 논문을 학회 출판본으로 분류 금지. |
| CVF Open Access | P1 | CVPR, ICCV, WACV 등의 공식 Proceedings 검증. |
| PMLR | P1 | ICML, AISTATS, CoRL 등 Proceedings, 페이지·volume·series. |
| NeurIPS Proceedings | P1 | NeurIPS 공식 출판정보. |
| ACL Anthology | P1 | ACL/EMNLP/NAACL/Findings 등 공식 출판정보. |
| DataCite | P1 | arXiv DOI, 타 등록기관 DOI의 메타데이터 확인. DOI resolver를 통해 접근 가능. |
| OpenAlex | P2 | 검색 후보 발굴, 여러 분야의 커버리지 확대. 자동으로 authoritative source로 취급하지 않음. |
| Semantic Scholar | P2 | 후보 발굴 보조. 상업적 사용 및 API 제한 별도 검토. |
| PubMed, INSPIRE, zbMATH Open 등 | 후속 | 타 분야 확장. |

Google Scholar는 공식 공개 검색 API가 없어 핵심 Provider로 삼지 않는다. 무단 scraping이나 제3자 유료 API를 기본 기능에 강제하지 않는다.

DBLP는 공식 FAQ 기준 `cs.*` arXiv 논문을 월 단위로 등록하고, 최초 DBLP 수록 이후 arXiv의 수정 사항을 동기화하지 않는다. arXiv와 정식 출판본도 별도 레코드로 관리한다. 따라서 DBLP만으로는 최신 AI 논문 및 출판 상태를 충분히 처리할 수 없다.

### 3.2 API 접근 방법

```http
GET https://dblp.org/search/publ/api?q=<urlencoded-title>&format=json&h=20
GET https://dblp.org/rec/<dblp-key>.bib
GET https://api.crossref.org/works/<doi>
GET https://api.crossref.org/works?query.bibliographic=<urlencoded-query>&rows=10
GET https://export.arxiv.org/api/query?id_list=<arxiv-id>
GET https://arxiv.org/bibtex/<arxiv-id>
```

DOI content negotiation:

```bash
curl -L -H 'Accept: application/vnd.citationstyles.csl+json' 'https://doi.org/<doi>'
curl -L -H 'Accept: application/x-bibtex' 'https://doi.org/<doi>'
```

가능하면 구조화된 원본 데이터를 사용하고, BibTeX는 적절한 parser를 통해 읽는다. DOI content negotiation은 여러 DOI 등록기관을 지원하지만 스키마 변환 과정에서 정보가 누락될 수 있다. HTML landing page를 BibTeX로 오인하지 않도록 HTTP status, content type, 실제 parse 결과를 확인한다.

DBLP, Crossref, arXiv는 일반적인 공개 조회에 유료 계정이 필요하지 않으므로 MVP를 무료 API 기반으로 설계할 수 있다. 단, 무료와 무제한/상업적 재사용 허용은 다른 개념이다. Provider마다 최신 API 제한, User-Agent/contact 요청, 라이선스, 캐싱 조건, 접근 정책을 확인하고 기록해야 한다. 공식 Proceedings의 웹 접근 가능성이 자동화 수집 허가를 의미하지 않는다. 이전 대화에서 제시한 호출 한도 수치는 변경 가능성이 있어 고정 사양에서 제외한다.

## 4. Citation Engine 아키텍처

```mermaid
flowchart TD
  PDF[Local PDF / existing metadata] --> EX[Identifier and metadata extraction]
  EX --> P[Provider coordinator / local cache]
  P --> D[DBLP]
  P --> C[Crossref / DOI]
  P --> A[arXiv]
  P --> O[Official Proceedings / OpenReview]
  D --> R[Identity and version resolution]
  C --> R
  A --> R
  O --> R
  R -->|Ambiguous| F[Optional semantic ranking / manual review]
  F --> V[Deterministic validation]
  R -->|Confirmed| V
  V --> M[Field-level merge and provenance]
  M --> N[Canonical metadata]
  N --> B[BibTeX serializer and validation]
  B --> U[Compact / Standard / Extended]
  U --> X[Copy to clipboard / optional .bib export]
```

### 4.1 모듈 경계 (언어 독립적 설계 제안)

```text
PdfMetadataExtractor
MetadataProvider             # search(query), fetch(identifier), capability metadata
ProviderCoordinator          # parallel lookup, targeted second pass, rate limits, cache
IdentityResolver             # same work / different work / uncertain
VersionResolver              # preprint, submitted, accepted, published, withdrawn, etc.
SemanticResolver (optional)  # rank existing candidates only
FieldResolver                # validate and merge same manifestation only
VenueRegistry                # venue identity, track, year, canonical display name
CitationKeyAllocator         # stable keys and collision handling
BibTeXSerializer             # deterministic formatting by profile
BibTeXValidator              # parse / mandatory fields / escaping / key checks
CitationStore                # records, provenance, selected version, cached results
```

기존 Folio 저장소 구조, 기술 스택, PDF 처리 방식, local storage 및 UI 패턴을 먼저 파악한다. 위 이름은 설계 예시이며 새 언어, 서버, 런타임을 강제로 도입하지 않는다.

### 4.2 Canonical data model

`work`(연구 결과의 개념적 동일성)와 `manifestation`(개별 preprint/학회/저널 출판 레코드)을 구분한다.

```ts
// 개념적 TypeScript 의사 코드; 실제 스키마는 기존 앱 기술 스택에 맞출 것.
type Evidence<T> = {
  value: T;
  provider: string;
  sourceUrl: string;
  sourceRecordId: string;
  retrievedAt: string;
  manifestationId: string;
};
type Person = {
  given?: string;
  family?: string;
  suffix?: string;
  literal?: string; // 단체 저자 또는 안전하게 분리할 수 없는 이름
  orcid?: string;
};
type PublicationStatus =
  'preprint' | 'submitted' | 'accepted' | 'published' |
  'withdrawn' | 'retracted' | 'unknown';
```

논문 레코드는 제목, 순서가 보존된 저자, publication type/status, 연도 및 날짜(online/issue/최초 공개/수정본 구분), venue id/name/track, pages, article number, volume, issue, series, publisher, editor, DOI, URL, arXiv ID/version/category, OpenReview/DBLP ID, relation, evidence, 충돌 및 누락 상태를 보존한다. 내부 필드명과 BibTeX 필드명을 분리한다.

각 필드에는 provenance(출처)를 저장한다. 원본 응답 또는 필요한 근거를 보관하고, 정규화된 값 및 사용자 수정값을 구분한다. CSL-JSON은 상호운용성 참고용으로 유용하지만 출처 및 버전 관계에 필요한 Folio 고유 필드를 별도로 관리한다.

## 5. 논문 식별 및 출판 버전 결정

### 5.1 기본 순서

1. PDF 첫 페이지와 내장 메타데이터에서 제목·저자·DOI·arXiv ID 추출. 파일명은 보조 단서. 문서 전체의 References에 등장하는 DOI를 대상 논문의 DOI로 선택하지 않도록 위치와 문맥을 검증한다.
2. 명시적 식별자 조회 및 제목/저자 검색을 수행. 동일 논문의 정식 출판 버전 탐색을 위해 필요한 Provider를 병렬 또는 단계적으로 조회한다.
3. 후보를 work 단위로 묶되 개별 출판 버전은 구분한다. 정규화된 제목, 저자, 연도, ID, 공식 cross-link를 비교한다.
4. 모호하지 않을 때만 자동 확정. 불명확한 경우 선택 후보를 표시한다.
5. 동일 manifestation으로 검증된 데이터만 필드별 보완한다. 전체 BibTeX를 무조건 합치지 않는다.
6. 사용자가 명시적으로 특정 버전을 선택한 경우 이를 유지한다. 기본은 검증된 정식 출판본 우선이다.

| 증거 | 기본 동작 |
| --- | --- |
| DOI/arXiv ID 정확히 일치 + 제목·저자에 중대한 모순 없음 | 해당 레코드 자동 선택 가능 |
| 공식적으로 연결된 preprint ↔ publication | 동일 work 관계 인정 가능 |
| 정규화 제목 및 저자 전체 일치 + 버전 증거 충분 | 자동 선택 후보 |
| 제목 변경, 저자 추가, 유사 제목 다수 | 추가 근거 조회; 필요 시 Jev/수동 확인 |
| 동일 제목만 존재 | 자동 확정 금지 |
| 서로 다른 DOI | 곧바로 동일 출판본으로 병합 금지; 별도 버전 관계 여부 검증 |
| 식별자가 다른 논문을 가리키는 등 명백한 충돌 | 자동 확정 금지 |
| API 실패/타임아웃 | 조회 실패 또는 부분 결과로 구분; 미출판으로 확정 금지 |

제목·저자 유사도 알고리즘 및 threshold는 실제 데이터셋에서 보정한다. 임의의 `0.9` 같은 기준을 최종 규격으로 정하지 않는다. 검색 결과 부재는 미출판의 증명이 아니다.

### 5.2 출판 버전 선택 정책

| 상황 | 정책 |
| --- | --- |
| arXiv만 확인 | 검증된 arXiv preprint 출력; 정식본 미확인 상태 표시 |
| arXiv와 동일 연구의 정식 학회 논문 | 정식 학회본 기본 선택 |
| 정식 저널 논문과 동일한 preprint | 정식 저널본 기본 선택 |
| 학회 논문 및 저널 확장판 | 서로 다른 출판물로 유지; 무조건 최신 저널로 대체하지 않음 |
| Workshop/Findings/Main | 각각의 트랙 및 출판 정체성 보존; 자동 합치기 금지 |
| OpenReview 공개 submission | 채택/출판이 확인되지 않으면 preprint/submitted로 분류 |
| ICLR 공식 출판본 | 공식 venue/status 검증 후 `@inproceedings` |
| 채택되었으나 Proceedings 미출판 | accepted 상태 별도 표시; 존재하지 않는 volume/pages/DOI 생성 금지 |
| 철회/취소/retraction | 경고하고 자동 추천 제외; 사용자가 필요 시 명시적으로 선택 |
| 특정 arXiv 수정본 인용 | 해당 version의 제목·저자·연도·ID를 사용 |

논문에 존재하는 구체적 내용이 preprint에만 있거나 정식본과 상당히 달라졌다면 사용자가 PDF에 해당하는 버전을 직접 선택할 수 있어야 한다.

### 5.3 필드별 충돌 및 누락 처리

- 출판사/공식 Proceedings의 정확한 출판 기록 및 DOI 등록정보를 우선 근거로 삼고, DBLP는 CS 식별과 venue 정리에 적극 활용한다. 단일 Provider의 전 필드가 항상 우수하다고 가정하지 않는다.
- arXiv 필드는 arXiv 레코드 자체를 우선한다. 학회 연도와 arXiv 연도, 서로 다른 판본의 저자 목록 및 페이지를 섞지 않는다.
- 충돌이 해결되지 않은 핵심 필드는 사용자 확인 대상으로 남긴다. 비핵심 필드의 누락은 허용한다. 빈 필드나 추측값을 출력하지 않는다.
- 페이지가 본래 없는 ICLR/OpenReview 논문이나 article number 기반 저널은 결손으로 처리하지 않는다. PDF의 자체 페이지 수를 출판 페이지 범위로 변환하지 않는다.
- `missing`, `not_applicable`, `conflict`, `unavailable`을 구분한다. 완전성은 실제 적용 가능한 필드 기준으로 판단한다.

## 6. Jev (선택적 후보 평가)

TypeSafe의 Jev는 미리 정의된 선택지에 대한 typed answer를 반환하는 판단 모델이다. 공식 문서의 Choice는 선택 결과, 확률, confidence를 반환한다. 일반 텍스트를 생성하는 LLM과 달리 출력 후보를 제한할 수 있지만 잘못된 판단까지 방지하는 것은 아니다.

### 연결 원칙

- 기본값 OFF, optional BYOK. API key가 없거나 실패해도 정상적으로 조회/복사/수동 선택 가능.
- 로컬의 결정론적 검증으로 확정되지 않는 사례에서만 선택적으로 사용.
- PDF 전체를 보내지 않고, 사용자에게 알린 뒤 필요한 제목·저자·연도·abstract 일부/공개 메타데이터만 전송. 미공개·익명 심사 자료는 기본 전송 금지. API key는 OS secure storage 등 기존 앱 보안 체계 활용.
- Jev가 BibTeX를 작성하거나 서지 필드를 수정하거나 새로운 ID/학회명을 만들지 못하도록 인터페이스 제한.
- 반환된 후보는 다시 결정론적 검증. 추가 증거가 없으면 자동 확정하지 않고 사용자 확인. `None` 옵션과 높은 confidence도 정답 보장은 아님.

```text
State: Target metadata + already retrieved candidate records
Question: Which candidate, if any, is the published version of the target work?
Options: candidate_1, candidate_2, ..., none, insufficient_evidence
Output: existing candidate IDs, choice/probabilities/confidence
Postcondition: hard conflicts cannot be overridden; require supporting evidence
```

대체 가능한 `SemanticResolver` 인터페이스를 사용하고, 실제 도입 여부는 deterministic-only baseline과 비교한 뒤 결정한다. 모델 버전, 사용 비용, API schema, confidence calibration, 후보 순서 민감도는 실험으로 확인한다. 초기 조사에서 직접적으로 유사한 Jev 기반 BibTeX 도구를 찾지 못했지만 최초 구현을 주장할 근거는 아니다. 가격은 변경 가능하므로 사양에 고정하지 않는다.

## 7. Folio BibTeX 규격 후보 (Folio Citation Standard v0.1)

### 7.1 호환성 및 세 프리셋

Classic BibTeX를 기본으로 사용한다. 주요 AI/CS 학회가 제공하는 `.bst` 및 Overleaf 환경에서 사용할 수 있어야 한다. BibLaTeX 전용 entry type이나 외부 macro/별도 `@proceedings` 레코드의 존재에 의존하지 않는다.

| 필드 | Compact | Standard (기본) | Extended |
| --- | :---: | :---: | :---: |
| title, author, year | 포함 | 포함 | 포함 |
| booktitle / journal | 포함 | 포함 | 포함 |
| pages (존재하는 경우) | 포함 | 포함 | 포함 |
| volume / number (해당되는 경우) | 포함 | 포함 | 포함 |
| DOI | 조건부* | 포함 | 포함 |
| URL | 조건부* | 조건부* | 포함 |
| publisher / series / editor | 필수·식별에 필요 시 | 의미 있는 경우 | 포함 |
| month / address / ISBN / ISSN | 필수·식별에 필요 시 | 보통 제외 | 포함 |
| arXiv 식별자 | 포함 | 포함 | 포함 |
| note | 의미상 필요한 경우 | 의미상 필요한 경우 | 의미상 필요한 경우 |
| abstract / keywords / timestamp / bibsource | 제외 | 제외 | 제외 |

모든 `포함`은 존재하고 검증된 경우에 한한다. *DOI 또는 URL은 논문을 정확하게 식별하는 데 필요한 경우 Compact에서도 보존한다. Standard에서는 DOI가 없으면 공식 landing URL을 유지하며, DOI가 있더라도 학회 요구나 식별상 필요한 경우 URL을 함께 출력한다. 이 정책은 이전 제안(Compact DOI 일괄 제외)을 정확한 식별자 보존이라는 목표에 맞추어 보완한 것이다. ACL/ARR 등에서는 정확한 식별자가 중요하다. **Compact가 필수 필드를 삭제하거나 잘못된 정보를 출력해서는 안 된다.**

Classic BibTeX에서 `eid`/article-number는 `.bst`마다 지원이 다르므로 내부 모델에 반드시 보존하고, 검증된 article number의 `pages` 또는 `note` 호환 출력 정책을 실제 스타일 테스트 후 확정한다. ISSN/ISBN은 해당 entry에 맞을 때만 포함한다.

### 7.2 Entry type

| Publication type | Classic BibTeX type |
| --- | --- |
| Conference / 정식 Workshop Proceedings | `@inproceedings` |
| Journal | `@article` |
| arXiv / 일반 preprint | `@misc` |
| Technical report | `@techreport` |
| Thesis | `@phdthesis` / `@mastersthesis` |
| Book / chapter | `@book` / `@incollection` |
| Website / software 등 | `@misc` (후속 범위) |

타입별 필수 필드도 적용한다. 예를 들어 `@inproceedings`는 author/title/booktitle/year, `@article`은 author/title/journal/year, `@techreport`는 institution, thesis는 school 등을 갖추도록 한다. 고전 BibTeX에서 `@misc`에 필수 필드가 없더라도 Folio는 논문 인용에 title/author/year/확인 가능한 식별 근거를 요구한다. 누락되면 경고 또는 미확정 상태로 표시한다.

### 7.3 arXiv 처리 상세

AI 분야에서 `@article` + `journal = {arXiv preprint arXiv:...}`가 널리 쓰이지만, arXiv 자체는 저널이 아니다. arXiv 공식 export는 `@misc` + `eprint`, `archivePrefix`, `primaryClass`, URL을 제공한다. Folio 자체 기본 정책은 **`@misc` + `howpublished`**로 제안한다. 기존 `.bst`에서도 식별자가 표시될 가능성을 높이기 위함이다. `eprint` 등은 내부에 보존하되, 기본 출력에서는 중복 표시 우려가 있어 제외한다. 실제 주요 템플릿 테스트 후 최종 확정한다.

Standard 예시 (가상의 preprint; 실제 데이터 출력 형식만 설명):

```bibtex
@misc{example2026paper,
  title        = {Example Paper},
  author       = {Example, Alice and Example, Bob},
  year         = {2026},
  howpublished = {arXiv preprint arXiv:YYMM.NNNNN},
  url          = {https://arxiv.org/abs/YYMM.NNNNN}
}
```

위 예시는 가상의 논문과 placeholder ID로, 실제 인용에 사용하지 않는다. Compact는 `howpublished`의 arXiv ID를 유지하고 URL을 생략할 수 있다. Standard는 검증된 DOI가 있으면 추가한다. Extended는 공식 URL 및 해당 버전의 확인된 날짜 등을 추가한다. `10.48550/arXiv.<id>` 형식을 알고 있더라도 실제 DataCite 등록과 해당 논문 일치를 확인하지 않고 생성하지 않는다.

버전 정책 제안:

- 일반 preprint 인용은 원칙적으로 최초 공개 연도 및 unversioned ID 사용. 내부에 최초 공개/최신 수정 날짜 모두 보존.
- 최초 버전과 최신 버전의 제목·저자가 실질적으로 다른 경우, 최초 연도와 최신 메타데이터를 무조건 섞지 않는다. 선택한 특정 버전의 날짜, title, authors, `vN` ID를 일치시킨다.
- 특정 version을 지칭한다면 `vN` ID, version 연도 및 공식 version URL 사용. 버전 전용 DOI는 등록 확인 시에만 사용.
- 동일 연구의 정식본 확인 시 해당 정식 출판 연도 및 metadata 사용. 이미 발급된 citation key는 자동 변경하지 않는다.

### 7.4 Citation key

기본 생성 규칙 후보: `firstAuthorSurname + year + firstSignificantTitleWord`.

예: `vaswani2017attention`, `he2016deep`, `kirillov2023segment`, `devlin2019bert`.

- 영문 소문자, ASCII 안전 문자. Unicode 이름을 key에만 transliteration할 때 결정론적인 라이브러리 사용. 실제 author 필드의 원문은 보존한다.
- 영문 stopword(A, An, The 등)를 제외한 제목 첫 유효 단어. 고정된 stopword 목록과 규칙 버전을 유지한다.
- 동명이인/동일 key 충돌 시 `a`, `b`, `c` suffix. 라이브러리 단위 할당 및 지속성 유지. 빈 author/연도 등의 예외도 명시적으로 처리한다.
- 프리셋, 재조회, 출판본 변경으로 기존 발급 key를 바꾸지 않는다. 사용자가 원하는 경우만 변경.
- 외부 Overleaf `.bib`를 읽지 않는 이상 외부 key 충돌은 보장할 수 없다. 추후 기존 `.bib` 가져오기/충돌 검사를 지원할 수 있다.

### 7.5 저자·제목·venue

저자: `Last, First`를 기본으로 하되 신뢰 가능한 구조화된 이름 데이터에 한한다. 전체 저자 목록 및 순서를 보존하고 `et al.`로 축약하지 않는다. 원문에 이니셜만 있으면 확장 추측 금지. 복합 성씨, particle, suffix, 한글·중국어 이름, 단체 저자(추가 중괄호) 및 이름 순서를 테스트한다. 안전하게 분리할 수 없는 이름은 원형을 보존한다.

제목: 원문을 보존하고 BERT, GPT-4, SAM 2, ImageNet 등 약어/고유명사의 대소문자 보호를 위한 중괄호를 추가할 수 있다. 원본 보호용 brace를 유지하고, 정규식/사전으로 안전한 경우만 추가 보호한다. 제목 전체를 무조건 이중 중괄호로 감싸거나 LLM으로 Title Case를 교정하지 않는다. 기존 TeX macro, 수식, 특수문자도 보존한다.

Venue Registry: `venueId + year + track` 기반으로 공식 명칭을 관리한다. 모든 프리셋에서 동일한 학회명을 사용하고 Compact라고 해서 학회명을 약어만으로 출력하지 않는다. 학회명 축약은 추후 별도 정책으로 고려할 수 있다.

| venueId | 대표 명칭 (연도별 실제 명칭 확인 필요) |
| --- | --- |
| cvpr | Proceedings of the IEEE/CVF Conference on Computer Vision and Pattern Recognition |
| iccv | Proceedings of the IEEE/CVF International Conference on Computer Vision |
| eccv | European Conference on Computer Vision (LNCS volume 및 part 별도 보존) |
| neurips | Advances in Neural Information Processing Systems |
| icml | Proceedings of the International Conference on Machine Learning (실제 ordinal/volume 확인) |
| iclr | International Conference on Learning Representations |
| aaai | Proceedings of the AAAI Conference on Artificial Intelligence |
| acl | Proceedings of the Annual Meeting of the Association for Computational Linguistics |
| wacv | Proceedings of the IEEE/CVF Winter Conference on Applications of Computer Vision |
| acmmm | Proceedings of the ACM International Conference on Multimedia |

위 표는 alias 정리 출발점이지 모든 연도에 적용할 정확한 문자열 사전이 아니다. 과거 IEEE/CVF 표기, NIPS, ACL Findings, workshop, demo/short track, 실제 Proceedings 이름과 ordinal을 확인한다. 임의로 합성한 공식 명칭을 출력하지 않고 알려지지 않은 venue는 원본 공식 명칭 유지.

### 7.6 Serializer 규칙

| 항목 | 기본 제안 |
| --- | --- |
| Entry/field case | 소문자 (필요한 표준 호환 필드 alias는 별도 처리) |
| Indentation | 공백 2칸 |
| Alignment | entry 내부 등호 정렬 |
| String values | 중괄호 |
| Field ordering | 타입별 고정 순서, 동일한 순서를 세 프리셋에서 공유 |
| Field order 예시 | title, author, booktitle/journal/howpublished, year, pages, volume, number, doi, url, series, publisher, editor, month, address, isbn, issn, note |
| Line wrapping | 기본 한 필드 한 줄; 임의 줄바꿈으로 값이 변경되지 않도록 처리 |
| Pages | `770--778` (확인된 범위만 정규화) |
| DOI | `10.xxx/...` bare identifier (URL prefix 제거; 원본 ID 의미 유지) |
| URL | 공식 landing URL 우선; 추적 파라미터/임의 링크 금지 |
| Empty fields | 생략 |
| Last field comma | 생략 |
| Entries | 빈 줄 1개로 구분, UTF-8 파일/클립보드 |
| External dependencies | `@string` 및 외부 crossref entry를 필요로 하지 않도록 인라인 해석 |
| LaTeX escaping | 실제 parser/serializer 사용; 기존 macro 및 brace를 이중 escaping하지 않음 |

Classic BibTeX + pdfLaTeX에서 Unicode가 항상 안전한 것은 아니다. 사용 가능한 Unicode→LaTeX 변환을 검증하고, 표현 불가능한 문자 또는 이름은 데이터 손실 없이 경고한다. 실제 엔진 및 template 조합을 테스트하여 기본 인코딩 정책을 확정한다. `%`, `&`, `_`, `#`, `$`, `{}`, `\\`, 악센트, 수식, URL/DOI 필드별 처리 차이를 테스트한다.

### 7.7 동일 출판본의 세 프리셋 예시

ResNet의 CVPR 2016 출판정보를 이용한 제안 형식이다. 아래 출력은 실제 API 결과를 그대로 복사한 것이 아니며 정식 fixture로 채택하기 전 공식 레코드와 다시 비교한다. Compact에서 DOI를 선택적으로 유지한다는 규칙과 아래 예시(페이지 및 공식 venue로 식별 충분하다고 가정)를 함께 적용한다.

**Compact**

```bibtex
@inproceedings{he2016deep,
  title     = {Deep Residual Learning for Image Recognition},
  author    = {He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},
  booktitle = {2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},
  year      = {2016},
  pages     = {770--778}
}
```

**Standard**

```bibtex
@inproceedings{he2016deep,
  title     = {Deep Residual Learning for Image Recognition},
  author    = {He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},
  booktitle = {2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},
  year      = {2016},
  pages     = {770--778},
  doi       = {10.1109/CVPR.2016.90}
}
```

**Extended**

```bibtex
@inproceedings{he2016deep,
  title     = {Deep Residual Learning for Image Recognition},
  author    = {He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},
  booktitle = {2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},
  year      = {2016},
  pages     = {770--778},
  doi       = {10.1109/CVPR.2016.90},
  url       = {https://doi.org/10.1109/CVPR.2016.90},
  publisher = {IEEE Computer Society}
}
```

프리셋은 포함 필드만 변경한다. Extended에서 추가 메타데이터가 실제로 없으면 Standard와 동일한 결과가 나와도 정상이다. Extended의 URL이 DOI URL과 동일 식별자를 반복하는 경우 허용 여부는 스타일 테스트 후 확정한다.

## 8. 기존 구현 및 참고 프로젝트

독창성 경쟁을 목표로 하지 않는다. 이미 비슷한 프로젝트가 존재한다는 것은 불편함이 여러 사용자에게 발생한다는 정성적인 증거다. 시장 규모, 수익화 가능성, 기존 도구 대비 정확도 우위를 입증하는 것은 아니다.

| 프로젝트 | 참고할 부분 | 링크 |
| --- | --- | --- |
| TheRightBibTeX | 가장 가까운 Citation Engine. 다중 소스 병렬 조회, 동일 work 그룹핑 및 version 구분, 필드별 출처, 출판본 우선, key 유지, 폴더·로컬 웹 UI, recorded fixtures. 공개 설명 기준 15개 이상 Provider. | [GitHub](https://github.com/marcpinet/therightbibtex), [PyPI](https://pypi.org/project/therightbibtex/) |
| BibCleaner | 기존 `.bib` 정리 및 누락 정보 보완, venue 및 이름 정규화 참고. | [GitHub](https://github.com/hzahera/BibCleaner) |
| Rebiber | DBLP/ACL 공식 출판 레코드 기반으로 기존 arXiv 인용을 갱신하는 방식. | [GitHub](https://github.com/yuchenlin/rebiber) |
| Better BibTeX for Zotero | key 생성/고정, LaTeX 변환, BibTeX export 구현 참고. | [Docs](https://retorque.re/zotero-better-bibtex/), [GitHub](https://github.com/retorquere/zotero-better-bibtex) |
| BibTeX Tidy | 기존 BibTeX 문자열 포맷 정리와 parser/formatter 참고. | [GitHub](https://github.com/FlamingTempura/bibtex-tidy) |
| Citation.js | CSL-JSON/BibTeX 등의 변환 및 structured metadata 처리 참고. | [GitHub](https://github.com/citation-js/citation-js) |
| Lume | 제품 형태가 유사한 로컬 academic paper organizer; PDF, AI 및 메타데이터 UX 참고. 공개 repo는 Prototype Stage로 표기. | [GitHub](https://github.com/LumeResearch/Lume) |
| Papyrus | macOS/iOS 기반 연구 논문 열람·정리 앱의 UX 참고. | [Website](https://zendax673.github.io/papyrus-release/index.html) |
| Zotero / Paperpile / JabRef | 기존 사용자 워크플로우 및 비교 평가의 baseline. | [Zotero](https://www.zotero.org/), [Paperpile](https://paperpile.com/), [JabRef](https://www.jabref.org/) |

추가 탐색 후보: [SimBiber](https://github.com/MLNLP-World/SimBiber), [BibTeX Updater](https://github.com/rpatrik96/bibtexupdater), [BibTeX Cleaning Agent](https://github.com/tohoku-nlp/bibtex-cleaning-agent). 이 세 프로젝트의 세부 구현은 이번 인계에서 재확인하지 않았으므로 사용 전 검토한다.

**개발 에이전트의 첫 조사 대상은 TheRightBibTeX.** README 기준으로 이 문서의 많은 설계 항목을 이미 구현하고 있다. 특히 `engine.py`, `sources/`, `bibtex.py`, `venues.py`, `query.py`, `pdfinfo.py`, `tests/`를 확인한다. 내부 구현과 테스트 품질을 직접 살펴보고 Folio에 적합한 재사용, 포팅 또는 참고 여부를 판단한다. BibCleaner/Rebiber의 venue mapping 및 공식본 갱신 방식, Better BibTeX의 key/escaping 로직도 참고한다.

기존 라이브러리의 실제 코드, 라이선스 호환성, 포함 데이터 및 의존성의 재배포 조건은 아직 감사하지 않았다. 코드 복사나 포크 전에 반드시 확인한다. 프로젝트가 공개되어 있다고 해서 코드 및 데이터의 모든 부분이 재배포 가능한 것은 아니다. 제품 전체를 기존 프로젝트에 종속시키거나 새로운 Python 런타임을 도입할지는 기존 Folio 구조와 비교해 결정한다.

## 9. UX 및 실패 처리

기본 화면은 기존 PDF 열람 UI를 방해하지 않는 metadata panel 또는 toolbar의 `Copy BibTeX` 액션을 사용한다. 복사 시 Standard가 기본값이며, 간단한 dropdown/segmented control에서 Compact/Extended 선택을 기억한다. 데이터 소스, 형식 세부사항을 매번 설정하게 하지 않는다.

| 상태 | UI 정책 |
| --- | --- |
| 확인된 레코드 | 바로 복사. 학회/연도 및 source link 표시. |
| 조회 중 | 진행 표시. 이미 캐시된 결과는 stale 여부를 표시. |
| preprint만 확인 | `Preprint · published version not found` 또는 동등한 표시. 절대 미출판 확정으로 표시하지 않음. |
| 후보 충돌 | 사용자가 제목/저자/venue/연도/ID 비교 후 선택. Jev는 선택적 추천. |
| 일부 필드 누락 | 실제 적용 필드가 누락된 경우에만 경고. 허용 가능한 부분 결과는 복사 가능. |
| API 연결 실패 | 재시도, 캐시 사용 또는 수동 입력. not found와 별도 상태. |
| 정식본 신규 발견 | 변경사항과 citation key 유지 사실 안내. 기존 사용자 선택을 덮어쓰지 않음. |
| 철회/retraction | 분명한 경고. 자동 추천 제외. |

Verified/Source-backed 표시는 실제 근거와 매칭 상태를 정확히 반영해야 한다. 모든 필드가 틀릴 가능성이 없다는 의미로 표시하지 않는다. 출처 세부내역은 필요할 때만 펼쳐볼 수 있도록 한다. PDF는 기본적으로 로컬에 유지하며 외부 Provider로는 필요한 서지 검색어만 보낸다.

## 10. 검증 및 평가 계획

### 10.1 테스트 계층

1. **Unit:** DOI/arXiv ID 파싱, 제목 정규화, 저자 이름, key 안정성/충돌, field-level merge, venue registry, parser/serializer, escaping.
2. **Recorded integration:** 실제 Provider 응답을 fixture로 저장하고 offline replay. 잘못된 ID, 중복, timeout, API schema 변경, 일부 조회 실패를 포함. Live API smoke test는 별도 수행.
3. **Golden output:** 각 entry type의 세 프리셋에 대해 예상 결과를 고정하고 regression 검증. 데이터 및 규칙의 버전을 고정하면 결과도 동일해야 한다.
4. **Compilation:** 공식 LaTeX 템플릿과 동일한 환경에서 각 프리셋의 `.bib`를 독립적으로 컴파일하고 `.blg`, `.bbl`, 최종 PDF를 확인한다. `\\nocite{*}`를 이용한 일괄 검증 가능. 단순 compile success가 서지 정확성까지 보장하지 않는다.
5. **UX:** PDF를 연 뒤 기본 BibTeX를 Overleaf에 붙여넣기까지 필요한 사용자 입력 및 수동 수정 횟수 측정.

### 10.2 필수 테스트 환경

| 환경 | 검증 대상 |
| --- | --- |
| CVPR/ICCV | 공식 IEEE/CVF 템플릿 및 `.bst` |
| NeurIPS | 해당 연도의 공식 템플릿 및 허용되는 natbib 스타일 |
| ICML | 해당 연도 공식 PMLR/ICML 템플릿 |
| ICLR | 해당 연도 공식 템플릿 |
| ACL/EMNLP | 공식 ACL 템플릿 및 `acl_natbib.bst` |
| ACM, IEEE Transactions | CS 저널 및 Proceedings 호환성 |
| Generic | `plain`, `unsrt`, `plainnat` 및 필요한 TeX 엔진 |

정확한 템플릿 파일명은 실제 다운로드한 release별로 고정한다. 컴파일 엔진, TeX Live 버전 및 template commit/version을 기록한다. DOI/URL/arXiv ID가 `.bbl`에서 실제로 출력되는지, 동일 정보가 중복 출력되지 않는지 검증한다. 학회가 요구하는 최종 인용 스타일 자체는 해당 템플릿이 담당한다.

### 10.3 Regression corpus

초기에는 대표 AI/CS 학회 논문 및 arXiv 중심의 50~100편으로 smoke test를 구성하고, 이후 학회별 20~50편, 전체 수백 편으로 확대하는 것을 제안한다. 표본 수는 개발 리소스에 따라 조정한다. 사용자 본인의 논문 라이브러리가 현실적인 평가 데이터셋이다.

필수 사례: 정식본만 존재, 최신 arXiv only, arXiv→학회, 제목 변경, 저자 추가, 연도 변경, workshop/main/Findings, 학회→저널 확장판, 공개 OpenReview submission vs 공식 채택, pages 없는 논문, article number, 이름에 Unicode/TeX, 단체 저자 및 대규모 저자, 수식 및 고유명사가 포함된 제목, 잘못된 DOI, 유사 제목, 철회 논문, 모든 API 실패, 외부 `.bib` key 충돌.

정답은 공식 출판 기록 및 arXiv version 정보를 직접 검증하여 만든다. DBLP 결과를 그대로 정답으로 설정하면 DBLP 기반 방법에 편향되므로 피한다. 비교군은 Zotero 기본 export, Zotero+Better BibTeX, DBLP 단독, DOI/Crossref 단독, TheRightBibTeX, Folio deterministic-only, Folio+optional Jev를 고려한다.

| Metric | 정의 / 목표 |
| --- | --- |
| Auto-match precision | 자동 확정 중 올바른 manifestation 비율. 최우선 최적화. |
| Auto-match coverage | 전체 평가 사례 중 자동 확정 가능 비율. precision과 함께 보고. |
| Metadata accuracy | 출력된 의미적 필드 중 공식 근거와 일치하는 비율. |
| Metadata completeness | 적용 가능하고 실제 확인 가능한 필드 중 포함된 비율. 프리셋별 평가. |
| Published-version resolution | 정식본이 실제 존재할 때 올바르게 찾아 제안하는 비율. |
| Wrong identifier rate | 다른 논문을 가리키는 DOI/URL/arXiv ID의 비율. 0을 목표. |
| Unsupported/generated fields | 유효한 출처 또는 명시된 결정론적 정규화 근거 없는 값의 수. 0 목표. |
| Compilation success | 대상 템플릿별 성공률, warning 및 식별자/대소문자 손상 별도 집계. |
| Format consistency | 동일 스키마와 프리셋 규칙 준수 및 출력 재현성. |
| Manual correction rate | BibTeX 복사 뒤 사용자가 수정해야 하는 사례 비율. |
| Latency | cold lookup 및 cache hit의 p50/p95. |

Jev 평가는 모호한 후보 subset에서 precision/coverage, calibration, 비용/지연, 후보 순서 민감도, none/insufficient-evidence 사례를 포함한다. 결과가 개선되지 않으면 optional resolver를 구현하지 않거나 기본 비활성화한다.

## 11. 구현 순서 (개발 에이전트용 제안)

- [ ] 기존 Folio repo의 PDF 추출, 저장소, UI 및 언어/의존성을 먼저 조사하고 설계에 맞춰 통합 지점을 정리.
- [ ] TheRightBibTeX 및 기타 관련 프로젝트의 코드/라이선스/데이터를 확인하고 재사용 전략 선택.
- [ ] 기존 기술 스택에 맞는 BibTeX parser/serializer 선정, canonical metadata 및 provenance model 정의.
- [ ] P0 Provider (DBLP, Crossref/DOI, arXiv) 구현과 offline fixtures 구축. OpenReview를 초기 ICLR 지원에 포함할지 판단.
- [ ] Identity/Version Resolver, field merge, key allocator, venue registry 최소 범위 구현.
- [ ] Standard / Compact / Extended serializer 및 golden outputs 작성.
- [ ] 기존 PDF Reader UI에 one-click copy, source/status, 간단한 preset switch, ambiguity handling 통합.
- [ ] 주요 공식 Proceedings 및 학회별 compile tests 추가, baseline 비교 및 정책 보완.
- [ ] Jev optional adapter는 deterministic baseline이 확보된 이후 평가/통합.
- [ ] 최종 규칙을 버전 관리되는 문서로 공개하고 실제 테스트 결과에 근거해 마케팅 문구 확정.

개발 에이전트는 위 순서를 강제로 고수하기보다 기존 코드 및 라이브러리를 먼저 확인한 뒤 최소 변경으로 계획을 수립한다. **독창성 증명이 아니라 실제로 자주 쓸 수 있는 안정적인 기능 완성이 우선**이다.

## 12. 확정 방향과 남은 결정

**확정 방향:** PDF Reader 중심; 폴더 분류; local-first; AI/CS 우선; 다중 출처 기반으로 정확하고 일관된 BibTeX; Overleaf에 바로 붙여넣는 단순한 UX; 생성형 AI로 서지정보를 만들지 않음; 선택적 Jev; 세 프리셋 구조. 독창성 자체는 목표가 아님.

**제안이므로 아직 확정하지 않은 것:** Standard의 기본값, Classic BibTeX 우선, Compact의 조건부 식별자, `@misc` + `howpublished`, 최초 arXiv 연도 정책, key 알고리즘, venue registry 표현, article-number mapping, Unicode/LaTeX 변환, P0/P1 분류, UI 위치, 성능 기준 및 구현 일정. 학회 요구와 실제 컴파일 결과를 바탕으로 변경 가능하다.

**조사 한계:** 공개 문서 및 repo 설명을 검토했지만 Folio repo 자체의 내부 코드는 읽지 않았다. 경쟁 도구를 직접 설치·실행하거나 API의 전체 coverage/정확도·rate limit을 계측하지 않았다. 실제 BibTeX compile suite와 Jev 매칭 benchmark도 수행하지 않았다. 따라서 완벽한 정확도·전 학회 호환성·Zero Error·최초 구현이라는 표현은 피한다. 생성형 AI의 서지정보 생성 경로를 제거할 수 있다는 것과 데이터/매칭 오류가 0이라는 것은 다르다.

## 13. 공식 자료 및 링크

아래 링크는 개발 시 다시 확인할 출처다. [재확인]은 이 인계 작성 과정에서 직접 확인한 페이지, [참고]는 이전 조사 또는 구현 참고 대상으로서 세부 정책의 최신 상태를 다시 확인해야 하는 페이지다.

### 공식 정책 및 BibTeX

- [재확인] CVPR 2026 Author Guidelines — https://cvpr.thecvf.com/Conferences/2026/AuthorGuidelines
- [재확인] ICML 2026 Author Instructions — https://icml.cc/Conferences/2026/AuthorInstructions
- [재확인] ACL Rolling Review guidelines on problematic references — https://github.com/acl-org/aclrollingreview/blob/main/references.md
- [재확인] ACL Rolling Review citation policy — https://www.aclweb.org/portal/content/acl-rolling-review
- [참고] NeurIPS — https://neurips.cc/
- [참고] ICLR — https://iclr.cc/
- [참고] Classic BibTeX documentation — https://ctan.org/pkg/bibtex
- [참고] Overleaf: Bibliography management with BibTeX — https://www.overleaf.com/learn/latex/Bibliography_management_with_bibtex

### 데이터 소스 및 API

- [재확인] DBLP Search API — https://dblp.org/faq/13501473.html
- [재확인] DBLP arXiv handling FAQ — https://dblp.org/faq/How%2Bdoes%2Bdblp%2Bhandle%2BarXiv%2Bpublications.html
- [참고] DBLP XML data — https://dblp.org/xml/
- [재확인] Crossref Content Negotiation — https://www.crossref.org/documentation/retrieve-metadata/content-negotiation
- [참고] Crossref REST API — https://www.crossref.org/documentation/retrieve-metadata/rest-api/
- [참고] arXiv API manual — https://info.arxiv.org/help/api/user-manual.html
- [재확인] arXiv official BibTeX example (Attention Is All You Need) — https://arxiv.org/bibtex/1706.03762
- [참고] arXiv record/version history — https://arxiv.org/abs/1706.03762
- [참고] DataCite API — https://support.datacite.org/docs/api
- [참고] OpenReview API — https://docs.openreview.net/
- [참고] CVF Open Access — https://openaccess.thecvf.com/
- [참고] PMLR — https://proceedings.mlr.press/
- [참고] NeurIPS Proceedings — https://proceedings.neurips.cc/
- [참고] ACL Anthology — https://aclanthology.org/
- [참고] BERT official citation metadata — https://aclanthology.org/N19-1423/
- [참고] OpenAlex documentation — https://docs.openalex.org/
- [참고] Semantic Scholar API — https://www.semanticscholar.org/product/api

### 기존 프로젝트 및 Jev

- [재확인] TheRightBibTeX public documentation — https://pypi.org/project/therightbibtex/
- [참고] TheRightBibTeX source — https://github.com/marcpinet/therightbibtex
- [재확인] BibCleaner — https://github.com/hzahera/BibCleaner
- [재확인] Rebiber — https://github.com/yuchenlin/rebiber
- [재확인] Lume — https://github.com/LumeResearch/Lume
- [참고] Better BibTeX — https://retorque.re/zotero-better-bibtex/
- [참고] BibTeX Tidy — https://github.com/FlamingTempura/bibtex-tidy
- [참고] Citation.js — https://citation.js.org/
- [재확인] TypeSafe Jev official quick start — https://docs.typesafe.ai/introduction/quickstart
- [재확인] TypeSafe ecosystem/tools — https://www.typesafeai.org/tools
- [참고] Awesome Jev community projects — https://github.com/hellogumbo/awesome-jev

---

**개발 방향 한 문장:** Folio는 논문을 읽는 연구자가 인용 정보를 고치기 위해 다른 사이트나 프로그램을 열 필요가 없도록 만드는 PDF Reader이며, Citation Engine은 신뢰할 수 있는 외부 서지정보를 비교·검증하여 일관된 Classic BibTeX로 출력하는 도구다.
